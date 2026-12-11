### Changed

- **`/flip-scan` is one market page: two labelled sections over one snapshot.** The flip scan and the vendor watch answer the same book, so `server.market_response` dispatches both engines and composes their sections under one page, one snapshot line and one footer receipt. Each section keeps its own floor, columns and refusal, so a vendor-price refusal or a dead flip engine leaves the other half drawn at 200; the page is a 409 only when both refuse. `/vendor-watch` is an alias of `/flip-scan`, so `ask.py` and every old link keep working.
