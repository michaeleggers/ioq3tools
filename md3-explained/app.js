// The page: state, drawing and controls. The format itself is in md3.js.
'use strict';
{
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const css = getComputedStyle(document.documentElement);
const PARTS = { lower: ['Legs', 'lower.md3'], upper: ['Torso', 'upper.md3'], head: ['Head', 'head.md3'], gun: ['Weapon', 'machinegun.md3'] };
const COLOR = Object.fromEntries(Object.keys(PARTS).map(p => [p, css.getPropertyValue('--' + p).trim()]));
COLOR.barrel = COLOR.gun;
const rgb = c => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16) / 255);
const fmt = (x, n = 2) => (Object.is(+x.toFixed(n), -0) ? 0 : x).toFixed(n);
const num = n => n.toLocaleString('en');

// ================================================================ state
const GUN = 'models/weapons2/machinegun/';
const builtin = Object.fromEntries(Object.entries(PAK).map(([k, s]) => { const t = atob(s), b = new Uint8Array(t.length); for (let i = 0; i < b.length; i++) b[i] = t.charCodeAt(i); return [k, b]; }));
const text = b => { let s = ''; for (const c of b) s += String.fromCharCode(c); return s.replace(/\r/g, ''); };
let who, files, base, model, broken, tex, skins, skinSets, skinSet, cfg, cfgText, cfgError;
let edits;                    // changes on top of the original files: {tags, names, patches, shift}
const view = { az: -0.8, el: 0.13, dist: 138, explode: 0, aimT: 0, aimH: 0, tags: false, wire: false, box: false, gun: true, shade: 'texture', lerp: true, panX: 0, panY: 0 };
const play = { on: !matchMedia('(prefers-reduced-motion: reduce)').matches, time: 0, legs: 'LEGS_RUN', torso: 'TORSO_STAND', t0: { legs: 0, torso: 0 } };
const sel = { tag: ['lower', 0], skin: 'upper', file: 'lower', chunk: 'header', idx: [0, 0], vert: 0, chapter: '' };
let now = { legs: { f0: 0, f1: 0, t: 0 }, torso: { f0: 0, f1: 0, t: 0 } };
const freshEdits = () => ({ tags: {}, names: {}, patches: [], shift: null });

// original bytes + all edits -> the file the "game" loads
function rebuild(p) {
  const b = base[p].slice(), o = new Md3(base[p]);
  for (const [key, e] of Object.entries(edits.tags)) {
    const [q, i, f] = key.split(':'); if (q !== p) continue;
    for (let n = f === 'all' ? 0 : +f; n < (f === 'all' ? o.numFrames : +f + 1); n++) {
      const at = o.ofsTags + (n * o.numTags + +i) * 112 + 64, F = k => readValue(b, at + 4 * k, 'f');
      const axis = mul3(anglesToAxis(e[3], e[4], e[5]), [[F(3), F(4), F(5)], [F(6), F(7), F(8)], [F(9), F(10), F(11)]]);
      for (let k = 0; k < 3; k++) writeValue(b, at + 4 * k, 'f', 4, F(k) + e[k]);
      axis.flat().forEach((x, k) => writeValue(b, at + 12 + 4 * k, 'f', 4, x));
    }
  }
  for (const [key, name] of Object.entries(edits.names)) {
    const [q, i] = key.split(':'); if (q !== p) continue;
    for (let n = 0; n < o.numFrames; n++) writeValue(b, o.ofsTags + (n * o.numTags + +i) * 112, 's', 64, name);
  }
  if (edits.shift && edits.shift.part === p) for (const s of o.surfs) for (let k = 0; k < s.numVerts * o.numFrames; k++) for (let j = 0; j < 3; j++) {
    const at = s.xyz + k * 8 + j * 2; writeValue(b, at, 'h', 2, readValue(b, at, 'h') + Math.round(edits.shift.by[j] * 64));
  }
  for (const e of edits.patches) if (e.part === p) writeValue(b, e.at, e.kind, e.size, e.val);
  bytes[p] = b; broken[p] = '';
  try { model[p] = new Md3(b); } catch (err) { model[p] = null; broken[p] = err.message; }
  upload(p);
}
const bytes = {};
const strip = n => n.toLowerCase().replace(/\\/g, '/').replace(/\.[a-z]+$/, '');
const FLAME = 'textures/sfx/firegorre';

async function load(name, f) {                                  // f: path -> bytes
  const dir = `models/players/${name}/`, need = n => { if (!f[dir + n]) throw Error(`${dir}${n} is missing`); return f[dir + n]; };
  const nb = { lower: need('lower.md3'), upper: need('upper.md3'), head: need('head.md3'), gun: builtin[GUN + 'machinegun.md3'], barrel: builtin[GUN + 'machinegun_barrel.md3'] };
  for (const [k, b] of Object.entries(nb)) try { new Md3(b); } catch (e) { throw Error(`${k}: ${e.message}`); }
  const nt = {}, bad = [];
  await Promise.all(Object.keys(f).filter(k => /\.(tga|jpe?g|png)$/.test(k)).map(async k => { try { if (!nt[strip(k)] || k.endsWith('.tga')) nt[strip(k)] = { file: k, img: await decodeImage(k, f[k]) }; } catch (e) { bad.push(k); } }));
  for (const t of Object.values(tex || {})) if (t.gl) gl.deleteTexture(t.gl);
  who = name; files = f; base = nb; tex = nt; model = {}; broken = {}; edits = freshEdits();
  skinSets = Object.keys(f).filter(k => k.startsWith(dir + 'lower_') && k.endsWith('.skin')).map(k => k.slice(dir.length + 6, -5)).filter(s => f[`${dir}upper_${s}.skin`] && f[`${dir}head_${s}.skin`]);
  skinSets.sort((a, b) => (b === 'default') - (a === 'default') || a.localeCompare(b));
  setCfg(f[dir + 'animation.cfg'] ? text(f[dir + 'animation.cfg']) : '');
  setSkins(skinSets[0]);
  Object.assign(sel, { tag: ['lower', 0], chunk: 'header', idx: [0, 0], vert: 0 });
  for (const p of Object.keys(base)) rebuild(p);
  $('vert').max = model.lower.surfs[0].numVerts - 1; $('vert').value = sel.vert = Math.min(120, +$('vert').max);
  refresh(true);
  return bad;
}
function setSkins(set) {
  const dir = `models/players/${who}/`; skinSet = set; skins = {};
  for (const p of ['lower', 'upper', 'head']) skins[p] = set === undefined ? '' : text(files[`${dir}${p}_${set}.skin`]);
}
function setCfg(t) {
  cfgText = t; const c = parseCfg(t); cfgError = c.error || '';
  if (!c.error) cfg = c; else if (!cfg || !cfg.clips) cfg = { clips: ANIMS.map(name => ({ name, raw: 0, first: 0, num: 1, loop: 1, fps: 15 })), skip: 0, notes: [] };
}
const clip = n => cfg.clips[ANIMS.indexOf(n)];

// texture for a surface, by the rules of R_AddMD3Surfaces
function shaderFor(p, s) {
  if (p === 'gun' || p === 'barrel') return { t: tex[GUN + 'machinegun'] || gunTex };
  const row = parseSkin(skins[p]).find(r => !r.tag && r.name === s.name);
  if (!row) return { why: 'surface' };
  const n = strip(row.shader || '');
  if (who === 'sarge' && files === builtin && n.endsWith('sarge/null')) return { hide: true, t: tex[n] };
  return tex[n] ? { t: tex[n], fire: files === builtin && n.endsWith('sarge/krusade') } : { why: 'texture', name: row.shader };
}

