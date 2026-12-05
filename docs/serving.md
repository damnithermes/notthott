# Serving the site

The site is one Python process: `wow-site/server.py`, stdlib only, `ThreadingHTTPServer`,
HTTP/1.1, a SQLite read per request and no template compile step. In front of it
sits a reverse proxy — nginx, and specifically Nginx Proxy Manager (NPM), which
terminates TLS and owns the vhost.

That split is the right one for this tree and this traffic, but the process on
its own was measurably slow in four ways, each of which is now fixed and held by
`testing/serve_gate.py`. This page records the measurements, the fixes, what the
proxy must be told, and what is still missing.

**Measured on this host** (16 threads, loopback, one client with `--conns 8`
keep-alive sockets, `testing/`-adjacent probe in the card's evidence). Loopback
flatters every number here; the ratios are what matter, not the absolute rps.

## What it costs today

| route | direct p50 | direct rps (c=8) | through nginx p50 | gzip on (bytes) |
|---|---|---|---|---|
| `/ask` | 2.0 ms | 3,495 | 1.8 ms | 4,560 → 1,933 |
| `/item/868` (warm) | 25.0 ms | 314 | 25.3 ms | 6,783 → 2,589 |
| `/item/{new id}` (cold, baseline) | 535 ms | — | — | — |
| `/item/{new id}` (cold, cached) | 30 ms | — | — | — |
| `/timeline` | 15.0 ms | 438 | 18.9 ms | 108,457 → 11,425 |
| `/static/style.css` | 0.4 ms | 3,400 | 1.9 ms | 10,551 → 3,502 |

One core answers ~3,300 light pages/s and ~310 item pages/s. The proxy costs
~25% on the lightest route and nothing on the item page, which is bound by the
work it does, not by transport.

## The four defects, and what each one was worth

### 1. Delayed ACK on every keep-alive response — one line, 17×

`BaseHTTPRequestHandler` writes the status line, the headers and the body as
separate small writes. With `Connection: keep-alive` the client's delayed ACK and
the server's Nagle interact and every response stalls for ~40 ms.

Measured before: `/ask` **41 ms p50, 24 rps on one connection, 195 rps on eight**.
After `disable_nagle_algorithm = True`: **0.3 ms p50, 3,051 rps on one
connection, 3,305 on eight**. Nothing else changed. This is the whole reason a
naive benchmark of this server looks catastrophic — and it is invisible to
`curl`, which opens one connection per request.

### 2. An interpreter per item page — 535 ms → 3.5 ms

`clientdata.facts()` runs `wow-sync/router/scripts/client_items.py` in a
subprocess per request, because the module rules forbid importing a neighbour.
That call loads a 19,377-row `ItemSparse` export and returns in ~500 ms: an item
page could not be served faster than twice a second per core.

The answer depends only on the item id and the client build, so `clientdata`
keeps it: `OrderedDict`, 4,096 ids, keyed by `(id, time // CACHE_TTL)` with
`CACHE_TTL = 900`. Warm pages are **3.5 ms** and the key rolls as one window, so
memory is bounded and a patched client build is noticed within 15 minutes. The
cache hands out a deep copy; a caller's edit cannot poison the next request.
`unavailable` is never cached: it is a state of this tree at this moment, so a
mount that comes back is picked up on the next request rather than after the
window. The key carries `NOTTHOTT_HOME` as well, because that is which export
the CLI will read.

**This fixed the repeat visit, not the first one.** The first request for any
item still paid the 500 ms subprocess, so a crawler walking 5,000 distinct item
ids still cost ~42 minutes of CPU. Section 5 is the cache that fixed that.

### 3. The listen backlog was 5 — burst visitors were refused

`socketserver.TCPServer.request_queue_size` defaults to 5. Above five
simultaneous pending connections the kernel drops or refuses them before a
thread exists. `NotthottServer.request_queue_size = 128`.

### 4. The proxy knew the visitor; the app logged `-`

`log_message` never wrote an address at all, and the socket peer behind NPM is
always the proxy. `visitor_address()` now takes the left-most `X-Forwarded-For`
hop **only when the peer is trusted** (`NOTTHOTT_TRUSTED_PROXIES`, default
`127.0.0.1,::1`), and the peer otherwise — so a direct client cannot name itself
in the log. Behind a proxy, every line would otherwise be one address.

### 5. A cold id parsed the export — 535 ms → 30 ms

`client_items.py --cache-build` reads the export once and writes
`client_items.sqlite3` beside the CSVs: `items` (one row per named
`ItemSparse` row), `icon` (every id `Item.csv` gives a file id) and `models`
(item → display id), plus a `meta` table with the build name, the sha256 of
`ItemSparse.csv` (and of `Item.csv` when it is there) and both files' size and
mtime. One file per client build; a new export is a new cache.

The answer path reads it when `meta.sha256` still describes the CSV. Size and
mtime are the cheap proof — the sha256 is only recomputed when the stat moves,
because hashing 5.4 MB per page is 10 ms the page should not pay — and a file
that changed is hashed and rejected by name on stderr, then parsed and the
cache rebuilt. A cache built from a different export is never used silently.
When the export has been pruned the cache is the build's record, and the proof
is its own provenance: `schema`, `meta.build` and the export hash/size it names
must all be there. A cache that records no export is refused by name rather
than trusted.
The document is byte-identical to the parsed one: the cache reproduces the
record's keys in the order the CSV reader builds them, and the serving gate
still compares the golden item page.

The other half of the cold cost was the interpreter itself. `clientdata` starts
it as `python3 -S -m client_items` from the script's own directory: `-S` skips
`site` (~13 ms) and `-m` runs the cached bytecode instead of compiling the
45 KB script as `__main__` every time (~10 ms). Measured on this host, a cold
`/item/{id}` for an id the LRU has never held: **30 ms p50, 33 ms worst** of six
ids, against the 535 ms baseline — an 18× cut, with the page's own 5 ms
render included.

`clientdata`'s LRU stays on top: the cache makes the first request per id
cheap, the LRU makes the second free. A missing cache is built by the first
request (the parse, once) when the export is still there; a build with neither
the export nor a usable cache is a named refusal, never a parse of nothing.
The cache file is build output — it lives in the
directory the exporter already writes and matches the tree's `*.sqlite3`
ignore, so it is never committed.

## What the proxy must be told

NPM generates this shape; the directives below are the ones that matter.

```nginx
upstream notthott {
    server 127.0.0.1:8765;
    keepalive 16;              # otherwise nginx opens a TCP connection per request
}

server {
    listen 80;
    # NPM adds listen 443 ssl and the certificate directives itself.

    location / {
        proxy_pass http://notthott;
        proxy_http_version 1.1;          # required for upstream keepalive
        proxy_set_header Connection "";  # required for upstream keepalive
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 60s;
        proxy_send_timeout 60s;
        client_max_body_size 20m;        # must not be under the /upload body cap
    }
}
```

gzip in the proxy's HTTP block, not in the app:

```nginx
gzip on;
gzip_vary on;
gzip_proxied any;
gzip_min_length 512;
gzip_types text/html text/css application/javascript application/json text/plain image/svg+xml;
```

Three things the proxy must **not** do:

- **Cache HTML.** Every page carries `Cache-Control: no-store` because it is
  derived from a database that is rebuilt on this host; a proxy cache would serve
  yesterday's item. If the deployment wants a page cache, it has to key on the
  read model's `built_at` — that is a decision, not a default.
- **Buffer uploads through a smaller body cap than the app.** `/upload` refuses
  an oversized body from its `Content-Length` before reading it; `client_max_body_size`
  under that cap turns the app's named refusal into nginx's 413.
- **Rewrite `Host`.** The app does not branch on it, but the `/ask` and `/search`
  links are relative, and a rewritten host makes the generated absolute links lie.

## What the gate holds

`testing/serve_gate.py` — six checks, each a planted defect in `--self-test`:

1. `nagle` — `disable_nagle_algorithm` is set.
2. `backlog` — `request_queue_size` is above the socketserver default of 5.
3. `keepalive` — twenty requests on one socket, p50 under 30 ms (the bug is 40).
4. `client-cache` — one subprocess per id, a copy out, a key that rolls with the
   window, bounded and clearable, and `unavailable` never cached.
5. `client-cache cold` — an id the LRU has never held answers in under 150 ms
   (the 535 ms baseline fails; so does the planted defect, which sets
   `NOTTHOTT_CLIENT_ITEMS_NO_CACHE=1` and makes every read parse the export).
6. `forwarded` — a trusted peer's `X-Forwarded-For` names the visitor, an
   untrusted peer cannot, and a trusted peer with no header logs the peer.

## Still open

- Concurrent cold requests for the same id each start their own subprocess; a
  single-flight lock would cap that at one.
- The app's own stylesheets and scripts (`/static/*`, 34.7 KB) carry
  `max-age=300`, so a returning visitor revalidates them every five minutes.
  A content hash in the name would let them be `immutable` like the vendored
  Bootstrap already is (232,803 B, `max-age=31536000, immutable`) — CSS is a
  build artefact here, so this moves with the asset plan, not the server.
