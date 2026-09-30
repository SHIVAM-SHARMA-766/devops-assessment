# JDK, not JRE: candidate code is compiled inside the sandbox.
FROM eclipse-temurin:21-jdk-alpine
# GNU coreutils, because the grader's harness needs three things busybox does
# not do: sub-second timestamps (date +%s%N), unwrapped base64 (-w 0), and a
# timeout that signals the whole process group so nothing outlives the test
# case that started it.
RUN apk add --no-cache coreutils \
    && (getent passwd 1000 >/dev/null || adduser -D -u 1000 runner)
# Java writes class files next to the source, so /code must be writable. The
# worker mounts it as a tmpfs; the rest of the filesystem stays read-only.
USER 1000:1000
WORKDIR /code
