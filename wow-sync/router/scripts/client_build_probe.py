#!/usr/bin/env python3
"""Ask Battle.net what build the wowf client is on, and archive the answer.

One unauthenticated GET answers the whole question:

    https://us.version.battle.net/v2/products/wowf/versions

The body is pipe-delimited with a typed header, a `## seqn = <n>` line that
moves on every manifest revision, and one row per region carrying the
BuildId, the VersionsName, the BuildConfig hash and the CDNConfig hash. The
configs come from `https://us.cdn.blizzard.com/tpr/wow/config/<aa>/<bb>/<hash>`
(`aa`/`bb` are the first four hex digits), 59 KB of `# Build Configuration` /
`# CDN Configuration` text. Nothing here needs a client install: this host
never reads 49 GB to answer "is there a new build".

What is stored, per build, under `wow-sync/databases/client-builds/<build>/`:

    versions.txt       the raw response body, byte for byte
    build-config.txt   the BuildConfig the response named
    cdn-config.txt     the CDNConfig the response named
    probe.json         build id, versions name, seqn, config hashes, and the
                       sha256 of each file above

**No clock in any file.** The seqn is the observation: two probes of the same
manifest write identical bytes, so a re-probe of the recorded response is a
no-op rather than a diff. A rebuild that reads `probe.json` dates the manifest
by the seqn Battle.net assigned, never by when this host happened to look.

Exit codes (a caller reads these, not the prose):

    0   unchanged — the stamped build is the build the endpoint reports
    10  changed   — a different build id; the response and its configs are stored
    20  unreachable — no usable answer (network, HTTP error, unparseable body)
    2   usage

`--response FILE` replays a recorded body, which is what CI and the acceptance
cases use: the network is not part of the contract. `--configs-dir DIR` reads
the two configs from local files named `<hash>` so a replay stays offline.

DEFAULT ROOT is the module's own `databases/client-builds`, NOTTHOTT_HOME wins.
The stamped build is read from the knowledge base (`meta.build`) unless
`--stamped` names it; a KB that cannot be read is reported as `no_stamp`, not
guessed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(os.environ.get("NOTTHOTT_HOME") or Path(__file__).resolve().parents[3])
BUILDS = ROOT / "wow-sync" / "databases" / "client-builds"
KB_SYSTEM = ROOT / "wow-sync" / "databases" / "recipes" / "wow-forever-db"

VERSIONS_URL = "https://us.version.battle.net/v2/products/wowf/versions"
CHECK_DEFAULT = 71139  # the build the 1.60.1 client install on this host is on
CONFIG_URL = "https://us.cdn.blizzard.com/tpr/wow/config/{aa}/{bb}/{hash}"
TIMEOUT = 30
USER_AGENT = "notthott-client-build-probe/1 (+https://github.com/damnithermes/notthott)"

REQUIRED_FIELDS = ("Region", "BuildConfig", "CDNConfig", "BuildId", "VersionsName")
SEQLINE = re.compile(r"^##\s*seqn\s*=\s*(\d+)\s*$", re.MULTILINE)


class ProbeError(RuntimeError):
    """No usable answer from the endpoint, or no usable recorded body."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def build_number(value) -> int | None:
    """`1.60.1.71139` and `71139` are the same build. A stamp may be either."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    tail = text.rsplit(".", 1)[-1]
    return int(tail) if tail.isdigit() else None


def parse_versions(body: bytes) -> dict:
    """Header, seqn and one row per region from the endpoint's body.

    The body is not JSON and not CSV: fields are typed (`Name!TYPE:width`) and
    rows repeat them positionally. A body without the header, the seqn line or a
    row is not an answer, and raises instead of guessing.
    """
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProbeError(f"versions body is not UTF-8: {exc}") from exc
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise ProbeError("versions body is empty")
    header = [cell.split("!", 1)[0] for cell in lines[0].split("|")]
    missing = [name for name in REQUIRED_FIELDS if name not in header]
    if missing:
        raise ProbeError(f"versions header lacks {', '.join(missing)}: {lines[0][:120]}")
    match = SEQLINE.search(text)
    if not match:
        raise ProbeError("versions body has no '## seqn = <n>' line")
    rows = {}
    for line in lines[1:]:
        if line.startswith("##"):
            continue
        cells = line.split("|")
        if len(cells) < len(header):
            raise ProbeError(f"versions row has {len(cells)} cells, header {len(header)}")
        row = dict(zip(header, cells))
        rows[row.get("Region", "")] = row
    if not rows:
        raise ProbeError("versions body carries no region row")
    return {"header": header, "seqn": int(match.group(1)), "rows": rows}


def pick_region(parsed: dict, region: str = "us") -> dict:
    rows = parsed["rows"]
    row = rows.get(region) or rows.get("us")
    if not row:
        raise ProbeError(f"no row for region {region!r}; body has {sorted(rows)}")
    if build_number(row.get("BuildId")) is None or not row.get("VersionsName"):
        raise ProbeError(f"region {region!r} row carries no build id: {row}")
    return row


def stamped_from_kb(kb=None) -> str | None:
    """`meta.build` from the knowledge base, or None when it cannot be read."""
    path = Path(kb) if kb else KB_SYSTEM / "wow_forever.db"
    if not Path(path).is_file():
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            row = con.execute("SELECT value FROM meta WHERE key='build'").fetchone()
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        return None
    return row[0] if row else None


def fetch_versions(url: str = VERSIONS_URL, timeout: int = TIMEOUT) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                raise ProbeError(f"HTTP {response.status} from {url}")
            return response.read()
    except urllib.error.HTTPError as exc:
        raise ProbeError(f"HTTP {exc.code} from {url}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise ProbeError(f"cannot reach {url}: {exc}") from exc


def config_path(root: Path, digest: str) -> Path:
    return Path(root) / f"{digest[:2]}/{digest[2:4]}/{digest}"


def fetch_config(digest: str, timeout: int = TIMEOUT) -> bytes:
    url = CONFIG_URL.format(aa=digest[:2], bb=digest[2:4], hash=digest)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                raise ProbeError(f"HTTP {response.status} from {url}")
            return response.read()
    except urllib.error.HTTPError as exc:
        raise ProbeError(f"HTTP {exc.code} for config {digest}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise ProbeError(f"cannot reach config {digest}: {exc}") from exc


def read_config(digest: str, configs_dir=None) -> bytes:
    """A config from the CDN, or from `<configs_dir>/<hash>` when one is named."""
    if configs_dir:
        path = Path(configs_dir) / digest
        if not path.is_file():
            raise ProbeError(f"config {digest} not in {configs_dir}")
        return path.read_bytes()
    return fetch_config(digest)


def write_if_changed(path: Path, data: bytes) -> bool:
    """Write only when the bytes differ, so a re-probe leaves the tree alone."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.read_bytes() == data:
        return False
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return True


