// The MD3 player format, read the way Quake III Arena reads it. No drawing in here.
// Function names in comments are from id's GPL source release.
'use strict';

const u8str = (b, o, n) => { let s = ''; for (let i = 0; i < n && b[o + i]; i++) s += String.fromCharCode(b[o + i]); return s; };

// ---------------------------------------------------------------- structs (qfiles.h)
// type: i = int32, f = float32, h = int16, n = packed normal (2 bytes), s<N> = text of N bytes
const STRUCT = {
  header: [['ident', 's4', 'Always IDP3'], ['version', 'i', 'Always 15'], ['name', 's64', 'Path, not used by the game'], ['flags', 'i', 'Not used'],
    ['numFrames', 'i', 'Animation frames'], ['numTags', 'i', 'Tags in each frame'], ['numSurfaces', 'i', 'Meshes in this file'], ['numSkins', 'i', 'Not used, left from older formats'],
    ['ofsFrames', 'i', 'Where the frame list starts'], ['ofsTags', 'i', 'Where the tags start'], ['ofsSurfaces', 'i', 'Where the first surface starts'], ['ofsEnd', 'i', 'File size']],
  frame: [['mins', 'f3', 'Bounding box, low corner'], ['maxs', 'f3', 'Bounding box, high corner'], ['localOrigin', 'f3', 'Centre of the bounding sphere'],
    ['radius', 'f', 'Radius of the bounding sphere'], ['name', 's16', 'Comment from the exporter']],
  tag: [['name', 's64', 'The game searches for this text'], ['origin', 'f3', 'Position'], ['axis[0]', 'f3', 'Direction of forward'], ['axis[1]', 'f3', 'Direction of left'], ['axis[2]', 'f3', 'Direction of up']],
  surface: [['ident', 's4', 'IDP3 again'], ['name', 's64', 'The .skin file refers to this name'], ['flags', 'i', 'Not used'], ['numFrames', 'i', 'Same as in the header'],
    ['numShaders', 'i', 'Entries in the shader list'], ['numVerts', 'i', 'Vertices in each frame'], ['numTriangles', 'i', 'Triangles'],
    ['ofsTriangles', 'i', 'Counted from the start of this surface'], ['ofsShaders', 'i', 'Counted from the start of this surface'], ['ofsSt', 'i', 'Counted from the start of this surface'],
    ['ofsXyzNormals', 'i', 'Counted from the start of this surface'], ['ofsEnd', 'i', 'Where the next surface starts']],
  shader: [['name', 's64', 'Texture used when there is no .skin file'], ['shaderIndex', 'i', 'Filled in by the game']],
  triangle: [['indexes', 'i3', 'Three vertex numbers']],
  st: [['st', 'f2', 'Position in the texture, 0 to 1']],
  xyz: [['xyz', 'h3', 'Position, in 1/64 units'], ['normal', 'n', 'Direction for the lighting']],
};
const SIZE = { header: 108, frame: 56, tag: 112, surface: 108, shader: 68, triangle: 12, st: 8, xyz: 8 };
const typeInfo = t => t[0] === 's' ? { kind: 's', n: 1, size: +t.slice(1) } : { kind: t[0], n: +t[1] || 1, size: t[0] === 'h' || t[0] === 'n' ? 2 : 4 };

function readValue(b, o, kind, size) {
  const v = new DataView(b.buffer, b.byteOffset, b.length);
  return kind === 's' ? u8str(b, o, size) : kind === 'i' ? v.getInt32(o, true) : kind === 'f' ? v.getFloat32(o, true) : kind === 'h' ? v.getInt16(o, true) : v.getUint16(o, true);
}
function writeValue(b, o, kind, size, val) {
  const v = new DataView(b.buffer, b.byteOffset, b.length);
  if (kind === 's') for (let i = 0; i < size; i++) b[o + i] = i < Math.min(val.length, size === 4 ? 4 : size - 1) ? val.charCodeAt(i) & 255 : 0;
  else if (kind === 'i') v.setInt32(o, val, true); else if (kind === 'f') v.setFloat32(o, val, true);
  else if (kind === 'h') v.setInt16(o, val, true); else v.setUint16(o, val, true);
}

