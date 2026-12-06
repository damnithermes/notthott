### Fixed

- **Avatars: a drawn geoset set is closed under adjacency.** A render no longer
  draws a sleeve, a boot, a chest shell or the hands with the body under it
  suppressed: the resolver adds the joined geoset groups (`avatar_armour.close`)
  and the renderer refuses a set that is still open (`geoset-open`) or draws two
  variants of one group (`geoset-doubled`), naming the fault instead of shipping a
  floating part. Garment pages composite `over` the body page rather than
  replacing it, every render's report line records the ids it drew, and
  `testing/avatar_geoset.py` gates both faults over the committed bake report.
