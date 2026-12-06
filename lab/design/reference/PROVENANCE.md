# Reference captures — Thottbot, archived

Five whole pages of the site this skin imitates, captured at real size from the
Internet Archive and measured by `testing/design_reference.py`. They exist
because the lineage
`Thottbot → memory of Thottbot → theme-2006.css → tokens.css → mockups` had no
reference artefact at any hop: every hop before this directory was recollection.
Here is the artefact.

**Reference-only analysis, never shipped.** These files are not linked from any
page, not copied into `wow-site/static/`, and not served. They are screenshots
of a third-party site, kept for pixel and computed-style measurement, and
recorded in `ATTRIBUTION.md` under "What this project learned from". Thottbot's
page text and imagery are Thottbot's (later ZAM's); the archive copies are the
Internet Archive's. Nothing here is redistributed as a design asset, and nothing
in the served tree loads these files.

## Captures

One row per capture, six fields. `testing/design_reference.py` refuses a capture
with no row here and a capture whose sha256 disagrees with its row, by name.

| file | source URL | captured at (ISO) | wayback snapshot id | sha256 | archivist |
|---|---|---|---|---|---|
| `captures/item-19018-2007-07-07.png` | https://web.archive.org/web/20070707225831/http://www.thottbot.com/i19018 | 2026-12-05T20:53:37-05:00 | 20070707225831 | cf0e57ef848e40a61e2f1b2a93b4bcb0ee1634db6d54a0682475b4239196a162 | hermes agent, `default` profile (Chromium full-page via CDP) |
| `captures/item-19019-2007-06-15.png` | https://web.archive.org/web/20070615023130/http://www.thottbot.com/i19019 | 2026-12-05T20:51:47-05:00 | 20070615023130 | c69beefb8734939aa58ed7ca2a7458849e54f380edb202ce9debea21079eef6b | hermes agent, `default` profile (Chromium full-page via CDP) |
| `captures/search-thunderfury-2007-01-16.png` | https://web.archive.org/web/20070116040112/http://www.thottbot.com/?s=thunderfury | 2026-12-05T20:51:52-05:00 | 20070116040112 | 402c850d35d3e8d435b22c91a6bcf5aa075f5a6edecbdb4264e9c75254a01b82 | hermes agent, `default` profile (Chromium full-page via CDP) |
| `captures/spell-21992-2007-06-16.png` | https://web.archive.org/web/20070616233622/http://www.thottbot.com/s21992 | 2026-12-05T20:51:55-05:00 | 20070616233622 | ac110b61fdedef3537305e9bb66c553a370cfff1bc9d8187f81f3d2b0d5eeed3 | hermes agent, `default` profile (Chromium full-page via CDP) |
| `captures/tooltip-19019-2007-06-15.png` | https://web.archive.org/web/20070615023130/http://www.thottbot.com/i19019 | 2026-12-05T20:51:51-05:00 | 20070615023130 | b197be1b8cbd2ad85cea2540e70cdb9e089082891d596220fd98b77f7fdaf464 | hermes agent, `default` profile (Chromium element crop via CDP) |

What each one is for:

| capture | what it shows | why it is here |
|---|---|---|
| `item-19018-2007-07-07` | A whole item page with no missing images: fact table, tooltip card, source line, the site chrome around it. 1265×4957. | The clean full-page sample. Every image in it still resolves in the archive, so what you see is what the archive can show. |
| `item-19019-2007-06-15` | The same page type on the site's most-commented item: fact table, source list, quest links, 43 comments, the screenshot grid. 1265×28747. | The dense sample. Row density, comment treatment and the tooltip card at their real text volume. Archive rot is documented below. |
| `search-thunderfury-2007-01-16` | A result list: 10 rows of `table.report`, mixed item rows, the search field. 1265×1422. | Row density on the one page whose whole job is rows — the thing the pastiche is trying to evoke. |
| `spell-21992-2007-06-16` | A spell page: a 153-row `table.report` of who teaches or drops it, plus the spell's tooltip card. 1265×7994. | A second density sample, at a row count large enough that the padding is measured over a hundred rows rather than four. |
| `tooltip-19019-2007-06-15` | The item's tooltip card alone — 300×540, the width the site gives `table.ttb`. | The card the skin's hover block imitates, captured as the site paints it, not as we remember it. |

## How they were captured

