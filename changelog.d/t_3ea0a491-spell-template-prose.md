### Fixed

- **A spell description is a client template, and the page drew it as prose.**
  `/spell/133` printed `Hurls a fiery ball that causes $s1 Fire damage and an
  additional $o2 Fire damage over $d.` — the row's own bytes, with the client's
  placeholders drawn as content. The quest page already had a resolver and the
  spell page did not. `wow-site/search.py` gains `spell_references()`, which
  reads the spells a template names by id, and `view._spell_text()` fills what
  the page's own rows answer: `$d` is the spell's duration, `$sN` the Nth
  effect's base points, `$25771d`/`$25771s1` the same two fields of a spell the
  template names, `$B` a space, and `$@spelldesc<id>` the pointed-at spell's own
  description one level deep. A sentence is printed only when every construct
  was filled — `$o2` (a periodic total over ticks), `$m`, `$?…[..]`, `${…}`, `$<`
  and any unknown letter are named in a notice as what the database does not
  carry, never guessed and never printed. Nothing is scaled to a caster. Swept
  against all 18,034 live descriptions: 0 print a `$` token, 13,073 print a
  resolved sentence (4,561 were token-free before, so 8,512 sentences were
  recovered), and the other 4,961 name a gap in words — Fireball's page names
  its periodic total instead of drawing `$o2`. `testing/site_gates.py` gains
  `client-markup-in-prose`: one scan over every route the fixture serves (20
  pages, both doors included), tags stripped, failing by page and token on `$` +
  letter, `$?`, `${`, `$@` or `$<`; its canary restores the raw-template render
  and requires the case red. `spell-page` gains the resolved sentence, the inline
  description and the gap notice; `docs/data-precedence.md`'s
  `spell.description` row no longer claims verbatim and gains a
  `spell.references` tier row.
