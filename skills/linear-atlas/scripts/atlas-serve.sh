#!/usr/bin/env bash
# atlas-serve.sh - (re)build the Linear atlas page container on a fixed port.
#
# The container mounts the whole skills/ directory of the plugin version that runs THIS file (the
# daemon imports the delivery resolver of the linear-project-artifact skill next to its own scripts),
# so every plugin update leaves a container still running the old code. Run this script after an
# update: it replaces the container, on the same name and the same port, and keeps the cache, the
# keys and the project list.
#
#   atlas-serve.sh            rebuild (or create) the container
#   atlas-serve.sh --check    exit 0 when the running container already mounts these skills, 1 when stale
#                             (a container built before the skills/ mount, which mounts /s, is stale)
#
# Mounts: skills/ at /skills (read-only, working directory /skills/linear-atlas/scripts), the SQLite
#         cache at /data, ~/.config/linear-atlas at /root/.config/linear-atlas (read-write, created
#         when absent: the atlas config, where a project's delivery model lives), and, only when it
#         is a file, ~/.config/modelo-workspace/bitbucket (read-only, same path under /root).
# Environment: ATLAS_PORT (default 4420), ATLAS_NAME (default linear-deps-serve),
#              ATLAS_DATA (host dir of the SQLite cache; default: the one of the running container,
#              else ~/.cache/linear-atlas), LINEAR_API_KEY (default: the running container's key,
#              else ~/.config/linear is mounted read-only), and the delivery credentials GH_TOKEN,
#              BB_EMAIL, BB_TOKEN (passed when set, else carried over from the running container).
# No key or token is ever printed, written to a file or put on a command line (docker gets `-e NAME`).
set -euo pipefail

NAME="${ATLAS_NAME:-linear-deps-serve}"
PORT="${ATLAS_PORT:-4420}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS="$(cd "$HERE/../.." && pwd)"
ATLAS_CONFIG_DIR="$HOME/.config/linear-atlas"
BB_CREDS="$HOME/.config/modelo-workspace/bitbucket"
SECRETS=(LINEAR_API_KEY GH_TOKEN BB_EMAIL BB_TOKEN)

exists() { docker inspect "$NAME" >/dev/null 2>&1; }
mount_src() { docker inspect "$NAME" --format "{{range .Mounts}}{{if eq .Destination \"$1\"}}{{.Source}}{{end}}{{end}}"; }
container_env() { docker inspect "$NAME" --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n "s/^$1=//p"; }

if [ "${1:-}" = "--check" ]; then
  exists || { echo "no container $NAME"; exit 1; }
  mounted="$(mount_src /skills)"
  [ "$mounted" = "$SKILLS" ] && { echo "up to date ($SKILLS)"; exit 0; }
  [ -n "$mounted" ] || mounted="$(mount_src /s)"          # built before the skills/ mount
  echo "stale: $NAME mounts ${mounted:-nothing}, current skills are $SKILLS"
  exit 1
fi

DATA="${ATLAS_DATA:-}"
PROJECTS=()
if exists; then
  [ -n "$DATA" ] || DATA="$(mount_src /data)"
  # keep the projects pinned on the command line (the ones added with "+" live in the SQLite file)
  while IFS= read -r p; do [ -n "$p" ] && PROJECTS+=(--project "$p"); done < <(
    docker inspect "$NAME" --format '{{range .Config.Cmd}}{{println .}}{{end}}' | grep -A1 -x -- '--project' | grep -v -x -e '--project' -e '--' || true)
  # keep the keys of the running container for the ones this shell does not hold (values stay in variables)
  for v in "${SECRETS[@]}"; do
    [ -n "${!v:-}" ] || export "$v=$(container_env "$v")"
  done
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

# delivery credentials: only the ones that are set; `-e NAME` makes docker read the value from this environment
for v in GH_TOKEN BB_EMAIL BB_TOKEN; do
  if [ -n "${!v:-}" ]; then export "$v"; KEY_ARGS+=(-e "$v"); fi
done
# atlas config (read-write: the model editor of the page saves into it), Bitbucket credentials file (read-only)
mkdir -p "$ATLAS_CONFIG_DIR"
KEY_ARGS+=(-v "$ATLAS_CONFIG_DIR:/root/.config/linear-atlas")
if [ -f "$BB_CREDS" ]; then
  KEY_ARGS+=(-v "$BB_CREDS:/root/.config/modelo-workspace/bitbucket:ro")
fi

if exists; then
  docker rm -f "$NAME" >/dev/null
fi
docker run -d --name "$NAME" --restart unless-stopped \
  -p "127.0.0.1:$PORT:$PORT" ${KEY_ARGS[@]+"${KEY_ARGS[@]}"} \
  -v "$DATA:/data" -v "$SKILLS:/skills:ro" -w /skills/linear-atlas/scripts python:3.12-slim \
  python -B -I linear_deps.py serve --host 0.0.0.0 --port "$PORT" --db /data/linear.sqlite \
  ${PROJECTS[@]+"${PROJECTS[@]}"} >/dev/null
echo "$NAME rebuilt on http://localhost:$PORT from $SKILLS (cache $DATA, atlas config $ATLAS_CONFIG_DIR)"
