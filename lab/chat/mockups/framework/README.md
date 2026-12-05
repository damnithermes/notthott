# Framework decision mockups

The decision and its evidence are in `lab/chat/FRAMEWORK.md`. This directory is
the artifact that produced it.

## Files

| File | What it is |
|---|---|
| `theme-2006.css` | The recommended theme: 13px Verdana/Tahoma, 1px rules, #369 links, dense tables, chat column, comment block, hover card, 390px layout. |
| `item-2006.html` | The finished surface rendered with `theme-2006.css` only. |
| `item-2006-preview.png` | 1280×2100 native screenshot of the above. |
| `item-2006-mobile-preview.png` | 390×844 native screenshot: page → chat → comments, no overflow. |
| `item-2006-pico.html` | The same body over Pico 2.1.1 plus `pico-bridge.css`; renders identically. |
| `pico-bridge.css` | The 35 declarations that stop Pico's element rules from changing this surface. |
| `pico-2.1.1.min.css` | The pinned comparison copy, MIT, byte-identical to the npm package. |
| `LICENSE-pico.txt` | Pico's MIT licence text, as the licence requires. |
| `item-2006-pico-preview.png` | 1280×2100 native screenshot of the Pico variant. |
| `build.py` | Regenerates both HTML files from one body; no network, no database. |

## Regenerate the pages

```bash
python3 lab/chat/mockups/framework/build.py
```

## Screenshot method

The mockup asks for `/icon/135349.png`, the route wow-site serves the
client-derived icon on. For a screenshot, serve the directory with that one route
mapped onto the icon cache, then load the page and capture the viewport:

```bash
python3 - <<'PY'
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
ROOT = "lab/chat/mockups/framework"
ICONS = "wow-sync/databases/polestar/data/sources/client-tables/1.60.1.71139/icons"
class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw): super().__init__(*a, directory=ROOT, **kw)
    def translate_path(self, p):
        return os.path.join(ICONS, os.path.basename(p)) if p.startswith("/icon/") else super().translate_path(p)
ThreadingHTTPServer(("127.0.0.1", 8792), H).serve_forever()
PY
```

Then, in the browser: `1280×2100` for the desktop preview (`390×844` for mobile),
set `.chat { position: static }` so the sticky column does not repeat in a tall
capture, and `Page.captureScreenshot` at native scale. The images in this
directory were taken that way; the desktop pair is 1280×2100, the mobile one
390×844.

Content note: the item facts are copied from the live `/item/19019` render. The
three comments and the chat history are mockup content, and the archive note on
the page says so.
