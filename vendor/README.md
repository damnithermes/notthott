# vendor/

Third-party code that ships inside this repository.

The rule this directory exists for: **nothing is installed, but not everything is
written here.** A dependency may be carried in-tree as a pinned copy — with its
version, its licence and its upstream named in `MANIFEST.json`, and its bytes
hashed — so that a clone still runs with no package manager, no lockfile and no
network, and a licence review can see exactly what came from where.

`testing/vendor_gate.py` is why that stays true. It fails when a file under
`vendor/` is not in the manifest, when a hash does not match, when an entry has
no licence or upstream, or when the licence is not one this project can carry.

## What belongs here

- A single file or a small tree that would otherwise be rewritten by hand.
- A licence on the gate's allowlist: MIT, BSD-2/3-Clause, ISC, Zlib, Apache-2.0,
  MPL-2.0, LGPL, GPL-3.0, AGPL-3.0.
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
   (a URL), `files` (path and sha256), and `python_module` when the copy is
   importable as a package.
3. Run `python3 testing/vendor_gate.py` and `python3 testing/chat_gates.py`.

A vendored Python package becomes importable only because its `python_module` is
in the manifest — that is the allowlist the site's `imports` case reads.
