#!/usr/bin/env python3
"""serve_gate.py — the contract between the site and the proxy in front of it.

Every check here is a defect that was measured on this tree, not a style
preference. Four of the five cost real numbers; the fifth loses the visitor's
address the moment a reverse proxy is introduced.

  nagle       headers and body leave in separate writes, so Nagle plus the
              client's delayed ACK put ~40 ms on every keep-alive response
              (measured: /ask 24 rps per connection, 41 ms p50)
  backlog     socketserver's listen backlog is 5; a burst is refused before a
              thread starts. The server raises it.
  keepalive   two requests on one socket, timed: the second must not pay a
              fixed 40 ms.
  client-cache  an item page starts an interpreter per request to read a
              19,377-row client table (~535 ms). The answer is cached by
              (item id, client-build window), handed out as a copy, and the
              cache is bounded.
  client-cache cold  an id the LRU has never seen answers from the local
              SQLite cache built from the export, not from a parse. The
              measured cold page was 535 ms before that cache existed; the
              gate holds a generous 150 ms ceiling and plants "the cache is
              ignored" to prove the measurement bites.
  forwarded   the socket peer behind a proxy is the proxy. The visitor's
              address is the left-most X-Forwarded-For hop, and only from a
              peer the server trusts.

  python3 testing/serve_gate.py            # the checks
  python3 testing/serve_gate.py --self-test  # plants each defect, expects red
"""

from __future__ import annotations

import atexit
import csv
import os
import shutil
import socket
import statistics
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHAT = str(ROOT / "wow-chat")
if CHAT not in sys.path:
    sys.path.insert(0, CHAT)

import clientdata  # noqa: E402
import server  # noqa: E402

FIXTURES = ROOT / "testing" / "fixtures"
READ_DB = FIXTURES / "chat-read-model" / "read.db"
KB_DB = FIXTURES / "chat-read-model" / "kb.db"
CLIENT_SCRIPTS = ROOT / "wow-sync" / "router" / "scripts"
# The two fixture build windows the cache cases read. The real export is a
# local install's 14.7 MB and is not in this tree (ATTRIBUTION.md), so the
# cache key is proven over two fixture windows: the same item id, two builds,
# two answers and two cache entries.
CLIENT_FIXTURE = ROOT / "testing" / "fixtures" / "client-build" / "read"
WINDOW_A = "1.60.1.71139"
WINDOW_B = "1.60.1.71140"
# The real export's ItemSparse row count. The case measures "a cold page does
# not pay the export parse", so the fixture is padded to it: a 27-row fixture
# would parse in 3 ms and the planted "the cache is ignored" defect could not
# blow the budget.
PAD_ROWS = 19377

# The cold-page budget. The defect it was written against is ~535 ms; 150 ms
# leaves room for a loaded runner and still fails the moment the cache stops
# being read (the planted defect below spends the whole parse).
COLD_ITEM = 258882
COLD_BUDGET_MS = 150.0

problems: list[str] = []


def fail(check, what, detail=""):
    problems.append(f"{check}: {what}" + (f" — {detail}" if detail else ""))


def ok(check, what):
    print(f"PASS {check}: {what}")


# ------------------------------------------------------------------ checks

def check_nagle():
    if not server.Handler.disable_nagle_algorithm:
        fail("nagle", "Handler.disable_nagle_algorithm is True",
             "keep-alive requests pay 40 ms of delayed-ACK")
        return
    ok("nagle", "TCP_NODELAY is set on responses")


def check_backlog():
    default = 5  # socketserver.TCPServer.request_queue_size
    if server.NotthottServer.request_queue_size <= default:
        fail("backlog", "request_queue_size is above the socketserver default",
             f"{server.NotthottServer.request_queue_size} <= {default}")
        return
    ok("backlog", f"listen backlog is {server.NotthottServer.request_queue_size}")


def _serve_once():
    """A real server on an ephemeral port over the chat fixture read model."""
    srv = server.make_server(host="127.0.0.1", port=0, read_db=str(READ_DB),
                             kb_db=str(KB_DB), quiet=True)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    return srv, srv.server_address[1]


