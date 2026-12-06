#!/usr/bin/env node
/* render_object.js — one M2 (item or creature) -> one square PNG, offline.
 *
 *   node render_object.js job.json
 *
 * The rasteriser is the avatar pipeline's own `render_bust.js` (see
 * wow-sync/router/recipes/character-avatars.md and t_f964acc7's verdict). This
 * file adds only what an item or a creature needs and a bust does not:
 *
 *   - framing. `draw()` anchors the portrait on a head shell in geoset range
 *     32xx, which no item and few creatures carry, so it falls back to the whole
 *     mesh and pins the top of the model to the top of the frame. An object is
 *     framed on its own camera-space extent instead, then trimmed and squared
 *     by the caller (`spike.py`), so a sword's long axis and a kobold's height
 *     land in the same 1:1 box.
 *   - texture binding by the model's own TXID chunk. `draw()` takes
 *     `surfaces: {slot: {fdid|blp}}`; a slot whose TXID is 0 is filled by the
 *     client at load time from ItemDisplayInfo/CreatureDisplayInfo, and the
 *     caller passes that file as an explicit slot.
 *
 * Deterministic: no clock, no randomness, fixed light. Same inputs, same bytes.
 */
'use strict';

const fs = require('fs');
const path = require('path');

const REPO = path.resolve(__dirname, '..', '..');
const RENDERER = process.env.NOTTHOTT_RENDER_BUST
  || path.join(REPO, 'wow-sync', 'router', 'scripts', 'avatars', 'render_bust.js');
const { loadModel, draw, triangles } = require(RENDERER);

const jobAt = process.argv.indexOf('--job');
const job = JSON.parse(fs.readFileSync(jobAt < 0 ? process.argv[2] : process.argv[jobAt + 1], 'utf8'));

// The camera basis, copied from render_bust.js `basis()` so the frame is
// measured in the same space the rasteriser projects into.
function basis(yaw, pitch) {
  const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
  const d = [cy * cp, sy * cp, sp];
  const right = [-sy, cy, 0];
  const up = [-d[2] * cy, -d[2] * sy, d[0] * cy + d[1] * sy];
  return { d, right, up };
}

function cameraExtent(mesh, yaw, pitch) {
  const { right, up } = basis(yaw, pitch);
  let rlo = Infinity, rhi = -Infinity, ulo = Infinity, uhi = -Infinity;
  for (let v = 0; v < mesh.count; v++) {
    const x = mesh.pos[v * 3], y = mesh.pos[v * 3 + 1], z = mesh.pos[v * 3 + 2];
    const r = x * right[0] + y * right[1] + z * right[2];
    const u = x * up[0] + y * up[1] + z * up[2];
    if (r < rlo) rlo = r; if (r > rhi) rhi = r;
    if (u < ulo) ulo = u; if (u > uhi) uhi = u;
  }
  return { width: rhi - rlo, height: uhi - ulo };
}

const mesh = loadModel(job.m2, job.skin);
const yaw = (job.yaw === undefined ? -75 : job.yaw) * Math.PI / 180;
const pitch = (job.pitch === undefined ? 12 : job.pitch) * Math.PI / 180;
const margin = job.margin === undefined ? 0.06 : job.margin;
const extent = cameraExtent(mesh, yaw, pitch);
const side = Math.max(extent.width, extent.height) / (1 - 2 * margin);
// portraitFrame() clamps head_fraction to [0.2, 0.95]; a model whose long axis
// is more than 5x its short one needs a bigger canvas, not a clipped frame.
const headFraction = Math.max(0.2, Math.min(0.95, extent.height / side));

const out = draw({
  ...job,
  head_fraction: headFraction,
  size: job.size || 512,
}, mesh);
fs.writeFileSync(job.out, out.png);
console.log(JSON.stringify({
  out: job.out, m2: job.m2, skin: job.skin,
  vertices: mesh.count, triangles: out.tris, surfaces: out.surfaces,
  camera: { yaw_deg: job.yaw, pitch_deg: job.pitch, margin, head_fraction: +headFraction.toFixed(4) },
  extent: { width: +extent.width.toFixed(4), height: +extent.height.toFixed(4) },
  size: job.size || 512,
}));
