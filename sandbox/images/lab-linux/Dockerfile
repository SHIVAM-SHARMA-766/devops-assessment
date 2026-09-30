# Interactive Linux lab. ttyd serves a real PTY over WebSocket; the API proxies
# to it, so this container publishes no host port.
FROM debian:12-slim

ARG TTYD_VERSION=1.7.7
ARG TARGETARCH=amd64

RUN apt-get update && apt-get install -y --no-install-recommends \
        bash ca-certificates coreutils curl file findutils gawk grep \
        iproute2 less nano procps sed util-linux vim-tiny python3 \
        openssh-client openssh-server \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    case "${TARGETARCH}" in \
      amd64) A=x86_64;  S=8a217c968aba172e0dbf3f34447218dc015bc4d5e59bf51db2f2cd12b7be4f55 ;; \
      arm64) A=aarch64; S=b38acadd89d1d396a0f5649aa52c539edbad07f4bc7348b27b4f4b7219dd4165 ;; \
      *) echo "unsupported arch ${TARGETARCH}"; exit 1 ;; \
    esac; \
    curl -fsSL -o /usr/local/bin/ttyd \
      "https://github.com/tsl0922/ttyd/releases/download/${TTYD_VERSION}/ttyd.${A}"; \
    echo "${S}  /usr/local/bin/ttyd" | sha256sum -c -; \
    chmod 0755 /usr/local/bin/ttyd; \
    /usr/local/bin/ttyd --version

# `ops` is baked in because /etc is read-only at runtime: a question that wants
# a second account to log into cannot create one from its setup script. Its home
# lives on the tmpfs the setup script writes, so -M rather than -m.
RUN groupadd -f ops \
    && useradd -m -s /bin/bash -G ops candidate \
    && useradd -M -g ops -d /srv/ops-home -s /bin/bash ops \
    && passwd -l root && passwd -l ops

COPY entrypoint.sh /usr/local/bin/entrypoint.sh
COPY setup.sh /opt/lab/setup.sh
# 0700 root-only: the setup script describes exactly where the flag is planted.
# A candidate who can read it has been handed the answer.
RUN chmod 0755 /usr/local/bin/entrypoint.sh \
    && chmod 0700 /opt/lab/setup.sh \
    && chmod 0700 /opt/lab

EXPOSE 7681
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
