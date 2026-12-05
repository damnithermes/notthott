# Serving the site

The site is one Python process: `wow-chat/server.py`, stdlib only, `ThreadingHTTPServer`,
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
| `/item/868` (unseen id) | 535 ms | — | — | — |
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
`unavailable` is never cached: it is a fact about this host at this moment, so a
mount that comes back is picked up on the next request rather than after the
window. The key carries `NOTTHOTT_HOME` as well, because that is which export
the CLI will read.

**This does not fix a cold id.** The first request for any item still pays the
500 ms subprocess, so a crawler walking 5,000 distinct item ids still costs ~42
minutes of CPU. The fix is a local client-table cache built once (a SQLite file
the server reads directly, one export per build) — its own card, not this one.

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

`testing/serve_gate.py` — five checks, each a planted defect in `--self-test`:

1. `nagle` — `disable_nagle_algorithm` is set.
2. `backlog` — `request_queue_size` is above the socketserver default of 5.
3. `keepalive` — twenty requests on one socket, p50 under 30 ms (the bug is 40).
4. `client-cache` — one subprocess per id, a copy out, a key that rolls with the
   window, bounded and clearable.
5. `forwarded` — a trusted peer's `X-Forwarded-For` names the visitor, an
   untrusted peer cannot, and a trusted peer with no header logs the peer.

## Still open

- A local client-table cache so a cold item id is not 500 ms (card filed).
- The app's own stylesheets and scripts (`/static/*`, 34.7 KB) carry
  `max-age=300`, so a returning visitor revalidates them every five minutes.
  A content hash in the name would let them be `immutable` like the vendored
  Bootstrap already is (232,803 B, `max-age=31536000, immutable`) — CSS is a
  build artefact here, so this moves with the asset plan, not the server.
- Concurrent cold requests for the same id each start their own subprocess; a
  single-flight lock would cap that at one.
