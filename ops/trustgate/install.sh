#!/usr/bin/env bash
# install.sh — one root act, once. Installs the notthott trust gatekeeper.
#
#   bash ops/trustgate/install.sh --dry-run       # unprivileged preview, writes nothing
#   sudo bash ops/trustgate/install.sh            # install + first pin
#   sudo bash ops/trustgate/install.sh --source /path/trustgate.py   # deliberate pre-merge build
#
# The gatekeeper is installed from origin/main's blob, never from the checkout's
# working tree. On 2026-12-09 the primary checkout sat on a lane branch cut
# before the latch-recovery fix; this script copied that older file, the
# 15-minute guard then ran a gatekeeper that could not clear its own halt, and
# land refused every tick while the tree verified. origin/main is the reviewed
# artifact; --source is the deliberate way to install anything else.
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

# --- replace-object immunity for root's git reads ------------------------------
#
# The repo root installs from (/home/ian/notthott by default) is agent-writable,
# and root installs the gatekeeper from a blob in it. A refs/replace/* entry can
# make `git show origin/main:ops/trustgate/trustgate.py` return different bytes
# than the commit that origin/main names, so the installed gatekeeper would not
# be the reviewed one. Every root git read below passes --no-replace-objects,
# and the export covers any root git call that forgets; the gatekeeper itself
# sets the same variable for every git read it runs.
export GIT_NO_REPLACE_OBJECTS=1

REPO_DIR="${TRUSTGATE_REPO:-/home/ian/notthott}"
REPO_SLUG="${TRUSTGATE_SLUG:-ianweedlun/notthott}"
MIRROR="${TRUSTGATE_MIRROR:-/var/lib/notthott/mirror}"
LIB=/usr/local/lib/notthott
CONF=/etc/notthott
STATE=/var/lib/notthott
UNIT=/etc/systemd/system
SRC_REF="origin/main:ops/trustgate/trustgate.py"
SRC_OVERRIDE=""

say() { printf 'install: %s\n' "$*"; }
die() { printf 'install: %s\n' "$*" >&2; exit 1; }

DRY=0
UNINSTALL=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --source) [ "$#" -ge 2 ] || die "--source needs a path"; SRC_OVERRIDE="$2"; shift ;;
    --source=*) SRC_OVERRIDE="${1#--source=}" ;;
    --repo) [ "$#" -ge 2 ] || die "--repo needs a path"; REPO_DIR="$2"; shift ;;
    --repo=*) REPO_DIR="${1#--repo=}" ;;
    *) die "unknown argument: $1" ;;
  esac
  shift
done

# --dry-run is unprivileged on purpose: an operator should be able to see the
# exact blob root would install, and its sha256, before granting root.
if [ "$DRY" -eq 0 ] && [ "$(id -u)" -ne 0 ]; then
  die "must run as root (--dry-run is the unprivileged preview)"
fi
git --no-replace-objects -C "$REPO_DIR" rev-parse --git-dir >/dev/null 2>&1 \
  || die "$REPO_DIR is not a git checkout"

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
OWNER_USER="${SUDO_USER:-ian}"

# --- resolve the source bytes ---------------------------------------------------
WORK=$(mktemp -d "${TMPDIR:-/tmp}/notthott-install.XXXXXX")
trap 'rm -rf "$WORK"' EXIT
SRC="$WORK/trustgate.py"

if [ -n "$SRC_OVERRIDE" ]; then
  [ -f "$SRC_OVERRIDE" ] || die "no gatekeeper source at $SRC_OVERRIDE"
  cp "$SRC_OVERRIDE" "$SRC"
  SOURCE_DESC="$SRC_OVERRIDE (--source; not origin/main)"
else
  if [ "$DRY" -eq 1 ]; then
    git -C "$REPO_DIR" fetch --quiet origin \
      || say "WARNING: could not fetch origin; resolving from the local origin/main ref as it stands"
  else
    say "fetching origin as $OWNER_USER (verify needs main's commit object, not just its sha)"
    runuser -u "$OWNER_USER" -- git -C "$REPO_DIR" fetch --quiet origin \
      || die "cannot fetch origin; refusing to install a gate that cannot read main"
  fi
  git --no-replace-objects -C "$REPO_DIR" show "$SRC_REF" > "$SRC" 2>/dev/null \
    || die "cannot read $SRC_REF in $REPO_DIR; refusing to install an unread version of the gate"
  SOURCE_DESC="$SRC_REF"
