#!/usr/bin/env node
/* render_bust.js — one character M2 + its SKIN + its textures -> a bust PNG.
 *
 * Orthographic, z-buffered, no culling: the depth test settles front and back
 * faces without caring which way a triangle winds, so a badly wound model still
 * renders solid. Deterministic — the same inputs give the same bytes, which is
 * what lets a rebuild be a hash comparison instead of a judgement call.
 *
 * Geometry. Legion+ models keep their vertices in the MD21 chunk and their LOD
 * in a separate SKIN file whose `vertices` table is an indirection:
 *
 *     model.vertices[ skin.vertices[ skin.indices[ i ] ] ]
 *
 * Reading `skin.indices` as a vertex index directly scrambles the surface into a
 * blob while every individual triangle still looks sane, which is a nasty way to
 * waste an afternoon. The indirection is always applied here.
 *
 * Textures. A character M2 does not have "one atlas". Its texture records name
 * 11 slots and every batch picks one by index; the slots are filled per look,
 * because the client composites a character's face and hair into page textures
 * before the model samples them. That is what a `surface` in the job spec
 * describes: either one BLP, or a page built by painting layer BLPs into a
 * canvas the model's own UVs already address (see `buildPage`). Binding one
 * texture for the whole mesh is what drew every haircut at once with no face.
 *
 * Geosets. An HD character M2 contains every customisation variant as its own
 * skin section: 26 hair styles, seven beards, four ear shapes, four face shapes.
 * `geosets` in the spec is the selection — the M2 section ids that are actually
 * this character. Omitted means every section, which is the pile of haircuts.
 *
 * Framing. The bust is found from the body's own width profile (`bustFrame`), so
 * a tauren's horns and a gnome's ears each frame themselves.
 *
 * Usage:
 *   node render_bust.js --m2 a.m2 --skin a.skin --atlas body.blp --out b.png
 *                       [--size 88] [--yaw -14] [--pitch 6] [--head-fraction 0.42]
 *   node render_bust.js --job job.json
 */
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');

const FORMAT = process.env.WOWSER_FORMAT
  || path.resolve(__dirname, '..', 'icons', 'node_modules', '@wowserhq', 'format');
// `--self-test` exercises the camera maths only and must run in a bare checkout:
// the renderer's node_modules are a devDependency CI installs, and a gate that
// cannot run where the change is reviewed answers nothing.
const SELF_TEST = process.argv.includes('--self-test');
const { M2Model, M2SkinProfile, Blp, BLP_IMAGE_FORMAT } = SELF_TEST ? {} : require(FORMAT);

const VSTRIDE = 48; // pos(3f) boneWeights(4B) boneIndices(4B) normal(3f) uv(2f) uv2(2f)
const HEAD_GEOSETS = new Set([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17]);

// M2 material blend modes (M2_MATERIAL_BLEND in @wowserhq/format).
const BLEND = { OPAQUE: 0, ALPHA_KEY: 1, ALPHA: 2, NO_ALPHA_ADD: 3, ADD: 4, MOD: 5, MOD2X: 6 };

// The eyeballs are a sphere inside a head whose every selectable face shape ships
// the same closed lid: measured, the lid's surface sits ~2 mm proud of the
// eyeball's front, and no page in the chain carries a hole for it, so binding the
// atlas still draws a shut eye. The client paints the eye material over the lid;
// the same thing here is a depth bias on the eye slot alone. 4 mm clears that
// gap; 15 mm read googly in the experiment, so keep it well under an eyeball.
const EYE_DEPTH_BIAS = 0.004;

// ---------------------------------------------------------------- PNG

function crc32(buf) {
  let table = crc32.table;
  if (!table) {
    table = crc32.table = new Int32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      table[n] = c;
    }
  }
  let c = -1;
  for (let i = 0; i < buf.length; i++) c = table[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  return (c ^ -1) >>> 0;
}

function pngChunk(kind, payload) {
  const head = Buffer.alloc(8);
  head.writeUInt32BE(payload.length, 0);
  head.write(kind, 4, 'latin1');
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(Buffer.concat([Buffer.from(kind, 'latin1'), payload])), 0);
  return Buffer.concat([head, payload, crc]);
}

function encodePng(width, height, rgba) {
  const stride = width * 4;
  const raw = Buffer.alloc(height * (stride + 1));
  for (let y = 0; y < height; y++) {
    raw[y * (stride + 1)] = 0;
    rgba.copy(raw, y * (stride + 1) + 1, y * stride, (y + 1) * stride);
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; ihdr[9] = 6; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    pngChunk('IHDR', ihdr),
    pngChunk('IDAT', zlib.deflateSync(raw, { level: 9 })),
    pngChunk('IEND', Buffer.alloc(0)),
  ]);
}

// ---------------------------------------------------------------- images

/** A BLP -> {width, height, rgba} with the first mip only. */
function loadBlp(blpPath) {
  const blp = new Blp();
  blp.load(fs.readFileSync(blpPath));
  // Without an explicit output format getImage hands back the stored compressed
  // bytes (these pages are DXT1/DXT5), so ask for the one whose bytes are
  // already RGBA.
  const image = blp.getImage(0, BLP_IMAGE_FORMAT.IMAGE_ABGR8888);
  const { width, height } = image;
  const data = image.data;
  if (data.length !== width * height * 4) {
    throw new Error(`blp gave ${data.length} bytes for ${width}x${height}`);
  }
  return { width, height, rgba: Buffer.from(data.buffer, data.byteOffset, data.length) };
}