// ---------------------------------------------------------------- the file (R_LoadMD3)
class Md3 {
  constructor(bytes) {
    const b = this.b = bytes, v = this.v = new DataView(b.buffer, b.byteOffset, b.length), I = o => v.getInt32(o, true);
    const need = (what, o, n) => { if (!(o >= 0 && n >= 0 && o + n <= b.length)) throw Error(`${what} would lie at byte ${o} to ${o + n}, but the file has ${b.length} bytes`); };
    need('The header', 0, 108);
    if (u8str(b, 0, 4) !== 'IDP3') throw Error('unknown fileid');
    if (I(4) !== 15) throw Error(`wrong version (${I(4)} should be 15)`);
    [this.numFrames, this.numTags, this.numSurfaces] = [I(76), I(80), I(84)];
    [this.ofsFrames, this.ofsTags, this.ofsSurfaces, this.ofsEnd] = [I(92), I(96), I(100), I(104)];
    if (this.numFrames < 1) throw Error('has no frames');
    need('The frame list', this.ofsFrames, this.numFrames * 56);
    need('The tags', this.ofsTags, this.numFrames * this.numTags * 112);
    this.surfs = [];
    let o = this.ofsSurfaces;
    if (this.numSurfaces > 32 || this.numSurfaces < 0) throw Error(`${this.numSurfaces} surfaces; the format allows 32`);
    for (let i = 0; i < this.numSurfaces; i++) {
      need(`Surface ${i}`, o, 108);
      const s = { at: o, rawName: u8str(b, o + 4, 64), numFrames: I(o + 72), numShaders: I(o + 76), numVerts: I(o + 80), numTris: I(o + 84), tris: o + I(o + 88), shaders: o + I(o + 92), st: o + I(o + 96), xyz: o + I(o + 100), end: o + I(o + 104) };
      s.name = s.rawName.toLowerCase().replace(/(.)_.$/, (m, a) => s.rawName.length > 2 ? a : m);   // the loader drops a trailing _1 or _2
      need(`${s.name}: triangles`, s.tris, s.numTris * 12); need(`${s.name}: texture coordinates`, s.st, s.numVerts * 8);
      need(`${s.name}: vertices`, s.xyz, s.numVerts * 8 * this.numFrames); need(`${s.name}: shaders`, s.shaders, s.numShaders * 68);
      s.index = new Uint32Array(s.numTris * 3);
      for (let k = 0; k < s.index.length; k++) if ((s.index[k] = I(s.tris + 4 * k)) >= s.numVerts) throw Error(`${s.name}: triangle ${k / 3 | 0} uses vertex ${s.index[k] | 0}, there are ${s.numVerts}`);
      s.uv = new Float32Array(s.numVerts * 2);
      for (let k = 0; k < s.uv.length; k++) s.uv[k] = v.getFloat32(s.st + 4 * k, true);
      this.surfs.push(s); o = s.end;
    }
  }
  // one vertex of one frame: 8 bytes -> position and normal
  vertex(s, f, i, out) {
    const o = s.xyz + (f * s.numVerts + i) * 8, v = this.v;
    const lat = this.b[o + 7] * Math.PI / 128, lng = this.b[o + 6] * Math.PI / 128;
    out[0] = v.getInt16(o, true) / 64; out[1] = v.getInt16(o + 2, true) / 64; out[2] = v.getInt16(o + 4, true) / 64;
    out[3] = Math.cos(lat) * Math.sin(lng); out[4] = Math.sin(lat) * Math.sin(lng); out[5] = Math.cos(lng);
    return out;
  }
  tagName(i, f = 0) { return u8str(this.b, this.ofsTags + (f * this.numTags + i) * 112, 64); }
  // R_GetTag: compare the text, take the first match
  tag(name, f) {
    f = Math.min(f, this.numFrames - 1);
    for (let i = 0; i < this.numTags; i++) if (this.tagName(i, f) === name) {
      const o = this.ofsTags + (f * this.numTags + i) * 112 + 64, F = k => this.v.getFloat32(o + 4 * k, true);
      return { o: [F(0), F(1), F(2)], a: [[F(3), F(4), F(5)], [F(6), F(7), F(8)], [F(9), F(10), F(11)]] };
    }
    return null;
  }
  frame(f) { const o = this.ofsFrames + f * 56; return Array.from({ length: 6 }, (_, k) => this.v.getFloat32(o + 4 * k, true)); }
}