fi

SRC_SHA=$(sha256sum "$SRC" | cut -d' ' -f1)
say "source: $SOURCE_DESC sha256=$SRC_SHA"

# The checkout's own copy is what this script used to install. Name the
# difference, so a stale checkout is visible in the transcript instead of
# silently deciding what the gate runs.
WORKTREE_SHA="absent"
if [ -f "$REPO_DIR/ops/trustgate/trustgate.py" ]; then
  WORKTREE_SHA=$(sha256sum "$REPO_DIR/ops/trustgate/trustgate.py" | cut -d' ' -f1)
fi
if [ -z "$SRC_OVERRIDE" ] && [ "$WORKTREE_SHA" != "$SRC_SHA" ]; then
  say "WARNING: $REPO_DIR/ops/trustgate/trustgate.py differs from origin/main (sha256=$WORKTREE_SHA); installing origin/main's bytes"
fi

INSTALLED_SHA="absent"
if [ -f "$LIB/trustgate.py" ]; then
  INSTALLED_SHA=$(sha256sum "$LIB/trustgate.py" | cut -d' ' -f1)
fi
say "installed: $LIB/trustgate.py sha256=$INSTALLED_SHA"

if [ -f "$STATE/kill-switch" ]; then
  say "latch: present ($STATE/kill-switch)"
else
  say "latch: absent"
fi

if [ "$DRY" -eq 1 ]; then
  say "would install $LIB/trustgate.py (0555 root:root) from sha256=$SRC_SHA"
  say "would create or refresh the root-owned read mirror at $MIRROR"
  say "would write $CONF/trustgate.env and create $STATE"
  say "would install notthott-trustgate.timer (every 15 min, root)"
  [ -f "$CONF/trust-root.sha256" ] || say "would seed $CONF/trust-root.sha256 from $MIRROR at main"
  say "dry run: nothing written; run as root to apply"
  exit 0
fi

# --- directories and permissions ------------------------------------------------
install -d -o root -g root -m 0755 "$LIB"
install -d -o root -g root -m 0755 "$CONF"
# 0755 root:root means the agent can read the audit but cannot create, rename or
# delete a file inside it. That is what makes the halt latch a halt.
install -d -o root -g root -m 0755 "$STATE"

install -o root -g root -m 0555 "$SRC" "$LIB/trustgate.py"
GOT_SHA=$(sha256sum "$LIB/trustgate.py" | cut -d' ' -f1)
[ "$GOT_SHA" = "$SRC_SHA" ] \
  || die "installed bytes do not match the resolved source ($GOT_SHA != $SRC_SHA); the gate was not installed"
say "installed $LIB/trustgate.py sha256=$GOT_SHA (0555 root:root)"

# --- the root-owned read mirror -------------------------------------------------
# The gatekeeper reads main's bytes from git. If that repository is the
# service user's checkout, the agent decides what the gate can see, and every
# merge nobody fetched reads as unreadable and halts the lane — both happened
# on 2026-12-09. The mirror is root-owned, is refreshed as root here and by
# the timer before every run, and carries only the public main history.
REMOTE_URL=$(git -C "$REPO_DIR" remote get-url origin 2>/dev/null || true)
[ -n "$REMOTE_URL" ] \
  || die "cannot read origin's URL from $REPO_DIR; refusing to install a gate without a read mirror"
if [ ! -d "$MIRROR" ]; then
  say "creating the root-owned read mirror at $MIRROR"
  install -d -o root -g root -m 0755 "$MIRROR"
  git clone --quiet --bare "$REMOTE_URL" "$MIRROR" \
    || die "cannot clone $REMOTE_URL into $MIRROR"
else
  say "refreshing the root-owned read mirror at $MIRROR"
fi
git -C "$MIRROR" fetch --quiet --prune origin \
  '+refs/heads/main:refs/heads/main' '+refs/pull/*/head:refs/pull/*/head' \
  || die "cannot fetch main into $MIRROR; refusing to install a gate that cannot read main"
chown -R root:root "$MIRROR"
say "read mirror ready: $MIRROR main=$(git -C "$MIRROR" rev-parse --short refs/heads/main)"

printf 'TRUSTGATE_REPO=%s\nTRUSTGATE_MIRROR=%s\nTRUSTGATE_SLUG=%s\n' \
  "$MIRROR" "$MIRROR" "$REPO_SLUG" > "$CONF/trustgate.env"
