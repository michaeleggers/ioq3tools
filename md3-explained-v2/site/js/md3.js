/*
 * md3.js — Quake 3 MD3 format parser + asset loaders.
 *
 * Everything here mirrors the ioquake3 source:
 *  - struct layouts:      code/qcommon/qfiles.h
 *  - model loading:       code/renderergl2/tr_model.c (R_LoadMD3)
 *  - normal decoding:     code/renderergl2/tr_model.c (R_LoadMD3, XyzNormals loop)
 *  - animation.cfg:       code/cgame/cg_players.c (CG_ParseAnimationFile, CG_RunLerpFrame)
 *  - skin files:          code/renderergl2/tr_image.c (RE_RegisterSkin)
 *  - texture fallback:    code/renderergl2/tr_image.c (R_LoadImage extension probe)
 *  - TGA decoding:        code/renderercommon/tr_image_tga.c (TGA_LoadImage)
 */

const MD3 = (() => {
  'use strict';

  const MD3_IDENT = 0x33504449;      // "IDP3" read as little-endian uint32
  const MD3_VERSION = 15;
  const MD3_XYZ_SCALE = 1 / 64;      // vertex coordinates are int16 scaled by 64

  // Animation indices — code/game/bg_public.h (clientInfo_t animation order)
  const ANIM_NAMES = [
    'BOTH_DEATH1', 'BOTH_DEAD1', 'BOTH_DEATH2', 'BOTH_DEAD2', 'BOTH_DEATH3', 'BOTH_DEAD3',
    'TORSO_GESTURE', 'TORSO_ATTACK', 'TORSO_ATTACK2', 'TORSO_DROP', 'TORSO_RAISE',
    'TORSO_STAND', 'TORSO_STAND2',
    'LEGS_WALKCR', 'LEGS_WALK', 'LEGS_RUN', 'LEGS_BACK', 'LEGS_SWIM',
    'LEGS_JUMP', 'LEGS_LAND', 'LEGS_JUMPB', 'LEGS_LANDB', 'LEGS_IDLE', 'LEGS_IDLECR', 'LEGS_TURN',
    'TORSO_GETFLAG', 'TORSO_GUARDBASE', 'TORSO_PATROL', 'TORSO_FOLLOWME', 'TORSO_AFFIRMATIVE', 'TORSO_NEGATIVE'
  ];
  const MAX_ANIMATIONS = 31;         // up to TORSO_NEGATIVE
  const TORSO_GESTURE = 6;
  const LEGS_WALKCR = 13;
  const TORSO_GETFLAG = 25;
  const TORSO_NEGATIVE = 30;
  const TORSO_STAND = 11;
  const LEGS_IDLE = 22;

  /* ------------------------------------------------------------------ */
  /* helpers                                                             */
  /* ------------------------------------------------------------------ */

  function readString(dv, offset, maxLen) {
    let end = offset;
    const stop = Math.min(offset + maxLen, dv.byteLength);
    while (end < stop && dv.getUint8(end) !== 0) end++;
    let s = '';
    for (let i = offset; i < end; i++) s += String.fromCharCode(dv.getUint8(i));
    return s;
  }

  // Spherical normal compression — renderergl2/tr_model.c:
  //   lat = (normal >> 8) & 0xff,  lng = normal & 0xff   (both scaled to [0, 2π))
  //   x = cos(lat)·sin(lng),  y = sin(lat)·sin(lng),  z = cos(lng)
  function decodeNormal(n) {
    const lat = ((n >> 8) & 0xff) / 256 * Math.PI * 2;
    const lng = (n & 0xff) / 256 * Math.PI * 2;
    const sl = Math.sin(lat);
    return [Math.cos(lat) * Math.sin(lng), sl * Math.sin(lng), Math.cos(lng)];
  }

  // Tokenizer matching the engine's CommaParse usage: whitespace/comma separated,
  // "//" starts a comment that runs to end of line.
  function tokenize(text) {
    const tokens = [];
    let i = 0;
    while (i < text.length) {
      const c = text[i];
      if (c === '/' && text[i + 1] === '/') {
        while (i < text.length && text[i] !== '\n') i++;
        continue;
      }
      if (/[\s,]/.test(c)) { i++; continue; }
      let j = i;
      while (j < text.length && !/[\s,]/.test(text[j]) && !(text[j] === '/' && text[j + 1] === '/')) j++;
      tokens.push(text.slice(i, j));
      i = j;
    }
    return tokens;
  }

  /* ------------------------------------------------------------------ */
  /* MD3 binary parser                                                   */
  /* ------------------------------------------------------------------ */

  function parseMD3(buffer) {
    const dv = new DataView(buffer);
    const ident = dv.getUint32(0, true);
    const version = dv.getInt32(4, true);
    if (ident !== MD3_IDENT) {
      throw new Error('Not an MD3 file (ident 0x' + ident.toString(16) + ', expected 0x33504449 "IDP3")');
    }
    if (version !== MD3_VERSION) {
      throw new Error('Unsupported MD3 version ' + version + ' (expected ' + MD3_VERSION + ')');
    }

    const header = {
      ident,
      version,
      name: readString(dv, 8, 64),
      flags: dv.getInt32(72, true),
      numFrames: dv.getInt32(76, true),
      numTags: dv.getInt32(80, true),
      numSurfaces: dv.getInt32(84, true),
      numSkins: dv.getInt32(88, true),
      ofsFrames: dv.getInt32(92, true),
      ofsTags: dv.getInt32(96, true),
      ofsSurfaces: dv.getInt32(100, true),
      ofsEnd: dv.getInt32(104, true)
    };

    // md3Frame_t — 56 bytes each
    const frames = [];
    for (let i = 0; i < header.numFrames; i++) {
      const o = header.ofsFrames + i * 56;
      frames.push({
        bounds: [
          [dv.getFloat32(o, true), dv.getFloat32(o + 4, true), dv.getFloat32(o + 8, true)],
          [dv.getFloat32(o + 12, true), dv.getFloat32(o + 16, true), dv.getFloat32(o + 20, true)]
        ],
        localOrigin: [dv.getFloat32(o + 24, true), dv.getFloat32(o + 28, true), dv.getFloat32(o + 32, true)],
        radius: dv.getFloat32(o + 36, true),
        name: readString(dv, o + 40, 16)
      });
    }

    // md3Tag_t — 112 bytes each, ONE SET PER FRAME (numFrames × numTags entries)
    const tags = [];
    for (let f = 0; f < header.numFrames; f++) {
      const frameTags = [];
      for (let t = 0; t < header.numTags; t++) {
        const o = header.ofsTags + (f * header.numTags + t) * 112;
        const origin = [dv.getFloat32(o + 64, true), dv.getFloat32(o + 68, true), dv.getFloat32(o + 72, true)];
        const axis = [];
        for (let a = 0; a < 3; a++) {
          axis.push([
            dv.getFloat32(o + 76 + a * 12, true),
            dv.getFloat32(o + 80 + a * 12, true),
            dv.getFloat32(o + 84 + a * 12, true)
          ]);
        }
        frameTags.push({ name: readString(dv, o, 64), origin, axis });
      }
      tags.push(frameTags);
    }

    // md3Surface_t — chained via ofsEnd (relative to each surface start)
    const surfaces = [];
    let surf = header.ofsSurfaces;
    for (let s = 0; s < header.numSurfaces; s++) {
      const so = surf;
      if (dv.getUint32(so, true) !== MD3_IDENT) {
        throw new Error('Bad surface header at offset ' + so);
      }
      const name = readString(dv, so + 4, 64);
      const numFrames = dv.getInt32(so + 72, true);
      const numShaders = dv.getInt32(so + 76, true);
      const numVerts = dv.getInt32(so + 80, true);
      const numTriangles = dv.getInt32(so + 84, true);
      const ofsTriangles = dv.getInt32(so + 88, true);
      const ofsShaders = dv.getInt32(so + 92, true);
      const ofsSt = dv.getInt32(so + 96, true);
      const ofsXyzNormals = dv.getInt32(so + 100, true);
      const ofsEnd = dv.getInt32(so + 104, true);

      // md3Shader_t — 68 bytes: name[64] + shaderIndex. Player models: names are empty.
      const shaders = [];
      for (let i = 0; i < numShaders; i++) {
        const ho = so + ofsShaders + i * 68;
        shaders.push({ name: readString(dv, ho, 64), shaderIndex: dv.getInt32(ho + 64, true) });
      }

      // md3Triangle_t — 3 vertex indexes each (engine winding: CW around outward normal)
      const triangles = [];
      for (let i = 0; i < numTriangles; i++) {
        const to = so + ofsTriangles + i * 12;
        triangles.push([dv.getInt32(to, true), dv.getInt32(to + 4, true), dv.getInt32(to + 8, true)]);
      }

      // md3St_t — 2 floats (u, v), shared across all frames
      const st = [];
      let minU = Infinity, maxU = -Infinity, minV = Infinity, maxV = -Infinity;
      for (let i = 0; i < numVerts; i++) {
        const sto = so + ofsSt + i * 8;
        const u = dv.getFloat32(sto, true), v = dv.getFloat32(sto + 4, true);
        st.push([u, v]);
        if (u < minU) minU = u; if (u > maxU) maxU = u;
        if (v < minV) minV = v; if (v > maxV) maxV = v;
      }

      // md3XyzNormal_t — 8 bytes: xyz int16 × 3 + normal uint16.
      // FRAME-MAJOR layout: frame f, vertex i  →  (f·numVerts + i) · 8
      const positions = new Float32Array(numFrames * numVerts * 3);
      const normals = new Float32Array(numFrames * numVerts * 3);
      // keep the raw bytes of vertex 0 / frame 0 for the docs "decode demo"
      const v0o = so + ofsXyzNormals;
      const firstVertRaw = {
        bytes: Array.from(new Uint8Array(buffer, v0o, 8)),
        xyz: [dv.getInt16(v0o, true), dv.getInt16(v0o + 2, true), dv.getInt16(v0o + 4, true)],
        normalRaw: dv.getUint16(v0o + 6, true)
      };
      for (let f = 0; f < numFrames; f++) {
        for (let i = 0; i < numVerts; i++) {
          const vo = so + ofsXyzNormals + (f * numVerts + i) * 8;
          const k = (f * numVerts + i) * 3;
          positions[k]     = dv.getInt16(vo, true) * MD3_XYZ_SCALE;
          positions[k + 1] = dv.getInt16(vo + 2, true) * MD3_XYZ_SCALE;
          positions[k + 2] = dv.getInt16(vo + 4, true) * MD3_XYZ_SCALE;
          const n = decodeNormal(dv.getUint16(vo + 6, true));
          normals[k] = n[0]; normals[k + 1] = n[1]; normals[k + 2] = n[2];
        }
      }

      surfaces.push({
        name, numFrames, numVerts, numTriangles, numShaders,
        shaders, triangles, st, positions, normals, firstVertRaw,
        uvBounds: { minU, maxU, minV, maxV },
        ofsEnd
      });
      surf += ofsEnd;
    }

    return {
      header,
      frames,
      tags,          // tags[frameIndex][tagIndex]
      surfaces,
      byteLength: header.ofsEnd,
      headerBytes: new Uint8Array(buffer, 0, Math.min(108, dv.byteLength))
    };
  }

  /* ------------------------------------------------------------------ */
  /* animation.cfg — replicates CG_ParseAnimationFile                    */
  /* ------------------------------------------------------------------ */

  function parseAnimationCfg(text) {
    const tokens = tokenize(text);
    const params = { sex: null, headoffset: null, footsteps: null, fixedlegs: false, fixedtorso: false };
    let p = 0;

    // Optional parameters before the animation table.
    while (p < tokens.length) {
      const t = tokens[p];
      if (/^[0-9-]/.test(t)) break;               // numeric token → animation table starts
      const key = t.toLowerCase();
      if (key === 'footsteps') { params.footsteps = tokens[++p]; }
      else if (key === 'headoffset') { params.headoffset = [Number(tokens[++p]), Number(tokens[++p]), Number(tokens[++p])]; }
      else if (key === 'sex') { params.sex = tokens[++p]; }
      else if (key === 'fixedlegs') { params.fixedlegs = true; }
      else if (key === 'fixedtorso') { params.fixedtorso = true; }
      p++;
    }

    const anims = [];
    let skip = 0;
    for (let i = 0; i < MAX_ANIMATIONS && p < tokens.length; i++) {
      const firstFrameRaw = parseInt(tokens[p++], 10);
      let numFrames = parseInt(tokens[p++], 10);
      const loopFrames = parseInt(tokens[p++], 10);
      const fps = parseFloat(tokens[p++]);
      let reversed = false;
      if (numFrames < 0) { numFrames = -numFrames; reversed = true; }

      // The engine computes `skip` at LEGS_WALKCR and shifts every leg animation
      // down by it, because upper.md3 and lower.md3 have different frame counts
      // for the shared part of the timeline.
      if (i === LEGS_WALKCR && anims[TORSO_GESTURE]) {
        skip = firstFrameRaw - anims[TORSO_GESTURE].firstFrameRaw;
      }

      const isLeg = i >= LEGS_WALKCR && i < TORSO_GETFLAG;
      anims.push({
        index: i,
        name: ANIM_NAMES[i],
        firstFrameRaw,
        firstFrame: isLeg ? firstFrameRaw - skip : firstFrameRaw,
        numFrames, loopFrames, fps, reversed,
        isLeg,
        isTorso: !isLeg,
        isDeath: i <= 5,
        isFlag: i >= TORSO_GETFLAG,
        filledFromGesture: false,
        drives: isLeg ? 'lower.md3' : 'upper.md3'
      });
    }

    // Entries 25..30 (flag animations) that the cfg omits are filled with copies
    // of TORSO_GESTURE by the engine.
    for (let i = anims.length; i < MAX_ANIMATIONS; i++) {
      if (i >= TORSO_GETFLAG && anims[TORSO_GESTURE]) {
        const g = anims[TORSO_GESTURE];
        anims.push({ ...g, index: i, name: ANIM_NAMES[i], filledFromGesture: true });
      }
    }

    return { params, anims, skip, raw: text };
  }

  // Continuous frame position for playback time t (ms) — replicates CG_RunLerpFrame.
  // `loopOverride` (optional) replaces anim.loopFrames: the viewer passes the
  // effective loop count, which is anim.numFrames when looping is forced on a
  // one-shot — the wrap below then restarts the whole animation at frame 0.
  function animationFrameAt(anim, tMs, loopOverride) {
    const frameLerp = 1000 / anim.fps;
    const loop = loopOverride === undefined ? anim.loopFrames : loopOverride;
    let f = tMs / frameLerp;
    let stuck = false;
    if (f >= anim.numFrames) {
      if (loop > 0) {
        f = anim.numFrames - loop + ((f - anim.numFrames) % loop);
      } else {
        f = anim.numFrames - 1;   // "stuck at the end" until re-triggered
        stuck = true;
      }
    }
    const frame = anim.reversed
      ? anim.firstFrame + anim.numFrames - 1 - f
      : anim.firstFrame + f;
    return { f, frame, frameLerp, stuck };
  }

  /* ------------------------------------------------------------------ */
  /* skin files — replicates RE_RegisterSkin                             */
  /* ------------------------------------------------------------------ */

  function parseSkinFile(text) {
    const tokens = tokenize(text);
    const entries = [];
    const map = {};                 // lowercased surface name → texture path
    let i = 0;
    while (i < tokens.length) {
      const surface = tokens[i++];
      if (surface.includes('tag_')) continue;   // engine skips tag entries (no texture consumed)
      const texture = i < tokens.length ? tokens[i++] : null;
      // Windows-authored .skin files write texture paths with backslashes
      // ("models\players\katsumi\head.tga"); the engine tolerates them
      // ("damn path names", tr_image.c), so normalize to slashes here —
      // otherwise the path never matches an entry inside a .pk3.
      const tex = texture ? texture.replace(/\\/g, '/') : null;
      entries.push({ surface, texture: tex });
      if (tex) map[surface.toLowerCase()] = tex;
    }
    return { entries, map, raw: text };
  }

  /* ------------------------------------------------------------------ */
  /* TGA decoder — replicates renderercommon/tr_image_tga.c              */
  /* ------------------------------------------------------------------ */

  function decodeTGA(buffer) {
    const dv = new DataView(buffer);
    const idLength = dv.getUint8(0);
    const ctype = dv.getUint8(2);
    const width = dv.getUint16(12, true);
    const height = dv.getUint16(14, true);
    const pixelSize = dv.getUint8(16);          // bits per pixel
    // The engine ignores the 0x20 "top-left" descriptor bit (just warns) and
    // always reads rows bottom-to-top. We do the same.
    let off = 18 + idLength;
    const bpp = pixelSize / 8;
    const data = new Uint8Array(width * height * 4);

    const readPixel = (o) => {
      // file order is B, G, R, A → output R, G, B, A
      const b = dv.getUint8(o), g = dv.getUint8(o + 1), r = dv.getUint8(o + 2);
      const a = bpp === 4 ? dv.getUint8(o + 3) : 255;
      return [r, g, b, a];
    };

    if (ctype === 2) {
      // uncompressed: rows stored bottom-to-top
      for (let row = 0; row < height; row++) {
        const outRow = height - 1 - row;
        for (let x = 0; x < width; x++) {
          const [r, g, b, a] = readPixel(off); off += bpp;
          const k = (outRow * width + x) * 4;
          data[k] = r; data[k + 1] = g; data[k + 2] = b; data[k + 3] = a;
        }
      }
    } else if (ctype === 10) {
      // RLE compressed
      for (let row = 0; row < height; row++) {
        const outRow = height - 1 - row;
        let x = 0;
        while (x < width) {
          const header = dv.getUint8(off++);
          const count = 1 + (header & 0x7f);
          if (header & 0x80) {
            const [r, g, b, a] = readPixel(off); off += bpp;
            for (let c = 0; c < count && x < width; c++, x++) {
              const k = (outRow * width + x) * 4;
              data[k] = r; data[k + 1] = g; data[k + 2] = b; data[k + 3] = a;
            }
          } else {
            for (let c = 0; c < count && x < width; c++, x++) {
              const [r, g, b, a] = readPixel(off); off += bpp;
              const k = (outRow * width + x) * 4;
              data[k] = r; data[k + 1] = g; data[k + 2] = b; data[k + 3] = a;
            }
          }
        }
      }
    } else if (ctype === 3) {
      // 8-bit grayscale
      for (let row = 0; row < height; row++) {
        const outRow = height - 1 - row;
        for (let x = 0; x < width; x++) {
          const v = dv.getUint8(off++);
          const k = (outRow * width + x) * 4;
          data[k] = v; data[k + 1] = v; data[k + 2] = v; data[k + 3] = 255;
        }
      }
    } else {
      throw new Error('Unsupported TGA type ' + ctype + ' (only 2/3/10 supported, like the engine)');
    }

    return { width, height, data, type: ctype, bitDepth: pixelSize };
  }

  /* ------------------------------------------------------------------ */
  /* texture loading with the engine's extension fallback                */
  /* ------------------------------------------------------------------ */

  const textureCache = new Map();
  const resolvedCache = new Map();   // source id + q3Path → file actually loaded

  // q3Path looks like "models/players/grunt/grunt.tga".
  // The pk3 ships .jpg files, so — exactly like R_LoadImage — we probe
  // png / tga / jpg / jpeg when the requested extension is missing.
  function extVariants(path) {
    const dot = path.lastIndexOf('.');
    const base = dot >= 0 ? path.slice(0, dot) : path;
    const out = [path];
    for (const e of ['.png', '.tga', '.jpg', '.jpeg']) {
      const c = base + e;
      if (c !== path) out.push(c);
    }
    return out;
  }

  // Default source: the pre-extracted assets/ tree served over HTTP.
  // "models/players/grunt/grunt.tga" → served from "assets/players/grunt/grunt.tga"
  const HTTP_SOURCE = {
    id: 'http',
    candidates: q3Path => extVariants(q3Path.replace(/^models\//, 'assets/')),
    readBinary: async path => {
      const resp = await fetch(path);
      if (!resp.ok) throw new Error(path + ': ' + resp.status);
      return resp.arrayBuffer();
    }
  };

  // A source is { id, candidates(q3Path), readBinary(path) }: where the bytes
  // for a path come from (HTTP tree or a user-opened .pk3 ZIP).
  async function loadTexture(q3Path, source) {
    const src = source || HTTP_SOURCE;
    const key = src.id + '|' + q3Path;
    if (textureCache.has(key)) return textureCache.get(key);

    for (const c of src.candidates(q3Path)) {
      let buf;
      try { buf = await src.readBinary(c); } catch (e) { continue; }
      let tex;
      if (c.toLowerCase().endsWith('.tga')) {
        const t = decodeTGA(buf);
        tex = new THREE.DataTexture(t.data, t.width, t.height);
        tex.generateMipmaps = false;
      } else {
        const mime = c.toLowerCase().endsWith('.png') ? 'image/png' : 'image/jpeg';
        const bmp = await createImageBitmap(new Blob([buf], { type: mime }));
        tex = new THREE.Texture(bmp);
      }
      tex.magFilter = THREE.LinearFilter;
      tex.minFilter = THREE.LinearFilter;
      tex.flipY = false;                       // Q3 samples v=0 at the TOP row of the image
      tex.encoding = THREE.sRGBEncoding;
      tex.needsUpdate = true;
      textureCache.set(key, tex);
      resolvedCache.set(key, c);
      return tex;
    }
    throw new Error('Texture not found for "' + q3Path + '" (tried ' + src.candidates(q3Path).join(', ') + ')');
  }

  /* ------------------------------------------------------------------ */
  /* hex helpers for the documentation panel                             */
  /* ------------------------------------------------------------------ */

  function hexByte(b) { return b.toString(16).padStart(2, '0').toUpperCase(); }

  function hexDump(bytes, bytesPerRow = 16) {
    const lines = [];
    for (let i = 0; i < bytes.length; i += bytesPerRow) {
      const row = bytes.slice(i, Math.min(i + bytesPerRow, bytes.length));
      const hex = Array.from(row, hexByte).join(' ');
      const ascii = Array.from(row, b => (b >= 32 && b < 127) ? String.fromCharCode(b) : '.').join('');
      lines.push({ offset: i, hex, ascii });
    }
    return lines;
  }

  function resolvedPath(q3Path, source) {
    const src = source || HTTP_SOURCE;
    return resolvedCache.get(src.id + '|' + q3Path) || null;
  }

  return {
    MD3_IDENT, MD3_VERSION, MD3_XYZ_SCALE,
    ANIM_NAMES, MAX_ANIMATIONS,
    TORSO_GESTURE, LEGS_WALKCR, TORSO_GETFLAG, TORSO_NEGATIVE, TORSO_STAND, LEGS_IDLE,
    parseMD3, decodeNormal, parseAnimationCfg, animationFrameAt,
    parseSkinFile, decodeTGA, loadTexture, resolvedPath, extVariants, tokenize, hexDump, hexByte
  };
})();