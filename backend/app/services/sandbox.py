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
import secrets
import shlex
import time
import uuid
from dataclasses import dataclass, field

import docker
from docker.errors import APIError, ImageNotFound, NotFound

from app.config import settings

TERMINAL_PORT = 7681

# A warm (pre-booted, not-yet-claimed) lab container carries the same
# ``assessment=sandbox`` label as a live one — so the same bookkeeping sees it —
# and is told apart only by this name prefix. Claiming one renames it, dropping
# the prefix, at which point it is a live lab in every respect. Name, not label,
# because a running container's labels cannot be changed but its name can.
WARM_PREFIX = "assessment-warm-"


def _is_warm(name: str) -> bool:
    return name.startswith(WARM_PREFIX)


def warm_profile(*, image: str, memory_mb: int, cpus: float,
                 network_enabled: bool) -> str:
    """The exact shape a warm container must have to stand in for a lab.

    Keyed on everything a claim cannot change after the fact — the image and the
    resource limits baked in at create time — so a candidate is never handed a
    warm machine with the wrong image or less memory than the question asked for.
    """
    return f"{image}|{memory_mb}|{cpus}|{int(network_enabled)}"


@dataclass
class RunOutput:
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: int
    timed_out: bool


@dataclass
class BatchOutput:
    """One submission built once and run against every test case."""
    runs: list[RunOutput] = field(default_factory=list)
    compiled: bool = True
    compile_stderr: str = ""
    duration_ms: int = 0
    # Set when the container itself never produced usable results — an image
    # that will not start, a daemon that refused. Distinct from the code being
    # wrong, and reported as such.
    error: str = ""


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


# The sandbox's report is one line per test case, tagged with a value the
# candidate's code cannot guess, so nothing it prints can be mistaken for the
# harness talking. Payloads are base64 so the bytes survive exactly — an
# `exact` comparison would otherwise turn on a trailing newline.
def _batch_script(*, writer: str, file_keys: list[str], count: int,
                  compile_command: str | None, run_command: str,
                  timeout: int, compile_timeout: int, limit: int, tag: str) -> str:
    """The shell the container runs: build once, then each case in turn.

    Written to be careful about the obvious ways a submission could interfere
    with its own grading now that the cases share a container:

      * the build and the source are made read-only before any candidate code
        runs, so one case cannot rewrite what the next one executes;
      * each case gets an empty working directory of its own, removed after;
      * the inputs arrive as environment variables which are copied into shell
        variables and unset before anything is run, so they are not in the
        environment of the process being graded;
      * `timeout` signals the whole process group, so nothing outlives the case
        that started it.
    """
    unset_files = "".join(f"unset {key}\n" for key in file_keys)
    build = ""
    if compile_command:
        build = rf"""
timeout -s KILL {compile_timeout} sh -c {shlex.quote("cd /code && " + compile_command)} \
    > /tmp/cout 2> /tmp/cerr
RC=$?
if [ $RC -ne 0 ]; then
  printf '%s build %s 0 ' "$D" "$RC"
  head -c {limit} /tmp/cout | base64 -w 0
  printf ' '
  head -c {limit} /tmp/cerr | base64 -w 0
  printf '\n'
  exit 0
fi
"""
    return rf"""
D='{tag}'
{writer}
I=0
while [ $I -lt {count} ]; do
  eval "IN_$I=\$SBX_IN_$I"
  eval "unset SBX_IN_$I"
  I=$((I + 1))
done
{unset_files}{build}
# Nothing under /code may change once the build is done: not the source, not
# the compiled output, not between one test case and the next.
chmod -R a-w /code 2>/dev/null || true

I=0
while [ $I -lt {count} ]; do
  rm -rf /tmp/w
  mkdir -p /tmp/w
  eval "printf %s \"\$IN_$I\"" | base64 -d > /tmp/w/stdin.txt
  cd /tmp/w
  S=$(date +%s%N)
  timeout -s KILL {timeout} sh -c {shlex.quote(run_command)} \
      < /tmp/w/stdin.txt > /tmp/w/out 2> /tmp/w/err
  RC=$?
  E=$(date +%s%N)
  cd /
  printf '%s %s %s %s ' "$D" "$I" "$RC" "$(( (E - S) / 1000000 ))"
  head -c {limit} /tmp/w/out | base64 -w 0
  printf ' '
  head -c {limit} /tmp/w/err | base64 -w 0
  printf '\n'
  I=$((I + 1))
done
rm -rf /tmp/w
"""


def _decode(chunk: str) -> str:
    try:
        return base64.b64decode(chunk.encode(), validate=True).decode("utf-8", errors="replace")
    except Exception:                                   # noqa: BLE001
        return ""


