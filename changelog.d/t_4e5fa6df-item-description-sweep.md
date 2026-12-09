### Fixed

- `testing/site_gates.py` `item-description`: the live sweep compared stored bytes against the page, but the view's prose cleaner documentedly rewrites descriptions (colour codes, control characters, whitespace folding, article agreement, unresolved placeholders drawn as not-recorded phrases); 83 of 4,875 correctly-rendered sentences read as drops, the release-candidate packet's one red. The sweep now asserts the Description block is present and every four-word fragment of the stored sentence, markup and placeholders removed, reaches the page.