// Kept under the old name: a job with one atlas is still one image.
const loadAtlas = loadBlp;

/** One block of a page: a whole image (or a sub-rect of it) scaled into a rect. */
function blit(dst, dstW, dstH, src, rect, blend, srcRect) {
  const [rx, ry, rw, rh] = rect || [0, 0, dstW, dstH];
  const [sx0, sy0, sw, sh] = srcRect || [0, 0, src.width, src.height];
  const x0 = Math.max(0, Math.round(rx));
  const y0 = Math.max(0, Math.round(ry));
  const x1 = Math.min(dstW, Math.round(rx + rw));
  const y1 = Math.min(dstH, Math.round(ry + rh));
  for (let y = y0; y < y1; y++) {
    // Nearest neighbour on purpose: a resample filter would make the output
    // depend on floating-point rounding two runs could disagree about.
    const sy = Math.min(sy0 + sh - 1, sy0 + Math.min(sh - 1, Math.floor(((y - ry) / rh) * sh)));
    for (let x = x0; x < x1; x++) {
      const sx = Math.min(sx0 + sw - 1, sx0 + Math.min(sw - 1, Math.floor(((x - rx) / rw) * sw)));
      const s = (sy * src.width + sx) * 4;
      const d = (y * dstW + x) * 4;
      const sa = src.rgba[s + 3];
      if (blend === 'copy' || sa === 255) {
        dst[d] = src.rgba[s]; dst[d + 1] = src.rgba[s + 1];
        dst[d + 2] = src.rgba[s + 2]; dst[d + 3] = sa;
        continue;
      }
      if (sa === 0) continue;
      const a = sa / 255;
      const keep = (dst[d + 3] / 255) * (1 - a);
      const outA = a + keep;
      dst[d] = (src.rgba[s] * a + dst[d] * keep) / outA;
      dst[d + 1] = (src.rgba[s + 1] * a + dst[d + 1] * keep) / outA;
      dst[d + 2] = (src.rgba[s + 2] * a + dst[d + 2] * keep) / outA;
      dst[d + 3] = outA * 255;
    }
  }
}

/**
 * A page texture: a canvas the model's UVs already address, filled by painting
 * the look's layer BLPs into it in order.
 *
 * The client works this way and the model hides it well: `humanmalefaceupper00`
 * is not "the head", it is the head-shaped region of a 512x512 page that the
 * head's own UVs point at, and that page is the right half of the body atlas.
 * Compositing it into the atlas is the difference between a face and an open
 * skull — the geometry is identical either way.
 */
function buildPage(spec, resolve) {
  const [width, height] = spec.page;
  const rgba = Buffer.alloc(width * height * 4);
  for (const layer of spec.layers || []) {
    const src = resolve(layer.source || layer);
    if (!src) throw new Error('a page layer resolved to nothing');
    blit(rgba, width, height, src, layer.rect, layer.blend || 'over', layer.srcRect);
  }
  return { width, height, rgba };
}

/** A surface spec -> image. `blp` is one file; `page` is a composite. */
function resolveSurface(spec, ctx) {
  if (!spec) return null;
  if (spec.blp) return loadBlp(ctx.resolvePath ? ctx.resolvePath(spec.blp) : spec.blp);
  if (spec.fdid) {
    const file = ctx.blpFor ? ctx.blpFor(spec.fdid) : null;
    if (!file) throw new Error(`no .blp for fileDataID ${spec.fdid}`);
    return loadBlp(file);
  }
  if (spec.page) {
    const key = JSON.stringify(spec);
    if (ctx.cache.has(key)) return ctx.cache.get(key);
    const page = buildPage(spec, (s) => resolveSurface(s, ctx));
    ctx.cache.set(key, page);
    return page;
  }
  return null;
}

// ---------------------------------------------------------------- geometry

function findChunk(bytes, tag) {
  // The trailing chunk region is not reliably contiguous, so scan for the tag
  // rather than walking a chain that breaks on the first unknown block.
  const from = Math.max(0, bytes.length - 4 * 1024 * 1024);
  const at = bytes.indexOf(tag, from);
  if (at < 0) return null;
  const count = bytes.readUInt32LE(at + 4);
  if (at + 8 + count * 4 > bytes.length) return null;
  const out = [];
  for (let i = 0; i < count; i++) out.push(bytes.readUInt32LE(at + 8 + i * 4));
  return out;
}

/**
 * Texture slot -> fileDataID, from the model's own TXID chunk.
 *
 * The header after the tag carries the byte length of the id array rather than
 * the number of ids — 44 for the eleven slots on every character model in this
 * build — so the model's own texture count is what bounds the read. An id of 0
 * means the client fills that slot from the character's customisation at load
 * time, which is exactly the slot a job's `surfaces` entry replaces.
 */
function txidOf(bytes, textureCount) {
  const len = bytes.readUInt32LE(4);
  const tail = bytes.subarray(8 + len);
  const at = tail.indexOf('TXID');
  if (at < 0) return [];
  const declared = tail.readUInt32LE(at + 4);
  const fits = Math.floor((tail.length - (at + 8)) / 4);
  const n = Math.min(fits, declared, textureCount);
  const ids = [];
  for (let i = 0; i < n; i++) ids.push(tail.readUInt32LE(at + 8 + i * 4));
  return ids;
}