def run_batch(
    *,
    image: str,
    run_command: str,
    files: dict[str, str],
    inputs: list[str],
    timeout: int,
    compile_command: str | None = None,
    compile_timeout: int = 30,
    memory_mb: int | None = None,
    cpus: float | None = None,
) -> BatchOutput:
    """Build a submission once and run it against every test case.

    A container per test case meant Java paid for `javac` again on every one,
    which is most of the four seconds a Java test used to take and none of it
    the candidate's fault. Nothing about the isolation changes: it is the same
    hardened, networkless container, and the code inside it belongs to one
    candidate either way.
    """
    if not inputs:
        return BatchOutput(runs=[])

    client = get_client()
    memory_mb = memory_mb or settings.sandbox_mem_mb
    cpus = cpus or settings.sandbox_cpus
    tag = secrets.token_hex(12)

    env, writer = _materialise(files)
    file_keys = list(env)
    for index, stdin in enumerate(inputs):
        env[f"SBX_IN_{index}"] = base64.b64encode(stdin.encode()).decode()

    script = _batch_script(
        writer=writer, file_keys=file_keys, count=len(inputs),
        compile_command=compile_command, run_command=run_command,
        timeout=timeout, compile_timeout=compile_timeout,
        limit=settings.run_max_output_bytes, tag=tag)

    # Every case may take its full allowance, so the container's own deadline
    # is their sum. It is the same total a container per case could take.
    overall = compile_timeout + timeout * len(inputs) + 15

    container = client.containers.create(
        image=image,
        command=["sh", "-c", script],
        environment=env,
        working_dir="/code",
        mem_limit=f"{memory_mb}m",
        memswap_limit=f"{memory_mb}m",
        nano_cpus=int(cpus * 1_000_000_000),
        pids_limit=settings.sandbox_pids,
        tmpfs={"/tmp": "rw,noexec,nosuid,size=64m",
               "/code": "rw,nosuid,size=32m,uid=1000,gid=1000"},
        labels={"assessment": "run"},
        **HARDENING,
    )
    started = time.monotonic()
    killed = False
    try:
        container.start()
        try:
            container.wait(timeout=overall + 10)
        except Exception:                               # noqa: BLE001
            killed = True
            try:
                container.kill()
            except (APIError, NotFound):
                pass
        raw = _truncate(container.logs(stdout=True, stderr=False))
        noise = _truncate(container.logs(stdout=False, stderr=True))
    finally:
        try:
            container.remove(force=True)
        except (APIError, NotFound):
            pass

    elapsed = int((time.monotonic() - started) * 1000)
    reports: dict[int, RunOutput] = {}
    build_failure: RunOutput | None = None
    for line in raw.splitlines():
        if not line.startswith(tag + " "):
            continue
        parts = line.split(" ")
        if len(parts) < 6:
            continue
        _, index, code, millis, out, err = parts[:6]
        try:
            exit_code, duration = int(code), int(millis)
        except ValueError:
            continue
        result = RunOutput(
            stdout=_decode(out), stderr=_decode(err), exit_code=exit_code,
            duration_ms=duration, timed_out=exit_code in (124, 137))
        if index == "build":
            build_failure = result
        else:
            try:
                reports[int(index)] = result
            except ValueError:
                continue

    if build_failure is not None:
        # A submission that does not compile fails every case, with the
        # compiler's own words rather than a blank.
        message = (build_failure.stderr or build_failure.stdout).strip()
        return BatchOutput(
            runs=[RunOutput(stdout="", stderr=message, exit_code=build_failure.exit_code,
                            duration_ms=0, timed_out=build_failure.timed_out)
                  for _ in inputs],
            compiled=False, compile_stderr=message, duration_ms=elapsed)

    missing = [i for i in range(len(inputs)) if i not in reports]
    if missing:
        # The container died, was killed, or never got that far. Those cases
        # are failures, not passes: an unreported case must never be counted as
        # correct.
        reason = ("the sandbox was stopped before it finished" if killed
                  else (noise.strip() or "the sandbox produced no result"))
        for index in missing:
            reports[index] = RunOutput(stdout="", stderr=reason, exit_code=-1,
                                       duration_ms=0, timed_out=killed)

    return BatchOutput(
        runs=[reports[i] for i in range(len(inputs))],
        duration_ms=elapsed,
        error="" if not missing else reason,
    )


def _lab_env(flag: str, setup: str | None) -> dict[str, str]:
    """What the lab's entrypoint needs, and nothing the candidate should see.

    The entrypoint unsets both before it drops privileges, so neither the flag
    nor the script that planted it survives into the candidate's shell.
    """
    env = {"EXAM_FLAG": flag}
    if (setup or "").strip():
        env["LAB_SETUP_B64"] = base64.b64encode(setup.encode()).decode()
    return env


def _terminal_run_kwargs(*, memory_mb: int, cpus: float, network_enabled: bool) -> dict:
    """The hardening every lab terminal shares, warm or live.

    Kept in one place so a warm container is confined exactly like the live one
    it becomes — a warm pool that quietly relaxed a limit would be a hole.
    """
    return dict(
        detach=True,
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
        network=settings.sandbox_network if not network_enabled else None,
        restart_policy={"Name": "unless-stopped"},
    )


