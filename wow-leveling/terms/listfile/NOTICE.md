# wowdev community listfile — derived paths only

This is the version-controlled copy of the terms. The data it governs lives in the
vendored Polestar checkout (`wow-leveling/router/polestar/polestar/data/sources/listfile/`),
which this repository keeps out of version control. `ATTRIBUTION.md` names this file
because a fresh clone has to be able to read the terms without the vendored pull.

Upstream: https://github.com/wowdev/wow-listfile (`community-listfile.csv`, a release asset of that
repository). On 2026-12-04 the repository published no licence file and GitHub reported none, so no
terms are assumed from it.

## What we carry

`data/road-texture-paths.csv` in the Polestar checkout, beside `data/road-textures.json`: 98 `fdid;path`
lines derived on 2026-12-04 from that community listfile release, holding every fileDataID whose
path is one of the 49 textures the allowlist names. Those paths are what the roads layer matches to
recognise a texture.

The community CSV itself is no longer carried here and is no longer downloaded by `forge`.

## What reads it

`road_paths()` in `rust/crates/forge/src/cli/nav.rs` hands the committed file to
`forge_navbuild::roads::build_roads`.

Regenerating `data/road-textures.json` (`forge nav layers roads --allowlist`) needs the community
listfile, and asks for it explicitly: `--listfile <community-listfile.csv>`, a file the maintainer
downloads. Nothing in the tree fetches it.

## Why this is not a licence claim

Upstream publishes no terms, so none are invented. A fileDataID and the name the community gives it
are facts; we keep the 98 the committed allowlist needs and nothing else.