function loadModel(m2Path, skinPath) {
  const bytes = fs.readFileSync(m2Path);
  if (bytes.toString('latin1', 0, 4) !== 'MD21') {
    throw new Error('not an MD21 model');
  }
  const len = bytes.readUInt32LE(4);
  const payload = bytes.subarray(8, 8 + len);
  const model = new M2Model();
  model.load(payload.buffer.slice(payload.byteOffset, payload.byteOffset + payload.byteLength));

  const skin = new M2SkinProfile(model);
  const sb = fs.readFileSync(skinPath);
  skin.load(sb.buffer.slice(sb.byteOffset, sb.byteOffset + sb.byteLength));

  const floats = new Float32Array(model.vertices);
  const count = model.vertices.byteLength / VSTRIDE;
  const pos = new Float32Array(count * 3);
  const uv = new Float32Array(count * 2);
  const nrm = new Float32Array(count * 3);
  for (let v = 0; v < count; v++) {
    const o = v * (VSTRIDE / 4);
    pos[v * 3] = floats[o];
    pos[v * 3 + 1] = floats[o + 1];
    pos[v * 3 + 2] = floats[o + 2];
    nrm[v * 3] = floats[o + 5];
    nrm[v * 3 + 1] = floats[o + 6];
    nrm[v * 3 + 2] = floats[o + 7];
    uv[v * 2] = floats[o + 8];
    uv[v * 2 + 1] = floats[o + 9];
  }

  const lookup = skin.vertices;
  const indices = skin.indices;
  // A geoset id is not unique: one hair style is several skin sections that
  // share an id and differ in both index range and texture slot (a ponytail can
  // be one hair-textured piece plus one skin-textured base). Key by the section's
  // position, never by its id, or the pieces collapse into one and every batch
  // redraws the whole geoset.
  const sections = skin.skinSections.map((s, index) => ({
    index, id: s.id, indexStart: s.indexStart, indexCount: s.indexCount,
  }));

  // Batches belong to one section instance and carry that section's index range.
  // Drawing a batch over the whole geoset is how a ponytail painted itself with
  // the body atlas: two batches, two slots, both covering every triangle.
  const slots = model.textures.map((t) => t.component);
  const batches = new Map();
  for (const b of skin.batches) {
    const index = b.skinSection ? skin.skinSections.indexOf(b.skinSection) : -1;
    if (index < 0) continue;
    if (!batches.has(index)) batches.set(index, []);
    batches.get(index).push({
      layer: b.layer,
      priorityPlane: b.priorityPlane,
      blend: b.material ? b.material.blend : 0,
      materialFlags: b.material ? b.material.flags : 0,
      slot: b.textures.length ? model.textures.indexOf(b.textures[0]) : -1,
      indexStart: b.skinSection.indexStart,
      indexCount: b.skinSection.indexCount,
    });
  }

  const textureCount = model.textures.length;
  return {
    pos, uv, nrm, count, lookup, indices, sections, batches, slots, textureCount,
    txids: txidOf(bytes, textureCount),
    // Which slot is the body and which is hair: the model's own texture types.
    skinSlot: slots.indexOf(1),
    hairSlot: slots.indexOf(6),
    // The eye material's slot. `ChrModelTextureLayer` maps target 25 to texture
    // type 19 on every layout, and the eyeball section is the one bound to it.
    eyeSlot: slots.indexOf(19),
  };
}

function triangles(mesh, sections) {
  const tris = [];
  for (const sec of sections) {
    const end = Math.min(sec.indexStart + sec.indexCount, mesh.indices.length);
    for (let i = sec.indexStart; i + 2 < end; i += 3) {
      const a = mesh.lookup[mesh.indices[i]];
      const b = mesh.lookup[mesh.indices[i + 1]];
      const c = mesh.lookup[mesh.indices[i + 2]];
      if (a >= mesh.count || b >= mesh.count || c >= mesh.count) continue;
      // [vertex a, b, c, geoset id, absolute index, section instance]
      tris.push([a, b, c, sec.id, i, sec.index]);
    }
  }
  return tris;
}

function zSpan(mesh, tris) {
  let lo = Infinity, hi = -Infinity;
  for (const t of tris) {
    for (let k = 0; k < 3; k++) {
      const z = mesh.pos[t[k] * 3 + 2];
      if (z < lo) lo = z;
      if (z > hi) hi = z;
    }
  }
  return [lo, hi];
}

/** The head band in Z, from the head's own geosets; body top as a fallback. */
function headBand(mesh, tris) {
  const head = tris.filter((t) => HEAD_GEOSETS.has(t[3]));
  if (head.length > 40) return zSpan(mesh, head);
  const [lo, hi] = zSpan(mesh, tris);
  return [hi - (hi - lo) * 0.18, hi];
}

/**
 * The bust's frame in model space, anchored on the head shell.
 *
 * Geoset ids do not mean the same thing on every model — 1..17 are the whole
 * head on a Classic human and only the muzzle on an HD tauren — so the head is
 * found by the one thing every HD character carries: a closed head/face shell
 * in the 32xx range (type 32). The frame is a fixed number of head heights
 * tall, which keeps a gnome and a tauren on the same portrait camera instead of
 * letting the body's width profile decide, which put the camera on a chest, the
 * crown or the waist depending on the race's stance.
 */