// what the game would do or say about the current files
function messages() {
  const m = [];
  for (const p of ['lower', 'upper', 'head', 'gun']) if (broken[p]) m.push(`${PARTS[p][1]}: ${broken[p]}`);
  for (const [p, tag, child] of [['lower', 'tag_torso', 'The torso'], ['upper', 'tag_head', 'The head'], ['upper', 'tag_weapon', 'The weapon']])
    if (model[p] && !model[p].tag(tag, 0) && !(tag === 'tag_weapon' && !view.gun)) m.push(`No ${tag} in ${PARTS[p][1]}. ${child} is drawn at the origin of the ${p === 'lower' ? 'legs' : 'torso'}. The game prints nothing.`);
  for (const p of ['lower', 'upper', 'head']) for (const s of model[p] ? model[p].surfs : []) {
    const h = shaderFor(p, s);
    if (h.why === 'surface') m.push(`WARNING: no shader for surface ${s.name} in skin ${p}_${skinSet}.skin`);
    if (h.why === 'texture') m.push(`WARNING: shader ${h.name || '(empty)'} in skin ${p}_${skinSet}.skin not found`);
  }
  if (cfgError) m.push(cfgError); else {
    m.push(...cfg.notes);
    const c = clip(play.legs), last = c.first + c.num - 1;
    if (model.lower && last >= model.lower.numFrames) m.push(`${c.name} needs frame ${last}, lower.md3 ends at ${model.lower.numFrames - 1}. The game shows frame 0 instead.`);
    const t = clip(play.torso), l2 = t.first + t.num - 1;
    if (model.upper && l2 >= model.upper.numFrames) m.push(`${t.name} needs frame ${l2}, upper.md3 ends at ${model.upper.numFrames - 1}. The game shows frame 0 instead.`);
  }
  return m;
}

// ================================================================ WebGL
const canvas = $('gl'), gl = canvas.getContext('webgl2', { antialias: true, alpha: true });
if (!gl) $('log').append(el('p', { textContent: 'This browser does not offer WebGL 2, so the character cannot be drawn.' }));
let prog, loc, white, dflt, gunTex;
const meshes = {};
function makeTexture(img, nearest) {
  const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img); gl.generateMipmap(gl.TEXTURE_2D);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, nearest ? gl.NEAREST : gl.LINEAR); return t;
}
function initGL() {
  const sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(s)); return s; };
  prog = gl.createProgram();
  gl.attachShader(prog, sh(gl.VERTEX_SHADER, `attribute vec3 p,n;attribute vec2 uv;uniform mat4 vp;varying vec3 vn;varying vec2 vt;void main(){gl_Position=vp*vec4(p,1.);vn=n;vt=uv;}`));
  gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, `precision highp float;varying vec3 vn;varying vec2 vt;uniform sampler2D tx,fire;uniform vec4 col;uniform int mode;uniform float time;uniform vec3 sun;
    void main(){vec3 n=normalize(vn);float l=.5+.85*max(dot(n,sun),0.)+.12*n.z;vec4 c=texture2D(tx,vt);
    if(mode==0)gl_FragColor=vec4(c.rgb*l,1.);
    else if(mode==1)gl_FragColor=vec4(col.rgb*(.35+.65*l),1.);
    else if(mode==2)gl_FragColor=vec4(n*.5+.5,1.);
    else if(mode==3)gl_FragColor=col;
    else{vec2 q=vt*4.+vec2(0.,time)+.25*sin(6.283*(vt.yx+time*1.6));gl_FragColor=vec4(mix(texture2D(fire,q).rgb,c.rgb*l,c.a),1.);}}`));
  gl.linkProgram(prog); gl.useProgram(prog);
  loc = Object.fromEntries([...['p', 'n', 'uv'].map(a => [a, gl.getAttribLocation(prog, a)]), ...['vp', 'tx', 'fire', 'col', 'mode', 'time', 'sun'].map(u => [u, gl.getUniformLocation(prog, u)])]);
  gl.enable(gl.DEPTH_TEST);
  // the game's default texture: dark with a white frame (R_CreateDefaultImage)
  dflt = el('canvas', { width: 16, height: 16 }); const g = dflt.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, 16, 16); g.fillStyle = '#202020'; g.fillRect(1, 1, 14, 14);
  dflt.tex = makeTexture(dflt, true);
}
function upload(p) {
  if (!gl) return;
  for (const m of meshes[p] || []) for (const b of [m.vb, m.ub, m.ib, m.lb]) gl.deleteBuffer(b);
  meshes[p] = (model[p] ? model[p].surfs : []).map(s => {
    const buf = (type, data) => { const b = gl.createBuffer(); gl.bindBuffer(type, b); gl.bufferData(type, data, gl.STATIC_DRAW); return b; }, L = new Uint32Array(s.numTris * 6);
    for (let i = 0; i < s.numTris; i++) { const [a, b, c] = s.index.subarray(i * 3, i * 3 + 3); L.set([a, b, b, c, c, a], i * 6); }
    return { s, data: new Float32Array(s.numVerts * 6), vb: gl.createBuffer(), ub: buf(gl.ARRAY_BUFFER, s.uv), ib: buf(gl.ELEMENT_ARRAY_BUFFER, s.index), lb: buf(gl.ELEMENT_ARRAY_BUFFER, L) };
  });
}
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
let cam;
function camera(w, h) {
  const asp = w / h, far = edits.shift ? 1 : 0, D = view.dist * Math.max(1, .82 / asp) * (1 + view.explode * .38 + far * .4) * (h < 430 ? 1.12 : 1), fov = 1 / Math.tan(.3), zn = 4, zf = 900;
  const back = [Math.cos(view.el) * Math.cos(view.az), Math.cos(view.el) * Math.sin(view.az), Math.sin(view.el)];
  const right = norm3(cross([0, 0, 1], back)), up = cross(back, right);
  const px = view.panX || 0, py = view.panY || 0, target = [0, 0, 5 + view.explode * 15 + far * 14 + (h < 430 ? 3 : 0)];
  for (let i = 0; i < 3; i++) target[i] += right[i] * px + up[i] * py;
  const eye = target.map((t, i) => t + back[i] * D);
  const V = [right, up, back].map(r => [...r, -dot(r, eye)]), A = fov / asp, B = (zf + zn) / (zn - zf), C = 2 * zf * zn / (zn - zf);
  const m = new Float32Array(16);
  for (let c = 0; c < 4; c++) { m[c * 4] = A * V[0][c]; m[c * 4 + 1] = fov * (V[1][c]) + (.1 * -V[2][c]); m[c * 4 + 2] = B * V[2][c] + (c === 3 ? C : 0); m[c * 4 + 3] = -V[2][c]; }
  cam = { m, right, back, sun: norm3([0, 1, 2].map(i => right[i] * -.55 + up[i] * .6 + back[i] * .75)),
    at: p => { const q = i => m[i] * p[0] + m[i + 4] * p[1] + m[i + 8] * p[2] + m[i + 12], W = q(3); return [(q(0) / W + 1) / 2 * w, (1 - q(1) / W) / 2 * h]; } };
}

