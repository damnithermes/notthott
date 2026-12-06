#!/usr/bin/env python3
"""agy_verdict.py — adjudicate a batch of items once, then remember the ruling.

The process watchdog (`testing/process_watchdog.py`) has to ask a judgement
question about things a script cannot decide: is this attack a real test, is
this path a capability, did this session apply the skill it loaded. `agy` is the
adjudicator for exactly that class, under the remit in
`docs/decisions/agy-as-adjudicator.md`. This module is the call shape, not a
second opinion:

  * **One call per bundle, never one per item.** Every item on one card goes into
    one prompt. The decision record fixes the call shape; a loop of calls would
    spend the weekly budget on the first card.
  * **Content-addressed.** The cache key is `sha256(canonical request)`, where
    the request holds the question, the rule, and the evidence hashes — never a
    timestamp. An unchanged artifact re-checked is a cache hit and spends zero
    calls. A changed byte is a new key.
  * **Fail closed.** A missing CLI, a timeout, a refusal, an empty response, a
    malformed response or a missing item is `AdjudicationUnavailable`. It is
    never a pass and never an empty verdict map that reads as one. The caller
    must block.
* **A chain, not a single house.** The primary is agy on `gemini-4-neon-high`,
  exactly as the call shape the record fixes. If it cannot answer, the next
  target is a different provider — the Nous free model this host is configured
  for — not another model from agy's house. Every model `agy models` lists is
  one provider, so swapping models inside agy is not a backup. A target that
  cannot run is recorded with its reason and the next is tried; if every target
  refuses, the error is `every-adjudicator-failed` with every reason joined.
  Unavailable is still a refusal, never a pass. The self-test is the canary:
  remove the backup target and it goes red, because the fallback it proves is
  gone.
  * **130 KB is a wall, not a target.** Linux caps one argv element at 131,072
    bytes, and the wrapper passes the prompt as one argument. A prompt over
    `MAX_PROMPT_BYTES` is refused by name. Evidence is never summarised to fit:
    a digest is somebody else's opinion wearing the evidence's clothes.

A verdict is advice about a judgement; a repository gate is a measurement. This
module never overrides a gate, never touches money, and never rules on policy.

    python3 testing/agy_verdict.py --request request.json --cache DIR --json
    python3 testing/agy_verdict.py --self-test
    python3 testing/agy_verdict.py --replay testing/fixtures/process-watchdog/verdict-replay.json
    python3 testing/agy_verdict.py --check-bindings
    python3 testing/agy_verdict.py --header

Exit codes: 0 the ruling is in hand (TRUE, FALSE or UNDECIDED all count), 1
usage, 2 a failed self-test or replay, 3 the adjudicator could not be reached or
its answer could not be read.

Standard library only. No clock in the decision path: `adjudicate()` takes the
time from its caller, so the self-test and the replay are deterministic.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

SCHEMA = "agy-verdict/1"
REQUEST_SCHEMA = "agy-request/1"
RULE_VERSION = "skill-use/1"

MODEL = "gemini-4-neon-high"
# The backup is a different provider, not another model from agy's house. Nous is
# the provider this host is configured for, and the free model it runs. The
# FREELLMAPI proxy was not implemented: no key is discoverable on the host (it
# answers "Invalid API key" and no FREELLMAPI_API_KEY exists in the environment),
# and a target that cannot run is worse than none.
NOUS_MODEL = "deepseek/deepseek-v4.1-flash-1017"
NOUS_BASE_URL = "https://inference-api.nousresearch.com/v1"
NOUS_AUTH = Path.home() / ".hermes" / "auth.json"
MAX_PROMPT_BYTES = 130_000          # 130 KB of prompt; the kernel's wall is 131,072
MAX_EVIDENCE_BYTES = 120_000        # leaves room for the template and the rule
DEFAULT_TIMEOUT = 300               # the adjudicator's own bound, per the record
DEFAULT_CACHE = Path(os.environ.get(
    "AGY_VERDICT_CACHE",
    str(Path.home() / ".hermes" / "cache" / "notthott" / "process-verdicts")))
DELEGATE = Path.home() / ".hermes" / "scripts" / "cli_delegate.py"
VERDICTS = ("TRUE", "FALSE", "UNDECIDED")

# The reads this module is built on, and the fields every cached entry carries.
# `--check-bindings` re-runs with a sentinel in each varying read and requires
# the prompt and the key to move; a request value hard-coded into the module
# would answer every later instance wrongly while every other gate stayed green.
BINDINGS = {
    "reads": {
        "model": "pinned adjudicator model id; varies with the request",
        "rule": "the governing rule text; varies with the request",
        "items": "each item's id, question and evidence; varies with the request",
    },
    "writes": ["schema", "key", "at", "model", "provider", "prompt_sha256",
               "prompt_bytes", "raw_sha256", "verdicts"],
}

PROMPT_TEMPLATE = """You are an adjudicator inside a repository gate. The model
answering is {model}. Rule:
{rule}