- **Replay, not a live site.** Each URL is the Internet Archive's `if_` replay
  of the snapshot named in the row: the archived bytes, rendered by Chromium
  with the archive's own toolbar suppressed. Nothing was retyped or rebuilt.
- **Real size.** Viewport 1280×900, device scale factor 1, CSS pixel = pixel.
  A full-page capture at that width, with no zoom, no print stylesheet and no
  clamp on the page height. The tooltip capture is an element clip at the same
  scale, because a tooltip is drawn at 300px by the site's own stylesheet and
  padding it out to a page width would measure our margins, not its card.
- **Computed styles, recorded at the same moment.** For each page the capture
  step also wrote `captures/probes/<capture>.json`: the computed family, size,
  line box, padding, border width/style/colour, row heights and the colour a
  link resolves to, read from the rendered DOM. Those are the numbers
  `testing/design_reference.py` compares; the PNG is the evidence that they
  were painted.
- **Line boxes** were measured with a one-line off-screen element carrying the
  element's own computed `font` and `line-height`, because `line-height: normal`
  resolves to a string, not a pixel count. The method is recorded inside each
  probe.

## Probe sidecars and archived stylesheets

`testing/design_reference.py` refuses a capture with no probe, and it refuses one
whose hash is not the hash recorded here: a capture's sha256 covers the pixels,
so without this table the numbers read out of a probe could be edited while every
capture still checked out. The probes and the two archived stylesheets are
therefore hashed, and one probe with no row or a disagreeing row is refused by
name:

| file | sha256 | what it is |
|---|---|---|
| `probes/item-19018-2007-07-07.json` | 6e1a7b82c97a116bbefe1b8159f10e49091557b5369a59644de0db343c439e69 | computed styles + density + line box for that capture |
| `probes/item-19019-2007-06-15.json` | e7032825ab41e00d214b5788ca2cbb8b1641c27937204004288c006ddd31e391 | computed styles + density + line box for that capture |
| `probes/search-thunderfury-2007-01-16.json` | efddb525e9502ff822a0345e1484d4a1da6fcc45ede8d503fb3a51c488b44cdb | computed styles + density + line box for that capture |
| `probes/spell-21992-2007-06-16.json` | c93f9718b5032e52324f676c6f47c49aa9a15e10f3e386dec0b0665d448cad3e | computed styles + density + line box for that capture |
| `probes/tooltip-19019-2007-06-15.json` | 092407bc82256bee1f2c75626e84d60a16864c84e7ca1208842921aa644393d0 | computed styles for the tooltip capture's page, and the card's rect |
| `probes/thottbot-1-20070619.css` | 9995334c176b698531aa2cda9a26d9d232309a60fe1f01e73a58b8a39b370cd5 | `i.thottbot.com/css/1.css`, snapshot 20070619202124 — the sheet the four 2007-06/07 pages link |
| `probes/thottbot-thott-20061205.css` | 428b3de266a55124595d05db62ce28bdf3512fa19b47b8ae930441b7c2e88510 | `i.thottbot.com/thott.css`, snapshot 20061205201202 — the sheet the 2007-01 search page links |

The visited-link colour cannot be read from a computed style (browsers refuse to
expose `:visited`), so `testing/design_reference.py` reads the unscoped
`a:visited` rule from the archived stylesheets: `#000088` in both.

## Known limits, stated rather than hidden

- **Archive rot on the item-19019 page.** 52 of its 61 images are not in the
  archive: the user screenshot thumbnails under `i.thottbot.com/ss/`, and one
  item icon. They render as broken-image boxes. The layout, type, colour and
  every table are intact; the missing pixels are the archive's, not a capture
  error. The item-19018 capture is the clean counterpart.
- **Ads.** Both 2007 pages carry third-party ad iframes from the archive's
  crawl. They are inside the page as it was served; the measurement ignores
  them by looking at `table.report` and the page body, not at the ad cells.
- **Two item pages, not one.** The card asked for an item page; there are two,
  because the canonical one (Thunderfury) is the one with rot. The clean one is
  there so a reader can see the skin without the broken boxes, and the dense one
  so the density measurement is not taken from four rows.
- **A page is not a skin.** These are 2007 captures of the 2006 design. The
  site changed its chrome more than once after 2006; what is archived in
  February-July 2007 is the pre-Wrath look that `theme-2006.css` imitates, and
  the palette and type in those pages are the ones our tokens name.