// ================================================================ one picture
let pose = {};
function frames(which, c) {
  let n = (play.time - play.t0[which]) * c.fps;
  if (!c.loop && n > c.num + c.fps * .9) { play.t0[which] = play.time; n = 0; }      // one-shot moves start again here, for looking at them
  n = Math.max(0, n + 1e-6); const i = Math.floor(n);
  return { f0: clipFrame(c, i), f1: clipFrame(c, i + 1), t: view.lerp ? n - i : 0 };
}
function assemble() {
  now = { legs: frames('legs', clip(play.legs)), torso: frames('torso', clip(play.torso)) };
  if (play.legs.startsWith('BOTH')) now.torso = { ...now.legs };
  const { legs: L, torso: T } = now, e = view.explode, n = {};
  n.lower = IDENT();
  const tags = { lower: lerpTag(model.lower, 'tag_torso', L.f0, L.f1, L.t), head: lerpTag(model.upper, 'tag_head', T.f0, T.f1, T.t), gun: lerpTag(model.upper, 'tag_weapon', T.f0, T.f1, T.t), barrel: lerpTag(model.gun, 'tag_barrel', 0, 0, 0) };
  n.upper = onTag(n.lower, tags.lower, anglesToAxis(view.aimT, 0, 0));
  n.head = onTag(n.upper, tags.head, anglesToAxis(view.aimH, 0, 0));
  n.gun = onTag(n.upper, tags.gun); n.barrel = onTag(n.gun, tags.barrel);
  // pulling apart is only for the eye: moved after everything is attached
  const by = { lower: [0, 0, 0], upper: [0, 0, 16 * e], head: [0, 0, 32 * e], gun: [10 * e, -20 * e, 12 * e], barrel: [22 * e, -20 * e, 12 * e] };
  const shown = {};
  for (const p in n) shown[p] = { o: n[p].o.map((x, i) => x + by[p][i]), a: n[p].a };
  pose = { n, shown, by };
}
const frameOf = p => p === 'lower' ? now.legs : p === 'upper' ? now.torso : { f0: 0, f1: 0, t: 0 };
const A = [], B = [];
function skinned(p, s, i, world = true) {                       // vertex i at this moment
  const m = model[p], F = frameOf(p), ok = f => f < m.numFrames ? f : 0;
  m.vertex(s, ok(F.f0), i, A);
  if (F.t) { m.vertex(s, ok(F.f1), i, B); for (let k = 0; k < 6; k++) A[k] += (B[k] - A[k]) * F.t; }
  return world ? point(pose.shown[p], A) : A.slice(0, 3);
}
function drawParts(w, h) {
  gl.viewport(0, 0, canvas.width, canvas.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.uniformMatrix4fv(loc.vp, false, cam.m); gl.uniform3fv(loc.sun, cam.sun); gl.uniform1f(loc.time, play.time % 1000); gl.uniform1i(loc.tx, 0); gl.uniform1i(loc.fire, 1);
  const glTex = t => t ? t.gl || (t.gl = makeTexture(t.img)) : dflt.tex;
  for (const p of Object.keys(base)) {
    if (!model[p] || (!view.gun && (p === 'gun' || p === 'barrel'))) continue;
    const { o, a } = pose.shown[p];
    for (const m of meshes[p]) {
      const h = shaderFor(p, m.s), d = m.data;
      if (h.hide && view.shade === 'texture') continue;
      for (let i = 0; i < m.s.numVerts; i++) {
        skinned(p, m.s, i, false); const k = i * 6;
        for (let j = 0; j < 3; j++) { d[k + j] = o[j] + A[0] * a[0][j] + A[1] * a[1][j] + A[2] * a[2][j]; d[k + 3 + j] = A[3] * a[0][j] + A[4] * a[1][j] + A[5] * a[2][j]; }
      }
      gl.bindBuffer(gl.ARRAY_BUFFER, m.vb); gl.bufferData(gl.ARRAY_BUFFER, d, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(loc.p); gl.vertexAttribPointer(loc.p, 3, gl.FLOAT, false, 24, 0);
      gl.enableVertexAttribArray(loc.n); gl.vertexAttribPointer(loc.n, 3, gl.FLOAT, false, 24, 12);
      gl.bindBuffer(gl.ARRAY_BUFFER, m.ub); gl.enableVertexAttribArray(loc.uv); gl.vertexAttribPointer(loc.uv, 2, gl.FLOAT, false, 0, 0);
      if (h.fire && tex[FLAME]) { gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, glTex(tex[FLAME])); }
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, glTex(h.t));
      gl.uniform1i(loc.mode, view.shade === 'parts' ? 1 : view.shade === 'normals' ? 2 : h.fire && tex[FLAME] ? 4 : 0);
      gl.uniform4fv(loc.col, [...rgb(COLOR[p]), 1]);
      gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(1, 1);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, m.ib); gl.drawElements(gl.TRIANGLES, m.s.index.length, gl.UNSIGNED_INT, 0);
      if (view.wire) { gl.uniform1i(loc.mode, 3); gl.uniform4f(loc.col, 1, 1, 1, 1); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, m.lb); gl.drawElements(gl.LINES, m.s.numTris * 6, gl.UNSIGNED_INT, 0); }
    }
  }
}
const over = $('over'), g2 = over.getContext('2d');
function line(a, b, c, w, dash = []) { const p = cam.at(a), q = cam.at(b); g2.setLineDash(dash); g2.strokeStyle = c; g2.lineWidth = w; g2.beginPath(); g2.moveTo(...p); g2.lineTo(...q); g2.stroke(); g2.setLineDash([]); }
function pill(p, t, c, dx = 10, dy = -10) {
  g2.font = '600 14px Barlow,sans-serif'; const w = g2.measureText(t).width + 12, x = Math.max(4, Math.min(over.clientWidth - w - 4, p[0] + dx)), y = p[1] + dy;
  g2.fillStyle = c; g2.fillRect(x, y - 11, w, 21); g2.fillStyle = '#241514'; g2.fillText(t, x + 6, y + 4);
}
function axes(node, len, w) { ['#ff5a47', '#6fdc6b', '#6aa8ff'].forEach((c, i) => line(node.o, node.o.map((x, k) => x + node.a[i][k] * len), c, w)); }
function drawOver(w, h) {
  g2.clearRect(0, 0, w, h);
  // floor: the game puts the player's origin 24 units above it
  const at = Array.from({ length: 49 }, (_, i) => cam.at([Math.cos(i * Math.PI / 24) * 24, Math.sin(i * Math.PI / 24) * 24, -24]));
  g2.strokeStyle = '#ffffff50'; g2.lineWidth = 1.5; g2.beginPath(); at.forEach((p, i) => i ? g2.lineTo(...p) : g2.moveTo(...p)); g2.stroke();
  if (view.explode > .15) for (const [child, tag] of [['upper', 'tag_torso'], ['head', 'tag_head'], ['gun', 'tag_weapon']]) {
    if (child === 'gun' && !view.gun) continue;
    const par = child === 'upper' ? 'lower' : 'upper', a = pose.n[child].o.map((x, i) => x + pose.by[par][i]);
    line(a, pose.shown[child].o, '#fff', 2, [5, 5]); pill(cam.at(a), tag, COLOR[par], 12, 0);
  }
  if (view.explode > .15) for (const p of ['lower', 'upper', 'head', 'gun']) if (p !== 'gun' || view.gun) { const q = cam.at(point({ ...pose.shown[p], o: pose.shown[p].o }, [0, 0, 0])); g2.fillStyle = '#fff'; g2.beginPath(); g2.arc(...q, 4, 0, 7); g2.fill(); }
  if (view.tags && view.explode <= .15) {
    axes(IDENT(), 9, 3); pill(cam.at([0, 0, 0]), 'origin of the legs', '#fff', 14, 12);
    for (const [c, t, par] of [['upper', 'tag_torso', 'lower'], ['head', 'tag_head', 'upper'], ['gun', 'tag_weapon', 'upper']]) {
      if (c === 'gun' && !view.gun) continue;
      line(pose.shown[par].o, pose.shown[c].o, '#fff', 2, [4, 4]);
    }
    for (const [c, t, par] of [['upper', 'tag_torso', 'lower'], ['head', 'tag_head', 'upper'], ['gun', 'tag_weapon', 'upper']]) {
      if ((c === 'gun' && !view.gun) || pose.n[c].missing) continue;
      axes(pose.shown[c], 11, 4); pill(cam.at(pose.shown[c].o), t, COLOR[par], 14, c === 'upper' ? 0 : -14);
    }
  }
  if (view.box) for (const p of ['lower', 'upper', 'head']) if (model[p]) box(p, Math.min(frameOf(p).f0, model[p].numFrames - 1));
  // the vertex or triangle the reader is looking at
  if (sel.chapter === 'vertices' && model.lower && model.lower.surfs[0]) vertexMark('lower', model.lower.surfs[0], Math.min(sel.vert, model.lower.surfs[0].numVerts - 1));
  if (sel.chapter === 'bytes') {
    const c = curChunk(), p = sel.file, s = c && c.surf; if (!c || !model[p]) return;
    if (c.struct === 'xyz' && s.numVerts) vertexMark(p, s, sel.idx[1]);
    if (c.struct === 'st' && s.numVerts) vertexMark(p, s, sel.idx[0]);
    if (c.struct === 'triangle' && s.numTris) { const q = [0, 1, 2].map(k => cam.at(skinned(p, s, s.index[sel.idx[0] * 3 + k]))); g2.fillStyle = '#fff'; g2.beginPath(); q.forEach((v, i) => i ? g2.lineTo(...v) : g2.moveTo(...v)); g2.fill(); pill(q[0], `triangle ${sel.idx[0]}`, COLOR[p]); }
    if (c.struct === 'frame') box(p, Math.min(sel.idx[0], model[p].numFrames - 1));
    if (c.struct === 'tag') { const t = model[p].tag(model[p].tagName(sel.idx[1], sel.idx[0]), sel.idx[0]); if (t) { const n = onTag(pose.shown[p], t); axes(n, 11, 4); pill(cam.at(n.o), model[p].tagName(sel.idx[1], sel.idx[0]), COLOR[p]); } }
  }
}
function vertexMark(p, s, i) { const v = skinned(p, s, i), a = pose.shown[p].a, n = [0, 1, 2].map(j => A[3] * a[0][j] + A[4] * a[1][j] + A[5] * a[2][j]); line(v, v.map((x, k) => x + n[k] * 9), '#fff', 3); const q = cam.at(v); g2.fillStyle = COLOR[p]; g2.strokeStyle = '#fff'; g2.lineWidth = 2; g2.beginPath(); g2.arc(...q, 6, 0, 7); g2.fill(); g2.stroke(); pill(q, `vertex ${i}`, COLOR[p]); }
function box(p, f) { const b = model[p].frame(f), c = i => point(pose.shown[p], [b[i & 1 ? 3 : 0], b[i & 2 ? 4 : 1], b[i & 4 ? 5 : 2]]); for (let i = 0; i < 8; i++) for (const k of [1, 2, 4]) if (!(i & k)) line(c(i), c(i | k), COLOR[p], 2); }

