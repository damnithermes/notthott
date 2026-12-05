### Fixed

- **Every link a visitor can click resolves, or says why it does not.**
  Three dead classes were live at once: `/credits` answered 404 while every
  provenance chip linked it; the `/timeline` rows for items removed between
  builds linked `/item/<id>` pages the current build cannot draw; and
  `/roadmap` published a live link for a shipped route whose screen answered
  409 `stale_snapshot` (the market screens), while the same route column also
  linked `{id}` templates and the CLI-first em dash as if they were pages.
  `/credits` is a 302 to `/thanks` and the chips link `/thanks` directly; a
  timeline item row links its page only when the served database answers it and
  otherwise renders as text carrying `data-dead="removed"` or `"not-served"`
  with the reason visible; `/roadmap` names a template, the em dash and a
  market route as text, and a market row says which pinned book it answers
  from. Rows are never dropped to make a link disappear: the row is the honest
  part. `testing/link_gate.py` serves the tree on a kernel-chosen loopback
  port, crawls one hop from a fixed seed tuple, and fails on a dead href, a
  shipped route that does not answer, a timeline row linking a page that does
  not exist, or a `data-dead` reason outside the pinned tuple or missing from
  the visible text; six planted defects prove each check can go red. It is
  wired as `site_gates.py`'s `link-resolution` case and as its own CI step.
  `refusal_census.py` reads a route the page names as text as well as a linked
  one, so a market screen it no longer links is still judged on the `shipped`
  state it claims. Closes #22. `t_12ad55a2`.

