#!/usr/bin/env bash
# Pull Notthott.lua (or any SavedVariables file by name) from the Windows
# FileZilla Server over LAN. Read-only. Credentials live in a 0600 config file:
#   HOST=<ip or hostname>
#   USER=<filezilla user>
#   PASS=<password>          (FTP only; FileZilla's own DB, not a Windows acct)
set -euo pipefail

DEST="/home/ian/.hermes/cache/scratch/hermesaddon"
CONF="/home/ian/.hermes/ftp-hermesaddon.conf"

# Active mode (-P -): the server connects back to curl, so no inbound passive
# data port needs to be open on the Windows firewall. Explicit TLS (--ssl-reqd)
# matches FileZilla's default "require TLS". -k trusts FileZilla's self-signed cert.
pull() {
    curl -fskS --ssl-reqd -P - -u "$USER:$PASS" "ftp://$HOST/$1" -o "$2"
}

[ -r "$CONF" ] || { echo "FATAL: $CONF missing or unreadable" >&2; exit 1; }
HOST="$(awk -F= '/^HOST=/{print $2}' "$CONF")"
USER="$(awk -F= '/^USER=/{print $2}' "$CONF")"
PASS="$(awk -F= '/^PASS=/{sub(/^PASS=/,""); print}' "$CONF")"
[ -n "$HOST" ] && [ -n "$USER" ] || { echo "FATAL: HOST/USER missing in $CONF" >&2; exit 1; }

mkdir -p "$DEST"

# The cache holds one canonical name, Notthott.lua, whatever the client called
# it. The addon writes Notthott.lua from 0.26.0; a client still on 0.25 writes
# HermesAddon.lua, and that file keeps importing, so the watcher falls back to
# it instead of going silent across the upgrade. Drop the fallback when no
# 0.25 install is left.
if [ "$#" -ge 1 ]; then
    FILE="$1"
    pull "$FILE" "$DEST/$FILE"
    CACHED="$FILE"
else
    FILE="Notthott.lua"
    CACHED="Notthott.lua"
    if ! pull "$FILE" "$DEST/$FILE"; then
        FILE="HermesAddon.lua"
        pull "$FILE" "$DEST/Notthott.lua"
    fi
fi
date -u +%s > "$DEST/fetchtime"

# Watchdog output: print only when the fetched content actually changed, so a
# cron no_agent job is silent until the player relogs / reloads and the dump updates.
HASH="$(sha256sum "$DEST/$CACHED" | cut -d' ' -f1)"
PREV="$(cat "$DEST/.last-hash" 2>/dev/null || true)"
echo "$HASH" > "$DEST/.last-hash"
if [ "$HASH" != "$PREV" ]; then
    # Warm the parsed-JSON cache so the first slice read of the new dump is fast.
    PARSER="/home/ian/.hermes/skills/wow-forever/addon/scripts/parse_dump.py"
    [ -x "$(command -v python3)" ] && [ -f "$PARSER" ] && \
        python3 "$PARSER" "$DEST/$CACHED" --character Douglas --slice quests >/dev/null 2>&1 || true
    echo "$FILE updated as $CACHED ($(stat -c%s "$DEST/$CACHED") bytes, $HASH)"
fi