// ---------------------------------------------------------------- vectors; axis = three rows: forward, left, up
const IDENT = () => ({ o: [0, 0, 0], a: [[1, 0, 0], [0, 1, 0], [0, 0, 1]] });
const mul3 = (a, b) => a.map(r => [0, 1, 2].map(j => r[0] * b[0][j] + r[1] * b[1][j] + r[2] * b[2][j]));
const norm3 = v => { const l = Math.hypot(...v) || 1; return v.map(x => x / l); };
const point = (n, p) => [0, 1, 2].map(j => n.o[j] + p[0] * n.a[0][j] + p[1] * n.a[1][j] + p[2] * n.a[2][j]);
// AnglesToAxis: yaw + = left, pitch + = down, in degrees
function anglesToAxis(yaw, pitch, roll) {
  const [sy, cy, sp, cp, sr, cr] = [yaw, pitch, roll].flatMap(d => [Math.sin(d * Math.PI / 180), Math.cos(d * Math.PI / 180)]);
  return [[cp * cy, cp * sy, -sp], [sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, sr * cp], [cr * sp * cy + sr * sy, cr * sp * sy - sr * cy, cr * cp]];
}
// R_LerpTag: blend two frames; when the name is not found the result is "no offset, no rotation"
function lerpTag(model, name, f0, f1, t) {
  const a = model && model.tag(name, f0), b = model && model.tag(name, f1);
  if (!a || !b) return { ...IDENT(), missing: true };
  const mix = (p, q) => p.map((x, i) => x + (q[i] - x) * t);
  return { o: mix(a.o, b.o), a: a.a.map((r, i) => norm3(mix(r, b.a[i]))) };
}
// CG_PositionRotatedEntityOnTag: put a child on a tag of its parent; own = the child's extra rotation (aiming)
const onTag = (parent, tag, own) => ({ o: point(parent, tag.o), a: mul3(own ? mul3(own, tag.a) : tag.a, parent.a), missing: tag.missing });

// ---------------------------------------------------------------- .skin (RE_RegisterSkin)
function parseSkin(text) {
  let p = 0; const rows = [];
  const token = () => {                                     // CommaParse
    for (;;) {
      while (p < text.length && text[p] <= ' ') p++;
      if (text.startsWith('//', p)) while (p < text.length && text[p] !== '\n') p++;
      else if (text.startsWith('/*', p)) { const e = text.indexOf('*/', p + 2); p = e < 0 ? text.length : e + 2; } else break;
    }
    if (p >= text.length) return '';
    let s = p;
    if (text[p] === '"') { const e = text.indexOf('"', p + 1); p = e < 0 ? text.length : e + 1; return text.slice(s + 1, e < 0 ? undefined : e); }
    do p++; while (p < text.length && text[p] > ' ' && text[p] !== ',');
    return text.slice(s, p);
  };
  while (p < text.length) {
    const name = token();
    if (!name) break;
    if (text[p] === ',') p++;
    if (name.includes('tag_')) { rows.push({ name, tag: true }); continue; }     // the game skips these lines
    rows.push({ name: name.toLowerCase(), shader: token() });
  }
  return rows;
}

// ---------------------------------------------------------------- animation.cfg (CG_ParseAnimationFile)
const ANIMS = ['BOTH_DEATH1', 'BOTH_DEAD1', 'BOTH_DEATH2', 'BOTH_DEAD2', 'BOTH_DEATH3', 'BOTH_DEAD3', 'TORSO_GESTURE', 'TORSO_ATTACK', 'TORSO_ATTACK2', 'TORSO_DROP', 'TORSO_RAISE',
  'TORSO_STAND', 'TORSO_STAND2', 'LEGS_WALKCR', 'LEGS_WALK', 'LEGS_RUN', 'LEGS_BACK', 'LEGS_SWIM', 'LEGS_JUMP', 'LEGS_LAND', 'LEGS_JUMPB', 'LEGS_LANDB', 'LEGS_IDLE', 'LEGS_IDLECR', 'LEGS_TURN'];
