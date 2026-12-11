#!/bin/sh
# notthott-repin.wrapper.sh — DRAFT root-owned launcher for the root-owned
# trustgate. NOT INSTALLED by this file.
#
# Install: `sudo bash ops/trustgate/install.sh` from origin/main installs this
# file and the gatekeeper together, refuses a pair whose digests disagree, and
# seeds /etc/sudoers.d/notthott-repin when the grant is absent. This file is not
# installed by hand any more; installing it alone is how this host ended up with
# a Dec-8 launcher execcing repo code as root beside a Dec-10 gatekeeper.
#   # sudoers — exactly this path-only line for the operator user:
#   #   <user> ALL=(root) NOPASSWD: /usr/local/sbin/notthott-repin
#   # The no-arguments rule is enforced by this wrapper itself: its first
#   # check refuses every argument by name before doing anything else.
#   # (A sudoers entry naming only the path does NOT by itself forbid
#   # arguments; the wrapper check remains the authoritative one.)
#
# The trust policy — PINNED set, API main sha, required check names,
# per-commit PR provenance, first-parent diffs, replace refs, merge
# resolution, and the atomic manifest write — lives only in the root-owned
# /usr/local/lib/notthott/trustgate.py. This wrapper never executes repo code
# as root. testing/repin_trust_root.py and testing/trust_root.py remain
# self-tested, unprivileged CLI/reference tools for humans and CI; their
# changes cost no root act.
#
# What was wrong with the old wrapper: it hashed and execed repo code as root,
# so any gate-tooling change invalidated the root anchor and forced an owner
# reinstall; and the repo repin path predates the replace-ref and
# merge-resolution fixes (PR #305, closed; the root policy carries them).
#
# Hardening here:
#   * No arguments at all. Any argument is refused by name; repo and manifest
#     paths are fixed constants in this root-owned file. (The old --check
#     passthrough is dropped with the rest: this wrapper pins, it does not
#     verify on request.)
#   * The gatekeeper is checked for root ownership and non-group/world
#     writability before it is exec'd, and digest-pinned against
#     EXPECTED_GATEKEEPER_SHA256. The wrapper and the gatekeeper are installed
#     together by the owner's single install: the digest is filled from
#     ops/trustgate/trustgate.py at the PR head, and a wrapper paired with a
#     different gatekeeper refuses, because the wrapper's policy is the
#     gatekeeper's policy and a stale pair would run the old pin path. Until
#     that install, the old installed pair stays parked (it is the c989bae
#     gatekeeper this PR replaces, not this wrapper).
#   * python3 -I (isolated: no PYTHONPATH, no user site, no .pth from the
#     invoking user) under env -i with a scrubbed environment.
#   * Git is immune to agent gitconfig three ways at once: HOME=/root,
#     GIT_CONFIG_GLOBAL=/dev/null, GIT_CONFIG_COUNT pairs forcing
#     core.fsmonitor=false and core.hooksPath=/dev/null for every child git
#     process (the gatekeeper also passes GIT_NO_REPLACE_OBJECTS=1).
#   * GH_CONFIG_DIR is a root-owned copy refreshed at each run from the
#     SUDO_USER account's gh config, so gh talks with the user's auth
#     without root ever reading the agent-writable originals as code. The
#     copy directory is created mode 0700 before any credential lands in
#     it (so there is no readable-credential window), symlinks anywhere in
#     the source refuse the run, files are tightened to 0600, and the
#     whole copy is deleted when the run ends.
#   * One run at a time: flock on a root-owned lock file for the whole run,
#     child included.
#   * The gatekeeper runs as a child, not an exec: the wrapper captures its
#     exit code, the EXIT trap removes the GH config copy, and the wrapper
#     exits with the child's code. The child's `pin` verifies the advance
#     first (timer and worktree checks off) and refuses on a halt; it never
#     writes a manifest for an unproved change. The owner-only --reseed
#     migration is not passed by this wrapper.
set -eu

if [ "$#" -ne 0 ]; then
    echo "notthott-repin: takes no arguments (fixed paths only); refusing: $*" >&2
    exit 2
