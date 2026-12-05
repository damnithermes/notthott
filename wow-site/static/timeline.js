/* The patch timeline's scroll enhancement.

   It changes two things and nothing else: `--near` on each node (which the
   stylesheet uses to dim the ones far from the middle of the frame) and the
   sticky readout's text. It never adds, removes or hides a row — the server
   rendered every row and every card, and the gate checks that with the script
   never run. A browser that ignores this file still has the whole page.

   `prefers-reduced-motion` turns the dimming off: the readout may still follow
   the frame, because a label moving is not motion a reader asked to stop. */
(() => {
  const root = document.querySelector('[data-timeline]');
  if (!root) return;

  const nodes = [...root.querySelectorAll('[data-timeline-node]')];
  if (!nodes.length) return;

  const version = root.querySelector('[data-timeline-version]');
  const meta = root.querySelector('[data-timeline-meta]');
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const readout = (node) => {
    if (!version || !meta) return;
    version.textContent = node.dataset.version || node.dataset.when.split(' · ')[0];
    const bits = [];
    if (node.dataset.build) bits.push(`build ${node.dataset.build}`);
    if (node.dataset.stamp) bits.push(`export fetched ${node.dataset.stamp}`);
    meta.textContent = bits.join(' · ');
  };

  let current = null;

  const frame = () => {
    const middle = window.innerHeight / 2;
    let best = null;
    let bestDistance = Infinity;
    for (const node of nodes) {
      const box = node.getBoundingClientRect();
      const distance = Math.abs(box.top + box.height / 2 - middle);
      if (!reduced) {
        const near = Math.max(0, Math.min(1, 1 - distance / (window.innerHeight * 0.85)));
        node.style.setProperty('--near', near.toFixed(3));
      }
      if (distance < bestDistance) {
        bestDistance = distance;
        best = node;
      }
    }
    if (!best) return;
    for (const node of nodes) node.classList.toggle('timeline__node--on', node === best);
    if (best !== current) {
      current = best;
      readout(best);
    }
  };

  let queued = false;
  const onScroll = () => {
    if (queued) return;
    queued = true;
    window.requestAnimationFrame(() => {
      queued = false;
      frame();
    });
  };

  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onScroll);
  frame();
})();
