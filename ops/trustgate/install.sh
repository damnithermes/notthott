#!/usr/bin/env bash
# install.sh — one root act, once. Installs the notthott trust gatekeeper.
#
#   sudo bash ops/trustgate/install.sh            # install + first pin
#   sudo bash ops/trustgate/install.sh --dry-run  # print what it would do
#
# Idempotent: re-running replaces the binary and the units, and re-pins only
# when the tree is clean. It is the only command in this mechanism that needs
# root, and it is never needed for a routine merge, a gate change or a
# determinism retirement again.
#
# What lands on the host:
#   /usr/local/lib/notthott/trustgate.py   root:root 0555   the gatekeeper
#   /etc/notthott/trust-root.sha256        root:root 0444   the manifest
#   /etc/notthott/trustgate.env            root:root 0444   repo path + slug
#   /var/lib/notthott/                     root:root 0755   state dir
#   /var/lib/notthott/audit.log            root:root 0644   hash-chained audit
#   /var/lib/notthott/last-verify.json     root:root 0644   dead-man's heartbeat
#   /etc/systemd/system/notthott-trustgate.{service,timer}
#
# Rollback: `sudo bash ops/trustgate/install.sh --uninstall`
set -euo pipefail

REPO_DIR="${TRUSTGATE_REPO:-/home/ian/notthott}"
REPO_SLUG="${TRUSTGATE_SLUG:-ianweedlun/notthott}"
LIB=/usr/local/lib/notthott
CONF=/etc/notthott
STATE=/var/lib/notthott
UNIT=/etc/systemd/system
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/trustgate.py"

say() { printf 'install: %s\n' "$*"; }
die() { printf 'install: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "must run as root"
[ -f "$SRC" ] || die "no gatekeeper source at $SRC"

DRY=0
UNINSTALL=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY=1 ;;
    --uninstall) UNINSTALL=1 ;;
    *) die "unknown argument: $arg" ;;
  esac
done

if [ "$UNINSTALL" -eq 1 ]; then
  say "stopping and removing the timer"
  systemctl disable --now notthott-trustgate.timer 2>/dev/null || true
  rm -f "$UNIT/notthott-trustgate.timer" "$UNIT/notthott-trustgate.service"
  systemctl daemon-reload
  say "removing the gatekeeper binary (manifest and audit are kept)"
  rm -f "$LIB/trustgate.py"
  say "done; /etc/notthott and $STATE were left in place deliberately"
  exit 0
fi

say "repo: $REPO_DIR ($REPO_SLUG)"
[ -d "$REPO_DIR/.git" ] || die "$REPO_DIR is not a git checkout"

if [ "$DRY" -eq 1 ]; then
  say "would install $SRC -> $LIB/trustgate.py (0555 root:root)"
  say "would write $CONF/trustgate.env and create $STATE"
  say "would install notthott-trustgate.timer (every 15 min, root)"
  [ -f "$CONF/trust-root.sha256" ] || say "would seed $CONF/trust-root.sha256 from $REPO_DIR at origin/main"
  exit 0
fi

# --- directories and permissions ------------------------------------------------
install -d -o root -g root -m 0755 "$LIB"
install -d -o root -g root -m 0755 "$CONF"
# 0755 root:root means the agent can read the audit but cannot create, rename or
# delete a file inside it. That is what makes the halt latch a halt.
install -d -o root -g root -m 0755 "$STATE"

install -o root -g root -m 0555 "$SRC" "$LIB/trustgate.py"
say "installed $LIB/trustgate.py (0555 root:root)"

printf 'TRUSTGATE_REPO=%s\nTRUSTGATE_SLUG=%s\n' "$REPO_DIR" "$REPO_SLUG" \
  > "$CONF/trustgate.env"
chown root:root "$CONF/trustgate.env"
chmod 0444 "$CONF/trustgate.env"
say "wrote $CONF/trustgate.env"

# --- seed the manifest ----------------------------------------------------------
if [ ! -f "$CONF/trust-root.sha256" ]; then
  say "seeding the manifest from origin/main"
  cd "$REPO_DIR"
  git fetch --quiet origin
  # The seed runs against a throwaway worktree at origin/main so an uncommitted
  # edit in the primary checkout can never become the expectation.
  TMP=$(mktemp -d "$STATE/.seed.XXXXXX")
  git worktree add --quiet --detach "$TMP/tree" origin/main
  python3 "$LIB/trustgate.py" pin --reason "initial install" \
    --repo-dir "$TMP/tree" --manifest "$CONF/trust-root.sha256" \
    --state "$STATE" --repo "$REPO_SLUG"
  git -C "$REPO_DIR" worktree remove --force "$TMP/tree"
  rmdir "$TMP"
else
  say "manifest present; leaving the current pin alone"
fi
chown root:root "$CONF/trust-root.sha256"
chmod 0444 "$CONF/trust-root.sha256"

# --- units ----------------------------------------------------------------------
cat > "$UNIT/notthott-trustgate.service" <<EOF
[Unit]
Description=notthott trust gatekeeper (verify, pin earned advances, halt on drift)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=root
Group=root
EnvironmentFile=$CONF/trustgate.env
ExecStart=$LIB/trustgate.py guard --repo-dir \${TRUSTGATE_REPO} --repo \${TRUSTGATE_SLUG}
# The gatekeeper needs: the repo, the manifest, its state, gh, and its own lib.
ProtectSystem=strict
ReadWritePaths=$STATE
ReadOnlyPaths=$REPO_DIR $CONF $LIB
PrivateTmp=true
PrivateDevices=true
ProtectHome=read-only
NoNewPrivileges=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictSUIDSGID=true
RestrictRealtime=true
MemoryDenyWriteExecute=true
SystemCallArchitectures=native
SystemCallFilter=@system-service
CapabilityBoundingSet=CAP_CHOWN CAP_DAC_OVERRIDE CAP_FOWNER
EOF

cat > "$UNIT/notthott-trustgate.timer" <<EOF
[Unit]
Description=notthott trust gatekeeper every 15 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=15min
AccuracySec=30s
Unit=notthott-trustgate.service

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now notthott-trustgate.timer
say "timer installed: $(systemctl is-active notthott-trustgate.timer)"

# --- first run, and prove the host agrees ---------------------------------------
systemctl start notthott-trustgate.service || true
if journalctl -u notthott-trustgate.service -n 20 --no-pager 2>/dev/null | tail -5; then :; fi
python3 "$LIB/trustgate.py" status --repo-dir "$REPO_DIR" --repo "$REPO_SLUG" || true
say "verify (agent-side, unprivileged):"
python3 "$LIB/trustgate.py" verify --repo-dir "$REPO_DIR" --repo "$REPO_SLUG" || true
say "done — the gatekeeper is installed and the timer is running"
say "rollback: sudo bash $0 --uninstall"