function bustFrame(mesh, tris, opts) {
  const span = (subset) => {
    let lo = Infinity, hi = -Infinity;
    for (const t of subset) {
      for (let k = 0; k < 3; k++) {
        const z = mesh.pos[t[k] * 3 + 2];
        if (z < lo) lo = z;
        if (z > hi) hi = z;
      }
    }
    return [lo, hi];
  };
  const shell = tris.filter((t) => t[3] >= 3200 && t[3] < 3300);
  const [headLo, headHi] = shell.length > 40 ? span(shell) : span(tris);
  const headH = Math.max(headHi - headLo, 1e-4);
  // Tall hair (a troll's mohawk) may crown the shell; let a little of it in, but
  // not so much that the face slides to the bottom of the frame.
  const hair = tris.filter((t) => t[3] > 0 && t[3] < 100);
  const hairHi = hair.length ? span(hair)[1] : headHi;
  const topPad = Math.min(Math.max(0.08 * headH, hairHi - headHi), 0.35 * headH);
  // The crop is as tall as the portrait it feeds: head at `head_fraction` of the
  // frame, so a wide chest-and-shoulders frame does not get its chest cut off
  // before it reaches the rasteriser.
  const frac = (opts && opts.headFraction) || 0.42;
  const side = headH / frac;
  const zTop = headHi + topPad;
  return { zTop, zBottom: zTop - side, side, cx: 0, cy: zTop - side / 2 };
}
/** Triangles with any vertex above the frame's floor: everything else is legs. */
function bustTriangles(mesh, tris, frame) {
  const floor = frame ? frame.zBottom - frame.side * 0.15 : -Infinity;
  return tris.filter((t) => {
    for (let k = 0; k < 3; k++) if (mesh.pos[t[k] * 3 + 2] >= floor) return true;
    return false;
  });
}

// ---------------------------------------------------------------- camera

function basis(yaw, pitch) {
  const cy = Math.cos(yaw), sy = Math.sin(yaw);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  const d = [cy * cp, sy * cp, sp];           // model -> camera
  const right = [-sy, cy, 0];
  const up = [
    -d[2] * cy,
    -d[2] * sy,
    d[0] * cy + d[1] * sy,
  ];
  return { d, right, up };
}

/**
 * Tri-depth-first draw list: every opaque (and alpha-keyed) run before any
 * blended one, so a glass layer can never occlude the surface behind it by
 * writing a depth it does not own.
 */
function drawList(mesh, tris) {
  const bySection = new Map();
  const order = [];
  for (const t of tris) {
    const section = t[5];
    if (!bySection.has(section)) { bySection.set(section, []); order.push(section); }
    bySection.get(section).push(t);
  }
  const opaque = [], blended = [];
  for (const section of order) {
    const all = bySection.get(section);
    const runs = (mesh.batches.get(section)
      || [{ layer: 0, priorityPlane: 0, blend: 0, slot: -1, indexStart: null, indexCount: null }])
      .slice().sort((a, b) => (a.priorityPlane - b.priorityPlane) || (a.layer - b.layer));
    runs.forEach((batch, i) => {
      // A batch owns one index range of its section, not the whole geoset. When
      // it does not declare one (a section the batch table never names), fall
      // back to the section's every triangle.
      const subset = batch.indexStart === null || batch.indexStart === undefined
        ? all
        : all.filter((t) => t[4] >= batch.indexStart
                        && t[4] < batch.indexStart + batch.indexCount);
      if (!subset.length) return;
      const keyed = batch.blend === BLEND.OPAQUE || batch.blend === BLEND.ALPHA_KEY;
      (keyed || i === 0 ? opaque : blended).push({ batch, tris: subset });
    });
  }
  return opaque.concat(blended);
}

/**
 * The portrait camera: where the frame sits and how wide it is.
 *
 * Anchored on the head shell's crown in *camera* space, not on the model's
 * silhouette. Those differ by exactly the horns, mohawks and ears that sit above
 * a head, and framing on the silhouette let every race pick its own camera:
 * measured over the 100-member cast, the top of the figure landed anywhere from
 * row 2 to row 25 of an 88px frame, tauren at the bottom of that range. A fixed
 * allowance above the shell keeps every face the same size in the same place;
 * hair taller than the allowance leaves the frame instead of moving it.
 *
 * `head_fraction` is the head's share of the frame's height and `margin` the
 * free space above the shell's crown, both as fractions of the frame. The house
 * standard is 0.42 with 0.10 for a head-and-shoulders crop; a look with a
 * garment bound widens to 0.5 and cuts through the upper chest, which is the
 * composition Blizzard's own `-avatar.jpg` uses.
 */
function portraitFrame(mesh, tris, axes, opts) {
  const { right, up } = axes;
  const shell = tris.filter((t) => t[3] >= 3200 && t[3] < 3300);
  const use = shell.length > 40 ? shell : tris;
  let ulo = Infinity, uhi = -Infinity, rlo = Infinity, rhi = -Infinity;
  for (const t of use) {
    for (let k = 0; k < 3; k++) {
      const v = t[k], x = mesh.pos[v * 3], y = mesh.pos[v * 3 + 1], z = mesh.pos[v * 3 + 2];
      const u = x * up[0] + y * up[1] + z * up[2];
      const r = x * right[0] + y * right[1] + z * right[2];
      if (u < ulo) ulo = u;
      if (u > uhi) uhi = u;
      if (r < rlo) rlo = r;
      if (r > rhi) rhi = r;
    }
  }
  const headH = Math.max(uhi - ulo, 1e-4);
  const frac = Math.min(Math.max(opts && opts.headFraction === undefined ? 0.42 : opts.headFraction, 0.2), 0.95);
  const margin = Math.max(opts && opts.margin === undefined ? 0.10 : opts.margin, 0);
  const side = headH / frac;
  return {
    side, cx: (rlo + rhi) / 2, cy: uhi + margin * side - side / 2,
    headH, frac, margin, crown: uhi,
  };
}