let last = 0, sig = '', dirty = true;
function tick(t) {
  requestAnimationFrame(tick);
  const dt = Math.min(.1, (t - last) / 1000 || 0); last = t; if (play.on) play.time += dt;
  if (!model || !gl) return;
  const w = canvas.clientWidth, h = canvas.clientHeight, r = Math.min(2, devicePixelRatio || 1);
  for (const c of [canvas, over]) if (c.width !== Math.round(w * r) || c.height !== Math.round(h * r)) { c.width = Math.round(w * r); c.height = Math.round(h * r); }
  g2.setTransform(r, 0, 0, r, 0, 0);
  assemble(); camera(w, h); drawParts(w, h); drawOver(w, h);
  const s = `${now.legs.f0},${now.torso.f0},${play.legs},${play.torso}`;
  if (s !== sig || dirty) { sig = s; dirty = false; live(); }
}

// ================================================================ text that follows the animation
function live() {
  const L = now.legs.f0, T = now.torso.f0;
  $('clips').innerHTML = [['lower', play.legs, L], ['upper', play.torso, T]].map(([p, n, f]) => `<span class="chip p-${p}"><s>${PARTS[p][0]}: </s>${n}<s>, frame</s> ${f}</span>`).join('');
  const [p, i] = sel.tag, m = model[p], f = m ? Math.min(p === 'lower' ? L : T, m.numFrames - 1) : 0;
  if (m && i < m.numTags) {
    const o = m.ofsTags + (f * m.numTags + i) * 112, F = k => fmt(readValue(bytes[p], o + 64 + 4 * k, 'f'), 3).padStart(9), row = k => F(k) + F(k + 1) + F(k + 2);
    $('tagread').textContent = `${PARTS[p][1]}, frame ${f}, byte ${num(o)}\nname    "${m.tagName(i, f)}"\norigin  ${row(0)}   forward, left, up\naxis[0] ${row(3)}   where forward points\naxis[1] ${row(6)}   where left points\naxis[2] ${row(9)}   where up points`;
  } else $('tagread').textContent = 'The file cannot be read.';
  if (!cfgError) for (const [id, c, f, orig] of [['head-cfg-l', clip(play.legs), L, 1], ['head-cfg-t', clip(play.torso), T, 1], ['head-upper', null, T], ['head-lower', null, L]]) {
    const e = $(id); if (e) e.style.left = 100 * (f + .5 + (orig && c.name.startsWith('LEGS') ? cfg.skip : 0)) / total + '%';
  }
  const c = clip(play.legs);
  $('filmtext').textContent = play.legs.startsWith('BOTH') ? `${play.legs} is in both files at the same place: frame ${L} of the legs and frame ${T} of the torso.`
    : `${play.legs} starts at ${c.raw} in animation.cfg. The legs file has no TORSO frames, so the game subtracts ${cfg.skip} and starts at frame ${c.first} of lower.md3. Now showing frame ${L}.`;
  vertexInfo();
}
const VC = ['#ff9b8a', '#ff9b8a', '#93dc8f', '#93dc8f', '#9cc2ff', '#9cc2ff', '#e2c4f0', '#e2c4f0'];
function vertexInfo() {
  const m = model.lower, s = m && m.surfs[0]; if (!s) { $('vertread').textContent = ''; return; }
  const f = Math.min(now.legs.f0, m.numFrames - 1), i = Math.min(sel.vert, s.numVerts - 1), o = s.xyz + (f * s.numVerts + i) * 8, b = bytes.lower, I = k => readValue(b, o + 2 * k, 'h'), v = m.vertex(s, f, i, []);
  $('vertread').innerHTML = [...b.subarray(o, o + 8)].map((x, k) => `<b style="background:${VC[k]}">${x.toString(16).padStart(2, '0')}</b>`).join('') 
    + ['x', 'y', 'z'].map((n, k) => `<span class="v">${n} ${I(k)}</span>`).join('') + `<span class="v">normal</span>`
    + [0, 1, 2].map(k => `<span class="v">÷64<br>${fmt(v[k])}</span>`).join('') + `<span class="v">${b[o + 7]}, ${b[o + 6]}</span><span class="w">Frame ${f}. The normal points to ${v.slice(3).map(x => fmt(x)).join(', ')}</span>`;
}

