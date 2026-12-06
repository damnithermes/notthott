### Fixed

- **The lander waited 200 s for a pipeline that takes 2 m 40 s.** Three PRs were refused while healthy on 2026-12-05 (`#154`, `#160`, `#166`) and `#166` merged on the very next invocation with no change to the branch. The budget is now 360 s, sized from three measured green runs rather than from the ~25 s figure the constant was written against.
