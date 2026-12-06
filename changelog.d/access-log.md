### Added

- **A visit produces a signal.** `:8080` serves `origin/main` and now writes one JSON line per request — route, query digest, status, duration, bytes, served sha and visitor — to `~/.hermes/state/notthott/access.jsonl`, rotating at 5 MB. The owner is the only visitor there, so his usage is the highest-signal corpus the loop can read: a route he reached and the status he got are things a rule can be written against, and the served sha lets a finding say which build he was looking at.