// ================================================================ controls
let total = 1;
function tabs(id, list, cur, pick) {                             // list: [value, label, class]
  $(id).replaceChildren(...list.map(([v, l, c]) => { const b = el('button', { textContent: l, className: c || '', onclick: () => pick(v) }); b.setAttribute('aria-pressed', v === cur); return b; }));
}
function refresh(all) {
  dirty = true;
  $('log').replaceChildren(...messages().slice(0, 5).map(t => el('p', { textContent: t })));
  drawChain(); drawSkin(all); drawInspector();
  if (all) { drawParts2(); drawTags(); drawFilm(); $('cfgtext').value = cfgText; }
  $('cfgstate').textContent = cfgError ? `${cfgError}. The game would refuse this character; the page keeps the last working version.` : '';
}
function drawParts2() {
  $('partlist').innerHTML = [['lower', 'Drawn first. Its origin is the player’s position, 24 units above the floor.'], ['upper', 'Torso and arms. Sits on tag_torso of the legs.'], ['head', 'Has one frame only. All its movement comes from tag_head of the torso.'], ['gun', 'The same weapon file fits every character. It hangs on tag_weapon.']].map(([p, t]) => {
    const m = model[p]; return `<div class="p-${p}"><span class="chip">${PARTS[p][1]}</span><span>${t}${m ? ` <span class="note">${num(m.numFrames)} ${m.numFrames > 1 ? 'frames' : 'frame'}, ${num(m.surfs.reduce((a, s) => a + s.numTris, 0))} triangles, ${esc(m.surfs.map(s => s.name).join(', '))}</span>` : ''}</span></div>`;
  }).join('');
  const s = model.lower && model.lower.surfs[0];
  if (s) $('sizesum').textContent = `This is also why the files are big: ${num(s.numVerts)} vertices × ${model.lower.numFrames} frames × 8 bytes = ${num(s.numVerts * model.lower.numFrames * 8)} bytes, ${Math.round(s.numVerts * model.lower.numFrames * 800 / base.lower.length)}% of ${who}’s lower.md3. In return the game needs no skeleton, only a blend between two lists.`;
}
function drawChain() {
  const T = (p, t) => model[p] && model[p].tag(t, 0) ? `on <code>${t}</code>` : `<span class="miss">${t} not found</span>`;
  $('chain').innerHTML = [['lower', 0, 'at the player’s position'], ['upper', 1, T('lower', 'tag_torso') + ' of the legs'], ['head', 2, T('upper', 'tag_head') + ' of the torso'], ['gun', 2, T('upper', 'tag_weapon') + ' of the torso']]
    .map(([p, d, t]) => `<li class="p-${p}" style="--d:${d}"><span class="chip">${PARTS[p][0]}</span> ${t}</li>`).join('');
}
// ---- tags
const TAGF = [['Forward', -20, 20, .25], ['Left', -20, 20, .25], ['Up', -20, 20, .25], ['Yaw', -180, 180, 1], ['Pitch', -180, 180, 1], ['Roll', -180, 180, 1]];
const tagKey = () => { const [p, i] = sel.tag; return `${p}:${i}:${$('tagone').checked ? (p === 'lower' ? now.legs.f0 : now.torso.f0) : 'all'}`; };
function drawTags() {
  const list = []; for (const p of ['lower', 'upper']) { const m = new Md3(base[p]); for (let i = 0; i < m.numTags; i++) if (!(p === 'upper' && m.tagName(i) === 'tag_torso') && !(p === 'lower' && m.tagName(i) !== 'tag_torso')) list.push([p, i, m.tagName(i)]); }
  if (!list.some(([p, i]) => p === sel.tag[0] && i === sel.tag[1]) && list[0]) sel.tag = list[0].slice(0, 2);
  const cur = sel.tag.join();
  tabs('tagtabs', list.map(([p, i, n]) => [`${p},${i}`, n]), cur, v => { const [p, i] = v.split(','); sel.tag = [p, +i]; $('tagone').checked = false; drawTags(); dirty = true; });
  const e = edits.tags[tagKey()] || [0, 0, 0, 0, 0, 0];
  $('tagsliders').replaceChildren(...TAGF.map(([l, a, b, s], k) => {
    const mk = type => el('input', { type, id: `tag${k}${type[0]}`, min: a, max: b, step: s, value: e[k], className: type === 'number' ? 'num' : '' }), r = mk('range'), n = mk('number'); n.setAttribute('aria-label', l);
    const set = v => { const key = tagKey(), x = edits.tags[key] ||= [0, 0, 0, 0, 0, 0]; x[k] = +v || 0; rebuild(sel.tag[0]); refresh(); };
    r.oninput = () => { n.value = r.value; set(r.value); }; n.oninput = () => { r.value = n.value; set(n.value); };
    return el('div', { className: 'tagrow' }, el('label', { htmlFor: r.id, textContent: `${l}${k < 3 ? '' : '°'}` }), r, n);
  }));
  $('tagname').value = edits.names[cur.replace(',', ':')] ?? new Md3(base[sel.tag[0]]).tagName(sel.tag[1]);
}
$('tagname').oninput = e => { edits.names[sel.tag.join(':')] = e.target.value; rebuild(sel.tag[0]); refresh(); };
$('tagone').onchange = () => { if ($('tagone').checked) setPlay(false); drawTags(); };
$('tagreset').onclick = () => { const k = sel.tag.join(':'); for (const key in edits.tags) if (key.startsWith(k + ':')) delete edits.tags[key]; delete edits.names[k]; rebuild(sel.tag[0]); drawTags(); refresh(); };
// ---- skin
function drawSkin(all) {
  const p = sel.skin, m = model[p], rows = parseSkin(skins[p]), names = m ? m.surfs.map(s => s.name) : [];
  tabs('skinsets', skinSets.map(s => [s, s]), skinSet, s => { setSkins(s); refresh(true); });
  tabs('skintabs', ['lower', 'upper', 'head'].map(q => [q, `${q}_${skinSet}.skin`, 'p-' + q]), p, q => { sel.skin = q; refresh(true); });
  $('skinfile').textContent = `models/players/${who}/${p}_${skinSet}.skin`;
  if (all) $('skintext').value = skins[p];
  $('skinread').innerHTML = rows.map(r => {
    if (r.tag) return `<li class="off"><b>${esc(r.name)}</b> skipped</li>`;
    if (!names.includes(r.name)) return `<li class="bad"><b>${esc(r.name)}</b> matches no surface, so it has no effect</li>`;
    const t = tex[strip(r.shader || '')]; return `<li class="${t ? '' : 'bad'}"><b>${esc(r.name)}</b> → ${t ? esc(t.file.split('/').pop()) : `“${esc(r.shader)}” not found, default texture`}</li>`;
  }).join('') + names.filter(n => !rows.some(r => r.name === n)).map(n => `<li class="bad"><b>${esc(n)}</b> is not in the file, default texture</li>`).join('');
  if (all) $('texlist').replaceChildren(...Object.keys(tex).filter(k => k.startsWith('models/players/')).sort().map(k => el('button', { textContent: k.split('/').pop(), title: `Use ${k}.tga for every surface of this part`, onclick: () => {
    skins[p] = skins[p].split('\n').map(l => { const c = l.indexOf(','); return c > 0 && !l.includes('tag_') ? `${l.slice(0, c)},${k}.tga` : l; }).join('\n'); refresh(true); } })));
  const c = $('uv'), g = c.getContext('2d'); g.fillStyle = '#241514'; g.fillRect(0, 0, 512, 512);
  const main = m && [...m.surfs].sort((a, b) => b.numTris - a.numTris)[0], sh = main && shaderFor(p, main);
  if (!main) return;
  g.imageSmoothingEnabled = !!sh.t; g.drawImage(sh.t ? sh.t.img : dflt, 0, 0, 512, 512); g.lineWidth = 1.2;
  for (const s of m.surfs) { if (shaderFor(p, s).t !== sh.t) continue; g.strokeStyle = COLOR[p]; g.beginPath(); for (let i = 0; i < s.index.length; i += 3) { for (let k = 0; k < 3; k++) { const v = s.index[i + k]; g[k ? 'lineTo' : 'moveTo'](s.uv[v * 2] * 512, s.uv[v * 2 + 1] * 512); } g.closePath(); } g.stroke(); }
}
$('skintext').oninput = e => { skins[sel.skin] = e.target.value; refresh(); };
// ---- animation
function start(which, name) {
  if (name.startsWith('BOTH')) { play.legs = play.torso = name; play.t0.legs = play.t0.torso = play.time; }
  else { play[which] = name; play.t0[which] = play.time; const o = which === 'legs' ? 'torso' : 'legs'; if (play[o].startsWith('BOTH')) { play[o] = o === 'legs' ? 'LEGS_IDLE' : 'TORSO_STAND'; play.t0[o] = play.time; } }
  drawFilm(); refresh();
}
function drawFilm() {
  for (const [id, w, pre] of [['legsAnim', 'legs', 'LEGS'], ['torsoAnim', 'torso', 'TORSO']])
    $(id).replaceChildren(...ANIMS.filter(n => n.startsWith(pre) || n.startsWith('BOTH')).map(n => el('option', { value: n, textContent: n, selected: play[w] === n })));
  total = Math.max(...cfg.clips.map(c => c.raw + c.num), 1);
  const strip = (id, title, clips, at, heads) => el('div', {}, el('span', { textContent: title }), el('div', { className: 'strip' }, ...clips.map(c => {
    const b = el('button', { title: `${c.name}, ${c.num} frames`, className: (c.name === play.legs || c.name === play.torso ? 'on ' : '') + 'p-' + { B: 'both', T: 'upper', L: 'lower' }[c.name[0]], onclick: () => start(c.name[0] === 'T' ? 'torso' : 'legs', c.name) });
    b.setAttribute('aria-label', c.name); b.style.left = 100 * at(c) / total + '%'; b.style.width = 100 * c.num / total + '%'; return b; }), ...heads.map(h => el('i', { id: h }))));
  const nf = p => model[p] ? model[p].numFrames : 0;
  $('film').replaceChildren(strip('c', `animation.cfg counts ${total} frames: deaths, torso, legs`, cfg.clips, c => c.raw, ['head-cfg-l', 'head-cfg-t']),
    strip('u', `upper.md3 has ${nf('upper')}: deaths, torso`, cfg.clips.filter(c => c.name[0] !== 'L'), c => c.first, ['head-upper']),
    strip('l', `lower.md3 has ${nf('lower')}: deaths, legs`, cfg.clips.filter(c => c.name[0] !== 'T'), c => c.first, ['head-lower']));
}
$('legsAnim').onchange = e => start('legs', e.target.value); $('torsoAnim').onchange = e => start('torso', e.target.value);
$('cfgtext').oninput = e => { setCfg(e.target.value); drawFilm(); refresh(); };
$('cfgreset').onclick = () => { setCfg(origCfg()); $('cfgtext').value = cfgText; drawFilm(); refresh(); };
const origCfg = () => { const b = files[`models/players/${who}/animation.cfg`]; return b ? text(b) : ''; };
function setPlay(on) { play.on = on; for (const i of ['play', 'play2']) $(i).textContent = on ? 'Pause' : 'Play'; }
$('play').onclick = $('play2').onclick = () => setPlay(!play.on);
const step = d => { setPlay(false); const f = clip(play.legs).fps, n = Math.round((play.time - play.t0.legs) * f - (d > 0 ? .49 : -.49)) + d; const nt = play.t0.legs + n / f; if (n < 0) { const c = clip(play.legs); play.t0.legs -= (c.loop || c.num) / c.fps; play.t0.torso -= 0; } play.time = n < 0 ? play.t0.legs + ((clip(play.legs).loop || clip(play.legs).num) + n) / f : nt; dirty = true; };
$('back1').onclick = () => step(-1); $('fwd1').onclick = () => step(1);
$('lerp').onchange = e => { view.lerp = e.target.checked; };
// ---- vertices
$('vert').oninput = e => { sel.vert = +e.target.value; dirty = true; };
const drawShade = () => tabs('shade', [['texture', 'Texture'], ['normals', 'Normals as colours'], ['parts', 'One colour per part']], view.shade, v => { view.shade = v; drawShade(); });
drawShade();
// ---- bytes
const DESC = { header: 'Fixed size. Everything else is found through the offsets in here. Shift ofsTags by 4 and see the tag names no longer match.', frame: 'One entry per frame. The game only uses it to skip characters that are off screen.', tag: 'All tags of frame 0, then all tags of frame 1, and so on.',
  surface: 'Each surface begins with its own header. Its offsets count from the start of the surface, not of the file.', shader: 'For players the .skin file decides, so this is ignored. In Sarge’s files the first letter is even a zero byte.', triangle: 'Three vertex numbers per triangle, shared by all frames.', st: 'One texture position per vertex, shared by all frames.', xyz: 'All vertices of frame 0, then of frame 1, and so on. This is where nearly all the bytes go.' };