fi
if [ "$(id -u)" -ne 0 ]; then
    echo "notthott-repin: must run as root (sudo /usr/local/sbin/notthott-repin)" >&2
    exit 2
fi
if [ -z "${SUDO_USER:-}" ] || [ "$SUDO_USER" = "root" ]; then
    echo "notthott-repin: SUDO_USER is unset or root; refusing (gh config source unknown)" >&2
    exit 2
fi

REPO="/var/lib/notthott/mirror"
MANIFEST="/etc/notthott/trust-root.sha256"
TRUSTGATE="/usr/local/lib/notthott/trustgate.py"
# The gatekeeper bytes this wrapper was written against, filled from
# ops/trustgate/trustgate.py at the PR head. The wrapper and the gatekeeper are
# installed together by the owner's single install; the repin self-test asserts
# this constant still equals that file, so a gatekeeper change without a wrapper
# refresh fails CI instead of shipping a stale pair. Keep the two in lockstep.
EXPECTED_GATEKEEPER_SHA256="6ff4d8d20f44ddf810d1c250a354ce085a198044b445a5f986aea50328e17601"
GH_DIR="/usr/local/lib/notthott-repin-gh"
LOCK_FILE="/usr/local/lib/notthott-repin.lock"
# Cleanup ownership (t_e4abd4b6 micro-amend): only the process that holds
# the flock may remove GH_DIR. The trap is installed before flock so early
# exits are safe, but cleanup no-ops until OWNED_RUN=1 is set after the lock
# is acquired — a flock-refused second invocation therefore exits without
# deleting the active run's shared directory.
OWNED_RUN=0

