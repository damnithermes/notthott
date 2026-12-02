#!/usr/bin/env bash
# Pull HermesAddon.lua (or any SavedVariables file by name) from the Windows
# FileZilla Server over LAN. Read-only. Credentials live in a 0600 config file:
#   HOST=<ip or hostname>
#   USER=<filezilla user>
#   PASS=<password>          (FTP only; FileZilla's own DB, not a Windows acct)
set -euo pipefail

DEST="/home/ian/.hermes/cache/scratch/hermesaddon"
CONF="/home/ian/.hermes/ftp-hermesaddon.conf"
FILE="${1:-HermesAddon.lua}"          # default: the addon's own saved vars

[ -r "$CONF" ] || { echo "FATAL: $CONF missing or unreadable" >&2; exit 1; }
HOST="$(awk -F= '/^HOST=/{print $2}' "$CONF")"
USER="$(awk -F= '/^USER=/{print $2}' "$CONF")"
PASS="$(awk -F= '/^PASS=/{sub(/^PASS=/,""); print}' "$CONF")"
[ -n "$HOST" ] && [ -n "$USER" ] || { echo "FATAL: HOST/USER missing in $CONF" >&2; exit 1; }

mkdir -p "$DEST"

# Active mode (-P -): the server connects back to curl, so no inbound passive
# data port needs to be open on the Windows firewall. Explicit TLS (--ssl-reqd)
# matches FileZilla's default "require TLS". -k trusts FileZilla's self-signed cert.
curl -fskS --ssl-reqd -P - -u "$USER:$PASS" "ftp://$HOST/$FILE" -o "$DEST/$FILE"
date -u +%s > "$DEST/fetchtime"

# Watchdog output: print only when the fetched content actually changed, so a
# cron no_agent job is silent until the player relogs / reloads and the dump updates.
HASH="$(sha256sum "$DEST/$FILE" | cut -d' ' -f1)"
PREV="$(cat "$DEST/.last-hash" 2>/dev/null || true)"
echo "$HASH" > "$DEST/.last-hash"
if [ "$HASH" != "$PREV" ]; then
    # Warm the parsed-JSON cache so the first slice read of the new dump is fast.
    PARSER="/home/ian/.hermes/skills/wow-forever/addon/scripts/parse_dump.py"
    [ -x "$(command -v python3)" ] && [ -f "$PARSER" ] && \
        python3 "$PARSER" "$DEST/$FILE" --character Douglas --slice quests >/dev/null 2>&1 || true
    echo "HermesAddon.lua updated ($(stat -c%s "$DEST/$FILE") bytes, $HASH)"
fi
