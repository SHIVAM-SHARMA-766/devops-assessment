"""Docker sandboxing. Only the worker imports this; the API has no Docker access.

Every container created here is hostile-by-assumption:

  * non-root user, all capabilities dropped, no-new-privileges
  * read-only root filesystem with small tmpfs mounts for the writable paths
  * memory, CPU, and PID limits
  * attached to an `internal` Docker network, so there is no route off the host
  * killed on a hard timeout

Candidate files are injected as base64 environment variables and written by the
container's own command. Two alternatives were tried and rejected: a bind mount
would resolve on the host, not inside the worker, because the worker talks to
the host's Docker daemon; and put_archive cannot write into /code because that
path is a tmpfs, which does not exist until the container starts.
"""

from __future__ import annotations

import base64
import shlex
import time
from dataclasses import dataclass

import docker
from docker.errors import APIError, ImageNotFound, NotFound

from app.config import settings

TERMINAL_PORT = 7681


@dataclass
class RunOutput:
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: int
    timed_out: bool


def get_client() -> docker.DockerClient:
    return docker.from_env()


def _materialise(files: dict[str, str]) -> tuple[dict[str, str], str]:
    """Turn files into env vars plus the shell that writes them into /code."""
    env: dict[str, str] = {}
    lines: list[str] = []
    for index, (name, content) in enumerate(files.items()):
        key = f"SBX_FILE_{index}"
        env[key] = base64.b64encode(content.encode()).decode()
        lines.append(f'printf %s "${key}" | base64 -d > {shlex.quote("/code/" + name)}')
    return env, " && ".join(lines)


def _truncate(raw: bytes) -> str:
    limit = settings.run_max_output_bytes
    text = raw.decode("utf-8", errors="replace")
    if len(text) > limit:
        return text[:limit] + f"\n...[truncated at {limit} bytes]"
    return text


HARDENING = dict(
    network_disabled=True,
    cap_drop=["ALL"],
    security_opt=["no-new-privileges"],
    read_only=True,
    user="1000:1000",
)


def run_code(
    *,
    image: str,
    command: str,
    files: dict[str, str],
    timeout: int,
    memory_mb: int | None = None,
    cpus: float | None = None,
) -> RunOutput:
    """Run candidate code once, in a throwaway container with no network."""
    client = get_client()
    memory_mb = memory_mb or settings.sandbox_mem_mb
    cpus = cpus or settings.sandbox_cpus

    env, writer = _materialise(files)
    # `timeout` inside the container as well as on the wait call: belt and
    # braces, because a wait timeout leaves the process running until killed.
    script = f"{writer} && timeout -s KILL {timeout} sh -c {shlex.quote(command)}"

    container = client.containers.create(
        image=image,
        command=["sh", "-c", script],
        environment=env,
        working_dir="/code",
        mem_limit=f"{memory_mb}m",
        memswap_limit=f"{memory_mb}m",
        nano_cpus=int(cpus * 1_000_000_000),
        pids_limit=settings.sandbox_pids,
        tmpfs={"/tmp": "rw,noexec,nosuid,size=32m", "/code": "rw,nosuid,size=32m,uid=1000,gid=1000"},
        labels={"assessment": "run"},
        **HARDENING,
    )
    started = time.monotonic()
    timed_out = False
    exit_code = -1
    try:
        container.start()
        try:
            exit_code = container.wait(timeout=timeout + 5).get("StatusCode", -1)
            # 137 is SIGKILL, which is how `timeout -s KILL` ends a runaway.
            if exit_code in (124, 137):
                timed_out = True
        except Exception:
            timed_out = True
            try:
                container.kill()
            except (APIError, NotFound):
                pass
            exit_code = 124

        stdout = _truncate(container.logs(stdout=True, stderr=False))
        stderr = _truncate(container.logs(stdout=False, stderr=True))
    finally:
        try:
            container.remove(force=True)
        except (APIError, NotFound):
            pass

    return RunOutput(
        stdout=stdout,
        stderr=stderr,
        exit_code=exit_code,
        duration_ms=int((time.monotonic() - started) * 1000),
        timed_out=timed_out,
    )


def start_terminal(
    *,
    name: str,
    image: str,
    flag: str,
    memory_mb: int,
    cpus: float,
    network_enabled: bool = False,
) -> str:
    """Start a long-lived shell container serving ttyd on the sandbox network."""
    client = get_client()
    destroy(name)

    network = settings.sandbox_network if not network_enabled else None

    container = client.containers.run(
        image=image,
        name=name,
        detach=True,
        environment={"EXAM_FLAG": flag},
        mem_limit=f"{memory_mb}m",
        memswap_limit=f"{memory_mb}m",
        nano_cpus=int(cpus * 1_000_000_000),
        pids_limit=settings.sandbox_pids,
        # The entrypoint needs these to plant the flag as root, then drops to
        # an unprivileged user before the candidate ever gets a prompt.
        cap_drop=["ALL"],
        cap_add=["CHOWN", "FOWNER", "FSETID", "SETUID", "SETGID"],
        security_opt=["no-new-privileges"],
        read_only=True,
        tmpfs={
            "/tmp": "rw,noexec,nosuid,size=64m",
            "/run": "rw,noexec,nosuid,size=16m",
            "/home/candidate": "rw,nosuid,size=64m,uid=1000,gid=1000",
            "/srv": "rw,nosuid,size=64m",
            "/var/tmp": "rw,nosuid,size=16m",
        },
        network=network,
        labels={"assessment": "sandbox"},
        restart_policy={"Name": "unless-stopped"},
    )
    return container.id


def destroy(name: str) -> None:
    client = get_client()
    try:
        client.containers.get(name).remove(force=True)
    except NotFound:
        pass
    except APIError:
        pass


def wait_ready(name: str, timeout: float = 30.0) -> bool:
    """Block until the container is actually serving a shell.

    docker run returns when the container has started, not when it is usable:
    the entrypoint still has to plant the flag and run the question's setup
    script before it execs ttyd. Reporting "ready" at the earlier moment let a
    candidate connect to a machine whose task had not been set up yet — which
    only showed up once the UI stopped polling every two seconds.

    ttyd is started last, so a port that accepts is a machine that is done.
    """
    client = get_client()
    deadline = time.monotonic() + timeout
    probe = ["bash", "-c", f"exec 3<>/dev/tcp/127.0.0.1/{TERMINAL_PORT}"]
    while time.monotonic() < deadline:
        try:
            container = client.containers.get(name)
            if container.status != "running":
                container.reload()
            if container.status == "running":
                result = container.exec_run(probe, user="root")
                if result.exit_code == 0:
                    return True
        except (NotFound, APIError):
            return False
        time.sleep(0.15)
    return False


def is_healthy(name: str) -> bool:
    try:
        return get_client().containers.get(name).status == "running"
    except (NotFound, APIError):
        return False


def ensure_image(image: str) -> bool:
    try:
        get_client().images.get(image)
        return True
    except (ImageNotFound, APIError):
        return False


def reap_idle(active_names: set[str]) -> int:
    """Remove sandbox containers whose attempt is finished."""
    client = get_client()
    removed = 0
    try:
        for container in client.containers.list(all=True, filters={"label": "assessment=sandbox"}):
            if container.name not in active_names:
                try:
                    container.remove(force=True)
                    removed += 1
                except APIError:
                    pass
    except APIError:
        pass
    return removed
