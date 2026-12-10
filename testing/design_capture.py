#!/usr/bin/env python3
"""design_capture.py — capture computed-style probes for the layout gate.

The layout gate reads probe documents (`<surface>-<viewport>.probe.json`) and
judges only what a box tree can answer. This is the producer that was missing:
it starts the site, drives headless Chromium over CDP, and writes one probe per
surface and viewport.

Cubert's ruling (2026-12-10) governs the classification: the capture decides
what is chrome. An element whose radius resolves from the sanctioned
tokens-modern.css variable scale (3/4/6 via a var() reference) is on the modern
side and is not era-judged. Everything else is era chrome and is held to the
strict rules — square corners, no blurred shadow, opaque border. A hand-written
literal radius outside the layer's mechanism must stay era:true so the gate
still flags it; excluding by selector alone would hide a real defect.

Stdlib only. Fail closed: no server, no browser, a non-200 page, or an empty
capture exits non-zero — never "no probes, so a pass."

    python3 testing/design_capture.py --out /tmp/probes
    python3 testing/layout_gate.py --probes /tmp/probes
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import shutil
import sqlite3
from contextlib import redirect_stderr
from datetime import datetime, timezone
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_READ_DB = ROOT / "wow-sync/databases/recipes/wow-forever-db/wow_read.db"
DEFAULT_KB_DB = ROOT / "wow-sync/databases/recipes/wow-forever-db/wow_forever.db"
CHROMIUM = shutil.which("chromium") or shutil.which("chromium-browser") or "chromium"

SURFACES = [
    ("item", "/item/19019"),
    ("search", "/search?q=thunderfury"),
    ("ask", "/ask?q=where+do+i+turn+in+5538"),
]
VIEWPORTS = ["1280x900", "390x844"]

# The collector runs in the page. It returns only what the gate judges: the
# selector, the era classification, and the computed values. No timestamps, no
# metrics that would make two runs differ.
COLLECTOR = r"""
() => {
  const RADII = new Set([3, 4, 6]);
  const MODERN_VARS = /var\(\s*--(bs-border-radius|nt-radius)\b/;

  function alpha(color) {
    const m = String(color).match(/rgba?\(([^)]+)\)/);
    if (!m) return 1;
    const p = m[1].split(',').map((s) => parseFloat(s));
    return p.length > 3 ? p[3] : 1;
  }

  function shadowBlur(shadow) {
    const m = String(shadow).match(/(-?\d+(?:\.\d+)?)px\s+(-?\d+(?:\.\d+)?)px\s+(-?\d+(?:\.\d+)?)px/);
    return m ? Math.max(0, parseFloat(m[3])) : 0;
  }

  function cssPath(el) {
    if (el.id) return '#' + CSS.escape(el.id);
    const parts = [];
    let node = el;
    while (node && node.nodeType === 1 && node !== document.documentElement && parts.length < 5) {
      let sel = node.tagName.toLowerCase();
      if (node.classList && node.classList.length) {
        sel += '.' + [...node.classList].slice(0, 2).map((c) => CSS.escape(c)).join('.');
      }
      const parent = node.parentElement;
      if (parent) {
        const same = [...parent.children].filter((c) => c.tagName === node.tagName);
        if (same.length > 1) sel += ':nth-of-type(' + (same.indexOf(node) + 1) + ')';
      }
      parts.unshift(sel);
      node = parent;
    }
    return parts.join(' > ');
  }

  // Collect every same-origin ruleset that can match, with document order, so
  // the winning declaration can be found by specificity and order. Imports are
  // followed when the browser exposes them; a sheet it does not expose cannot
  // be attributed and is treated as base, which fails closed toward the gate.
  const rules = [];
  let order = 0;
  for (const sheet of document.styleSheets) {
    let href = '';
    try { href = sheet.href || ''; } catch (e) { href = ''; }
    let list;
    try { list = sheet.cssRules; } catch (e) { continue; }
    for (const rule of list) {
      if (!rule.selectorText) continue;
      rules.push({ index: order++, selector: rule.selectorText, href, style: rule.style });
    }
  }

  function specificity(selector) {
    let ids = 0, hands = 0, elements = 0;
    for (const part of selector.split(',')[0].match(/(#[^\s,#:.]+)|([_a-zA-Z][-\w]*)|\.([^.\s]+)|\[([^\]]+)\]/g) || []) {
      if (part.startsWith('#')) ids++;
      else if (part.startsWith('.')) hands++;
      else if (part.startsWith('[')) hands++;
      else if (part && !part.startsWith('@')) elements++;
    }
    return ids * 10000 + hands * 100 + elements;
  }

  function winning(el, prop) {
    let best = null, bestScore = -1;
    for (const r of rules) {
      let matches = false;
      try { matches = el.matches(r.selector); } catch (e) { continue; }
      if (!matches) continue;
      const value = r.style.getPropertyValue(prop);
      if (!value) continue;
      const score = specificity(r.selector) * 1e6 + r.index;
      if (score > bestScore) { bestScore = score; best = { value: value.trim(), href: r.href }; }
    }
    return best;
  }

  function modernRadius(el) {
    const cs = getComputedStyle(el);
    const radius = parseFloat(cs.borderRadius) || 0;
    if (!RADII.has(radius)) return false;
    const win = winning(el, 'border-radius');
    if (!win) return false;
    const value = win.value.toLowerCase();
    if (/^(inherit|unset|initial|revert)/.test(value)) {
      return el.parentElement ? modernRadius(el.parentElement) : false;
    }
    if (!MODERN_VARS.test(value)) return false;  // a literal is not the layer's variable
    return true;
  }

  function modernShadow(el) {
    const win = winning(el, 'box-shadow');
    if (!win) return false;
    return win.href && win.href.endsWith('tokens-modern.css');
  }

  function modernBorder(el) {
    const win = winning(el, 'border-top-color');
    if (!win) return false;
    if (win.href && win.href.endsWith('tokens-modern.css')) return true;
    return /var\(\s*--(bs-border-color-translucent|nt-hair)\b/.test(win.value);
  }

  const chrome = 'header, nav, footer, button, a, .btn, .card, .table, th, td, caption, ' +
    'figcaption, .tooltip, .wow-tooltip, input, select, textarea, img, svg, [role="button"]';

  const elements = [];
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    const rect = el.getBoundingClientRect();
    const isImg = el.tagName === 'IMG';
    const radius = parseFloat(cs.borderRadius) || 0;
    const blur = shadowBlur(cs.boxShadow);
    const borderAlpha = Math.min(alpha(cs.borderTopColor), alpha(cs.borderLeftColor));
    const overflowX = el.scrollWidth > el.clientWidth + 1 &&
      cs.overflowX !== 'auto' && cs.overflowX !== 'scroll';
    const eraRelevant = radius > 0.5 || blur > 0.5 || (borderAlpha > 0 && borderAlpha < 0.99);
    if (!eraRelevant && !overflowX && !isImg && !el.matches(chrome)) continue;

    const modern = modernRadius(el) || modernShadow(el) || modernBorder(el);
    elements.push({
      selector: cssPath(el),
      era: !modern,
      borderRadius: cs.borderRadius,
      boxShadow: cs.boxShadow,
      borderTopColor: cs.borderTopColor,
      borderLeftColor: cs.borderLeftColor,
      overflowX: overflowX,
      scrollWidth: el.scrollWidth,
      clientWidth: el.clientWidth,
      brokenImage: isImg && !(el.complete && el.naturalWidth > 0),
      src: isImg ? (() => {
        try { const u = new URL(el.src); return u.pathname + u.search + u.hash; }
        catch (e) { return el.src; }
      })() : undefined,
    });
  }
  return elements;
}
"""


class CDPError(RuntimeError):
    pass


class WebSocket:
    """Minimal websocket client for CDP: handshake, masked sends, reassembly."""

    def __init__(self, url: str) -> None:
        from urllib.parse import urlparse
        parsed = urlparse(url)
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        self.sock = socket.create_connection((self.host, self.port), timeout=20)
        key = base64.b64encode(os.urandom(16)).decode()
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {self.host}:{self.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(request.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise CDPError("websocket handshake failed")
            buf += chunk
        head, _, rest = buf.partition(b"\r\n\r\n")
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise CDPError(f"websocket handshake: {head.splitlines()[0]!r}")
        self.buf = rest

    def _read_exact(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise CDPError("websocket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self, opcode: int, payload: bytes) -> None:
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        length = len(payload)
        if length < 126:
            header = bytes([0x80 | opcode, 0x80 | length])
        elif length < 65536:
            header = bytes([0x80 | opcode, 0x80 | 126]) + length.to_bytes(2, "big")
        else:
            header = bytes([0x80 | opcode, 0x80 | 127]) + length.to_bytes(8, "big")
        self.sock.sendall(header + mask + masked)

    def send(self, obj: dict) -> None:
        self._frame(0x1, json.dumps(obj).encode())

    def recv(self) -> dict:
        fragments = bytearray()
        while True:
            b1, b2 = self._read_exact(2)
            opcode = b1 & 0x0F
            masked = b2 & 0x80
            length = b2 & 0x7F
            if length == 126:
                length = int.from_bytes(self._read_exact(2), "big")
            elif length == 127:
                length = int.from_bytes(self._read_exact(8), "big")
            payload = self._read_exact(length)
            if masked:
                mask = self._read_exact(4)
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x9:  # ping
                self._frame(0xA, payload)
                continue
            if opcode == 0xA:  # pong
                continue
            if opcode == 0x8:  # close
                raise CDPError("websocket closed by peer")
            if opcode in (0x0, 0x1):
                fragments += payload
                if opcode == 0x1 or (b1 & 0x80):
                    text = fragments.decode("utf-8", "replace")
                    fragments = bytearray()
                    return json.loads(text)
            # continuation (0x0) falls through and accumulates

    def call(self, method: str, params: dict | None = None, timeout: float = 20.0) -> dict:
        msg_id = getattr(self, "_next_id", 1)
        self._next_id = msg_id + 1
        self.send({"id": msg_id, "method": method, "params": params or {}})
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            msg = self.recv()
            if msg.get("id") == msg_id:
                if "error" in msg:
                    raise CDPError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            # events are interleaved; ignore them here
        raise CDPError(f"{method}: timed out after {timeout}s")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_http(url: str, timeout: float = 15.0) -> int:
    deadline = time.monotonic() + timeout
    last = 0
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                return resp.status
        except urllib.error.HTTPError as exc:
            last = exc.code
        except OSError:
            pass
        time.sleep(0.2)
    raise CDPError(f"server did not answer {url} (last HTTP {last})")


def start_server(port: int, read_db: Path, kb_db: Path) -> subprocess.Popen:
    log = tempfile.TemporaryFile(mode="w+")
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "wow-site/server.py"),
         "--host", "127.0.0.1", "--port", str(port),
         "--read-db", str(read_db), "--db", str(kb_db)],
        stdout=log, stderr=subprocess.STDOUT,
    )
    try:
        wait_http(f"http://127.0.0.1:{port}/healthz", timeout=15)
    except CDPError:
        proc.terminate()
        raise
    proc._log = log  # type: ignore[attr-defined]
    return proc


def start_chromium(port: int, user_data: Path) -> subprocess.Popen:
    proc = subprocess.Popen(
        [CHROMIUM, "--headless=new", "--no-sandbox", "--disable-gpu",
         "--hide-scrollbars", "--force-device-scale-factor=1",
         f"--remote-debugging-port={port}", f"--user-data-dir={user_data}",
         "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2) as resp:
                if resp.status == 200:
                    return proc
        except OSError:
            pass
        if proc.poll() is not None:
            raise CDPError("chromium exited during startup")
        time.sleep(0.2)
    proc.terminate()
    raise CDPError("chromium did not open its debugger port")


def page_target(port: int) -> str:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as resp:
        targets = json.load(resp)
    for target in targets:
        if target.get("type") == "page" and target.get("webSocketDebuggerUrl"):
            return target["webSocketDebuggerUrl"]
    raise CDPError("no page target in the browser")


def capture_surface(ws: WebSocket, url: str, viewport: str) -> list[dict]:
    width, height = (int(v) for v in viewport.split("x"))
    ws.call("Page.enable")
    ws.call("Emulation.setDeviceMetricsOverride", {
        "width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < 500,
    })
    ws.call("Page.navigate", {"url": url})
    deadline = time.monotonic() + 20
    loaded = False
    while time.monotonic() < deadline:
        try:
            state = ws.call("Runtime.evaluate", {
                "expression": "document.readyState",
                "returnByValue": True,
            }, timeout=5)
            if state.get("result", {}).get("value") == "complete":
                loaded = True
                break
        except CDPError:
            pass
        time.sleep(0.2)
    if not loaded:
        raise CDPError(f"{url}: page did not reach complete")
    # Fonts and web font swaps change computed metrics; wait for them.
    ws.call("Runtime.evaluate", {
        "expression": "document.fonts ? document.fonts.ready.then(() => true) : true",
        "awaitPromise": True,
        "returnByValue": True,
    }, timeout=10)
    time.sleep(0.3)
    result = ws.call("Runtime.evaluate", {
        "expression": "(" + COLLECTOR + ")()",
        "awaitPromise": False,
        "returnByValue": True,
    }, timeout=30)
    value = result.get("result", {}).get("value")
    if not isinstance(value, list):
        detail = result.get("exceptionDetails") or result.get("result", {}).get("description")
        raise CDPError(f"{url}: collector returned {type(value).__name__}: {detail}")
    return value


class UsageError(Exception):
    pass


def parse_surfaces(spec: str) -> list[tuple[str, str]]:
    """Parse name=path overrides; an empty spec means the three core pages."""
    if not spec.strip():
        return list(SURFACES)
    surfaces = []
    for item in spec.split(","):
        name, sep, path = item.partition("=")
        name, path = name.strip(), path.strip()
        if not sep or not name or not path.startswith("/"):
            raise UsageError(
                f"--surfaces entry {item!r} needs name=/path with a path starting /")
        surfaces.append((name, path))
    return surfaces


def parse_viewports(spec: str) -> list[str]:
    """Parse WIDTHxHEIGHT entries; every dimension must be positive."""
    viewports = []
    for item in spec.split(","):
        viewport = item.strip()
        if not re.fullmatch(r"[1-9][0-9]*x[1-9][0-9]*", viewport):
            raise UsageError(
                f"--viewports entry {item!r} is not WIDTHxHEIGHT with positive integers")
        viewports.append(viewport)
    return viewports


REQUIRED_ELEMENT_FIELDS = (
    "selector", "era", "borderRadius", "boxShadow", "borderTopColor",
    "borderLeftColor", "overflowX", "scrollWidth", "clientWidth", "brokenImage",
)


def probe_schema_ok(probe: object) -> list[str]:
    """Refuse a probe document the layout gate could not read, naming the field."""
    if not isinstance(probe, dict):
        return ["probe is not an object"]
    problems = []
    if not isinstance(probe.get("surface"), str) or not probe["surface"]:
        problems.append("probe.surface missing or not a non-empty string")
    if not isinstance(probe.get("viewport"), str) or not re.fullmatch(
            r"[1-9][0-9]*x[1-9][0-9]*", probe.get("viewport") or ""):
        problems.append("probe.viewport missing or not WIDTHxHEIGHT")
    elements = probe.get("elements")
    if not isinstance(elements, list) or not elements:
        return problems + ["probe.elements missing or empty"]
    for index, element in enumerate(elements):
        if not isinstance(element, dict):
            problems.append(f"elements[{index}] is not an object")
            continue
        for field in REQUIRED_ELEMENT_FIELDS:
            if field not in element:
                problems.append(f"elements[{index}].{field} missing")
        for field in ("scrollWidth", "clientWidth"):
            if not isinstance(element.get(field), int) or isinstance(element.get(field), bool):
                problems.append(f"elements[{index}].{field} is not an integer")
        for field in ("era", "overflowX", "brokenImage"):
            if not isinstance(element.get(field), bool):
                problems.append(f"elements[{index}].{field} is not a boolean")
    return problems


def _clone_db(src: Path, dst: Path) -> None:
    source = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    target = sqlite3.connect(dst)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()


def _mutate_read(db: Path) -> None:
    con = sqlite3.connect(db)
    try:
        cur = con.execute("UPDATE r_items SET name=? WHERE id=19019", ("X" * 300,))
        if cur.rowcount != 1:
            raise RuntimeError("sentinel row 19019 not found in r_items")
        con.commit()
    finally:
        con.close()


def _mutate_kb(db: Path) -> None:
    con = sqlite3.connect(db)
    try:
        cur = con.execute("UPDATE items SET name=? WHERE id=19019", ("Y" * 300,))
        if cur.rowcount != 1:
            raise RuntimeError("sentinel row 19019 not found in items")
        con.commit()
    finally:
        con.close()


def _ns(out: Path, read_db: Path, db: Path,
        surfaces: str, viewports: str) -> argparse.Namespace:
    return argparse.Namespace(out=out, read_db=read_db, db=db, base_url=None,
                             surfaces=surfaces, viewports=viewports)


def _capture_dir(args: argparse.Namespace) -> int:
    """Capture to --out and return the process exit code (0 green, 1 fail, 2 usage)."""
    try:
        surfaces = parse_surfaces(args.surfaces)
        viewports = parse_viewports(args.viewports)
    except UsageError as exc:
        print(f"design-capture: {exc}", file=sys.stderr)
        return 2
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.probe.json"):
        old.unlink()

    server = None
    browser = None
    ws = None
    user_data = None
    debug_port = free_port()
    try:
        if args.base_url:
            base = args.base_url.rstrip("/")
        else:
            port = free_port()
            server = start_server(port, args.read_db, args.db)
            base = f"http://127.0.0.1:{port}"
        # The snap's Chromium cannot create its SingletonLock under the
        # scratch TMPDIR this session uses; /tmp is writable and ephemeral.
        user_data = Path(tempfile.mkdtemp(prefix="design-capture-profile-", dir="/tmp"))
        browser = start_chromium(debug_port, user_data)
        ws = WebSocket(page_target(debug_port))

        written = 0
        failures: list[str] = []
        for name, path in surfaces:
            for viewport in viewports:
                url = base + path
                try:
                    status = wait_http(url, timeout=10)
                    if status != 200:
                        failures.append(f"{name}@{viewport}: HTTP {status}")
                        continue
                    elements = capture_surface(ws, url, viewport)
                    if not elements:
                        failures.append(f"{name}@{viewport}: capture found 0 elements")
                        continue
                    probe = {"surface": name, "viewport": viewport, "elements": elements}
                    target = out / f"{name}-{viewport}.probe.json"
                    target.write_text(json.dumps(probe, indent=1, sort_keys=True) + "\n",
                                      encoding="utf-8")
                    written += 1
                except CDPError as exc:
                    failures.append(f"{name}@{viewport}: {exc}")
        if failures:
            for failure in failures:
                print(f"design-capture: FAIL {failure}", file=sys.stderr)
            print(f"design-capture: {len(failures)} capture failure(s), nothing passed",
                  file=sys.stderr)
            return 1
        if written == 0:
            print("design-capture: no probes written", file=sys.stderr)
            return 1
        print(f"design-capture: wrote {written} probe(s) to {out}")
        return 0
    finally:
        try:
            if ws is not None:
                ws.sock.close()
        except Exception:
            pass
        for obj in (browser, server):
            try:
                if obj is not None and hasattr(obj, "terminate"):
                    obj.terminate()
            except Exception:
                pass
        shutil.rmtree(user_data, ignore_errors=True) if user_data else None


def _silent_main(argv: list[str]) -> int:
    buffer = io.StringIO()
    with redirect_stderr(buffer):
        return main(argv)


def _expect_usage(fn, needle: str) -> None:
    try:
        fn()
    except UsageError as exc:
        if needle not in str(exc):
            raise AssertionError(f"refused with {exc!r}, which does not name {needle!r}")
        return
    raise AssertionError("did not refuse")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def self_test() -> int:
    """Plant bad inputs and require each named refusal; count the assertions."""
    checks: list[tuple[str, bool]] = []

    def check(name: str, fn) -> None:
        try:
            fn()
            checks.append((name, True))
        except Exception as exc:  # noqa: BLE001 - a failed assertion is the finding
            checks.append((name, False))
            print(f"FAIL {name}: {exc}")

    check("default surfaces are the three core pages",
          lambda: _require(parse_surfaces("") == SURFACES, str(parse_surfaces(""))))
    check("default viewports are 1280x900 and 390x844",
          lambda: _require(parse_viewports(", ".join(VIEWPORTS)) == VIEWPORTS,
                          str(parse_viewports(", ".join(VIEWPORTS)))))
    for bad in ("= /x", "name", "a=b=c", "a="):
        check(f"refuses malformed --surfaces {bad!r}",
              lambda bad=bad: _expect_usage(lambda: parse_surfaces(bad), "--surfaces"))
    for bad in ("1280", "abcx100", "0x100", "1280x0", "1280x900x2"):
        check(f"refuses malformed --viewports {bad!r}",
              lambda bad=bad: _expect_usage(lambda: parse_viewports(bad), "--viewports"))
    check("refuses a capture with no --out",
          lambda: _require(_silent_main([]) == 2, "rc != 2"))
    check("refuses a capture with no read model",
          lambda: _require(_silent_main(["--out", "/tmp/dc-stale-out",
                                        "--read-db", "/nonexistent/read.db",
                                        "--db", "/nonexistent/kb.db"]) == 2,
                          "rc != 2"))

    valid = {"surface": "item", "viewport": "1280x900", "elements": [{
        "selector": "body", "era": True, "borderRadius": "0px", "boxShadow": "none",
        "borderTopColor": "rgb(0, 0, 0)", "borderLeftColor": "rgb(0, 0, 0)",
        "overflowX": False, "scrollWidth": 100, "clientWidth": 100,
        "brokenImage": False,
    }]}
    check("accepts a probe document with every required field",
          lambda: _require(probe_schema_ok(valid) == [], str(probe_schema_ok(valid))))
    broken = json.loads(json.dumps(valid))
    del broken["elements"][0]["era"]
    check("refuses a probe missing a required element field",
          lambda: _require(any("elements[0].era" in p for p in probe_schema_ok(broken)),
                           "accepted a broken probe"))

    caught = sum(1 for _, ok in checks if ok)
    for name, ok in checks:
        if not ok:
            print(f"FAILED: {name}")
    print(f"PASS: {caught}/{len(checks)} assertions")
    return 0 if caught == len(checks) else 1


def replay(fixture_path: Path) -> int:
    """Re-capture and require byte-identical probes to a recorded capture.

    The fixture names the recorded probes, the databases, the surfaces and the
    viewports they came from. Replay is a determinism test, not a shape check:
    if any input moved, the probes move and the replay goes red.
    """
    try:
        doc = json.loads(fixture_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"design-capture: replay fixture unreadable: {exc}", file=sys.stderr)
        return 2
    if not isinstance(doc, dict) or not doc.get("source"):
        print("design-capture: replay fixture names no source", file=sys.stderr)
        return 2
    probes = doc.get("probes")
    if not probes:
        print("design-capture: replay fixture names no probes directory", file=sys.stderr)
        return 2
    probes_dir = Path(probes)
    if not probes_dir.is_dir():
        print(f"design-capture: replay probes directory missing: {probes_dir}",
              file=sys.stderr)
        return 2
    read_db = Path(doc.get("read-db", DEFAULT_READ_DB))
    db = Path(doc.get("db", DEFAULT_KB_DB))
    surfaces = doc.get("surfaces") or [f"{name}={path}" for name, path in SURFACES]
    viewports = doc.get("viewports") or list(VIEWPORTS)
    with tempfile.TemporaryDirectory(prefix="design-capture-replay-") as raw:
        fresh = Path(raw) / "fresh"
        rc = _capture_dir(_ns(fresh, read_db, db, ",".join(surfaces),
                             ",".join(viewports)))
        if rc != 0:
            print(f"design-capture: replay recapture failed (rc={rc})", file=sys.stderr)
            return 1
        expected = sorted(p.name for p in probes_dir.glob("*.probe.json"))
        actual = sorted(p.name for p in fresh.glob("*.probe.json"))
        if expected != actual:
            print(f"design-capture: replay probe set differs: "
                  f"recorded {len(expected)}, recaptured {len(actual)}", file=sys.stderr)
            return 1
        differences = [name for name in expected
                       if (probes_dir / name).read_bytes() != (fresh / name).read_bytes()]
        if differences:
            print(f"design-capture: replay differs on {len(differences)} probe(s): "
                  f"{', '.join(differences)}", file=sys.stderr)
            return 1
        print(f"PASS: design-capture replay: {len(expected)}/{len(expected)} probe(s) "
              f"byte-identical to the recorded capture "
              f"({doc['source'][:80]})")
        return 0


def check_bindings() -> int:
    """Prove both databases reach the capture.

    Flip one row in a temp copy of each database and recapture the same
    surfaces; the probes must move. Then restore a clean copy and recapture;
    it must match the baseline exactly, so the movement is the sentinel's
    doing, not drift.
    """
    common_surfaces = "item=/item/19019,search=/search?q=thunderfury"
    common_viewports = "1280x900"
    with tempfile.TemporaryDirectory(prefix="design-capture-bindings-") as raw:
        tmp = Path(raw)
        base = tmp / "base"
        if _capture_dir(_ns(base, DEFAULT_READ_DB, DEFAULT_KB_DB,
                           common_surfaces, common_viewports)) != 0:
            print("FAIL check-bindings: baseline capture failed", file=sys.stderr)
            return 1

        def recapture(name: str, read_db: Path, db: Path) -> bool:
            out = tmp / name
            return _capture_dir(_ns(out, read_db, db, common_surfaces,
                                   common_viewports)) == 0

        def moved(a: Path, b: Path) -> bool:
            na = sorted(p.name for p in a.glob("*.probe.json"))
            nb = sorted(p.name for p in b.glob("*.probe.json"))
            if na != nb:
                return False
            return any((a / n).read_bytes() != (b / n).read_bytes() for n in na)

        read_mut = tmp / "read_mut.db"
        _clone_db(DEFAULT_READ_DB, read_mut)
        _mutate_read(read_mut)
        read_out = tmp / "read_mut"
        if not recapture("read_mut", read_mut, DEFAULT_KB_DB):
            print("FAIL check-bindings: read-model sentinel capture failed",
                  file=sys.stderr)
            return 1
        if not moved(base, read_out):
            print("FAIL check-bindings: flipping a read-model row moved no probe; "
                  "the read model is not reaching the capture", file=sys.stderr)
            return 1

        read_ctl_out = tmp / "read_ctl"
        if not recapture("read_ctl", DEFAULT_READ_DB, DEFAULT_KB_DB):
            print("FAIL check-bindings: restored read-model control capture failed",
                  file=sys.stderr)
            return 1
        if moved(base, read_ctl_out):
            print("FAIL check-bindings: restored read model still differs from "
                  "baseline; the sentinel movement is not isolated", file=sys.stderr)
            return 1

        kb_mut = tmp / "kb_mut.db"
        _clone_db(DEFAULT_KB_DB, kb_mut)
        _mutate_kb(kb_mut)
        kb_out = tmp / "kb_mut"
        if not recapture("kb_mut", DEFAULT_READ_DB, kb_mut):
            print("FAIL check-bindings: knowledge-base sentinel capture failed",
                  file=sys.stderr)
            return 1
        if not moved(base, kb_out):
            print("FAIL check-bindings: flipping a knowledge-base row moved no "
                  "probe; the knowledge base is not reaching the capture",
                  file=sys.stderr)
            return 1

        kb_ctl_out = tmp / "kb_ctl"
        if not recapture("kb_ctl", DEFAULT_READ_DB, DEFAULT_KB_DB):
            print("FAIL check-bindings: restored knowledge-base control capture failed",
                  file=sys.stderr)
            return 1
        if moved(base, kb_ctl_out):
            print("FAIL check-bindings: restored knowledge base still differs "
                  "from baseline; the sentinel movement is not isolated",
                  file=sys.stderr)
            return 1

    print("PASS: design-capture bindings: a flipped row in each database moves "
          "the probes; the restored controls match the baseline exactly")
    return 0


def header_document() -> dict:
    """Provenance: what was read, from where, and when it was last checked."""
    try:
        build = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        build = ""
    inputs = [Path(__file__).resolve(), DEFAULT_READ_DB, DEFAULT_KB_DB,
              ROOT / "wow-site/server.py"]
    existing = [path for path in inputs if path.is_file()]
    checked = max((path.stat().st_mtime for path in existing), default=0.0)
    return {
        "source": "testing/design_capture.py",
        "build": build or "unknown",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "content_checked_at": (datetime.fromtimestamp(checked, timezone.utc)
                              .isoformat(timespec="seconds") if checked else "unknown"),
        "bindings": BINDINGS,
        "writes": list(BINDINGS["writes"]),
    }


BINDINGS = {
    "reads": {
        "read-db": "wow-sync/databases/recipes/wow-forever-db/wow_read.db (serves the captured pages)",
        "kb-db": "wow-sync/databases/recipes/wow-forever-db/wow_forever.db (serves the captured pages)",
        "surfaces": "the three core routes, or --surfaces",
        "viewports": "the default sizes, or --viewports",
    },
    "writes": ["*.probe.json under --out"],
    "path": "testing/design_capture.py",
    "detail": "producer for the layout gate; read model and knowledge base are inputs",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="capture layout probes for the layout gate")
    parser.add_argument("--out", type=Path, help="directory for *.probe.json")
    parser.add_argument("--read-db", type=Path, default=DEFAULT_READ_DB)
    parser.add_argument("--db", type=Path, default=DEFAULT_KB_DB)
    parser.add_argument("--base-url", default=None,
                        help="capture an already-running site instead of starting one")
    parser.add_argument("--surfaces", default="",
                        help="comma-separated name=path overrides (default: the three core pages)")
    parser.add_argument("--viewports", default=",".join(VIEWPORTS))
    parser.add_argument("--self-test", action="store_true", help="run the proof self-test")
    parser.add_argument("--replay", metavar="FIXTURE", default=None,
                        help="re-capture and require byte-identical probes to a recorded fixture")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove both databases reach the capture")
    parser.add_argument("--header", action="store_true", help="print the tool header as JSON")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.replay:
        return replay(Path(args.replay))
    if args.check_bindings:
        return check_bindings()
    if args.header:
        print(json.dumps({"header": header_document()}, indent=2, sort_keys=True))
        return 0
    if args.out is None:
        print("design-capture: --out is required for a capture", file=sys.stderr)
        return 2
    if not args.read_db.is_file():
        print(f"design-capture: no read model at {args.read_db}", file=sys.stderr)
        return 2
    if not args.db.is_file():
        print(f"design-capture: no knowledge base at {args.db}", file=sys.stderr)
        return 2
    return _capture_dir(args)


if __name__ == "__main__":
    sys.exit(main())