Answer every item below. For each item, decide whether its claim is established
by the evidence given with it. You may rule only from the evidence in this
prompt; if the evidence does not settle the question, answer UNDECIDED. A
confident wrong ruling is worse than UNDECIDED.

Reply with exactly one block per item, in this form, and nothing else:

ITEM <the item id, copied exactly>
VERDICT: TRUE | FALSE | UNDECIDED
REASON: <at most 80 words naming the line, command or clause that decides it>

TRUE means the claim is established. FALSE means the evidence shows it is not.
Do not restate the question. Do not add items.

{items}
"""


class AdjudicationUnavailable(Exception):
    """The adjudicator did not answer. The caller must block, never pass."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


class AdjudicationRefused(Exception):
    """The request itself cannot be sent (size, shape). Still a block."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


class Answer(str):
    """The ruling text and the provider that produced it.

    A fallback cached under a request the record attributes to agy would otherwise
    look like agy's ruling. The provider travels with the text so the cache entry
    and the result say who answered; everything downstream that treats it as a
    `str` is unchanged.
    """

    provider: str

    def __new__(cls, text: str, provider: str):
        obj = super().__new__(cls, text)
        obj.provider = provider
        return obj


def canonical_bytes(document) -> bytes:
    """One spelling for the same document. The cache key depends on it."""
    return json.dumps(document, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def request_key(request: dict) -> str:
    material = {
        "schema": REQUEST_SCHEMA,
        "rule_version": request.get("rule_version") or RULE_VERSION,
        "model": request.get("model") or MODEL,
        "rule": request.get("rule") or "",
        "items": request.get("items") or [],
    }
    return hashlib.sha256(canonical_bytes(material)).hexdigest()


def _evidence_block(item: dict) -> str:
    evidence = item.get("evidence")
    if isinstance(evidence, str):
        body = evidence
    else:
        body = json.dumps(evidence or {}, indent=1, sort_keys=True)
    raw = body.encode("utf-8")
    if len(raw) > MAX_EVIDENCE_BYTES:
        raise AdjudicationRefused(
            "evidence-too-large",
            f"item {item.get('id')} carries {len(raw)} B of evidence; split the "
            f"card or pin the artifact by path+commit+sha256, never a digest")
    return (f"ITEM {item['id']}\n"
            f"QUESTION: {item.get('question', '')}\n"
            f"CLAIM: {item.get('claim', '')}\n"
            f"EVIDENCE:\n{body}\n")


def build_prompt(request: dict) -> str:
    items = request.get("items") or []
    if not items:
        raise AdjudicationRefused("empty-request", "no items to adjudicate")
    seen = set()
    for item in items:
        ident = str(item.get("id") or "")
        if not ident or ident in seen:
            raise AdjudicationRefused("item-identity",
                                      f"missing or repeated item id {ident!r}")
        seen.add(ident)
    prompt = PROMPT_TEMPLATE.format(
        model=request.get("model") or MODEL, rule=request.get("rule") or "",
        items="\n".join(_evidence_block(i) for i in items))
    size = len(prompt.encode("utf-8"))
    if size > MAX_PROMPT_BYTES:
        raise AdjudicationRefused(
            "prompt-too-large",
            f"{size} B > {MAX_PROMPT_BYTES} B; the 130 KB rule is a transport "
            f"wall and evidence is never digested to fit")
    return prompt


def parse_verdicts(text: str, ids: list[str]) -> dict:
    """Exactly one VERDICT and one REASON per requested item, or a refusal."""
    found: dict[str, dict] = {}
    current = None
    for raw in (text or "").splitlines():
        line = raw.strip().strip("*`").strip()
        upper = line.upper()
        if upper.startswith("ITEM "):
            current = line[5:].strip().strip("*`").strip()
            if current in found:
                raise AdjudicationUnavailable(
                    "repeated-item", f"the adjudicator answered {current} twice")
            continue
        if current is None:
            continue
        if upper.startswith("VERDICT:"):
            value = line.split(":", 1)[1].strip().strip("*`").upper()
            value = value.split()[0] if value else ""
            if value not in VERDICTS:
                raise AdjudicationUnavailable(
                    "bad-verdict", f"item {current}: {value!r} is not "
                                   f"TRUE/FALSE/UNDECIDED")
            found.setdefault(current, {})["verdict"] = value
        elif upper.startswith("REASON:"):
            reason = line.split(":", 1)[1].strip().strip("*`").strip()
            found.setdefault(current, {})["reason"] = reason[:400]
    missing = [ident for ident in ids if ident not in found
               or "verdict" not in found[ident]]
    extra = sorted(set(found) - set(ids))
    if extra:
        raise AdjudicationUnavailable("unknown-item",
                                      f"the adjudicator answered unrequested "
                                      f"items: {', '.join(extra)}")
    if missing:
        raise AdjudicationUnavailable(
            "missing-item", f"no verdict for: {', '.join(missing)}")
    for ident in ids:
        found[ident].setdefault("reason", "")
    return found


class AdjudicatorTarget:
    """One provider in the chain. `run` is patchable so the self-test can put a
    target down and prove the next one answers — the canary is the point.

    `primary` marks the first target: it is the only one that receives the
    request's model, because the backup has its own pinned model and must never
    be asked for an agy model id.
    """

    def __init__(self, name: str, provider: str, model: str, run,
                 primary: bool = False):
        self.name = name
        self.provider = provider
        self.model = model
        self.run = run
        self.primary = primary

    def __call__(self, prompt: str, timeout: int = DEFAULT_TIMEOUT,
                 model: str | None = None) -> str:
        return self.run(prompt, timeout=timeout, model=model or self.model)


def _call_agy(prompt: str, timeout: int = DEFAULT_TIMEOUT,
              model: str = MODEL) -> str:
    """One prompt, the wrapper, plan mode — the call shape the record fixes."""
    if not DELEGATE.is_file():
        raise AdjudicationUnavailable("no-wrapper", f"{DELEGATE} is missing")
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False,
                                     encoding="utf-8") as handle:
        handle.write(prompt)
        prompt_file = handle.name
    try:
        argv = [sys.executable, str(DELEGATE), "--cli", "agy", "--mode", "plan",
                "--model", model or MODEL, "--output-format", "json",
                "--timeout", str(timeout), "--prompt-file", prompt_file]
        try:
            proc = subprocess.run(argv, capture_output=True, text=True,
                                  timeout=timeout + 60)
        except subprocess.TimeoutExpired:
            raise AdjudicationUnavailable("timeout",
                                          f"agy did not answer in {timeout + 60}s")
        except OSError as exc:
            raise AdjudicationUnavailable("no-cli", str(exc))
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[-400:]
            raise AdjudicationUnavailable("cli-failed",
                                          f"exit {proc.returncode}: {detail}")
        try:
            envelope = json.loads(proc.stdout)
        except ValueError:
            envelope = None
        if isinstance(envelope, dict) and envelope.get("ok"):
            response = envelope.get("response")
            if isinstance(response, str) and response.strip():
                return Answer(response, "agy")
            raise AdjudicationUnavailable("empty-response",
                                          "the wrapper returned no response text")
        raise AdjudicationUnavailable("bad-envelope",
                                      (proc.stdout or "").strip()[:200])
    finally:
        try:
            os.unlink(prompt_file)
        except OSError:
            pass


def _nous_token() -> str | None:
    """The host's live Nous access token, read at call time.

    It is never refreshed here: Nous refresh tokens are single-use and only
    Hermes may redeem them, so an expired token is a reason to skip the target,
    not a licence to spend the agent's own session credentials. The agent
    refreshes the token on its own calls; when it is stale the target reports
    401 and the chain refuses rather than pass.
    """
    override = os.environ.get("NOUS_ACCESS_TOKEN")
    if override:
        return override.strip()
    try:
        state = json.loads(NOUS_AUTH.read_text(encoding="utf-8"))
        token = state["providers"]["nous"]["access_token"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return token if isinstance(token, str) and token.strip() else None


def _call_nous(prompt: str, timeout: int = DEFAULT_TIMEOUT,
               model: str | None = None) -> str:
    """The backup: a different provider (Nous), the free model this host runs."""
    token = _nous_token()
    if not token:
        raise AdjudicationUnavailable(
            "no-nous-credentials",
            f"{NOUS_AUTH} holds no Nous access token; the free target is "
            f"unavailable and the chain refuses rather than pass")
    body = json.dumps({
        "model": model or NOUS_MODEL,
        "messages": [{"role": "user", "content": prompt}],
    }).encode("utf-8")
    request = urllib.request.Request(
        f"{NOUS_BASE_URL}/chat/completions", data=body, method="POST",
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:400]
        except OSError:
            pass
        if exc.code == 401:
            detail = ("the Nous access token was rejected (401); this target does "
                      "not refresh, and Nous refresh tokens are single-use and "
                      f"belong to the agent: {detail[:200]}")
        raise AdjudicationUnavailable("nous-http",
                                     f"HTTP {exc.code}: {detail}".strip())
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AdjudicationUnavailable("nous-unreachable", str(exc))
    try:
        content = payload["choices"][0]["message"]["content"]
    except (TypeError, KeyError, IndexError):
        raise AdjudicationUnavailable(
            "nous-envelope",
            f"unexpected response shape: {json.dumps(payload)[:200]}")
    if not isinstance(content, str) or not content.strip():
        raise AdjudicationUnavailable("nous-empty-response", "no text came back")
    return Answer(content, "nous-free")


# The order is the chain. The first entry is the call shape the record fixes; the
# second must stay a different provider — a canary in self_test() fails if it is
# not, so "swap to another agy model" cannot quietly become the backup.
ADJUDICATOR_TARGETS: tuple[AdjudicatorTarget, ...] = (
    AdjudicatorTarget("agy", "agy", MODEL, _call_agy, primary=True),
    AdjudicatorTarget("nous-free", "nous", NOUS_MODEL, _call_nous),
)


def default_runner(prompt: str, timeout: int = DEFAULT_TIMEOUT,
                   model: str = MODEL) -> str:
    """The provider chain, first successful answer wins.

    The primary call is untouched: agy, the wrapper, plan mode, one prompt. A
    target that cannot run raises its own `AdjudicationUnavailable`; the reason
    is kept and the next target is tried. If every target refuses, the error is
    `every-adjudicator-failed` with every reason joined — a refusal, never a pass.
    """
    reasons = []
    for target in ADJUDICATOR_TARGETS:
        try:
            # The primary carries the request's model; the backup keeps its own.
            return target(prompt, timeout=timeout,
                          model=model if target.primary else None)
        except AdjudicationUnavailable as exc:
            reasons.append(f"{target.name} ({target.provider}): "
                           f"{exc.code}: {exc.detail}")
        except Exception as exc:                  # a target that crashed is no answer
            reasons.append(f"{target.name} ({target.provider}): "
                           f"{type(exc).__name__}: {exc}")
    raise AdjudicationUnavailable(
        "every-adjudicator-failed",
        "no adjudicator answered: " + " | ".join(reasons))


def cache_path(cache_dir: Path, key: str) -> Path:
    return Path(cache_dir) / f"{key}.json"


def read_cache(cache_dir: Path, key: str, ids: list[str]) -> dict | None:
    try:
        entry = json.loads(cache_path(cache_dir, key).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(entry, dict) or entry.get("key") != key:
        return None
    verdicts = entry.get("verdicts")
    if not isinstance(verdicts, dict):
        return None
    if any(ident not in verdicts for ident in ids):
        return None
    if any(verdicts[ident].get("verdict") not in VERDICTS for ident in ids):
        return None
    return entry


def write_cache(cache_dir: Path, entry: dict) -> None:
    """Atomic: a second run may read while this one writes. Best effort only:
    a cache that cannot be written costs a call next time, never a verdict."""
    path = cache_path(cache_dir, entry["key"])
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entry, indent=1, sort_keys=True) + "\n",
                       encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def adjudicate(request: dict, *, cache_dir: Path | str = DEFAULT_CACHE,
               at: str = "", runner=None, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """One batched adjudication, with the cache in front of it.

    Returns `{key, cache, calls, prompt_sha256, prompt_bytes, verdicts, at}`.
    Raises AdjudicationRefused / AdjudicationUnavailable; never returns an empty
    map that a caller could read as a pass.
    """
    prompt = build_prompt(request)
    key = request_key(request)
    ids = [item["id"] for item in request["items"]]
    cached = read_cache(Path(cache_dir), key, ids)
    if cached is not None:
        return {"key": key, "cache": "hit", "calls": 0,
                "prompt_sha256": cached.get("prompt_sha256"),
                "prompt_bytes": cached.get("prompt_bytes"),
                "verdicts": cached["verdicts"], "at": cached.get("at", ""),
                "provider": cached.get("provider", "")}

    runner = runner or default_runner
    try:
        text = runner(prompt, timeout=timeout,
                      model=request.get("model") or MODEL)
    except AdjudicationUnavailable:
        raise
    except Exception as exc:                       # a runner that crashes is no verdict
        raise AdjudicationUnavailable("runner-crashed",
                                      f"{type(exc).__name__}: {exc}")
    if not isinstance(text, str) or not text.strip():
        raise AdjudicationUnavailable("empty-response", "no text came back")
    verdicts = parse_verdicts(text, ids)
    provider = getattr(text, "provider", "") or ""
    entry = {
        "schema": SCHEMA,
        "key": key,
        "at": at or "",
        "model": request.get("model") or MODEL,
        "provider": provider,
        "rule_version": request.get("rule_version") or RULE_VERSION,
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "prompt_bytes": len(prompt.encode("utf-8")),
        "raw_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "verdicts": verdicts,
    }
    write_cache(Path(cache_dir), entry)
    return {"key": key, "cache": "miss", "calls": 1,
            "prompt_sha256": entry["prompt_sha256"],
            "prompt_bytes": entry["prompt_bytes"],
            "verdicts": verdicts, "at": entry["at"],
            "provider": entry["provider"]}


# --- offline proof -----------------------------------------------------------

def _request(items: list[dict], rule: str = "Evidence rule: rule/1") -> dict:
    return {"schema": REQUEST_SCHEMA, "rule_version": RULE_VERSION,
            "model": MODEL, "rule": rule, "items": items}


def _item(ident: str, claim: str = "the claim holds") -> dict:
    return {"id": ident, "question": f"Does {ident} hold?",
            "claim": claim, "evidence": {"artifact": f"{ident}.py",
                                          "sha256": "0" * 64}}


class FakeRunner:
    """A recorded answer and a call counter. No quota, no clock."""

    def __init__(self, text: str):
        self.text = text
        self.calls = 0

    def __call__(self, prompt, timeout=DEFAULT_TIMEOUT, model=MODEL):
        self.calls += 1
        return self.text


def _reply(*ids: str, verdict: str = "TRUE") -> str:
    return "\n".join(f"ITEM {i}\nVERDICT: {verdict}\nREASON: the evidence settles it"
                     for i in ids)


def self_test(quiet: bool = False) -> int:
    checks = []

    def check(name: str, condition: bool, detail: str = "") -> None:
        checks.append((name, bool(condition), detail))

    base = _request([_item("a"), _item("b")])
    same = _request([_item("a"), _item("b")])
    check("key is stable under dict reordering", request_key(base) == request_key(same))
    moved = _request([_item("a"), _item("b", claim="a different claim")])
    check("key moves when an artifact claim moves", request_key(base) != request_key(moved))
    model_moved = dict(base, model="gemini-other")
    check("key moves when the model moves", request_key(base) != request_key(model_moved))

    prompt = build_prompt(base)
    check("one prompt carries every item",
          prompt.count("ITEM a") == 1 and prompt.count("ITEM b") == 1)
    check("prompt stays under the 130 KB wall",
          len(prompt.encode()) < MAX_PROMPT_BYTES)

    calls = FakeRunner(_reply("a", "b"))
    first = adjudicate(base, cache_dir=Path(tempfile.mkdtemp()), at="2026-12-05T00:00:00Z",
                       runner=calls)
    check("a new bundle costs exactly one call", first["calls"] == 1 and first["cache"] == "miss")
    check("both verdicts are recorded", set(first["verdicts"]) == {"a", "b"})

    cache = Path(tempfile.mkdtemp())
    runner = FakeRunner(_reply("a", "b"))
    one = adjudicate(base, cache_dir=cache, runner=runner)
    two = adjudicate(base, cache_dir=cache, runner=runner)
    check("an unchanged bundle re-checked makes zero calls",
          one["calls"] == 1 and two["calls"] == 0 and two["cache"] == "hit"
          and runner.calls == 1)
    check("the cached verdicts are the ones that were ruled",
          two["verdicts"] == one["verdicts"])

    try:
        adjudicate(base, cache_dir=Path(tempfile.mkdtemp()),
                   runner=FakeRunner("no verdict here at all"))
        check("an unreadable answer is unavailable", False)
    except AdjudicationUnavailable as exc:
        check("an unreadable answer is unavailable", exc.code == "missing-item", exc.code)

    try:
        adjudicate(base, cache_dir=Path(tempfile.mkdtemp()),
                   runner=FakeRunner(_reply("a")))
        check("a partially answered batch is unavailable", False)
    except AdjudicationUnavailable as exc:
        check("a partially answered batch is unavailable", exc.code == "missing-item")

    try:
        def dead(prompt, timeout=DEFAULT_TIMEOUT, model=MODEL):
            raise AdjudicationUnavailable("no-cli", "agy is not installed")
        adjudicate(base, cache_dir=Path(tempfile.mkdtemp()), runner=dead)
        check("an unreachable adjudicator is never a pass", False)
    except AdjudicationUnavailable as exc:
        check("an unreachable adjudicator is never a pass", exc.code == "no-cli")

    # The chain canary. The per-target calls are patched, so these cases spend no
    # quota and stay deterministic; what they prove is the wiring and the fallback.
    chain = list(ADJUDICATOR_TARGETS)
    check("the first target is agy on the pinned model",
          bool(chain) and chain[0].name == "agy" and chain[0].provider == "agy"
          and chain[0].model == MODEL,
          f"chain starts at {[(t.name, t.provider, t.model) for t in chain]}")
    check("the backup is a different provider, not another agy model",
          len(chain) >= 2 and chain[-1].provider != "agy"
          and "gemini" not in chain[-1].model.lower(),
          f"backup is {chain[-1].name}/{chain[-1].provider}/{chain[-1].model}"
          if len(chain) >= 2 else "no backup target")

    primary = next((target for target in chain if target.name == "agy"), None)
    backup = next((target for target in chain if target.name == "nous-free"), None)
    seen: list[str] = []

    def primary_down(prompt, timeout=DEFAULT_TIMEOUT, model=MODEL):
        seen.append("agy")
        raise AdjudicationUnavailable("no-cli", "agy is not installed")

    def backup_up(prompt, timeout=DEFAULT_TIMEOUT, model=MODEL):
        seen.append("nous-free")
        return _reply("a", "b")

    saved = [(target, target.run) for target in chain]
    try:
        if primary is not None:
            primary.run = primary_down
        if backup is not None:
            backup.run = backup_up
        answer = default_runner(build_prompt(base), timeout=5)
        fallback_ok = answer == _reply("a", "b") and seen == ["agy", "nous-free"]
    except AdjudicationUnavailable:
        fallback_ok = False
    finally:
        for target, run in saved:
            target.run = run
    check("the free provider answers when agy is unavailable", fallback_ok,
          f"seen={seen}")

    seen_all: list[str] = []

    def make_down(name: str):
        def run(prompt, timeout=DEFAULT_TIMEOUT, model=MODEL):
            seen_all.append(name)
            raise AdjudicationUnavailable(f"{name}-down", f"{name} is not installed")
        return run

    saved_all = [(target, target.run) for target in chain]
    try:
        for target in chain:
            target.run = make_down(target.name)
        try:
            default_runner(build_prompt(base), timeout=5)
            all_down = False
        except AdjudicationUnavailable as exc:
            all_down = (exc.code == "every-adjudicator-failed"
                        and "agy-down" in exc.detail
                        and "nous-free-down" in exc.detail)
    finally:
        for target, run in saved_all:
            target.run = run
    check("every target down is a refusal naming every reason", all_down,
          f"seen={seen_all}")

    tried = FakeRunner(_reply("a", "b"))
    try:
        huge = _item("a")
        huge["evidence"] = {"artifact": "x" * 130_000}
        adjudicate(_request([huge]),
                   cache_dir=Path(tempfile.mkdtemp()), runner=tried)
        check("oversize evidence is refused by name", False)
    except AdjudicationRefused as exc:
        check("oversize evidence is refused by name",
              exc.code == "evidence-too-large" and tried.calls == 0)

    undecided = adjudicate(_request([_item("a")]), cache_dir=Path(tempfile.mkdtemp()),
                           runner=FakeRunner(_reply("a", verdict="UNDECIDED")))
    check("UNDECIDED is kept as a result, not turned into a yes",
          undecided["verdicts"]["a"]["verdict"] == "UNDECIDED")

    failed = [(name, detail) for name, ok, detail in checks if not ok]
    if not quiet:
        for name, ok, detail in checks:
            print(f"{'PASS' if ok else 'FAIL'} {name}"
                  + (f" ({detail})" if detail and not ok else ""))
        print(f"\nself-test: {len(checks) - len(failed)}/{len(checks)} checks passed")
    return 0 if not failed else 2


def replay(path: Path) -> int:
    """Recorded requests and answers, replayed. The fixture names its source."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {path}: {exc}", file=sys.stderr)
        return 1
    if not str(document.get("source") or "").strip():
        print(f"replay: {path.name} names no source for its cases", file=sys.stderr)
        return 1
    failures = 0
    for case in document.get("cases") or []:
        request = case.get("request") or {}
        expected = case.get("expect") or {}
        try:
            got = adjudicate(request, cache_dir=Path(tempfile.mkdtemp()),
                             at="fixture", runner=FakeRunner(case.get("response") or ""))
            actual = {ident: row["verdict"] for ident, row in got["verdicts"].items()}
        except (AdjudicationUnavailable, AdjudicationRefused) as exc:
            actual = {"error": exc.code}
        ok = actual == expected
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} replay {case.get('name')}: "
              f"{actual if not ok else 'verdicts as recorded'}")
    if failures:
        return 2
    print(f"replay: {len(document.get('cases') or [])} case(s) from {Path(path).name}")
    return 0