def probe(response=None, configs_dir=None, region="us", build_dir=None,
          timeout=TIMEOUT, record=True) -> dict:
    """One observation: fetch (or replay), compare, store, return the document.

    `build_dir` lets a caller archive into a directory of its choosing; the
    default is `<BUILDS>/<versions name>`. With `record=False` nothing is
    written, which is what a comparison-only caller wants.
    """
    if response:
        path = Path(response)
        if not path.is_file():
            raise ProbeError(f"no recorded response at {path}")
        body = path.read_bytes()
        source = "recorded"
    else:
        body = fetch_versions(timeout=timeout)
        source = "live"
    parsed = parse_versions(body)
    row = pick_region(parsed, region)
    versions_name = row["VersionsName"]
    build_id = build_number(row["BuildId"])
    target = Path(build_dir) if build_dir else BUILDS / versions_name

    files = {}
    if record:
        write_if_changed(target / "versions.txt", body)
        files["versions.txt"] = sha256_bytes(body)

    configs = {}
    for label, field, name in (("build", "BuildConfig", "build-config.txt"),
                               ("cdn", "CDNConfig", "cdn-config.txt")):
        digest = (row.get(field) or "").strip().lower()
        if not digest:
            configs[label] = {"hash": "", "stored": False, "error": f"{field} is empty"}
            continue
        try:
            blob = read_config(digest, configs_dir if source == "recorded" else None)
        except ProbeError as exc:
            if source == "recorded" and configs_dir is None:
                # A replay is offline by design; the hash is still the fact.
                configs[label] = {"hash": digest, "stored": False, "error": str(exc)}
                continue
            raise
        configs[label] = {"hash": digest, "stored": True}
        if record:
            write_if_changed(target / name, blob)
            files[name] = sha256_bytes(blob)

    document = {
        "product": "wowf",
        "region": region,
        "build": versions_name,
        "build_id": build_id,
        "versions_name": versions_name,
        "seqn": parsed["seqn"],
        "keyring": (row.get("KeyRing") or "").strip().lower(),
        "product_config": (row.get("ProductConfig") or "").strip().lower(),
        "build_config": configs["build"],
        "cdn_config": configs["cdn"],
        "files": files,
    }
    if record:
        write_if_changed(target / "probe.json",
                         (json.dumps(document, indent=2, sort_keys=True) + "\n").encode())
    return document


