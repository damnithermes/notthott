#!/usr/bin/env bash
# On-demand TSM helper start. Does not refresh by itself: start the app under
# Xvfb, let it write AppData.lua, then run wow_tsm_import.py.
set -euo pipefail
DISPLAY_NUM=:91
ROOT=/home/ian/.hermes/cache/scratch/tsm
APP="$ROOT/squashfs-root/AppRun"
LOG="$ROOT/tsm-refresh.log"

if ! pgrep -f "Xvfb $DISPLAY_NUM" >/dev/null 2>&1; then
  Xvfb "$DISPLAY_NUM" -screen 0 1280x1024x24 >"$ROOT/xvfb.log" 2>&1 &
  sleep 2
fi
export DISPLAY="$DISPLAY_NUM"
if pgrep -f "$APP" >/dev/null 2>&1; then
  echo "TSM helper already running on $DISPLAY_NUM"
  exit 0
fi
"$APP" --no-sandbox >"$LOG" 2>&1 &
echo "TSM helper started pid=$! display=$DISPLAY_NUM log=$LOG"
echo "Wait for AppData.lua mtime to advance, then: python3 ~/.hermes/scripts/wow_tsm_import.py"
