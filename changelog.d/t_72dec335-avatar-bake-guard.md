### Fixed

- The avatar bake no longer dies `KeyError` on the first selected member whose
  look resolves. The removal loop indexed a report line that only exists after
  rendering; it now treats an absent line as "nothing to remove", and a new
  `avatar-bake-renders` case draws a resolving member at both sizes, verifies
  the report, and requires the pre-fix line to die on the same member.