def start_terminal(
    *,
    name: str,
    image: str,
    flag: str,
    memory_mb: int,
    cpus: float,
    network_enabled: bool = False,
    setup: str | None = None,
) -> str:
    """Start a long-lived shell container serving ttyd on the sandbox network."""
    client = get_client()
    destroy(name)

    container = client.containers.run(
        image=image,
        name=name,
        environment=_lab_env(flag, setup),
        labels={"assessment": "sandbox"},
        **_terminal_run_kwargs(memory_mb=memory_mb, cpus=cpus,
                               network_enabled=network_enabled),
    )
    return container.id


def start_warm(
    *,
    image: str,
    memory_mb: int,
    cpus: float,
    network_enabled: bool = False,
) -> str:
    """Boot a spare lab container that holds no flag and runs no shell yet.

    It waits, as root, for a claim written into its tmpfs; until then there is
    nothing in it a candidate could reach. Returns the warm container's name.
    """
    client = get_client()
    name = f"{WARM_PREFIX}{uuid.uuid4().hex[:12]}"
    profile = warm_profile(image=image, memory_mb=memory_mb, cpus=cpus,
                           network_enabled=network_enabled)
    client.containers.run(
        image=image,
        name=name,
        environment={"LAB_WARM": "1"},
        # The profile is recorded so the pool hands a waiting candidate a warm
        # container with the same image and limits the question asked for.
        labels={"assessment": "sandbox", "lab_warm": "1",
                "lab_image": image, "lab_profile": profile},
        **_terminal_run_kwargs(memory_mb=memory_mb, cpus=cpus,
                               network_enabled=network_enabled),
    )
    return name


def claim_warm(warm_name: str, *, live_name: str, flag: str,
               setup: str | None = None) -> bool:
    """Hand a warm container to a specific candidate.

    The flag and the question's setup are written into the container's root-only
    tmpfs over `docker exec`, the flag first and a `ready` marker last so the
    entrypoint never reads a half-written claim. Only on success is the container
    renamed to its live name — so a claim that fails leaves it warm rather than
    stranding a half-provisioned machine under a candidate's session.
    """
    client = get_client()
    try:
        container = client.containers.get(warm_name)
    except (NotFound, APIError):
        return False

    setup_b64 = ""
    if (setup or "").strip():
        setup_b64 = base64.b64encode(setup.encode()).decode()

    script = (
        "set -e; mkdir -p /run/claim; "
        'printf %s "$CLAIM_FLAG" > /run/claim/flag; '
        'if [ -n "$CLAIM_SETUP_B64" ]; then printf %s "$CLAIM_SETUP_B64" > /run/claim/setup_b64; fi; '
        ": > /run/claim/ready"
    )
    try:
        # Values go through the environment, never interpolated into the script,
        # so nothing in a flag or a setup payload can break out of it.
        result = container.exec_run(
            ["bash", "-c", script], user="root",
            environment={"CLAIM_FLAG": flag, "CLAIM_SETUP_B64": setup_b64})
        if result.exit_code != 0:
            return False
        container.rename(live_name)
    except (NotFound, APIError):
        return False
    return True


def list_warm(profile: str | None = None) -> list:
    """Warm containers still waiting to be claimed, optionally of one profile.

    Membership is by name prefix, not by the ``lab_warm`` label: a claimed
    container keeps that label (labels are immutable) but loses the prefix when
    it is renamed, so the prefix is what says "still in the pool".
    """
    client = get_client()
    out = []
    try:
        for c in client.containers.list(filters={"label": "lab_warm=1"}):
            if not _is_warm(c.name):
                continue
            if profile is not None and c.labels.get("lab_profile") != profile:
                continue
            out.append(c)
    except APIError:
        pass
    return out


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


def active_sandbox_count() -> int:
    """How many lab containers are alive right now.

    Counts running sandbox terminals only — the long-lived, resource-hungry
    ones the concurrency cap exists for — and not the short-lived exec runs
    (labelled ``assessment=run``), which come and go in seconds.

    Warm, unclaimed containers are included: they hold the same memory a live
    lab does, so the cap — which exists to protect the host — has to see them.
    The pool manager leans on that, keeping warm + live within the cap.
    """
    try:
        return len(get_client().containers.list(filters={"label": "assessment=sandbox"}))
    except APIError:
        # If Docker cannot be reached the cap cannot be enforced; better to let
        # the start attempt proceed and fail loudly than to wedge every lab.
        return 0


def reap_idle(active_names: set[str]) -> int:
    """Remove live sandbox containers whose attempt is finished.

    Warm containers are left alone: they belong to no attempt, so they are never
    in ``active_names``, and the warm pool — not this reaper — owns their
    lifecycle. They are told apart by name prefix, which a claim removes, so a
    claimed container reaps here exactly like any other live lab.
    """
    client = get_client()
    removed = 0
    try:
        for container in client.containers.list(all=True, filters={"label": "assessment=sandbox"}):
            if _is_warm(container.name):
                continue
            if container.name not in active_names:
                try:
                    container.remove(force=True)
                    removed += 1
                except APIError:
                    pass
    except APIError:
        pass
    return removed
