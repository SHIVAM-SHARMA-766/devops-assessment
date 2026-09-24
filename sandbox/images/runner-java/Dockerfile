# JDK, not JRE: candidate code is compiled inside the sandbox.
FROM eclipse-temurin:21-jdk-alpine
# Create uid 1000 only if the base image does not already have one.
RUN getent passwd 1000 >/dev/null || adduser -D -u 1000 runner
# Java writes class files next to the source, so /code must be writable. The
# worker mounts it as a tmpfs; the rest of the filesystem stays read-only.
USER 1000:1000
WORKDIR /code