function parseCfg(text) {
  const tok = text.replace(/\/\*[^]*?\*\//g, ' ').replace(/\/\/[^\n]*/g, ' ').split(/\s+/).filter(Boolean), notes = [];
  let i = 0;
  while (i < tok.length && !/^[0-9]/.test(tok[i])) {
    const k = tok[i++].toLowerCase();
    if (k === 'sex' || k === 'footsteps') i++; else if (k === 'headoffset') i += 3; else if (k !== 'fixedlegs' && k !== 'fixedtorso') notes.push(`unknown token '${tok[i - 1]}'`);
  }
  const clips = []; let skip = 0;
  for (const [n, name] of ANIMS.entries()) {
    if (i + 4 > tok.length) return { error: `Error parsing animation file: ${clips.length} of ${ANIMS.length} animations found`, notes };
    const [raw, num, loop] = tok.slice(i, i + 3).map(x => parseInt(x) || 0), fps = parseFloat(tok[i + 3]) || 1; i += 4;
    if (name === 'LEGS_WALKCR') skip = raw - clips[6].raw;      // first LEGS frame minus first TORSO frame
    clips.push({ name, raw, first: raw - (n >= 13 ? skip : 0), num: Math.abs(num), reversed: num < 0, loop, fps });
  }
  return { clips, skip, notes };
}
// CG_RunLerpFrame: which frame is shown n frames after the start
function clipFrame(c, n) {
  if (n >= c.num) n = c.loop ? (n - c.num) % c.loop + c.num - c.loop : c.num - 1;
  return c.first + (c.reversed ? c.num - 1 - n : n);
}

// ---------------------------------------------------------------- images and pk3 files
async function decodeImage(name, bytes) {
  if (!/\.tga$/i.test(name)) {
    const im = await createImageBitmap(new Blob([bytes])), c = Object.assign(document.createElement('canvas'), { width: im.width, height: im.height });
    c.getContext('2d').drawImage(im, 0, 0); return c;
  }
  const type = bytes[2], w = bytes[12] | bytes[13] << 8, h = bytes[14] | bytes[15] << 8, n = bytes[16] >> 3;
  if (!(type === 2 || type === 10) || n < 3 || !w || !h) throw Error('only 24 and 32 bit TGA');
  const c = Object.assign(document.createElement('canvas'), { width: w, height: h }), g = c.getContext('2d'), im = g.createImageData(w, h);
  let p = 18 + bytes[0], run = 0, rle = false;
  for (let k = 0; k < w * h; k++) {
    if (type === 10) { if (!run) { const q = bytes[p++]; rle = q > 127; run = (q & 127) + 1; } else if (rle) p -= n; run--; }
    const o = ((h - 1 - (k / w | 0)) * w + k % w) * 4;               // rows are stored bottom up
    im.data[o] = bytes[p + 2]; im.data[o + 1] = bytes[p + 1]; im.data[o + 2] = bytes[p]; im.data[o + 3] = n === 4 ? bytes[p + 3] : 255; p += n;
  }
  g.putImageData(im, 0, 0); return c;
}
// a .pk3 is a zip file: read its directory, unpack single files on demand
async function openPk3(file) {
  const part = async (a, b) => new Uint8Array(await file.slice(a, b).arrayBuffer());
  const tail = await part(Math.max(0, file.size - 66000), file.size), tv = new DataView(tail.buffer);
  let e = tail.length - 22;
  while (e >= 0 && tv.getUint32(e, true) !== 0x06054b50) e--;
  if (e < 0) throw Error('This is not a pk3 (zip) file.');
  const start = tv.getUint32(e + 16, true), dir = await part(start, start + tv.getUint32(e + 12, true)), v = new DataView(dir.buffer), list = new Map();
  for (let p = 0; p + 46 <= dir.length && v.getUint32(p, true) === 0x02014b50;) {
    const nl = v.getUint16(p + 28, true), name = new TextDecoder().decode(dir.subarray(p + 46, p + 46 + nl)).toLowerCase().replace(/\\/g, '/');
    list.set(name, { method: v.getUint16(p + 10, true), size: v.getUint32(p + 20, true), at: v.getUint32(p + 42, true) });
    p += 46 + nl + v.getUint16(p + 30, true) + v.getUint16(p + 32, true);
  }
  return {
    names: [...list.keys()],
    async read(name) {
      const z = list.get(name), h = new DataView((await part(z.at, z.at + 30)).buffer), a = z.at + 30 + h.getUint16(26, true) + h.getUint16(28, true), raw = file.slice(a, a + z.size);
      return new Uint8Array(await (z.method ? new Response(raw.stream().pipeThrough(new DecompressionStream('deflate-raw'))) : raw).arrayBuffer());
    },
  };
}