function render(mesh, tris, surfaces, opts) {
  const { width, height, yaw, pitch } = opts;
  const gamma = opts.gamma === undefined ? 1 : opts.gamma;
  let gammaLut = null;
  if (gamma !== 1) {
    // The client's darkest coats (a tauren's black fur) are painted far darker
    // than the game ever displays them; a gamma lift on the final texel keeps
    // the brow and muzzle alive at 44 px without touching the geometry.
    gammaLut = new Uint8Array(256);
    for (let i = 0; i < 256; i++) gammaLut[i] = Math.min(255, Math.round(255 * Math.pow(i / 255, gamma)));
  }
  const { d, right, up } = basis(yaw, pitch);
  const project = (v) => {
    const x = mesh.pos[v * 3], y = mesh.pos[v * 3 + 1], z = mesh.pos[v * 3 + 2];
    return [
      x * right[0] + y * right[1] + z * right[2],
      x * up[0] + y * up[1] + z * up[2],
      x * d[0] + y * d[1] + z * d[2],
    ];
  };

  // Frame from the body's own shape (bustFrame) for the leg crop, but frame the
  // portrait in *camera* space. A model-space z span is the screen's vertical
  // only when the camera has no pitch; an undead male rests with his face to
  // the floor, and tilting the camera to find it walked the head out of a
  // z-anchored frame.
  const frame = opts.frame || bustFrame(mesh, tris);
  const view = portraitFrame(mesh, tris, { right, up }, opts);
  const proj = new Float32Array(mesh.count * 3);
  const seen = new Uint8Array(mesh.count);
  for (const t of tris) {
    for (let k = 0; k < 3; k++) {
      const v = t[k];
      if (seen[v]) continue;
      seen[v] = 1;
      const p = project(v);
      proj[v * 3] = p[0]; proj[v * 3 + 1] = p[1]; proj[v * 3 + 2] = p[2];
    }
  }
  const scale = width / view.side;
  const tx = (x) => (x - view.cx) * scale + width / 2;
  const ty = (y) => height / 2 - (y - view.cy) * scale;

  const zbuf = new Float32Array(width * height).fill(-Infinity);
  const out = Buffer.alloc(width * height * 4);
  const light = [0.35, -0.55, 0.75];
  const own = surfaces.get('*') || null;

  for (const run of drawList(mesh, tris)) {
    const image = surfaces.get(run.batch.slot) || own;
    if (!image) continue;
    const eyeRun = mesh.eyeSlot >= 0 && run.batch.slot === mesh.eyeSlot;
    const bias = eyeRun ? EYE_DEPTH_BIAS : 0;
    const blend = run.batch.blend;
    const writesDepth = blend === BLEND.OPAQUE || blend === BLEND.ALPHA_KEY;
    const aw = image.width, ah = image.height, adata = image.rgba;

    for (const t of run.tris) {
      const a = t[0], b = t[1], c = t[2];
      const pa = [tx(proj[a * 3]), ty(proj[a * 3 + 1]), proj[a * 3 + 2]];
      const pb = [tx(proj[b * 3]), ty(proj[b * 3 + 1]), proj[b * 3 + 2]];
      const pc = [tx(proj[c * 3]), ty(proj[c * 3 + 1]), proj[c * 3 + 2]];

      // Vertex normals, interpolated: a face shaded from face normals is a
      // shattered mosaic of flat facets, and the face texture is already painted
      // with its own lighting.
      const na = a * 3, nb = b * 3, nc = c * 3;
      let nx = 0, ny = 0, nz = 0, shade = 1;

      const area = (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0]);
      if (Math.abs(area) < 1e-9) continue;
      const minX = Math.max(0, Math.floor(Math.min(pa[0], pb[0], pc[0])));
      const maxX = Math.min(width - 1, Math.ceil(Math.max(pa[0], pb[0], pc[0])));
      const minY = Math.max(0, Math.floor(Math.min(pa[1], pb[1], pc[1])));
      const maxY = Math.min(height - 1, Math.ceil(Math.max(pa[1], pb[1], pc[1])));
      if (minX > maxX || minY > maxY) continue;

      const ua = mesh.uv[a * 2], va = mesh.uv[a * 2 + 1];
      const ub = mesh.uv[b * 2], vb = mesh.uv[b * 2 + 1];
      const uc = mesh.uv[c * 2], vc = mesh.uv[c * 2 + 1];

      for (let y = minY; y <= maxY; y++) {
        for (let x = minX; x <= maxX; x++) {
          const px = x + 0.5, py = y + 0.5;
          const wb = ((px - pa[0]) * (pc[1] - pa[1]) - (py - pa[1]) * (pc[0] - pa[0])) / area;
          const wc = ((pb[0] - pa[0]) * (py - pa[1]) - (pb[1] - pa[1]) * (px - pa[0])) / area;
          const wa = 1 - wb - wc;
          if (wa < 0 || wb < 0 || wc < 0) continue;
          const nxv = wa * mesh.nrm[na] + wb * mesh.nrm[nb] + wc * mesh.nrm[nc];
          const nyv = wa * mesh.nrm[na + 1] + wb * mesh.nrm[nb + 1] + wc * mesh.nrm[nc + 1];
          const nzv = wa * mesh.nrm[na + 2] + wb * mesh.nrm[nb + 2] + wc * mesh.nrm[nc + 2];
          const nl = Math.hypot(nxv, nyv, nzv) || 1;
          const lit = Math.abs((nxv * light[0] + nyv * light[1] + nzv * light[2]) / nl);
          shade = 0.62 + 0.38 * lit;
          const depth = wa * pa[2] + wb * pb[2] + wc * pc[2];
          const idx = y * width + x;
          const covered = out[idx * 4 + 3] > 0 || zbuf[idx] > -Infinity;
          // A coplanar layer passes against the surface it decorates; anything
          // genuinely behind it does not. The eye slot carries the one offset:
          // its lid is 2 mm in front of an eyeball the client still draws over.
          if (writesDepth ? depth + bias <= zbuf[idx]
                          : (!covered || depth + bias < zbuf[idx] - 1e-3)) continue;

          // Interpolate UV and sample the page with wrap.
          const u = wa * ua + wb * ub + wc * uc;
          const v = wa * va + wb * vb + wc * vc;
          let su = Math.round(u * aw) % aw; if (su < 0) su += aw;
          let sv = Math.round(v * ah) % ah; if (sv < 0) sv += ah;
          const o = (sv * aw + su) * 4;
          let r = adata[o], g = adata[o + 1], bl = adata[o + 2];
          const alpha = adata[o + 3] / 255;
          // The eye decal is a lid-and-iris painted on a transparent page. The
          // client alpha-tests that material at 224/255 (M2/Rendering: alpha-key
          // is GREATEREQUAL against alphaRef), not at half, and that harder cut
          // is what keeps the bare sclera from reading as a pale ball. Every
          // other alpha-keyed material keeps the gentler cut so hair cards and
          // cape edges do not thin out.
          const alphaCut = eyeRun ? 224 / 255 : 0.5;
          if (blend === BLEND.ALPHA_KEY && alpha < alphaCut) continue;
          // An empty texel paints nothing at all, whatever the blend mode says:
          // a geoset sampling outside its island is a hole, not a black slab.
          // DXT leaves near-zero alpha texels with black RGB along a page's
          // island edge, and at nearest sampling those fringe the garment with
          // a dark outline; treat that residue as empty too.
          if (alpha < 0.02) continue;
          r = Math.min(255, r * shade);
          g = Math.min(255, g * shade);
          bl = Math.min(255, bl * shade);
          if (gammaLut) {
            r = gammaLut[Math.round(r)];
            g = gammaLut[Math.round(g)];
            bl = gammaLut[Math.round(bl)];
          }
          const p = idx * 4;
          if (writesDepth) zbuf[idx] = depth;

          const dstA = out[p + 3] / 255;
          let srcA = blend === BLEND.ALPHA ? alpha
            : (blend === BLEND.MOD || blend === BLEND.MOD2X) ? (dstA > 0 ? 1 : 0)
            : blend === BLEND.ADD || blend === BLEND.NO_ALPHA_ADD ? alpha
            : 1;
          if (blend === BLEND.MOD && dstA > 0) {
            r = (r / 255) * out[p]; g = (g / 255) * out[p + 1]; bl = (bl / 255) * out[p + 2];
          } else if (blend === BLEND.MOD2X && dstA > 0) {
            r = Math.min(255, 2 * r * out[p] / 255);
            g = Math.min(255, 2 * g * out[p + 1] / 255);
            bl = Math.min(255, 2 * bl * out[p + 2] / 255);
          }

          if (srcA >= 1) {
            out[p] = r; out[p + 1] = g; out[p + 2] = bl; out[p + 3] = 255;
          } else {
            const keep = dstA * (1 - srcA);
            const outA = srcA + keep;
            if (outA <= 0) continue;
            out[p] = (r * srcA + out[p] * keep) / outA;
            out[p + 1] = (g * srcA + out[p + 1] * keep) / outA;
            out[p + 2] = (bl * srcA + out[p + 2] * keep) / outA;
            out[p + 3] = outA * 255;
          }
        }
      }
    }
  }
  return encodePng(width, height, out);
}

