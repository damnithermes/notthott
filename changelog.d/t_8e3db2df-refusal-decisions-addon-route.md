### Fixed

- `lab/chat/question-corpus/refusal-decisions.md` said of `/addon` that "the site has no route and no link" — true when the decision was written, false since the manifest row `addon-install` shipped (`wow-site/server.py` serving `wow-site/view.py` `addon_install()`). The cell now says the route shipped and names the row, and the claims baseline drops row `77ea0f96b40c` with it (35 → 34 findings).
