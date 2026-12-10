#!/usr/bin/env bash
# atlas-serve.sh - (re)build the Linear atlas page container on a fixed port.
#
# The container mounts the scripts of the plugin version that runs THIS file, so every plugin update
# leaves a container still running the old code. Run this script after an update: it replaces the
# container, on the same name and the same port, and keeps the cache, the key and the project list.
#
#   atlas-serve.sh            rebuild (or create) the container
#   atlas-serve.sh --check    exit 0 when the running container already mounts these scripts, 1 when stale
#
# Environment: ATLAS_PORT (default 4420), ATLAS_NAME (default linear-deps-serve),
#              ATLAS_DATA (host dir of the SQLite cache; default: the one of the running container,
#              else ~/.cache/linear-atlas), LINEAR_API_KEY (default: the running container's key,
#              else ~/.config/linear is mounted read-only).
# The key is never printed.
set -euo pipefail

NAME="${ATLAS_NAME:-linear-deps-serve}"
PORT="${ATLAS_PORT:-4420}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

exists() { docker inspect "$NAME" >/dev/null 2>&1; }
mount_src() { docker inspect "$NAME" --format "{{range .Mounts}}{{if eq .Destination \"$1\"}}{{.Source}}{{end}}{{end}}"; }

if [ "${1:-}" = "--check" ]; then
  exists || { echo "no container $NAME"; exit 1; }
  [ "$(mount_src /s)" = "$HERE" ] && { echo "up to date ($HERE)"; exit 0; }
  echo "stale: $NAME mounts $(mount_src /s), current scripts are $HERE"
  exit 1
fi

DATA="${ATLAS_DATA:-}"
PROJECTS=()
if exists; then
  [ -n "$DATA" ] || DATA="$(mount_src /data)"
  # keep the projects pinned on the command line (the ones added with "+" live in the SQLite file)
  while IFS= read -r p; do [ -n "$p" ] && PROJECTS+=(--project "$p"); done < <(
    docker inspect "$NAME" --format '{{range .Config.Cmd}}{{println .}}{{end}}' | grep -A1 -x -- '--project' | grep -v -x -e '--project' -e '--' || true)
  if [ -z "${LINEAR_API_KEY:-}" ]; then
    LINEAR_API_KEY="$(docker inspect "$NAME" --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/^LINEAR_API_KEY=//p')"
  fi
fi
DATA="${DATA:-$HOME/.cache/linear-atlas}"
mkdir -p "$DATA"

KEY_ARGS=()
if [ -n "${LINEAR_API_KEY:-}" ]; then
  export LINEAR_API_KEY
  KEY_ARGS+=(-e LINEAR_API_KEY)
elif [ -d "$HOME/.config/linear" ]; then
  KEY_ARGS+=(-v "$HOME/.config/linear:/root/.config/linear:ro")
else
  echo "error: no LINEAR_API_KEY and no ~/.config/linear to read it from" >&2
  exit 1
fi

if exists; then
  docker rm -f "$NAME" >/dev/null
fi
docker run -d --name "$NAME" --restart unless-stopped \
  -p "127.0.0.1:$PORT:$PORT" ${KEY_ARGS[@]+"${KEY_ARGS[@]}"} \
  -v "$DATA:/data" -v "$HERE:/s:ro" -w /s python:3.12-slim \
  python -B -I linear_deps.py serve --host 0.0.0.0 --port "$PORT" --db /data/linear.sqlite \
  ${PROJECTS[@]+"${PROJECTS[@]}"} >/dev/null
echo "$NAME rebuilt on http://localhost:$PORT from $HERE (cache $DATA)"
