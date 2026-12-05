#!/bin/sh
# Behavioural page tests (jsdom), Docker only. Run from the repo root:
#   sh skills/linear-project-artifact/tests/run-browser-tests.sh
set -eu
root=$(git rev-parse --show-toplevel)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
docker run --rm -v "$root":/work -v "$tmp":/out -w /work python:3.12-slim sh -c '
  S=skills/linear-project-artifact/scripts/project_report.py
  python -I $S collect --from-json skills/linear-atlas/tests/fixtures/linear-deps-milestones.json --out /out >/dev/null
  printf "%s" "{\"status\":\"at_risk\",\"headline\":\"h\",\"summary\":[\"s\"],\"blockers\":[],\"risks\":[],\"next\":[],\"milestones\":{}}" > /out/narrative.json
  python -I $S build --out /out >/dev/null'
docker run --rm -v "$root/skills/linear-project-artifact/tests/browser":/t:ro -v "$tmp":/out:ro -e REPORT_HTML=/out/report.html \
  -w /tmp node:22-slim sh -c 'npm i --silent --no-audit --no-fund jsdom >/dev/null 2>&1 && NODE_PATH=/tmp/node_modules node --test /t/persistence.test.js'
