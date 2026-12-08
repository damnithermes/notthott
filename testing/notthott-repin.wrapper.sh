#!/bin/sh
# notthott-repin.wrapper.sh — DRAFT hardened replacement for
# /usr/local/sbin/notthott-repin. NOT INSTALLED by this file.
#
# Install (Ian's hand step, after this lands on main and the digests below
# are filled from that merged tree):
#   sha256sum testing/repin_trust_root.py testing/trust_root.py   # on main
#   fill EXPECTED_REPIN_SHA256 / EXPECTED_TRUST_ROOT_SHA256 below
#   sudo install -o root -g root -m 0755 testing/notthott-repin.wrapper.sh \
#       /usr/local/sbin/notthott-repin
#   # sudoers — install exactly this path-only line for the operator user:
#   #   <user> ALL=(root) NOPASSWD: /usr/local/sbin/notthott-repin
#   # Accuracy note: a sudoers entry naming only the path does NOT by itself
#   # forbid arguments — sudo would permit any arguments the caller passes.
#   # The no-arguments rule is enforced by this wrapper itself: its first
#   # check refuses every argument by name before doing anything else.
#   # (Adding "" after the path in sudoers would also make sudo refuse
#   # arguments; the wrapper check remains the authoritative one.)
#
# What was wrong with the old wrapper (audit 2026-12-08, executed proofs):
# HOME=/home/ian plus python3 without -I ran user .pth files as root before
# any digest check; the imported trust_root.py was agent-writable and only
# the repin script was hashed; ~/.gitconfig core.fsmonitor executed during
# the repin's git calls; hash->exec was TOCTOU on an agent-writable path;
# and "$@" forwarded caller-chosen --root/--manifest.
#
# Hardening here:
#   * No arguments at all. Any argument is refused by name; repo and
#     manifest paths are fixed constants in this root-owned file. (The old
#     --check passthrough is dropped with the rest: this wrapper pins, it
#     does not verify on request.)
#   * Both scripts are digest-checked against hashes embedded in this
#     root-owned wrapper, copied to a root-owned directory, re-hashed
#     there, and only the copies are executed. A swap between check and
#     exec changes the copy's digest and refuses.
#   * python3 -I (isolated: no PYTHONPATH, no user site, no .pth from the
#     invoking user) under env -i with a scrubbed environment.
#   * Git is immune to agent gitconfig three ways at once: HOME=/root,
#     GIT_CONFIG_GLOBAL=/dev/null, GIT_CONFIG_COUNT pairs forcing
#     core.fsmonitor=false and core.hooksPath=/dev/null for every child
#     git process (the repin script also passes the same -c overrides
#     itself).
#   * GH_CONFIG_DIR is a root-owned copy refreshed at each run from the
#     SUDO_USER account's gh config, so gh talks with the user's auth
#     without root ever reading the agent-writable originals as code. The
#     copy directory is created mode 0700 before any credential lands in
#     it (so there is no readable-credential window), symlinks anywhere in
#     the source refuse the run, files are tightened to 0600, and the
#     whole copy is deleted when the run ends.
#   * One run at a time: flock on a root-owned lock file for the whole
#     run, child included.
#   * The repin runs as a child, not an exec: the wrapper captures its
#     exit code, the EXIT trap removes the execution copies and the GH
#     config copy, and the wrapper exits with the child's code.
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

REPO="/home/ian/notthott-main"
MANIFEST="/etc/notthott/trust-root.sha256"
REPIN_SRC="$REPO/testing/repin_trust_root.py"
TRUST_SRC="$REPO/testing/trust_root.py"
GH_DIR="/usr/local/lib/notthott-repin-gh"
LOCK_FILE="/usr/local/lib/notthott-repin.lock"
WORK=""
# Cleanup ownership (t_e4abd4b6 micro-amend): only the process that holds
# the flock may remove WORK/GH_DIR. The trap is installed before flock so
# early exits are safe, but cleanup no-ops until OWNED_RUN=1 is set after
# the lock is acquired — a flock-refused second invocation therefore
# exits without deleting the active run's shared directories.
OWNED_RUN=0