# shellcheck disable=SC2329  # invoked by the EXIT trap below
cleanup() {
    [ "$OWNED_RUN" = "1" ] || return 0
    rm -rf "$GH_DIR"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# One run at a time, lock held (fd 9) until this wrapper exits, child
# included. A second invocation refuses instead of racing the first.
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
    echo "notthott-repin: REFUSED — another notthott-repin run holds $LOCK_FILE" >&2
    exit 1
fi
OWNED_RUN=1

# The policy is the root-owned gatekeeper. Refuse if it is missing, a
# symlink, not root-owned, or group/world-writable. The root-owned filesystem
# is the trust; no repo code is read or executed here.
if [ ! -f "$TRUSTGATE" ] || [ -L "$TRUSTGATE" ]; then
    echo "notthott-repin: REFUSED — $TRUSTGATE missing or not a regular file" >&2
    exit 1
fi
if [ "$(stat -c '%u' "$TRUSTGATE" 2>/dev/null || echo 1)" != "0" ]; then
    echo "notthott-repin: REFUSED — $TRUSTGATE is not root-owned" >&2
    exit 1
fi
if [ -n "$(find "$TRUSTGATE" -perm /022 -print -quit 2>/dev/null)" ]; then
    echo "notthott-repin: REFUSED — $TRUSTGATE is group/world-writable" >&2
    exit 1
fi

# The pair check. Ownership and mode say who can write the gatekeeper, not
# whether the bytes are the ones this wrapper was written against: an older
# root-owned gatekeeper would still run the old pin path. Read the same
# root-owned file the wrapper is about to exec, so a swap between this check
# and the exec would also change what runs.
ACTUAL_GATEKEEPER_SHA=$(sha256sum "$TRUSTGATE" | cut -d' ' -f1)
if [ "$ACTUAL_GATEKEEPER_SHA" != "$EXPECTED_GATEKEEPER_SHA256" ]; then
    echo "notthott-repin: REFUSED — $TRUSTGATE is sha256=$ACTUAL_GATEKEEPER_SHA, expected $EXPECTED_GATEKEEPER_SHA256; the wrapper and gatekeeper must be installed together" >&2
    exit 1
fi

# Refresh the read mirror. The guard and the pin both need main's commit
# object locally; without a fetch here, a merge that landed since the last tick
# reads as unreadable and halts the lane. The repository is public, so the
# fetch needs no credential, and the mirror is root-owned: the service cannot
# write the tree the gate reads.
if [ ! -d "$REPO" ] || [ -L "$REPO" ]; then
    echo "notthott-repin: REFUSED — read mirror $REPO is missing or not a directory" >&2
    exit 1
fi
if [ "$(stat -c '%u' "$REPO")" != "0" ]; then
    echo "notthott-repin: REFUSED — read mirror $REPO is not root-owned" >&2
    exit 1
fi
if [ -n "$(find "$REPO" -maxdepth 0 -perm /022 -print -quit 2>/dev/null)" ]; then
    echo "notthott-repin: REFUSED — read mirror $REPO is group/world-writable" >&2
    exit 1
fi
if ! env -i \
        PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
        HOME="/root" \
        GIT_CONFIG_GLOBAL="/dev/null" \
        GIT_CONFIG_SYSTEM="/dev/null" \
        GIT_NO_REPLACE_OBJECTS="1" \
        GIT_TERMINAL_PROMPT="0" \
        git -C "$REPO" fetch --quiet --prune origin '+refs/heads/main:refs/heads/main'; then
    echo "notthott-repin: REFUSED — cannot refresh the read mirror at $REPO; refusing to verify against a stale tree" >&2
    exit 1
fi

# Root-owned GH config copy, refreshed from SUDO_USER's gh config. The
# destination directory exists at mode 0700 before any file is copied, so
# credentials are never readable by anyone but root during the copy; any
# symlink in the source (or appearing in the copy) refuses the run.
SUDO_HOME=$(getent passwd "$SUDO_USER" | cut -d: -f6)
GH_SRC="$SUDO_HOME/.config/gh"
[ -n "$SUDO_HOME" ] && [ -d "$GH_SRC" ] && [ ! -L "$GH_SRC" ] || {
    echo "notthott-repin: no gh config directory for SUDO_USER=$SUDO_USER; refusing" >&2; exit 2; }
if [ -n "$(find "$GH_SRC" -type l -print -quit)" ]; then
    echo "notthott-repin: REFUSED — symlinks in $GH_SRC; refusing to copy agent-writable links as root" >&2
    exit 1
fi
rm -rf "$GH_DIR"
install -d -o root -g root -m 0700 "$GH_DIR"
cp -a --no-dereference "$GH_SRC/." "$GH_DIR/"
if [ -n "$(find "$GH_DIR" -type l -print -quit)" ]; then
    echo "notthott-repin: REFUSED — symlink appeared in the copied gh config" >&2
    exit 1
fi
chown -R root:root "$GH_DIR"
find "$GH_DIR" -type d -exec chmod 0700 {} +
find "$GH_DIR" -type f -exec chmod 0600 {} +

# Scrubbed environment, isolated python, fixed repo/manifest (this wrapper's
# constants — never the caller's). GIT_CONFIG_COUNT pairs ride along so every
# git subprocess the gatekeeper spawns inherits fsmonitor-off/hooks-off. The
# gatekeeper reads the API main tree from the mirror and writes the manifest
# atomically. Runs as a child so the EXIT trap fires: the GH config copy is
# removed, and this wrapper exits with the gatekeeper's code.
set +e
env -i \
    PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
    HOME="/root" \
    GH_CONFIG_DIR="$GH_DIR" \
    GIT_CONFIG_GLOBAL="/dev/null" \
    GIT_CONFIG_SYSTEM="/dev/null" \
    GIT_CONFIG_COUNT="2" \
    GIT_CONFIG_KEY_0="core.fsmonitor" \
    GIT_CONFIG_VALUE_0="false" \
    GIT_CONFIG_KEY_1="core.hooksPath" \
    GIT_CONFIG_VALUE_1="/dev/null" \
    /usr/bin/python3 -I "$TRUSTGATE" \
        --repo-dir "$REPO" \
        --manifest "$MANIFEST" \
        --actor "notthott-repin($SUDO_USER)" \
        --reason "notthott-repin" \
        pin
rc=$?
set -e
exit "$rc"