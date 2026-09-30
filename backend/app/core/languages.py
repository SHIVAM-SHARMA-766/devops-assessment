"""The one place that knows which languages exist.

The worker needs the image and the command; the API needs to validate what a
candidate submitted and hand the editor a starter. Keeping two lists in step by
hand is exactly the kind of thing that works until the day it does not, so both
read this.

Adding a language is an entry here plus a Dockerfile. Nothing else changes.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Runtime:
    key: str
    label: str
    # Short form for the candidate's picker, where four long labels wrap onto
    # two lines and eat the editor.
    short: str
    image: str
    filename: str
    # What turns the source into something runnable, run once per submission
    # in /code. None for a language that needs no build step.
    compile_command: str | None
    # How to run it. It reads stdin, which the sandbox supplies per test case —
    # the command must not redirect its own input.
    run_command: str
    starter: str
    memory_mb: int = 256
    # Building is a fixed cost that has nothing to do with how hard the
    # question is, so it gets its own allowance instead of being taken out of
    # the time a candidate has to solve the problem.
    compile_seconds: int = 0
    # And starting the runtime is a fixed cost per test case — the JVM is half
    # a second before a line of the candidate's code runs.
    startup_seconds: int = 0

    @property
    def command(self) -> str:
        """One-shot form: build if needed, then run against /code/stdin.txt.

        Only the output checker uses this now. Grading builds once and runs
        every test case in the same container.
        """
        run = f"{self.run_command} < /code/stdin.txt"
        return f"cd /code && {self.compile_command} && {run}" if self.compile_command \
            else f"cd /code && {run}"


RUNTIMES: dict[str, Runtime] = {
    "python": Runtime(
        key="python", label="Python 3", short="Python", image="assessment/runner-python:1",
        filename="main.py", compile_command=None, run_command="python3 /code/main.py",
        starter="import sys\n\ndata = sys.stdin.read().split()\n",
    ),
    "javascript": Runtime(
        key="javascript", label="JavaScript (Node)", short="JavaScript", image="assessment/runner-node:1",
        filename="main.js", compile_command=None, run_command="node /code/main.js",
        starter="const input = require('fs').readFileSync(0, 'utf8').trim();\n",
        memory_mb=320,
    ),
    "java": Runtime(
        key="java", label="Java 21", short="Java", image="assessment/runner-java:1",
        # The class must be Main, because that is what the command runs.
        filename="Main.java",
        # Compiled once per submission. Running from a clean directory with the
        # class path pointed at /code keeps the build out of reach of the code
        # being graded.
        compile_command="javac Main.java",
        run_command="java -XX:TieredStopAtLevel=1 -Xshare:auto -cp /code Main",
        starter=("import java.util.*;\n\npublic class Main {\n"
                 "    public static void main(String[] args) {\n"
                 "        Scanner sc = new Scanner(System.in);\n\n    }\n}\n"),
        memory_mb=640, compile_seconds=20, startup_seconds=2,
    ),
    "bash": Runtime(
        key="bash", label="Bash", short="Bash", image="assessment/runner-bash:1",
        filename="main.sh", compile_command=None, run_command="bash /code/main.sh",
        starter="#!/bin/bash\n\nwhile read -r line; do\n  :\ndone\n",
    ),
}

SUPPORTED = list(RUNTIMES)


def is_supported(key: str) -> bool:
    return key in RUNTIMES


def catalogue() -> list[dict]:
    """What the admin and candidate UIs offer, with default starters."""
    return [{"key": r.key, "label": r.label, "short": r.short, "starter": r.starter}
            for r in RUNTIMES.values()]