// ---------------------------------------------------------------- CLI

function arg(name, fallback) {
  const i = process.argv.indexOf('--' + name);
  return i < 0 ? fallback : process.argv[i + 1];
}

function surfacesFor(job, ctx, mesh) {
  const surfaces = new Map();
  for (const [slot, spec] of Object.entries(job.surfaces || {})) {
    const image = resolveSurface(spec, ctx);
    if (!image) continue;
    // A job may name the page by what it is rather than by index: the slot a
    // texture type lands in moves between races (human hair is slot 1, undead
    // hair is slot 6), and a fixed index silently binds the wrong page.
    const named = slot === 'body' ? mesh.skinSlot : slot === 'hair' ? mesh.hairSlot
      : slot === 'eye' ? mesh.eyeSlot : Number(slot);
    if (named >= 0 && named !== null && !Number.isNaN(named)) surfaces.set(named, image);
  }
  return surfaces;
}

// Which groups a drawn group physically joins, in geoset-group numbers. The
// owner of this rule is `avatar_armour.joins`; this copy is the renderer's own
// refusal, because an open set has to be named at draw time rather than left for
// a later reader to notice. `job.arm_shell` is the one per-model fact the tables
// do not carry: the arm is group 4 on a tauren and the body group 0 on a human.
function joins(group, arm) {
  const out = [];
  if (group === 0 && arm) out.push(arm);   // the hands are the ends of the arm
  if (group === 5) out.push(0);            // a boot is the foot's own shell
  if (group === 8) out.push(arm);          // a sleeve is the arm's outer surface
  if (group === 10) out.push(22);          // a chest shell is the torso's own
  if (group === 13) out.push(11);          // a robe hangs off the leg
  return out.filter((need) => need !== group);
}

