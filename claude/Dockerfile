# Self-contained Claude Code server for Remote Control (see README).
FROM docker.io/library/node:22-bookworm-slim

ARG CLAUDE_CODE_VERSION=2.1.345

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git jq less openssh-client procps ripgrep tini \
 && rm -rf /var/lib/apt/lists/*
RUN npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
 && npm cache clean --force

# Updates come from bumping CLAUDE_CODE_VERSION in this repository.
ENV DISABLE_AUTOUPDATER=1 \
    CLAUDE_REMOTE_CONTROL_SESSION_NAME_PREFIX=homeserver

COPY entrypoint.sh /usr/local/bin/claude-entrypoint
RUN chmod 0755 /usr/local/bin/claude-entrypoint \
 && mkdir -p /workspace \
 && chown node:node /workspace

USER node
WORKDIR /workspace
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/claude-entrypoint"]