def check_bindings() -> int:
    """Every declared varying read must move the prompt and the key."""
    prompt_runner = FakeRunner(_reply("a"))
    request = _request([_item("a")])
    baseline = (request_key(request), build_prompt(request))
    mutations = {
        "model": dict(request, model="gemini-sentinel"),
        "rule": dict(request, rule="Evidence rule: sentinel"),
        "items": _request([_item("a", claim="sentinel claim")]),
    }
    failures = 0
    for name, mutation in mutations.items():
        key, prompt = request_key(mutation), build_prompt(mutation)
        moved = key != baseline[0] and prompt != baseline[1]
        failures += 0 if moved else 1
        print(f"{'PASS' if moved else 'FAIL'} binding {name}: "
              f"{'moves the prompt and the key' if moved else 'is hard-coded'}")
    try:
        adjudicate(request, cache_dir=Path(tempfile.mkdtemp()), runner=prompt_runner)
        failures += 0 if prompt_runner.calls == 1 else 1
    except (AdjudicationUnavailable, AdjudicationRefused):
        failures += 1
    print(f"{'PASS' if not failures else 'FAIL'} bindings: {len(mutations)} read(s)")
    return 0 if not failures else 2


def header() -> dict:
    import datetime
    import subprocess
    try:
        sha = subprocess.run(["git", "-C", str(Path(__file__).resolve().parent),
                              "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        sha = ""
    return {
        "header": {
            "source": "testing/agy_verdict.py",
            "build": sha or "no-git",
            "generated_at": datetime.datetime.now(
                datetime.timezone.utc).isoformat(timespec="seconds"),
            "content_checked_at": "2026-12-05T23:30:00+00:00",
            "model": MODEL,
            "cache": str(DEFAULT_CACHE),
            "bindings": BINDINGS,
        }
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="One batched, content-addressed agy adjudication.")
    parser.add_argument("--request", help="a request JSON document")
    parser.add_argument("--cache", default=str(DEFAULT_CACHE))
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    parser.add_argument("--out", help="write the verdict entry here as well")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--replay", help="replay recorded cases from this fixture")
    parser.add_argument("--check-bindings", action="store_true")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header and exit")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.self_test:
        return self_test()
    if args.replay:
        return replay(Path(args.replay))
    if args.check_bindings:
        return check_bindings()
    if args.header:
        print(json.dumps(header(), indent=1, sort_keys=True))
        return 0
    if not args.request:
        print("agy_verdict: --request is required", file=sys.stderr)
        return 1
    try:
        request = json.loads(Path(args.request).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"agy_verdict: cannot read {args.request}: {exc}", file=sys.stderr)
        return 1
    import datetime
    at = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    try:
        result = adjudicate(request, cache_dir=Path(args.cache), at=at,
                            timeout=args.timeout)
    except AdjudicationRefused as exc:
        print(f"agy_verdict: refused {exc.code}: {exc.detail}", file=sys.stderr)
        return 3
    except AdjudicationUnavailable as exc:
        print(f"agy_verdict: unavailable {exc.code}: {exc.detail}", file=sys.stderr)
        return 3
    document = {"header": header()["header"], "request_key": result["key"], **result}
    if args.out:
        Path(args.out).write_text(json.dumps(document, indent=1, sort_keys=True)
                                  + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(document, indent=1, sort_keys=True))
    else:
        print(f"agy_verdict: {len(result['verdicts'])} item(s), "
              f"{result['cache']}, {result['calls']} call(s)")
        for ident, row in sorted(result["verdicts"].items()):
            print(f"  {ident}: {row['verdict']} — {row['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