cleanup() {
    [ "$OWNED_RUN" = "1" ] || return 0
    [ -n "$WORK" ] && rm -rf "$WORK"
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

# Trust anchors: fill these at install time from merged main (see header).
# The wrapper refuses while either placeholder remains.
EXPECTED_REPIN_SHA256="493f9bba66a622e30a27ddb4aae4fdae94e06c93c2110f0560443d21da1884be"
EXPECTED_TRUST_ROOT_SHA256="00acda4e76e3bab0f22df3b936fcaf6d8945b4196426493a71de0c24b3c4a0ff"
case "$EXPECTED_REPIN_SHA256 $EXPECTED_TRUST_ROOT_SHA256" in
    *REPLACE_AT_INSTALL*) echo "notthott-repin: embedded digests not filled at install; refusing" >&2; exit 2 ;;
esac

PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export PATH

for f in "$REPIN_SRC" "$TRUST_SRC"; do
    [ -f "$f" ] || { echo "notthott-repin: missing $f" >&2; exit 1; }
done

sha256_of() { sha256sum "$1" | cut -d' ' -f1; }
[ "$(sha256_of "$REPIN_SRC")" = "$EXPECTED_REPIN_SHA256" ] || {
    echo "notthott-repin: REFUSED — $REPIN_SRC digest does not match the embedded anchor" >&2; exit 1; }
[ "$(sha256_of "$TRUST_SRC")" = "$EXPECTED_TRUST_ROOT_SHA256" ] || {
    echo "notthott-repin: REFUSED — $TRUST_SRC digest does not match the embedded anchor" >&2; exit 1; }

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

# Root-owned execution copies; re-hash the copies and exec only those.
WORK=$(mktemp -d /usr/local/lib/notthott-repin.XXXXXX)
cp "$REPIN_SRC" "$TRUST_SRC" "$WORK/"
chmod 0755 "$WORK"
chmod 0644 "$WORK/repin_trust_root.py" "$WORK/trust_root.py"
chown -R root:root "$WORK"
[ "$(sha256_of "$WORK/repin_trust_root.py")" = "$EXPECTED_REPIN_SHA256" ] || {
    echo "notthott-repin: REFUSED — copied repin_trust_root.py digest mismatch (swap during copy?)" >&2; exit 1; }
[ "$(sha256_of "$WORK/trust_root.py")" = "$EXPECTED_TRUST_ROOT_SHA256" ] || {
    echo "notthott-repin: REFUSED — copied trust_root.py digest mismatch (swap during copy?)" >&2; exit 1; }

# Scrubbed environment, isolated python, fixed repo/manifest (the wrapper's
# own constants — never the caller's). GIT_CONFIG_COUNT pairs ride along so
# every git subprocess the repin spawns inherits fsmonitor-off/hooks-off.
# Runs as a child so the EXIT trap fires: copies and the GH config copy
# are removed, and this wrapper exits with the child's code.
set +e
env -i \
    PATH="$PATH" \
    HOME="/root" \
    GH_CONFIG_DIR="$GH_DIR" \
    GIT_CONFIG_GLOBAL="/dev/null" \
    GIT_CONFIG_SYSTEM="/dev/null" \
    GIT_CONFIG_COUNT="2" \
    GIT_CONFIG_KEY_0="core.fsmonitor" \
    GIT_CONFIG_VALUE_0="false" \
    GIT_CONFIG_KEY_1="core.hooksPath" \
    GIT_CONFIG_VALUE_1="/dev/null" \
    /usr/bin/python3 -I "$WORK/repin_trust_root.py" \
    --root "$REPO" --manifest "$MANIFEST"
rc=$?
set -e
exit "$rc"