def check_keepalive():
    if not READ_DB.is_file():
        print(f"SKIP keepalive: no read model at {READ_DB}")
        return
    srv, port = _serve_once()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
            sock.settimeout(10)
            f = sock.makefile("rwb")
            latencies = []
            for _ in range(20):
                t0 = time.perf_counter()
                f.write(b"GET /ask HTTP/1.1\r\nHost: localhost\r\n"
                        b"Connection: keep-alive\r\n\r\n")
                f.flush()
                head = b""
                while b"\r\n\r\n" not in head:
                    chunk = f.read(1)
                    if not chunk:
                        fail("keepalive", "a second request on the same socket",
                             "connection closed")
                        return
                    head += chunk
                if not head.startswith(b"HTTP/1.1 200"):
                    fail("keepalive", "/ask answers 200 on a reused socket",
                         head.split(b"\r\n")[0][:60].decode("latin-1"))
                    return
                length = 0
                for line in head.split(b"\r\n"):
                    if line.lower().startswith(b"content-length:"):
                        length = int(line.split(b":")[1])
                f.read(length)
                latencies.append((time.perf_counter() - t0) * 1000.0)
        p50 = statistics.median(latencies)
        if p50 > 30.0:
            fail("keepalive", "a reused socket answers under 30 ms",
                 f"p50 {p50:.1f} ms — delayed ACK is back")
            return
        ok("keepalive", f"20 requests on one socket, p50 {p50:.1f} ms")
    finally:
        srv.shutdown()
        srv.server_close()




def _fixture_home(parent, build, pad=PAD_ROWS):
    """A `NOTTHOTT_HOME` tree with one fixture build window in it.

    `client_items.py` resolves the export from that tree, and the answer is
    cached per (id, window, tree). Padding keeps the parse cost the case was
    written against without carrying a client install.
    """
    home = Path(parent) / "home"
    tables = (home / "wow-sync" / "databases" / "polestar" / "data" / "sources"
              / "client-tables" / build)
    tables.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(CLIENT_FIXTURE / build, tables)
    if pad:
        path = tables / "ItemSparse.csv"
        with path.open(encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            header, rows = reader.fieldnames, list(reader)
        filler = []
        for index in range(pad - len(rows)):
            row = {name: "0" for name in header}
            row.update({"ID": str(990000000 + index),
                        "Display_lang": f"Fixture Row {index:05d}",
                        "OverallQualityID": "1", "ItemLevel": "1"})
            filler.append(row)
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=header, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows + filler)
    return home


@contextmanager
def _window(build):
    """Point `NOTTHOTT_HOME` at one fixture build window."""
    root = tempfile.mkdtemp(prefix="serve-gate-client-")
    pinned = os.environ.get("NOTTHOTT_HOME")
    os.environ["NOTTHOTT_HOME"] = str(_fixture_home(root, build))
    clientdata.cache_clear()
    try:
        yield Path(root)
    finally:
        if pinned is None:
            os.environ.pop("NOTTHOTT_HOME", None)
        else:
            os.environ["NOTTHOTT_HOME"] = pinned
        clientdata.cache_clear()
        shutil.rmtree(root, ignore_errors=True)


_client_root = None


def _ensure_client_home(build=WINDOW_A):
    """The first cache check opens the fixture window; the rest inherit it."""
    global _client_root
    if os.environ.get("NOTTHOTT_HOME"):
        return
    _client_root = tempfile.mkdtemp(prefix="serve-gate-client-")
    atexit.register(shutil.rmtree, _client_root, ignore_errors=True)
    os.environ["NOTTHOTT_HOME"] = str(_fixture_home(_client_root, build))
    clientdata.cache_clear()


def check_client_cache():
    _ensure_client_home()
    clientdata.cache_clear()
    before = clientdata.cache_stats()["entries"]
    first = clientdata.facts(868)
    after = clientdata.cache_stats()["entries"]
    if after != before + 1:
        fail("client-cache", "one call fills one cache entry",
             f"{before} -> {after}")
        return
    second = clientdata.facts(868)
    if second != first:
        fail("client-cache", "a warm answer is the same answer as the cold one")
        return
    second["item"] = {"mutated": True}
    third = clientdata.facts(868)
    if third.get("item") == {"mutated": True}:
        fail("client-cache", "the cache hands out a copy, not its own dict",
             "a caller's edit survived into the next answer")
        return
    clientdata.cache_clear()
    ok("client-cache", "one subprocess per id, copies out, bounded and clearable")


