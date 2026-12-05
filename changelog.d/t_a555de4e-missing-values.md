### Added

- **An absent value is a null with a reason, never `None`, `no`, `?` or
  `0 bytes`.** `wow-site/absence.py` now carries both shapes a hole takes on
  this site under one registry: the fixed phrase (`phrase(code)`, `named`) and
  the reason-carrying wrapper (`{"value": null, "reason": <code>, "source":
  <index>}`) with `missing`, `is_missing`, `source_of`, `text_of` and
  `labelled`. The codes and phrases stay the registry's four; the source rides
  in the cell's `title` as evidence, never in the visitor's sentence. Six
  renderers that printed the hole as data now emit or look up the wrapper:
  `_client_value` no longer prints `None` for a present-but-null export column,
  `_timeline_server` no longer prints `sha256 None` or `0 bytes`,
  `_quest_blocks`/`quest_endpoints` no longer turn a missing boolean into `no`
  (or a missing endpoint name into `?`), `_dump_rows` no longer passes a key off
  as a display name and no longer says `not captured`/`level unrecorded`, and
  the Moonbrook roster no longer draws a nameless member or a grey disc for a
  missing class colour. `_quest_facts` draws its sharable row only where the
  client's flags bit was read, so a missing decode claims nothing instead of
  `Not sharable`. `testing/site_gates.py`'s `absence-literal` renders each shape
  through the live renderer and refuses a page containing `None`, `nan`,
  `sha256 None`, a `0 bytes` for an absent size, a `?` placeholder or the grey
  disc, with planted `client-none` and `flag-false` canaries in `--self-test`.
