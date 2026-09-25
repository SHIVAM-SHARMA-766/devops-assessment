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
    command: str
    starter: str
    memory_mb: int = 256
    # Compilation is a fixed cost that has nothing to do with how hard the
    # question is, so it is added to the limit rather than eaten from it.
    extra_seconds: int = 0


RUNTIMES: dict[str, Runtime] = {
    "python": Runtime(
        key="python", label="Python 3", short="Python", image="assessment/runner-python:1",
        filename="main.py", command="python3 /code/main.py < /code/stdin.txt",
        starter="import sys\n\ndata = sys.stdin.read().split()\n",
    ),
    "javascript": Runtime(
        key="javascript", label="JavaScript (Node)", short="JavaScript", image="assessment/runner-node:1",
        filename="main.js", command="node /code/main.js < /code/stdin.txt",
        starter="const input = require('fs').readFileSync(0, 'utf8').trim();\n",
        memory_mb=320,
    ),
    "java": Runtime(
        key="java", label="Java 21", short="Java", image="assessment/runner-java:1",
        # The class must be Main, because that is what the command runs.
        filename="Main.java",
        command=("cd /code && javac Main.java && "
                 "java -XX:TieredStopAtLevel=1 -Xshare:auto Main < stdin.txt"),
        starter=("import java.util.*;\n\npublic class Main {\n"
                 "    public static void main(String[] args) {\n"
                 "        Scanner sc = new Scanner(System.in);\n\n    }\n}\n"),
        memory_mb=640, extra_seconds=10,
    ),
    "bash": Runtime(
        key="bash", label="Bash", short="Bash", image="assessment/runner-bash:1",
        filename="main.sh", command="bash /code/main.sh < /code/stdin.txt",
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