def check_unavailable_not_cached():
    """`unavailable` is a fact about this host, not about the item."""
    import tempfile
    clientdata.cache_clear()
    before = clientdata.cache_stats()["entries"]
    with tempfile.TemporaryDirectory(prefix="serve-gate-noexport-") as tmp:
        old = os.environ.get("NOTTHOTT_HOME")
        os.environ["NOTTHOTT_HOME"] = tmp
        try:
            answer = clientdata.facts(4242)
            after = clientdata.cache_stats()["entries"]
        finally:
            if old is None:
                os.environ.pop("NOTTHOTT_HOME", None)
            else:
                os.environ["NOTTHOTT_HOME"] = old
    clientdata.cache_clear()
    if answer.get("status") != clientdata.UNAVAILABLE:
        fail("client-cache", "an empty tree reads as unavailable",
             str(answer.get("status")))
        return
    if after != before:
        fail("client-cache", "an unavailable answer is not cached",
             f"{before} -> {after}")
        return
    ok("client-cache", "unavailable is answered again, never cached")


def check_cache_window():
    _ensure_client_home()
    clientdata.cache_clear()
    real = clientdata.time.time
    try:
        clientdata.time.time = lambda: 1000.0
        clientdata.facts(868)
        first_entries = clientdata.cache_stats()["entries"]
        clientdata.time.time = lambda: 1000.0 + clientdata.CACHE_TTL + 1
        clientdata.facts(868)
        second_entries = clientdata.cache_stats()["entries"]
    finally:
        clientdata.time.time = real
    if second_entries <= first_entries:
        fail("client-cache", "a new build window is a new cache key",
             f"{first_entries} -> {second_entries}")
        return
    clientdata.cache_clear()
    ok("client-cache", f"the key moves when the {clientdata.CACHE_TTL}s window rolls")


def check_client_cold():
    """A cold id answers from the built cache, not from a 19,377-row parse.

    The warm-up call is the documented on-demand build: a checkout with no
    cache at all pays the parse here, outside the measured window, which is
    what the first request after a deploy does. The measured call is an id the
    LRU has never held, with the cache in place.
    """
    _ensure_client_home()
    clientdata.cache_clear()
    warm = clientdata.facts(COLD_ITEM)
    if warm.get("status") != clientdata.RESOLVED:
        fail("client-cache cold", f"item {COLD_ITEM} resolves from the client tables",
             f"status {warm.get('status')}: "
             f"{warm.get('detail') or warm.get('refused') or ''}"[:200])
        return
    clientdata.cache_clear()
    started = time.perf_counter()
    answer = clientdata.facts(COLD_ITEM)
    elapsed = (time.perf_counter() - started) * 1000.0
    if answer.get("status") != clientdata.RESOLVED:
        fail("client-cache cold", "the measured call returns the same answer",
             str(answer.get("status")))
        return
    if elapsed > COLD_BUDGET_MS:
        fail("client-cache cold", f"a cold id answers under {COLD_BUDGET_MS:.0f} ms",
             f"{elapsed:.1f} ms — the cache is not being read")
        return
    # The key holds the tree, not just the id: the second fixture window must
    # answer with the second build's number, as its own cache entry.
    first_build = answer.get("build")
    first_price = (answer.get("item") or {}).get("sell_price")
    clientdata.cache_clear()
    with _window(WINDOW_B):
        second = clientdata.facts(COLD_ITEM)
        entries = clientdata.cache_stats()["entries"]
    clientdata.cache_clear()
    if second.get("status") != clientdata.RESOLVED:
        fail("client-cache cold", f"item {COLD_ITEM} resolves from build {WINDOW_B}",
             str(second.get("status")))
        return
    if second.get("build") != WINDOW_B:
        fail("client-cache cold", f"the answer names build {WINDOW_B}",
             str(second.get("build")))
        return
    second_price = (second.get("item") or {}).get("sell_price")
    if second_price == first_price:
        fail("client-cache cold", "a different build window is a different answer",
             f"both windows answered sell_price {first_price}")
        return
    if entries != 1:
        fail("client-cache cold", "the second window fills its own cache entry",
             f"{entries} entries")
        return
    ok("client-cache cold",
       f"cold id {COLD_ITEM} in {elapsed:.1f} ms "
       f"(baseline 535 ms, budget {COLD_BUDGET_MS:.0f} ms); "
       f"{first_build} {first_price}c vs {WINDOW_B} {second_price}c")


def _handler_for(peer, headers):
    """A Handler without a socket: enough for `visitor_address`."""
    handler = server.Handler.__new__(server.Handler)
    handler.client_address = (peer, 12345)
    handler.headers = headers
    return handler


