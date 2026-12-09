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
OWNER_USER="${SUDO_USER:-ian}"
say "fetching origin as $OWNER_USER (verify needs main's commit object, not just its sha)"
runuser -u "$OWNER_USER" -- git -C "$REPO_DIR" fetch --quiet origin \
  || die "cannot fetch origin; refusing to install a gate that cannot read main"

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

# --- seed or migrate the manifest ----------------------------------------------
SEED=0
SEED_ARGS=(--reason "initial install")
if [ -f "$CONF/trust-root.sha256" ]; then
  if python3 - "$CONF/trust-root.sha256" <<'PY'
import json, sys
try:
    doc = json.load(open(sys.argv[1]))
except Exception:
    raise SystemExit(1)
raise SystemExit(0 if doc.get("schema") == 2 else 1)
PY
  then
    say "manifest present at schema 2; leaving the current pin alone"
  else
    say "manifest is legacy or unreadable — reseeding from origin/main, audited"
    SEED=1
    SEED_ARGS=(--reseed --reason "migrate the legacy manifest: it carries no schema, no ruleset fingerprint, and a main sha that no longer exists; an unverifiable pin cannot be continued, so it is replaced and the reseed is recorded")
  fi
else
  SEED=1
fi

# `gh` authenticates as the repo owner, not as root. The installer runs as root,
# so without this the seed's API reads fail and the manifest can never be
# written. Pass the owner's home only to this subprocess.
OWNER_HOME="${TRUSTGATE_OWNER_HOME:-$(getent passwd "${SUDO_USER:-ian}" | cut -d: -f6)}"

if [ "$SEED" -eq 1 ]; then
  cd "$REPO_DIR"
  # The seed runs against a throwaway worktree at origin/main so an uncommitted
  # edit in the primary checkout can never become the expectation.
  TMP=$(mktemp -d "$STATE/.seed.XXXXXX")
  # git worktree add runs as the owner, so the owner must be able to write here.
  chown "$OWNER_USER" "$TMP"
  runuser -u "$OWNER_USER" -- git -C "$REPO_DIR" worktree add --quiet --detach "$TMP/tree" origin/main
  env HOME="$OWNER_HOME" GH_CONFIG_DIR="$OWNER_HOME/.config/gh" \
    python3 "$LIB/trustgate.py" pin "${SEED_ARGS[@]}" \
    --repo-dir "$TMP/tree" --manifest "$CONF/trust-root.sha256" \
    --state "$STATE" --repo "$REPO_SLUG"
  runuser -u "$OWNER_USER" -- git -C "$REPO_DIR" worktree remove --force "$TMP/tree"
  rmdir "$TMP"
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
# The gatekeeper reads the ruleset and main through gh, which authenticates as
# the repo owner. Root has no GitHub credentials of its own.
Environment=HOME=$OWNER_HOME
Environment=GH_CONFIG_DIR=$OWNER_HOME/.config/gh
ExecStart=$LIB/trustgate.py guard --repo-dir \${TRUSTGATE_REPO} --repo \${TRUSTGATE_SLUG}
# Sandboxing that is kept is only what was proven to work under this unit on this
# host. ProtectSystem=strict makes /etc read-only while the gatekeeper writes the
# manifest there, and that write was never exercised before the unit shipped — so
# the filesystem sandbox is deliberately absent rather than an untested guess.
# The root of trust is root ownership of $LIB and the manifest, not this stanza.
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictSUIDSGID=true
RestrictRealtime=true
SystemCallArchitectures=native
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
# The first run must succeed, not merely happen: a oneshot that crashes leaves a
# stale manifest and a dead heartbeat, which is the failure this install exists to
# end. Prove it here instead of discovering it on the next tick.
systemctl start notthott-trustgate.service || true
result=$(systemctl show -p Result --value notthott-trustgate.service 2>/dev/null || echo unknown)
journalctl -u notthott-trustgate.service -n 20 --no-pager 2>/dev/null | tail -5 || true
if [ "$result" != "success" ]; then
  say "INSTALL FAILED: the first gatekeeper run ended '$result' — see the journal above"
  exit 1
fi

python3 "$LIB/trustgate.py" status --repo-dir "$REPO_DIR" --repo "$REPO_SLUG" || true
say "verify (as root, with the owner's gh credentials):"
if env HOME="$OWNER_HOME" GH_CONFIG_DIR="$OWNER_HOME/.config/gh" \
     python3 "$LIB/trustgate.py" verify --repo-dir "$REPO_DIR" --repo "$REPO_SLUG"; then
  # The latch goes only once the tree verifies, so a failed install never leaves
  # a host that looks unhalted and is not.
  if [ -f "$STATE/kill-switch" ]; then
    say "clearing the latch this install resolved, with an audit row"
    python3 "$LIB/trustgate.py" clear \
      --reason "install: the first guard run succeeded and the tree verifies; the halt was the stale worktree check this build removes" \
      --actor "install.sh" || true
  fi
  say "done — the gatekeeper is installed, the tree verifies, the timer is running"
else
  say "INSTALL FAILED: the tree does not verify; the latch stands and land will refuse"
  exit 1
fi
say "rollback: sudo bash $0 --uninstall"
