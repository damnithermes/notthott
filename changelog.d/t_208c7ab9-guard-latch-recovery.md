### Fixed

- The trust-root gatekeeper no longer leaves a halt in place after the condition
  it named has cleared. A guard run that reaches `intact`, `pinned` or
  `refreshed` removes a latch an earlier refusal wrote and records the code it
  superseded in the audit chain; a run that still refuses keeps its latch, so
  fail-closed behaviour is unchanged. One transient refusal had frozen landing
  since 07:45Z while three later runs verified the tree intact.