def compare(document: dict, stamped) -> tuple:
    """(unchanged, reason). A missing stamp is not an unchanged build."""
    wanted = build_number(stamped)
    if wanted is None:
        return False, "no_stamp"
    if document["build_id"] == wanted:
        return True, "same_build"
    return False, "different_build"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Probe the wowf build on the Battle.net CDN and archive it.")
    ap.add_argument("--product", default="wowf", help="product (only wowf is known)")
    ap.add_argument("--region", default="us", help="region row to compare (default us)")
    ap.add_argument("--root", help="client-builds root (default wow-sync/databases/client-builds)")
    ap.add_argument("--build-dir", help="archive into this directory instead of <root>/<build>")
    ap.add_argument("--kb", help="knowledge base whose meta.build is the stamp")
    ap.add_argument("--stamped", help="build id to compare against (overrides the KB)")
    ap.add_argument("--response", help="replay this recorded body instead of the network")
    ap.add_argument("--configs-dir", help="read configs from local files named <hash>")
    ap.add_argument("--no-record", action="store_true", help="compare only, write nothing")
    ap.add_argument("--json", action="store_true", help="print the probe document")
    ap.add_argument("--verbose", action="store_true", help="print the unchanged line too")
    ap.add_argument("--timeout", type=int, default=TIMEOUT)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()

    global BUILDS
    if args.root:
        BUILDS = Path(args.root).expanduser()
    stamped = args.stamped if args.stamped is not None else stamped_from_kb(args.kb)

    try:
        document = probe(response=args.response, configs_dir=args.configs_dir,
                         region=args.region, build_dir=args.build_dir,
                         timeout=args.timeout, record=not args.no_record)
    except ProbeError as exc:
        print(f"CLIENT BUILD PROBE UNREACHABLE: {exc}", file=sys.stderr)
        return 20

    unchanged, reason = compare(document, stamped)
    if args.json:
        print(json.dumps({**document, "stamped": stamped,
                          "unchanged": unchanged, "reason": reason}, sort_keys=True))
    target = Path(args.build_dir) if args.build_dir else BUILDS / document["build"]
    if unchanged:
        if args.verbose:
            print(f"client build unchanged: {document['build']} "
                  f"(seqn {document['seqn']}, archived at {target})")
        return 0
    print(f"CLIENT BUILD CHANGED: {document['build']} (seqn {document['seqn']}) "
          f"!= stamped {stamped or 'none'} [{reason}]; archived at {target}")
    return 10


# ---------------------------------------------------------------------- self-test

def _body(build: str = "1.60.1.71139", build_id: str = "71139",
          build_config: str = "7a16decda3672d84db0d34d0784fda98",
          cdn_config: str = "d7c85042ebbd42c5df3f9017ac0c1272",
          seqn: int = 4173199) -> bytes:
    header = ("Region!STRING:0|BuildConfig!HEX:16|CDNConfig!HEX:16|KeyRing!HEX:16|"
              "BuildId!DEC:4|VersionsName!String:0|ProductConfig!HEX:16")
    row = f"us|{build_config}|{cdn_config}||{build_id}|{build}|0d21f2f209a32c57f8c9b838cb35fd0a"
    return f"{header}\n## seqn = {seqn}\n{row}\n".encode()