function chunks() {
  const b = bytes[sel.file], L = [{ id: 'header', label: 'Header', at: 0, struct: 'header', dims: [] }], m = model[sel.file]; if (!m) return L;
  L.push({ id: 'frames', label: 'Frames', at: m.ofsFrames, struct: 'frame', dims: [['Frame', m.numFrames]] }, { id: 'tags', label: 'Tags', at: m.ofsTags, struct: 'tag', dims: [['Frame', m.numFrames], ['Tag', m.numTags]] });
  m.surfs.forEach((s, i) => L.push({ id: 's' + i, label: `Surface ${s.name}`, at: s.at, struct: 'surface', dims: [], surf: s }, ...[['shaders', 'Shaders', s.shaders, 'shader', [['Shader', s.numShaders]]], ['tris', 'Triangles', s.tris, 'triangle', [['Triangle', s.numTris]]], ['st', 'Texture coordinates', s.st, 'st', [['Vertex', s.numVerts]]], ['xyz', 'Vertices', s.xyz, 'xyz', [['Frame', m.numFrames], ['Vertex', s.numVerts]]]]
    .map(([k, label, at, struct, dims]) => ({ id: `s${i}${k}`, label, at, struct, dims, surf: s, sub: true }))));
  for (const c of L) c.size = c.dims.reduce((a, d) => a * d[1], 1) * SIZE[c.struct];
  return L;
}
const curChunk = () => { const L = chunks(); return L.find(c => c.id === sel.chunk) || L[0]; };
let hot = -1;
function drawInspector() {
  tabs('filetabs', Object.entries(PARTS).map(([p, [, f]]) => [p, f, 'p-' + p]), sel.file, p => { sel.file = p; sel.chunk = 'header'; sel.idx = [0, 0]; hot = -1; drawInspector(); });
  const L = chunks(), c = curChunk(), b = bytes[sel.file], len = b.length;
  $('map').replaceChildren(...L.map(k => {
    const w = 100 * (k.size || 108) / len, i = el('i'); i.style.left = Math.min(99, 100 * k.at / len) + '%'; i.style.width = w + '%';
    const e = el('button', { className: k.sub ? 'sub' : '', onclick: () => { sel.chunk = k.id; sel.idx = [0, 0]; hot = -1; drawInspector(); } }, el('span', { textContent: k.label }), el('span', { className: 'where' }, i), el('span', { className: 'kb', textContent: k.size > 9999 ? `${Math.round(k.size / 1024)} KB` : `${num(k.size || 108)} B` }));
    e.setAttribute('aria-pressed', k.id === c.id); return e; }));
  drawEntry(c);
}
function drawEntry(c) {
  const p = sel.file, b = bytes[p], n = c.dims.map((d, i) => Math.max(0, Math.min(sel.idx[i], d[1] - 1))); sel.idx = [n[0] || 0, n[1] || 0];
  const at = c.at + (c.dims.length === 2 ? n[0] * c.dims[1][1] + n[1] : n[0] || 0) * SIZE[c.struct], empty = c.dims.some(d => !d[1]);
  $('inspwhat').textContent = `${DESC[c.struct]} ${empty ? 'This list is empty here.' : `These ${SIZE[c.struct]} bytes start at byte ${num(at)}.`}`;
  $('steps').replaceChildren(...c.dims.map(([l, m], i) => { const x = el('input', { type: 'number', id: 'step' + i, className: 'num', min: 0, max: m - 1, value: n[i] }); x.oninput = () => { sel.idx[i] = Math.max(0, Math.min(m - 1, parseInt(x.value) || 0)); drawBytes(curChunk(), true); }; return el('label', { htmlFor: x.id }, `${l} (0 to ${m - 1})`, x); }));
  drawBytes(c);
}
function drawBytes(c) {
  const p = sel.file, b = bytes[p], n = sel.idx, at = c.at + (c.dims.length === 2 ? n[0] * c.dims[1][1] + n[1] : n[0]) * SIZE[c.struct];
  if (c.dims.some(d => !d[1])) { $('hex').replaceChildren(); $('fields').replaceChildren(); return; }
  $('inspwhat').textContent = `${DESC[c.struct]} These ${SIZE[c.struct]} bytes start at byte ${num(at)}.`;
  const cells = [], rows = []; let o = 0;
  STRUCT[c.struct].forEach(([name, type, what], fi) => {
    const t = typeInfo(type), pick = () => { hot = hot === fi ? -1 : fi; mark(); }, wrap = el('div', { className: 'in' });
    for (let k = 0; k < t.n; k++) {
      const a = at + o + k * t.size;
      for (let j = 0; j < t.size; j++) cells.push(el('b', { textContent: b[a + j].toString(16).padStart(2, '0'), className: fi % 2 ? 'a' : '', onclick: pick }));
      const val = readValue(b, a, t.kind, t.size), x = el('input', { type: t.kind === 's' ? 'text' : 'number', step: t.kind === 'f' ? 'any' : 1, value: t.kind === 'f' ? +val.toFixed(4) : val, className: 'num mono' + (t.n === 1 ? ' wide' : ''), id: `f${fi}-${k}` });
      if (edits.patches.some(e => e.part === p && e.at === a)) x.classList.add('mod');
      x.setAttribute('aria-label', name + (t.n > 1 ? ` ${k}` : '')); x.onfocus = () => { hot = fi; mark(); };
      x.onchange = () => {
        let v = x.value; if (t.kind !== 's') { v = +v; if (!isFinite(v)) return; if (t.kind !== 'f') v = Math.trunc(v); if (t.kind === 'h') v = Math.max(-32768, Math.min(32767, v)); if (t.kind === 'n') v = Math.max(0, Math.min(65535, v)); }
        edits.patches = edits.patches.filter(e => !(e.part === p && e.at === a)); edits.patches.push({ part: p, at: a, kind: t.kind, size: t.size, val: v }); rebuild(p); refresh();
      };
      wrap.append(x);
    }
    o += t.n * t.size; rows.push(el('div', {}, el('span', { className: 'mono', textContent: name }), wrap, el('small', { textContent: what })));
    cells.slice(-t.n * t.size).forEach(e => e.dataset.f = fi);
  });
  $('hex').replaceChildren(...cells); $('fields').replaceChildren(...rows); mark();
  function mark() { cells.forEach(e => e.classList.toggle('on', +e.dataset.f === hot)); rows.forEach((e, i) => e.classList.toggle('on', i === hot)); }
}
$('filereset').onclick = () => { edits.patches = edits.patches.filter(e => e.part !== sel.file); rebuild(sel.file); drawInspector(); refresh(); };
// ---- faults
const FAULTS = [
  ['The torso sinks into the legs', 'tag_torso is misspelled, here “tag_tors”. The game finds no tag and uses the origin of the legs.', () => { const m = new Md3(base.lower); for (let i = 0; i < m.numTags; i++) if (m.tagName(i) === 'tag_torso') edits.names[`lower:${i}`] = 'tag_tors'; rebuild('lower'); }],
  ['The head floats above the body', 'The head was exported where it stood on the whole body, not around the neck. The game adds the tag positions once more.', () => { edits.shift = { part: 'head', by: [...pose.n.head.o] }; rebuild('head'); }],
  ['A part is dark with white lines', 'The surface is called h_face in the skin file but something else in the model. Without a match the game uses its default texture.', () => { skins.head = skins.head.split('\n').map(l => l.includes('tag_') || !l.includes(',') || /cigar/.test(l) ? l : 'h_face' + l.slice(l.indexOf(','))).join('\n'); sel.skin = 'head'; }],
  ['The legs jump once in every loop', 'The first LEGS line was changed from its right number by 3. The game measures the length of the torso block with this one line, so every leg move is now 3 frames off.', () => { let n = 0; setCfg(cfgText.split('\n').map(l => /^\s*\d/.test(l) && n++ === 13 ? l.replace(/\d+/, x => +x - 3) : l).join('\n')); play.legs = 'LEGS_RUN'; play.t0.legs = play.time; }],
  ['The weapon points backwards', 'tag_weapon has the right position but the wrong direction, turned by 180 degrees. Forward must be the first axis of the tag.', () => { const m = new Md3(base.upper); for (let i = 0; i < m.numTags; i++) if (m.tagName(i) === 'tag_weapon') { edits.tags[`upper:${i}:all`] = [0, 0, 0, 180, 0, 0]; sel.tag = ['upper', i]; } view.gun = true; rebuild('upper'); }],
  ['The legs disappear', 'numFrames in the header is too large. The game does not check this and would read past the end of the file. This page checks, and leaves the part out.', () => { edits.patches.push({ part: 'lower', at: 76, kind: 'i', size: 4, val: 5000 }); sel.file = 'lower'; sel.chunk = 'header'; rebuild('lower'); }],
];
let fault = -1;
function drawFaults() {
  $('faultlist').replaceChildren(...FAULTS.map(([t, d], i) => { const b = el('button', { onclick: () => { const was = fault; resetFiles(); fault = was === i ? -1 : i; if (fault >= 0) FAULTS[i][2](); drawFaults(); toggles(); refresh(true); } }, el('b', { textContent: t }), fault === i ? `${d} Press again to repair it.` : d); b.setAttribute('aria-pressed', fault === i); return b; }));
}
function resetFiles() {
  edits = freshEdits(); setSkins(skinSets.includes(skinSet) ? skinSet : skinSets[0]); setCfg(origCfg()); fault = -1; $('tagone').checked = false;
  for (const p of Object.keys(base)) rebuild(p);
}
$('reset').onclick = () => {
  setSkins(skinSets[0]); resetFiles(); Object.assign(view, { explode: 0, aimT: 0, aimH: 0, az: -0.8, el: .13, dist: 138, panX: 0, panY: 0, gun: true, shade: 'texture', lerp: true });
  for (const i of ['explode', 'aimT', 'aimH']) $(i).value = 0; $('lerp').checked = true;
  play.legs = 'LEGS_RUN'; play.torso = 'TORSO_STAND'; drawShade(); drawFaults(); toggles(); refresh(true);
};
// ---- stage
const TOG = { tTags: 'tags', tWire: 'wire', tBox: 'box', tGun: 'gun' };
const toggles = () => { for (const [id, k] of Object.entries(TOG)) $(id).setAttribute('aria-pressed', view[k]); };
for (const [id, k] of Object.entries(TOG)) $(id).onclick = () => { view[k] = !view[k]; toggles(); refresh(); };
for (const i of ['explode', 'aimT', 'aimH']) $(i).oninput = e => { view[i] = +e.target.value; };
const zoom = f => { view.dist = Math.max(40, Math.min(320, view.dist * f)); };
$('zin').onclick = () => zoom(.85); $('zout').onclick = () => zoom(1.18);
const turn = (dx, dy) => { view.az -= dx * .01; view.el = Math.max(-1.2, Math.min(1.45, view.el + dy * .01)); };
const pan = (dx, dy) => { const s = view.dist * .002; view.panX -= dx * s; view.panY += dy * s; };
let drag = null;                                     // {x, y, pan} while a button is held
canvas.onpointerdown = e => { drag = { x: e.clientX, y: e.clientY, pan: e.button === 1 }; canvas.setPointerCapture(e.pointerId); if (e.button === 1) e.preventDefault(); };
canvas.onmousedown = e => { if (e.button === 1) e.preventDefault(); };   // no middle-click autoscroll
canvas.onpointermove = e => {
  if (!drag) return;
  const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
  drag.x = e.clientX; drag.y = e.clientY;
  if (drag.pan) pan(dx, dy); else turn(dx, e.pointerType === 'touch' ? 0 : dy);
};
canvas.onpointerup = canvas.onpointercancel = () => { drag = null; };
// the wheel over the viewer zooms the model instead of scrolling the page; elsewhere the page scrolls
$('stage').addEventListener('wheel', e => {
  e.preventDefault();
  const d = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaMode === 2 ? e.deltaY * 100 : e.deltaY;
  zoom(Math.exp(d * 0.0015));
}, { passive: false });
// over the viewer: spacebar toggles play/pause, '.' and ',' step one frame; the page does not scroll
let overStage = false;
$('stage').addEventListener('mouseenter', () => { overStage = true; });
$('stage').addEventListener('mouseleave', () => { overStage = false; });
document.addEventListener('keydown', e => {
  if (!overStage) return;
  const a = document.activeElement;                       // don't steal keys from a text field
  if (a && (a.isContentEditable || a.tagName === 'TEXTAREA' || (a.tagName === 'INPUT' && !/^(button|submit|reset|checkbox|radio|range|color|file|image|hidden)$/.test(a.type)))) return;
  if (e.code === 'Space') { e.preventDefault(); if (!e.repeat) setPlay(!play.on); }
  else if (e.key === '.') { e.preventDefault(); if (!e.repeat) step(1); }
  else if (e.key === ',') { e.preventDefault(); if (!e.repeat) step(-1); }
});
canvas.onkeydown = e => { const k = { ArrowLeft: [-12, 0], ArrowRight: [12, 0], ArrowUp: [0, 10], ArrowDown: [0, -10] }[e.key]; if (k) { e.preventDefault(); turn(...k); } };
// each chapter switches on what it talks about
const SHOW = { tags: { tags: true }, vertices: { wire: true }, bytes: { wire: true } };
const seen = new IntersectionObserver(es => { for (const e of es) if (e.isIntersecting && sel.chapter !== e.target.id) { sel.chapter = e.target.id; Object.assign(view, { tags: false, wire: false, box: false }, SHOW[sel.chapter]); toggles(); } }, { rootMargin: '-60% 0px -35% 0px' });
document.querySelectorAll('main > section').forEach(s => seen.observe(s));
// ---- own models
let pak = null;
async function choose(name) {
  const st = $('pk3state'); st.textContent = `Reading ${name}…`;
  try {
    const dir = `models/players/${name}/`, f = {};
    const want = new Set(pak.names.filter(n => n.startsWith(dir) && !n.slice(dir.length).includes('/') && /\.(md3|skin|cfg|tga|jpe?g|png)$/.test(n) && !/_[12]\.md3$|\/icon_/.test(n)));
    await Promise.all([...want].map(async n => { f[n] = await pak.read(n); }));
    const refs = Object.keys(f).filter(n => n.endsWith('.skin')).flatMap(n => parseSkin(text(f[n]))).filter(r => r.shader).map(r => strip(r.shader));
    await Promise.all(pak.names.filter(n => !want.has(n) && /\.(tga|jpe?g|png)$/.test(n) && refs.includes(strip(n))).map(async n => { f[n] = await pak.read(n); }));
    const bad = await load(name, f); fault = -1; drawFaults(); $('sarge').hidden = false;
    st.textContent = `${name} is on the stage. Every section now shows this model.${bad.length ? ` Could not read ${bad.join(', ')}.` : ''}`;
  } catch (e) { st.textContent = `${name} could not be loaded. ${e.message}.`; }
}
async function openFile(file) {
  if (!file) return;
  try {
    pak = await openPk3(file); const names = [...new Set(pak.names.map(n => (n.match(/^models\/players\/([^/]+)\/lower\.md3$/) || [])[1]).filter(Boolean))].sort();
    if (!names.length) { $('pk3state').textContent = 'There is no player model in this file (models/players/name/lower.md3).'; return; }
    $('who').replaceChildren(...names.map(n => el('option', { value: n, textContent: n }))); $('wholabel').hidden = names.length < 2; await choose(names[0]);
  } catch (e) { $('pk3state').textContent = `Could not open ${file.name}. ${e.message}`; }
}
$('pk3').onchange = e => openFile(e.target.files[0]); $('who').onchange = e => choose(e.target.value);
$('sarge').onclick = async () => { await load('sarge', builtin); $('sarge').hidden = true; $('wholabel').hidden = true; $('pk3').value = ''; $('pk3state').textContent = ''; drawFaults(); };
const stage = $('stage'); stage.ondragover = e => e.preventDefault(); stage.ondrop = e => { e.preventDefault(); openFile(e.dataTransfer.files[0]); };

// ================================================================ go
setPlay(play.on); toggles(); drawFaults();
if (gl) {
  initGL();
  decodeImage('g.jpg', builtin[GUN + 'machinegun.jpg']).then(img => { gunTex = { file: 'machinegun.jpg', img }; return load('sarge', builtin); }).then(() => requestAnimationFrame(tick));
}
window.md3page = { view, play, sel, get model() { return model; }, get edits() { return edits; }, get pose() { return pose; }, messages, openFile, get cfg() { return cfg; } };
}
