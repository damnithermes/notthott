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

The files the gate counts are the ones `git ls-files` reports under a `scope`
root — a file the tree's `.gitignore` excludes is not carried, so the addon's
`dist/*.zip` release archive is a named skip (`ignored build artefact, not
carried: …`), never a manifest entry and never a red.

## Why the scope stops there

`lab/chat/mockups/framework/pico-2.1.1.min.css` is Pico CSS 2.1.1, MIT, with
`LICENSE-pico.txt` beside it, and it is deliberately **not** in this manifest.
Pico is the recorded fallback framework (`lab/chat/FRAMEWORK.md`), not something
the site serves: the site loads `/vendor/bootstrap.min.css` (Bootstrap is the one
vendored stylesheet, and it is in this manifest), then `/static/tokens.css`,
`/static/style.css`, `/static/theme-2006.css` and `/static/tooltip.css`. A
mockup nobody receives is not a redistribution, and putting `lab/` inside the
walk would make this gate police experiments.

What the tree holds and what it hands over are different questions. This gate
answers the second one, because that is where a licence obligation attaches.

## The other half: art this project shows and never carries

`vendor_gate.py` also answers the origin question the manifest cannot: whose
bytes are these, and where may they live? The owner's ruling draws four classes
— `client` (served for display, **never** committed), `vendor` (served only as a
pinned copy, which is this manifest), `human` (ours, committed) and `generated`
(never where a visitor would take it for the game's art).

So the same gate refuses, by name: a client file format (`.blp`, `.m2`, `.skin`,
…) anywhere in the index; an image inside one of the render caches; a cache that
stopped being covered by `.gitignore`, asked of `git check-ignore` rather than
read from the file; a `client` provenance row (`lab/models/manifest.json`) with
no `origin: client`, build id or file data id; a row whose attribution does not
resolve in a current `wow-site/data/credits.json`; and a tracked file under
`wow-site/static/` that is not authored text. Each has a planted defect in
`--self-test`. The images themselves are never inspected: the caches are
gitignored, and the rule is about what git carries.

## Bootstrap: the CSS, and none of the JavaScript

`bootstrap/` holds two files from the Bootstrap **5.3.3** release: the minified
stylesheet and the MIT licence beside it. Both are hashed in `MANIFEST.json`
(`bootstrap.min.css` is `3c8f27e6…`, the licence `8c14611a…`), the entry names the
upstream repository and the npm tarball whose sha512 the registry publishes
(`sha512-HLCdWgyo…`), so the copy can be traced to a release and re-fetched
byte-for-byte. Nothing here is trimmed: the whole stylesheet ships, because a
subset is a build step and a later card that reaches for a class the subset
dropped would render unstyled in silence.

It is served as `/vendor/bootstrap.min.css`, not copied into `wow-site/static/`:
`wow-site/server.py` holds a closed name map (`VENDOR_STATIC`) from that URL to
this file, so the bytes the browser receives are the bytes this manifest hashes,
and no request path reaches the filesystem. The response is `immutable` for a
year — a version bump is a new entry and a new hash, not a new byte under the old
name.

**No JavaScript is vendored, and none is loaded.** The native-first rule from
`lab/chat/FRAMEWORK.md` was applied before adding anything: the shell's nav is
two links (a landmark and the platform's focus behaviour, no collapse), and
`/chat`'s confirm-the-clear is a native `<dialog>` opened by `showModal()` and
closed by a `method="dialog"` form — focus trap, Escape, `::backdrop` and focus
return are the platform's. The bundle is 80,721 B / 23,700 B gzip and unused
here. A component that later needs script ships as its own file, with its own
entry here and a note saying why the platform cannot do it.

## What it refuses

- a tracked file under a scope root with no manifest entry, or one claimed twice;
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
3. Run `python3 testing/vendor_gate.py` and `python3 testing/site_gates.py`.

A vendored Python package becomes importable only because its `python_module` is
in the manifest — that is the allowlist the site's `imports` case reads.

To record or move a clone, add or edit its `clones` entry with the full
40-character `commit` (`git -C <clone> rev-parse HEAD`), its upstream URL and the
tag its checkout reports. To bump the addon, re-record `version`, the TOC's
sha256, and any file you touched; fetch the base tag to get `base_sha256` for the
files the fork changed.