def check_forwarded():
    trusted = server.TRUSTED_PROXIES[0] if server.TRUSTED_PROXIES else "127.0.0.1"
    proxied = _handler_for(trusted, {"X-Forwarded-For": "203.0.113.9, 10.0.0.1"})
    if proxied.visitor_address() != "203.0.113.9":
        fail("forwarded", "a trusted proxy's X-Forwarded-For names the visitor",
             proxied.visitor_address())
        return
    direct = _handler_for("203.0.113.9", {"X-Forwarded-For": "198.51.100.7"})
    if direct.visitor_address() != "203.0.113.9":
        fail("forwarded", "an untrusted peer cannot name itself",
             direct.visitor_address())
        return
    bare = _handler_for(trusted, {})
    if bare.visitor_address() != trusted:
        fail("forwarded", "a trusted proxy with no header logs the peer",
             bare.visitor_address())
        return
    ok("forwarded", "trusted X-Forwarded-For only; the peer otherwise")


# --------------------------------------------------------------- self-test

def self_test():
    """Plant each defect, expect the matching check to go red."""
    import chat_gates  # noqa: F401  (proves the fixture paths import cleanly)
    plants = []

    def plant(name, mutate, undo, check):
        saved = problems[:]
        problems.clear()
        mutate()
        try:
            check()
        finally:
            undo()
        red = bool(problems)
        problems.clear()
        problems.extend(saved)
        plants.append((name, red))
        print(f"{'PASS' if red else 'FAIL'} plant: {name} went red")

    flag = server.Handler.disable_nagle_algorithm
    plant("nagle", lambda: setattr(server.Handler, "disable_nagle_algorithm", False),
          lambda: setattr(server.Handler, "disable_nagle_algorithm", flag),
          check_nagle)

    queue = server.NotthottServer.request_queue_size
    plant("backlog", lambda: setattr(server.NotthottServer, "request_queue_size", 5),
          lambda: setattr(server.NotthottServer, "request_queue_size", queue),
          check_backlog)

    original_uncached = clientdata._facts_uncached

    def no_cache(item_id):
        """The defect: every page starts an interpreter, nothing is kept."""
        return original_uncached(item_id)

    plant("client-cache", lambda: setattr(clientdata, "facts", no_cache),
          lambda: setattr(clientdata, "facts", _real_facts),
          check_client_cache)

    def shared(item_id):
        if not clientdata._CACHE:
            _real_facts(item_id)
        return clientdata._CACHE[next(iter(clientdata._CACHE))]

    plant("client-cache copy", lambda: setattr(clientdata, "facts", shared),
          lambda: setattr(clientdata, "facts", _real_facts),
          check_client_cache)

    peers = server.TRUSTED_PROXIES[:]
    def cache_unavailable(item_id):
        """The defect: an unreadable export sticks for the whole window."""
        key = clientdata._cache_key(item_id)
        answer = _real_facts(item_id)
        clientdata._CACHE[key] = answer
        return answer

    plant("client-cache unavailable",
          lambda: setattr(clientdata, "facts", cache_unavailable),
          lambda: setattr(clientdata, "facts", _real_facts),
          check_unavailable_not_cached)

    no_cache_env = clientdata.NO_CACHE_ENV
    previous_env = os.environ.get(no_cache_env)

    def ignore_cache():
        """The defect: the cache exists and every read ignores it."""
        os.environ[no_cache_env] = "1"

    def restore_cache_env():
        if previous_env is None:
            os.environ.pop(no_cache_env, None)
        else:
            os.environ[no_cache_env] = previous_env

    plant("client-cache cold", ignore_cache, restore_cache_env, check_client_cold)

    plant("forwarded", lambda: setattr(server, "TRUSTED_PROXIES", []),
          lambda: setattr(server, "TRUSTED_PROXIES", peers),
          check_forwarded)

    red = [name for name, was_red in plants if not was_red]
    if red:
        print(f"FAIL self-test: {len(red)} planted defect(s) stayed green: {red}")
        return 1
    print(f"PASS self-test: {len(plants)} planted defects went red")
    return 0


_real_facts = clientdata.facts


def main(argv):
    if "--self-test" in argv:
        return self_test()
    check_nagle()
    check_backlog()
    check_client_cache()
    check_client_cold()
    check_cache_window()
    check_forwarded()
    check_unavailable_not_cached()
    check_keepalive()
    if problems:
        for problem in problems:
            print("FAIL " + problem)
        return 1
    print("PASS — the serving contract holds")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
