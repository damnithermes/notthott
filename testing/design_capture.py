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
import json
import os
import shutil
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="capture layout probes for the layout gate")
    parser.add_argument("--out", type=Path, required=True, help="directory for *.probe.json")
    parser.add_argument("--read-db", type=Path, default=DEFAULT_READ_DB)
    parser.add_argument("--db", type=Path, default=DEFAULT_KB_DB)
    parser.add_argument("--base-url", default=None,
                        help="capture an already-running site instead of starting one")
    parser.add_argument("--surfaces", default="",
                        help="comma-separated name=path overrides (default: the three core pages)")
    parser.add_argument("--viewports", default=",".join(VIEWPORTS))
    args = parser.parse_args(argv)

    if not args.read_db.is_file():
        print(f"design-capture: no read model at {args.read_db}", file=sys.stderr)
        return 2
    if not args.db.is_file():
        print(f"design-capture: no knowledge base at {args.db}", file=sys.stderr)
        return 2

    surfaces = list(SURFACES)
    if args.surfaces:
        surfaces = []
        for item in args.surfaces.split(","):
            name, _, path = item.partition("=")
            surfaces.append((name.strip(), path.strip()))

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
            for viewport in (v.strip() for v in args.viewports.split(",") if v.strip()):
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


if __name__ == "__main__":
    sys.exit(main())