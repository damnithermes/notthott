#!/usr/bin/env bash
# smoke_models.sh — run the leveling-guide recipe on several models and verify the artifacts.
#
# The model is the *driver*, not the judge: each cell runs `hermes -z` with a one-line
# instruction, then this script verifies the output with smoke_check.py. A model that
# reports "PASS" wrongly, or dies while reporting, cannot fake the result.
#
# Usage:
#   router/scripts/smoke_models.sh                       # solar + stepfun x douglas + money
#   MODELS="upstage/solar-mini4:free" CHARS="douglas-falcon" router/scripts/smoke_models.sh
#
# Env: MODELS (space list), CHARS (space list), TIMEOUT (s, default 300), OUTROOT.
# Exit 0 only when every cell passes.

set -u
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)
CHECK="$ROOT/wow-leveling/router/scripts/smoke_check.py"
RUNNER="wow-leveling/router/scripts/char_guide.py"
OUTROOT=${OUTROOT:-/home/ian/.hermes/cache/scratch/smoke-matrix}
TIMEOUT=${TIMEOUT:-300}
MODELS=${MODELS:-"upstage/solar-mini4:free stepfun/step-3.7-flash:free"}
CHARS=${CHARS:-"douglas-falcon money-bananastand"}

mkdir -p "$OUTROOT"
fail=0
printf '%-34s %-20s %-6s %s\n' MODEL CHARACTER AGENT RESULT

for model in $MODELS; do
  for char in $CHARS; do
    tag=$(printf '%s' "$model" | tr '/:' '__')
    out="$OUTROOT/$tag/$char"
    log="$OUTROOT/$tag-$char.agent.log"
    rm -rf "$out" "$log"
    prompt="Work only in $ROOT. Run this exact command and nothing else, with no trailing punctuation:
python3 $RUNNER --char $char --no-playtest --out $out
When it exits, reply with the single word DONE. Do not inspect files, do not summarize."
    # The model only has to make the artifact exist; once evidence.json is on disk the
    # cell is decided. Own process group so a provider backoff cannot hold the batch up.
    setsid timeout "$TIMEOUT" hermes -z "$prompt" -m "$model" --provider nous -t terminal \
      >"$log" 2>&1 &
    agent_pid=$!
    waited=0
    while [ ! -f "$out/evidence.json" ] && [ "$waited" -lt "$TIMEOUT" ]; do
      sleep 1
      waited=$((waited + 1))
    done
    sleep 1
    kill -TERM -"$agent_pid" 2>/dev/null
    wait "$agent_pid" 2>/dev/null
    agent_rc=$?
    if python3 "$CHECK" --dir "$out" --fixture "$char" >"$OUTROOT/$tag-$char.check.log" 2>&1; then
      verdict=PASS
    else
      verdict=FAIL
      fail=1
    fi
    note=""
    if [ "$verdict" = PASS ] && { [ "$agent_rc" = 143 ] || [ "$agent_rc" = 124 ]; }; then
      note=" (agent killed once the artifact existed)"
    fi
    printf '%-34s %-20s %-6s %s\n' "$model" "$char" "rc=$agent_rc" "$verdict$note"
  done
done

echo
echo "checks: $OUTROOT/*.check.log   agent logs: $OUTROOT/*.agent.log"
exit "$fail"