chown root:root "$CONF/trustgate.env"
chmod 0444 "$CONF/trustgate.env"
say "wrote $CONF/trustgate.env"

# --- seed or migrate the manifest ----------------------------------------------
SEED=0
SEED_ARGS=(--reason "initial install")
if [ -f "$CONF/trust-root.sha256" ]; then
  # A pin names the digest of the gatekeeper that wrote it, so installing
  # different bytes makes verify() refuse `trust-root-gatekeeper-changed` on
  # the very next tick. Deciding that after the fact is how 2026-12-10 ended
  # in halt/reseed/halt churn: the installer replaced the binary and left a pin
  # that could never verify. The decision lives in reseed_needed.py so it can
  # be tested without root.
  RESEED_REASON=$(python3 "$(dirname "$0")/reseed_needed.py" \
      "$CONF/trust-root.sha256" "$SRC_SHA" 2>/dev/null) && RESEED=1 || RESEED=0
  if [ "$RESEED" -eq 1 ]; then
    say "pin does not describe the gatekeeper being installed — reseeding: $RESEED_REASON"
    SEED=1
    SEED_ARGS=(--reseed --reason "install: $RESEED_REASON")
  else
    say "manifest describes this gatekeeper; leaving the current pin alone"
  fi
else
  SEED=1
fi

# `gh` authenticates as the repo owner, not as root. The installer runs as root,
# so without this the seed's API reads fail and the manifest can never be
# written. Pass the owner's home only to this subprocess.
OWNER_HOME="${TRUSTGATE_OWNER_HOME:-$(getent passwd "${SUDO_USER:-ian}" | cut -d: -f6)}"

if [ "$SEED" -eq 1 ]; then
  # The seed runs against a throwaway worktree of the root-owned mirror so an
  # uncommitted edit in any service-user checkout can never become the
  # expectation, and so the pinned digests come from the same bytes the timer
  # will read.
  TMP=$(mktemp -d "$STATE/.seed.XXXXXX")
  git -C "$MIRROR" worktree add --quiet --detach "$TMP/tree" refs/heads/main
  env HOME="$OWNER_HOME" GH_CONFIG_DIR="$OWNER_HOME/.config/gh" \
    python3 "$LIB/trustgate.py" pin "${SEED_ARGS[@]}" \
    --repo-dir "$TMP/tree" --manifest "$CONF/trust-root.sha256" \
    --state "$STATE" --repo "$REPO_SLUG"
  git -C "$MIRROR" worktree remove --force "$TMP/tree"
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
# Refresh the root-owned read mirror before verifying. Without this, a merge
# that landed since the last tick has no local commit object, the advance is
# unreadable, and the guard halts a lane that is actually fine (2026-12-09).
# Pull heads are fetched too: a squash merge names the PR head, and verify()
# compares the merge's gate bytes against it. With only main in the mirror that
# head is absent, every pinned path reads as differing, and the guard halts a
# merge that resolved nothing (2026-12-10).
ExecStartPre=/usr/bin/git -C \${TRUSTGATE_MIRROR} fetch --quiet --prune origin +refs/heads/main:refs/heads/main +refs/pull/*/head:refs/pull/*/head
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

python3 "$LIB/trustgate.py" status --repo-dir "$MIRROR" --repo "$REPO_SLUG" || true
say "verify (as root, with the owner's gh credentials):"
if env HOME="$OWNER_HOME" GH_CONFIG_DIR="$OWNER_HOME/.config/gh" \
     python3 "$LIB/trustgate.py" verify --repo-dir "$MIRROR" --repo "$REPO_SLUG"; then
  # The latch goes only once the tree verifies, so a failed install never leaves
  # a host that looks unhalted and is not.
  if [ -f "$STATE/kill-switch" ]; then
    say "clearing the latch this install resolved, with an audit row"
    python3 "$LIB/trustgate.py" clear \
      --reason "install: the first guard run succeeded and the tree verifies; the halt was superseded by this install" \
      --actor "install.sh" || true
  fi
  say "done — the gatekeeper is installed, the tree verifies, the timer is running"
else
  say "INSTALL FAILED: the tree does not verify; the latch stands and land will refuse"
  exit 1
fi
say "rollback: sudo bash $0 --uninstall"