def self_test() -> int:
    """Every exit code is exercised, and a blinded comparison must go red."""
    failures = []

    def check(name, condition, detail=""):
        if condition:
            print(f"PASS {name}")
        else:
            print(f"FAIL {name}" + (f": {detail}" if detail else ""))
            failures.append(name)

    with tempfile.TemporaryDirectory(prefix="client-build-probe-") as tmp:
        tmp = Path(tmp)
        recorded = tmp / "versions-71139.txt"
        recorded.write_bytes(_body())

        # 1. The recorded response re-probes as unchanged against its own stamp.
        document = probe(response=recorded, build_dir=tmp / "out-a", record=True)
        unchanged, reason = compare(document, "1.60.1.71139")
        check("recorded-unchanged", unchanged and reason == "same_build", reason)
        check("replay-archives-versions",
              (tmp / "out-a" / "versions.txt").read_bytes() == recorded.read_bytes())
        check("replay-records-seqn", document["seqn"] == 4173199, str(document["seqn"]))
        check("replay-keyring-empty", document["keyring"] == "", document["keyring"])

        # A bare build number is the same stamp as the full versions name.
        check("stamp-accepts-build-number", compare(document, 71139)[0])

        # 2. Determinism: a second probe writes identical bytes, and no file
        #    carries a clock.
        first = (tmp / "out-a" / "probe.json").read_bytes()
        probe(response=recorded, build_dir=tmp / "out-a", record=True)
        second = (tmp / "out-a" / "probe.json").read_bytes()
        check("re-probe-is-byte-identical", first == second)
        text = first.decode()
        check("no-clock-in-probe", not re.search(r"\d{4}-\d\d-\d\dT\d\d:", text), text[:80])
        check("seqn-is-the-observation", '"seqn": 4173199' in text)

        # 3. A doctored 71140 response is a change, archived under its own name.
        doctored = tmp / "versions-71140.txt"
        doctored.write_bytes(_body("1.60.1.71140", "71140",
                                   build_config="aaaa" + "0" * 28,
                                   cdn_config="bbbb" + "0" * 28, seqn=4173200))
        changed = probe(response=doctored, build_dir=tmp / "out-b", record=True)
        check("doctored-is-a-change", compare(changed, "1.60.1.71139") == (False, "different_build"))
        check("doctored-records-new-build", changed["build"] == "1.60.1.71140")
        check("doctored-records-new-seqn", changed["seqn"] == 4173200)

        # 4. Configs come from local files named <hash> without a network call.
        configs = tmp / "configs"
        configs.mkdir()
        (configs / "7a16decda3672d84db0d34d0784fda98").write_bytes(b"# Build Configuration\nroot = abc\n")
        (configs / "d7c85042ebbd42c5df3f9017ac0c1272").write_bytes(b"# CDN Configuration\narchives = def\n")
        document = probe(response=recorded, configs_dir=configs,
                         build_dir=tmp / "out-c", record=True)
        check("configs-stored",
              (tmp / "out-c" / "build-config.txt").is_file()
              and (tmp / "out-c" / "cdn-config.txt").is_file())
        check("configs-hashed",
              document["files"].get("cdn-config.txt") == sha256_bytes(b"# CDN Configuration\narchives = def\n"))

        # 5. A missing stamp is never "unchanged".
        check("no-stamp-is-not-unchanged", compare(document, None) == (False, "no_stamp"))

        # 6. Garbage bodies are unreachable (20), not a change and not a crash.
        for label, body in (("empty", b""),
                            ("no-seqn", b"Region!STRING:0|BuildId!DEC:4\nus|71139\n"),
                            ("bad-header", b"not|the|header\n## seqn = 1\nx\n")):
            garbage = tmp / f"garbage-{label}.txt"
            garbage.write_bytes(body)
            try:
                probe(response=garbage, build_dir=tmp / f"garbage-{label}", record=False)
            except ProbeError:
                check(f"garbage-{label}-refused", True)
            else:
                check(f"garbage-{label}-refused", False, "parsed a body that is not an answer")

        # 7. The CLI maps the codes: 0 unchanged, 10 changed, 20 unreachable.
        cli = Path(__file__).resolve()
        run = subprocess.run([sys.executable, str(cli), "--response", str(recorded),
                              "--stamped", "71139", "--build-dir", str(tmp / "cli-0")],
                             capture_output=True, text=True)
        check("cli-unchanged-exit-0", run.returncode == 0, run.stderr.strip())
        check("cli-unchanged-is-silent", run.stdout.strip() == "", run.stdout)
        run = subprocess.run([sys.executable, str(cli), "--response", str(doctored),
                              "--stamped", "71139", "--build-dir", str(tmp / "cli-10")],
                             capture_output=True, text=True)
        check("cli-changed-exit-10", run.returncode == 10, run.stderr.strip())
        check("cli-changed-says-so", "CLIENT BUILD CHANGED" in run.stdout, run.stdout)
        run = subprocess.run([sys.executable, str(cli), "--response",
                              str(tmp / "missing.txt"), "--stamped", "71139"],
                             capture_output=True, text=True)
        check("cli-unreachable-exit-20", run.returncode == 20, run.stdout)

        # 8. A comparison against the wrong stamp must not read as unchanged:
        #    this is the canary for a compare() that always returns True.
        check("canary-wrong-stamp", compare(document, "1.60.1.71138") == (False, "different_build"))

    print(f"client_build_probe: {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
