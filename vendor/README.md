# vendor/

Third-party code **this project ships**.

The rule this directory exists for: **nothing is installed, but not everything is
written here.** A dependency may be carried in-tree as a pinned copy — with its
version, its licence and its upstream named in `MANIFEST.json`, and its bytes
hashed — so that a clone still runs with no package manager, no lockfile and no
network, and a licence review can see exactly what came from where.

## The sentence the gate enforces

**Every third-party file this project ships is listed in `MANIFEST.json`, and
`testing/vendor_gate.py` walks exactly the roots `MANIFEST.json` names in
`scope`** — today `vendor/` and `wow-character/router/hermes-addon/`. A file under
one of those roots with no entry is red. An entry claiming a file outside them is
red too, so the scope cannot quietly shrink while the sentence stays.

Ships means *handed to someone*: the copies under `vendor/` that the site may
import, and the addon fork that leaves the repository in a release zip.

## Why the scope stops there

`lab/chat/mockups/framework/pico-2.1.1.min.css` is Pico CSS 2.1.1, MIT, with
`LICENSE-pico.txt` beside it, and it is deliberately **not** in this manifest.
Pico is the recorded fallback framework (`lab/chat/FRAMEWORK.md`), not something
the site serves: the site loads `/static/style.css`, `/static/theme-2006.css` and
`/static/tooltip.css`, all hand-written. A mockup nobody receives is not a
redistribution, and putting `lab/` inside the walk would make this gate police
experiments.

What the tree holds and what it hands over are different questions. This gate
answers the second one, because that is where a licence obligation attaches.

## What it refuses

- a file under a scope root with no manifest entry, or one claimed twice;
- a sha256 that does not match the bytes on disk;
- an entry with no version, licence or upstream URL;
- a licence outside the allowlist: MIT, BSD-2/3-Clause, ISC, Zlib, Apache-2.0,
  MPL-2.0, LGPL-2.1, LGPL-3.0, GPL-2.0, GPL-3.0, AGPL-3.0;
- a `version_file` whose `## Version:` line disagrees with the recorded version;
- a fork (`"fork": true`) with no `upstream_base`;
- a scope root that shrank while an entry still claims files under it.

## Forks

A fork entry records `upstream_base` — repo, tag and commit — and, per file, a
`base_sha256`: the hash of that same path at the base tag. A file with no
`base_sha256` was added by the fork.

The gate prints the divergence it can compute offline:

```
note addon fork: upstream base v0.20.0 (2e1732a96f02), local 0.25.0, 23 of 73
files differ from base (15 changed, 8 added by the fork)
```

It cannot print "N commits behind": the fork was folded into this repository
without upstream history, so there is no commit graph to compare. File bytes are
comparable, and they answer the question the prose could not. Missing
`upstream_base` is red — an unrecorded fork is the defect.

The fork's `NOTICE` states GPL-3.0-or-later; the manifest records `GPL-3.0`,
which is the family the allowlist names, and the `or-later` grant stays in the
`NOTICE` and the file headers beside it.

## Clones kept out of the tree

`wow-leveling/router/polestar/polestar` and
`wow-leveling/router/spf/shortest-path-forever` are gitignored upstream
checkouts — 13 GB and 210 MB, not redistributed, absent from a clean clone. They
are not in `scope`, because none of their bytes ship, but their revisions are
recorded under `clones` in `MANIFEST.json`: a guide drafted from one of them has
to be attributable, and `char_guide.py` cannot be reproduced from "pull the
latest".

The gate reads their `HEAD`:

- at the recorded commit: `polestar: clone at 3862c3dd7b5e matches the pin (v0.4.3.1)`
- at anything else: red, with both shas printed
- absent: `polestar: clone absent, revision unverified (recorded 3862c3dd7b5e)`, exit 0

Absent is the normal case for CI and for a fresh clone. A named skip with the
recorded sha is the honest result; a silent pass would make the pin look verified
when nothing looked.

`tag` is the release the checkout reports in its own `package.json` or
`CHANGELOG.md`. It is documentation, not something the gate can verify —
`fitzforge/polestar` keeps no tags inside a checkout, and its `next` branch sits
far behind the v0.4.4.x line. `commit` is the enforced fact.

## What belongs here

- A single file or a small tree that would otherwise be rewritten by hand.
- A licence on the gate's allowlist.
- A version you can name. `main` is not a version.

## What does not

- A dependency with a native build step. The point of carrying it in-tree is that
  a clone needs nothing but Python.
- Code with no licence, or a licence that forbids redistribution inside an AGPL
  project.
- Blizzard assets. Icons and textures are display-only and never committed; see
  `SUCCESSION.md`.

## Adding one

1. Copy the file(s) under `vendor/<name>/`, keeping the upstream licence file.
2. Add an entry to `MANIFEST.json` with `name`, `version`, `licence`, `upstream`
   (a URL), `files` (path and sha256, paths relative to the repository root), and
   `python_module` when the copy is importable as a package. Add `version_file`
   when the copy states its version somewhere a reader can check.
3. Run `python3 testing/vendor_gate.py` and `python3 testing/chat_gates.py`.

A vendored Python package becomes importable only because its `python_module` is
in the manifest — that is the allowlist the site's `imports` case reads.

To record or move a clone, add or edit its `clones` entry with the full
40-character `commit` (`git -C <clone> rev-parse HEAD`), its upstream URL and the
tag its checkout reports. To bump the addon, re-record `version`, the TOC's
sha256, and any file you touched; fetch the base tag to get `base_sha256` for the
files the fork changed.
