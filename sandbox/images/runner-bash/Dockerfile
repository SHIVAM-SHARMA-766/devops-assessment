FROM debian:12-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
        bash coreutils gawk grep sed findutils \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1000 -s /usr/sbin/nologin runner
USER 1000:1000
WORKDIR /code
