#!/usr/bin/env bash
set -euo pipefail

export HOME="/Users/wesleykeetch"
export PATH="/Users/wesleykeetch/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

REPO="/Users/wesleykeetch/Documents/Developer/weskcode"
cd "$REPO"

timestamp() {
  date "+%Y-%m-%d %H:%M:%S"
}

if [[ "$(git rev-parse --abbrev-ref HEAD)" != "main" ]]; then
  echo "[$(timestamp)] Skipping: repo is not on main."
  exit 0
fi

if [[ -n "$(git status --porcelain)" ]]; then
  echo "[$(timestamp)] Skipping: working tree has uncommitted changes."
  exit 0
fi

remote_url="$(git remote get-url origin)"
if [[ "$remote_url" != *"github.com"*"weskcode/weskcode"* ]]; then
  echo "[$(timestamp)] Aborting: unexpected origin remote ($remote_url)."
  exit 1
fi

git fetch origin main --quiet
git pull --ff-only origin main --quiet

python3 scripts/update-heatmap.py

if [[ -z "$(git status --porcelain -- assets/heatmap-dark.svg assets/heatmap-light.svg index.html)" ]]; then
  echo "[$(timestamp)] Heatmap unchanged; nothing to push."
  exit 0
fi

git add assets/heatmap-dark.svg assets/heatmap-light.svg index.html
git commit -m "Update shipping timeline heatmap" --quiet
git push origin main --quiet
echo "[$(timestamp)] Pushed updated heatmap ($(git rev-parse --short HEAD))."
