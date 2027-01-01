/*
 * pak.js — read Quake III .pk3 / .pak archives (plain ZIP) in the browser.
 *
 * A .pk3 is just a ZIP file, and the engine only ever asks it for entries by
 * name, so this module implements the minimum of the ZIP format needed to do
 * the same:
 *  - end-of-central-directory record (scanned backwards from the end of file)
 *  - central directory entries: name, compression method, sizes, local-header
 *    offset (the central directory is authoritative; local headers can carry
 *    different name/extra lengths and data descriptors)
 *  - entry decompression: stored (method 0) or raw DEFLATE (method 8) via the
 *    browser's DecompressionStream('deflate-raw')
 *
 * On top of that it discovers player characters: directories under
 * models/players/<name>/ that carry head.md3, upper.md3, lower.md3 and
 * animation.cfg — exactly the set the viewer needs to render a player.
 */

const PAK = (() => {
  'use strict';

  const EOCD_SIG = 0x06054b50;   // "PK\x05\x06"
  const CD_SIG = 0x02014b50;     // "PK\x01\x02"
  const LOCAL_SIG = 0x04034b50;  // "PK\x03\x04"

  function findEOCD(dv, len) {
    const start = Math.max(0, len - 65557);   // comment can be up to 65535 bytes
    for (let i = len - 22; i >= start; i--) {
      if (dv.getUint32(i, true) === EOCD_SIG) return i;
    }
    throw new Error('not a ZIP/.pk3 file (no end-of-central-directory record)');
  }

  function parsePak(buffer) {
    const dv = new DataView(buffer);
    const len = buffer.byteLength;
    const e = findEOCD(dv, len);
    const count = dv.getUint16(e + 10, true);
    const cdOff = dv.getUint32(e + 16, true);
    if (count === 0xFFFF || cdOff === 0xFFFFFFFF) {
      throw new Error('ZIP64 archives are not supported');
    }

    const files = new Map();
    let p = cdOff;
    for (let i = 0; i < count; i++) {
      if (dv.getUint32(p, true) !== CD_SIG) {
        throw new Error('corrupt central directory at entry ' + i);
      }
      const flags = dv.getUint16(p + 8, true);
      const method = dv.getUint16(p + 10, true);
      const compSize = dv.getUint32(p + 20, true);
      const nameLen = dv.getUint16(p + 28, true);
      const extraLen = dv.getUint16(p + 30, true);
      const commentLen = dv.getUint16(p + 32, true);
      const localOff = dv.getUint32(p + 42, true);
      const name = new TextDecoder().decode(buffer.slice(p + 46, p + 46 + nameLen));
      if (flags & 0x0001) throw new Error('encrypted entry "' + name + '" is not supported');
      if (compSize === 0xFFFFFFFF) throw new Error('ZIP64 entry "' + name + '" is not supported');
      if (!name.endsWith('/')) files.set(name, { name, method, compSize, localOff });
      p += 46 + nameLen + extraLen + commentLen;
    }

    async function inflate(comp) {
      if (typeof DecompressionStream !== 'function') {
        throw new Error('this browser cannot decompress the pak (no DecompressionStream)');
      }
      const stream = new Blob([comp]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
      return await new Response(stream).arrayBuffer();
    }

    async function read(name) {
      const ent = files.get(name);
      if (!ent) throw new Error('no entry "' + name + '" in this pak');
      // the local header carries its own name/extra lengths, which may differ
      // from the central directory's
      const lp = ent.localOff;
      if (dv.getUint32(lp, true) !== LOCAL_SIG) {
        throw new Error('corrupt local header for "' + name + '"');
      }
      const dataStart = lp + 30 + dv.getUint16(lp + 26, true) + dv.getUint16(lp + 28, true);
      const comp = buffer.slice(dataStart, dataStart + ent.compSize);
      if (ent.method === 0) return comp;
      if (ent.method === 8) return inflate(comp);
      throw new Error('unsupported compression method ' + ent.method + ' for "' + name + '"');
    }

    async function readText(name) {
      return new TextDecoder().decode(await read(name));
    }

    function has(name) {
      return files.has(name);
    }

    function list(prefix) {
      const out = [];
      for (const name of files.keys()) if (name.startsWith(prefix)) out.push(name);
      return out;
    }

    // A player character is a directory under models/players/ that carries the
    // four files the viewer needs; anything else in the pak is ignored.
    function characters() {
      const dirs = new Map();
      for (const name of files.keys()) {
        const m = /^models\/players\/([^/]+)\/([^/]+)$/.exec(name);
        if (!m) continue;
        if (!dirs.has(m[1])) dirs.set(m[1], new Set());
        dirs.get(m[1]).add(m[2]);
      }
      const need = ['head.md3', 'upper.md3', 'lower.md3', 'animation.cfg'];
      const out = [];
      for (const [dir, set] of dirs) {
        if (need.every(f => set.has(f))) out.push(dir);
      }
      return out.sort();
    }

    return { files, read, readText, has, list, characters, entryCount: files.size };
  }

  return { parsePak };
})();