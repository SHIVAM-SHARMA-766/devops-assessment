# Code-execution runtime. No shell tools beyond what Python needs, no network
# at runtime (the container is created with network_disabled), and nothing
# writable except the tmpfs the worker mounts.
FROM python:3.12-slim
RUN useradd -m -u 1000 -s /usr/sbin/nologin runner
USER 1000:1000
WORKDIR /code
