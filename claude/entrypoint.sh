#!/bin/sh
set -eu

# Wait for a claude.ai sign-in instead of crash-looping. Remote Control needs
# subscription auth: API keys and `claude setup-token` tokens are refused.
until claude auth status >/dev/null 2>&1; do
  echo "Claude Code is not signed in. Run: sudo podman exec -it claude claude auth login"
  sleep 30
done

# Trust /workspace once so new sessions don't stop at the folder-trust prompt.
node -e '
  const fs = require("fs"), f = process.env.HOME + "/.claude.json";
  let c = {};
  try { c = JSON.parse(fs.readFileSync(f, "utf8")); } catch (_) {}
  c.projects = c.projects || {};
  c.projects["/workspace"] = Object.assign({}, c.projects["/workspace"], { hasTrustDialogAccepted: true });
  fs.writeFileSync(f, JSON.stringify(c, null, 2));
'

exec claude remote-control \
  --spawn same-dir \
  --permission-mode "${CLAUDE_PERMISSION_MODE:-acceptEdits}"