/**
 * Every way one drawn set contradicts the mesh, by fault name.
 *
 * `geoset-open` is a drawn group whose partner this model presents and the set
 * does not draw: the drawn part has no surface to join, so it floats. A join
 * whose partner the model does not have is vacuous, not a fault.
 */
function closureProblems(chosen, sections, arm) {
  const present = new Set(sections.map((s) => Math.floor(s.id / 100)));
  const groups = new Map();
  for (const s of chosen) {
    const group = Math.floor(s.id / 100);
    if (!groups.has(group)) groups.set(group, new Set());
    groups.get(group).add(s.id);
  }
  const problems = [];
  for (const [group, ids] of [...groups.entries()].sort((a, b) => a[0] - b[0])) {
    const unique = [...ids].sort((a, b) => a - b);
    if (unique.length > 1) {
      problems.push(`geoset-doubled: group ${group} draws variants ${unique.join(',')}`);
    }
    for (const need of joins(group, arm)) {
      if (groups.has(need) || !present.has(need)) continue;
      problems.push(`geoset-open: group ${group} (${unique[0]}) joins group ${need}, `
        + 'which this model has and the set does not draw');
    }
  }
  return problems;
}

function draw(job, mesh) {
  const ctx = { cache: new Map(), blpFor: job.blpFor || null };
  const surfaces = surfacesFor(job, ctx, mesh);
  // The bare torso is not a customisation choice, so a job never names it: an
  // HD character keeps it in geosets 22xx, separate from the sleeves and hands
  // in 0. Without them a bust has a hole between the neck and the arms.
  const torso = (s) => s.id >= 2200 && s.id < 2300;
  // No customisation option on this build selects the eyeballs: Eye Color is a
  // page and Eye Style is empty, so a job can never name their geoset and no
  // caller should have to remember it. The model itself says which sections are
  // the eyes — the ones bound to the eye texture type — and they are drawn only
  // when an eye page was actually bound, so a race without one is unaffected.
  const eye = (s) => surfaces.has(mesh.eyeSlot)
    && (mesh.batches.get(s.index) || []).some((b) => b.slot === mesh.eyeSlot);
  // Armour shells named as geoset-id ranges rather than ids: a chest is 10xx on
  // every race, and the exact section ids differ between builds.
  const ranges = job.geoset_ranges || [];
  const inRange = (id) => ranges.some(([lo, hi]) => id >= lo && id < hi);
  const wanted = job.geosets
    ? mesh.sections.filter((s) => job.geosets.includes(s.id) || torso(s) || eye(s) || inRange(s.id))
    : mesh.sections;
  // One variant per group. A group's numbers are alternatives -- `22**: torso
  // {1: regular, 2: armoured}`, `11**: pant doublet {2: skirt, 4: armoured}` --
  // and a range names the group, so every render drew 2201 and 2202 on top of
  // each other: two hollow shells, one inside the other. Keep the lowest id each
  // group presents, which is the base variant; a garment page is painted into
  // the component rects either way, so the variant's job is only the silhouette.
  const lowest = new Map();
  for (const s of wanted) {
    const group = Math.floor(s.id / 100);
    if (!lowest.has(group) || s.id < lowest.get(group)) lowest.set(group, s.id);
  }
  const chosen = wanted.filter((s) => s.id === lowest.get(Math.floor(s.id / 100)));
  const arm = job.arm_shell === undefined ? 0 : job.arm_shell;
  const open = closureProblems(chosen, mesh.sections, arm);
  if (open.length) throw new Error(open.join('; '));
  const all = triangles(mesh, chosen);
  const headFraction = job.head_fraction === undefined ? 0.42 : job.head_fraction;
  const frame = bustFrame(mesh, all, { hunched: !!job.hunched, headFraction });
  const bust = bustTriangles(mesh, all, frame);
  const size = job.size || 88;
  return {
    png: render(mesh, bust, surfaces, {
      width: size, height: size, frame,
      yaw: (job.yaw === undefined ? -14 : job.yaw) * Math.PI / 180,
      pitch: (job.pitch === undefined ? 5 : job.pitch) * Math.PI / 180,
      headFraction,
      margin: job.margin === undefined ? 0.10 : job.margin,
      gamma: job.gamma === undefined ? 1 : job.gamma,
    }),
    frame, tris: bust.length, surfaces: surfaces.size,
    drawn: [...new Set(chosen.map((s) => s.id))].sort((a, b) => a - b),
  };
}


/**
 * --self-test: the camera must not be moved by what grows out of a head.
 *
 * Two synthetic models differ only in how far a horn rises above an identical
 * head shell. Anchored on the shell (what this file now does) both land on the
 * same camera; anchored on the silhouette (what it used to do) the horn pushes
 * `cy` down and the two portraits disagree — which is the 2-to-25 row spread
 * measured across the 100-member cast.
 */
function selfTest() {
  const failures = [];
  const check = (ok, what) => { if (!ok) failures.push(what); };
  // 44 shell triangles (> 40, the count `portraitFrame` needs before it trusts a
  // head shell at all) spanning z 0..height on a small ring: a stand-in head.
  const head = (height) => {
    const pos = [];
    for (let i = 0; i <= 44; i++) {
      const a = (i / 44) * Math.PI * 2;
      pos.push(Math.cos(a), Math.sin(a), 0, Math.cos(a), Math.sin(a), height);
    }
    const tris = [];
    for (let i = 0; i < 43; i++) tris.push([i * 2, i * 2 + 1, i * 2 + 2, 3202, 0]);
    return { pos: Float32Array.from(pos), count: pos.length / 3, tris };
  };
  const withHorn = (mesh, rise) => {
    const pos = Array.from(mesh.pos);
    let top = -Infinity;
    for (let v = 0; v < mesh.count; v++) top = Math.max(top, pos[v * 3 + 2]);
    pos.push(0, 0, top + rise);
    return { pos: Float32Array.from(pos), count: pos.length / 3,
             tris: mesh.tris.concat([[mesh.count, 0, 1, 0, 0]]) };   // geoset 0 = hair
  };
  const axes = { right: [1, 0, 0], up: [0, 0, 1] };
  const plain = head(10);
  const tall = withHorn(plain, 6);

  const a = portraitFrame(plain, plain.tris, axes, {});
  const b = portraitFrame(tall, tall.tris, axes, {});
  const crownShare = (f) => ((f.cy + f.side / 2) - f.crown) / f.side;  // free space above the crown

  check(Math.abs(a.side - b.side) < 1e-9, `frame width moved with the horn: ${a.side} vs ${b.side}`);
  check(Math.abs(a.cy - b.cy) < 1e-9, `camera moved with the horn: cy ${a.cy} vs ${b.cy}`);
  check(Math.abs(crownShare(a) - 0.10) < 1e-9, `crown is not at the margin: ${crownShare(a)}`);
  check(Math.abs(crownShare(b) - 0.10) < 1e-9, `crown is not at the margin: ${crownShare(b)}`);
  check(Math.abs(a.headH / a.side - 0.42) < 1e-9, `head share is ${a.headH / a.side}`);
  check(Math.abs(a.headH / a.side - b.headH / b.side) < 1e-9, "head share differs between the two");
  const wide = portraitFrame(plain, plain.tris, axes, { headFraction: 0.5, margin: 0.10 });
  check(Math.abs(wide.headH / wide.side - 0.5) < 1e-9, `garment look did not widen: ${wide.headH / wide.side}`);

  if (failures.length) {
    console.error(`FAIL self-test: ${failures.length} check(s)`);
    for (const f of failures) console.error(`  ${f}`);
    return 1;
  }
  console.log("PASS self-test: the camera ignores what grows above the head (7 checks)");
  return 0;
}

if (require.main === module && process.argv.includes('--self-test')) process.exit(selfTest());

if (require.main === module) {
  const jobAt = arg('job');
  if (jobAt) {
    const job = JSON.parse(fs.readFileSync(jobAt, 'utf8'));
    const mesh = loadModel(job.m2, job.skin);
    const failed = [];
    let rendered = 0;
    for (const one of (job.jobs || [job])) {
      try {
        const out = draw({ ...job, ...one }, mesh);
        fs.writeFileSync(one.out, out.png);
        rendered += 1;
      } catch (error) {
        failed.push({ out: one.out, error: String((error && error.message) || error) });
      }
    }
    console.log(JSON.stringify({ rendered, failed }));
    if (failed.length) process.exitCode = 1;
  } else {
    const m2 = arg('m2'), skin = arg('skin'), atlasPath = arg('atlas'), outPath = arg('out');
    if (!m2 || !skin || !outPath) {
      console.error('--m2, --skin and --out are required');
      process.exit(2);
    }
    const mesh = loadModel(m2, skin);
    const surfaces = new Map();
    if (atlasPath) surfaces.set('*', loadAtlas(atlasPath));
    const all = triangles(mesh, mesh.sections);
    const frame = bustFrame(mesh, all);
    const bust = bustTriangles(mesh, all, frame);
    const width = +arg('size', 88);
    fs.writeFileSync(outPath, render(mesh, bust, surfaces, {
      width, height: width, frame,
      yaw: (+arg('yaw', -14)) * Math.PI / 180,
      pitch: (+arg('pitch', 5)) * Math.PI / 180,
      headFraction: +arg('head-fraction', 0.42),
      margin: +arg('margin', 0.02),
    }));
    console.log(JSON.stringify({
      ok: true, out: outPath, size: width, tris: bust.length,
      frame: [+frame.zBottom.toFixed(3), +frame.zTop.toFixed(3)],
      atlas: atlasPath ? `${surfaces.get('*').width}x${surfaces.get('*').height}` : 'flat',
      txids: mesh.txids,
    }));
  }
}

module.exports = {
  loadModel, triangles, bustTriangles, bustFrame, headBand, portraitFrame, render, loadAtlas,
  loadBlp, encodePng, findChunk, buildPage, resolveSurface, txidOf, drawList, draw,
};
