/*
 * app.js — UI wiring + live documentation.
 *
 * Every number shown in the left-hand docs is parsed from the actual pak0.pk3
 * assets at runtime by js/md3.js (a faithful port of the ioquake3 loaders).
 */

(() => {
  'use strict';

  const $ = s => document.querySelector(s);
  const $$ = s => Array.from(document.querySelectorAll(s));
  const fmt = (v, d = 2) => Number(v).toFixed(d);
  const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const v3 = a => `(${fmt(a[0])}, ${fmt(a[1])}, ${fmt(a[2])})`;

  const PARTS = ['head', 'upper', 'lower'];
  const PART_FILE = { head: 'head.md3', upper: 'upper.md3', lower: 'lower.md3' };
  const VIS_KEY = { head: 'head', upper: 'torso', lower: 'legs' };

  // role of a tag, keyed by "<model>:<name>" — the same name can mean different
  // things in different files (upper.md3 carries a vestigial tag_torso that the
  // engine never reads; the torso attaches via lower.md3's tag_torso)
  const TAG_ROLES = {
    'lower:tag_torso':  { attaches: 'upper.md3 — the torso is placed on this tag', ref: 'cg_players.c:2348' },
    'upper:tag_head':   { attaches: 'head.md3 — the head is placed on this tag',   ref: 'cg_players.c:2574' },
    'upper:tag_weapon': { attaches: 'the carried weapon (first-person & world)',   ref: 'cg_weapons.c:1252' },
    'upper:tag_barrel': { attaches: 'the weapon\'s barrel / muzzle reference',     ref: 'cg_weapons.c:1283' },
    'upper:tag_torso':  { attaches: 'not read by the engine — the torso attaches via lower.md3\'s tag_torso', ref: '' },
    'head:tag_head':    { attaches: 'not read by the engine — the head attaches via upper.md3\'s tag_head',   ref: '' }
  };

  let viewer = null;
  const state = { char: 'grunt', part: 'upper', skin: 'default', animIndex: MD3.LEGS_IDLE, scrubbing: false };
  let timeline = null;
  const userChars = [];   // characters discovered in pak files the user opened

  /* ---- asset sources ------------------------------------------------
   * A source tells the viewer where a character's files come from:
   * the extracted assets/ tree (built-ins) or a user-opened .pk3 ZIP.
   */

  // q3Path → path relative to the character directory — the same convention
  // readBinary/readText use, so candidates must not carry the base/prefix.
  function relOf(q3Path, dir) {
    return q3Path.startsWith(dir) ? q3Path.slice(dir.length) : q3Path;
  }

  function builtinSource(name) {
    const base = 'assets/players/' + name + '/';
    return {
      id: 'http:' + name,
      readBinary: rel => fetch(base + rel).then(r => { if (!r.ok) throw new Error(rel + ': ' + r.status); return r.arrayBuffer(); }),
      readText: rel => fetch(base + rel).then(r => { if (!r.ok) throw new Error(rel + ': ' + r.status); return r.text(); }),
      candidates: q3Path => MD3.extVariants(relOf(q3Path, 'models/players/' + name + '/')),
      skinVariants: async () => ['default', 'red', 'blue', 'stripe', 'daemia', 'krusade']
    };
  }

  function pakSource(pak, char) {
    const prefix = 'models/players/' + char + '/';
    return {
      id: 'pak:' + pak.fileName + ':' + char,
      readBinary: rel => pak.read(prefix + rel),
      readText: rel => pak.readText(prefix + rel),
      candidates: q3Path => MD3.extVariants(relOf(q3Path, prefix)),
      skinVariants: async () => {
        // discover the variants from the .skin files actually in the pak
        const set = new Set();
        for (const name of pak.list(prefix)) {
          const m = /^(?:head|upper|lower)_(.+)\.skin$/.exec(name.slice(prefix.length));
          if (m) set.add(m[1]);
        }
        return [...set].sort();
      }
    };
  }

  /* ================================================================== */
  /* boot                                                                */
  /* ================================================================== */

  async function init() {
    if (location.protocol === 'file:') {
      showError('This page must be served over HTTP(S) — browsers block fetch of the .md3 assets on file:// URLs. Deploy the site/ folder to any static web server, or for a local preview run e.g.  python3 -m http.server 8000  inside site/ and open http://localhost:8000/');
      return;
    }
    viewer = new MD3Viewer($('#viewport'));
    viewer.onFrame = onFrame;
    viewer.onSelectTag = onSelectTag;
    viewer.onPlayState = syncPlayButton;
    timeline = $('#timeline');
    wireControls();
    const q = new URLSearchParams(location.search);
    let source = null;
    let char = null;
    if (q.has('pak')) {
      // debug/test hook: load a pak over HTTP instead of via the file picker
      const res = await openPakUrl(q.get('pak'));
      if (res && res.chars.length) {
        char = res.chars.includes(q.get('char')) ? q.get('char') : res.chars[0];
        const entry = userChars.find(u => u.char === char && u.pakName === res.pak.fileName);
        source = entry ? entry.source : null;
        if (entry) $('#pak-char-select').value = entry.key;
      }
    }
    if (!char) char = ['grunt', 'major', 'sarge', 'visor'].includes(q.get('char')) ? q.get('char') : 'grunt';
    await loadCharacter(char, source);
  }

  /* ---- opening a user pak ------------------------------------------- */

  function registerPak(fileName, buffer) {
    const status = $('#pak-status');
    status.hidden = false;
    let pak;
    try {
      pak = PAK.parsePak(buffer);
      pak.fileName = fileName;
    } catch (e) {
      status.textContent = 'Could not read "' + fileName + '": ' + e.message;
      return null;
    }
    const chars = pak.characters();
    if (!chars.length) {
      status.textContent = '"' + fileName + '" contains no player characters — a character needs models/players/<name>/ with head.md3, upper.md3, lower.md3 and animation.cfg.';
      return null;
    }
    for (const c of chars) {
      const key = fileName + ':' + c;
      const entry = { key, char: c, pakName: fileName, source: pakSource(pak, c) };
      // re-opening the same pak must not stack duplicates in the dropdown:
      // the new parse overwrites the old entry for that character.
      const i = userChars.findIndex(u => u.key === key);
      if (i >= 0) userChars[i] = entry; else userChars.push(entry);
    }
    refreshPakSelect();
    status.textContent = chars.length + ' character' + (chars.length === 1 ? '' : 's') +
      ' in ' + fileName + ': ' + chars.join(', ') + ' — pick one in the dropdown.';
    return { pak, chars };
  }

  async function openPakFile(file) {
    const res = registerPak(file.name, await file.arrayBuffer());
    // the character should appear right away — with a single character the
    // dropdown's only option is pre-selected, so picking it fires no change.
    // if the character already on screen came from this pak, reload that one;
    // otherwise fall back to the first character.
    if (res && res.chars.length) {
      const name = res.chars.includes(state.char) ? state.char : res.chars[0];
      const entry = userChars.find(u => u.key === file.name + ':' + name);
      if (entry) {
        $('#pak-char-select').value = entry.key;
        await loadCharacter(entry.char, entry.source);
      }
    }
    return res;
  }

  async function openPakUrl(url) {
    let buf;
    try {
      const r = await fetch(url);
      if (!r.ok) throw new Error('HTTP ' + r.status);
      buf = await r.arrayBuffer();
    } catch (e) {
      const status = $('#pak-status');
      status.hidden = false;
      status.textContent = 'Could not fetch "' + url + '": ' + e.message;
      return null;
    }
    return registerPak(url.split('/').pop(), buf);
  }

  function refreshPakSelect() {
    const sel = $('#pak-char-select');
    sel.innerHTML = '';
    for (const e of userChars) {
      const opt = document.createElement('option');
      opt.value = e.key;
      opt.textContent = e.char + '  (' + e.pakName + ')';
      sel.appendChild(opt);
    }
    sel.hidden = userChars.length === 0;
  }

  function showError(msg) {
    const el = $('#error');
    el.hidden = false;
    el.textContent = msg;
  }

  async function loadCharacter(name, source) {
    state.char = name;
    state.skin = 'default';
    state.animIndex = MD3.LEGS_IDLE;
    $('#hud').innerHTML = '<div class="hud-title">loading ' + esc(name) + '…</div>';
    try {
      await viewer.loadCharacter(name, source || builtinSource(name));
    } catch (e) {
      showError('Failed to load character "' + name + '": ' + e.message);
      return;
    }
    $('#error').hidden = true;
    for (const b of $('#char-buttons').children) b.classList.toggle('active', b.dataset.char === name);
    populateSkinSelect();
    populateAnimSelect();
    renderAll();
    syncPlayButton(viewer.player.playing);
    // debug params: ?only=head|torso|legs  ?explode=0..1
    const q = new URLSearchParams(location.search);
    if (q.has('only')) {
      const only = q.get('only');
      for (const p of ['head', 'torso', 'legs']) {
        viewer.setPartVisible(p, p === only);
        const cb = $('input[data-part="' + p + '"]');
        if (cb) cb.checked = p === only;
      }
    }
    if (q.has('explode')) {
      const v = parseFloat(q.get('explode'));
      viewer.setExplode(v);
      viewer.fitCamera(false);
      $('#explode').value = String(v);
      $('#explode-val').textContent = Math.round(v * 100) + '%';
    }
    if (q.has('wire')) {
      viewer.setWireframe(true);
      $('#tg-wire').checked = true;
    }
    if (q.has('normals')) {
      viewer.setNormals(true);
      $('#tg-normals').checked = true;
    }
    if (q.has('skin') && viewer.availableSkins.includes(q.get('skin'))) {
      state.skin = q.get('skin');
      $('#skin-select').value = state.skin;
      await viewer.setSkin(state.skin);
      renderSkins();
    }
    if (q.has('anim')) {
      const i = parseInt(q.get('anim'), 10);
      if (i >= 0 && i < viewer.character.cfg.anims.length) selectAnimation(i);
    }
    if (q.has('loop')) {   // debug/test hook: check the Force-loop checkbox
      $('#tg-loop').checked = true;
      viewer.setForceLoop(true);
      // resize the scrub track like the checkbox listener does — a programmatic
      // .checked = true does not fire 'change'
      $('#scrub').max = scrubMax(viewer.character.cfg.anims[state.animIndex]);
    }
    if (q.has('time')) viewer.player.time = parseFloat(q.get('time'));   // ms into the animation
    if (q.has('paused')) viewer.pause();                                 // freeze at ?time (screenshots)
    // ?section=id shows a single doc section from its top (no scrolling needed)
    if (q.has('section')) {
      for (const s of $$('#doc > section')) s.style.display = s.id === q.get('section') ? '' : 'none';
      const nav = $('#docnav');
      if (nav) nav.style.display = 'none';
    }
  }

  /* ================================================================== */
  /* controls                                                            */
  /* ================================================================== */

  function wireControls() {
    for (const b of $('#char-buttons').children) {
      b.addEventListener('click', () => loadCharacter(b.dataset.char));
    }

    $('#skin-select').addEventListener('change', async e => {
      state.skin = e.target.value;
      await viewer.setSkin(state.skin);
      renderSkins();
    });

    $('#anim-select').addEventListener('change', e => {
      state.animIndex = parseInt(e.target.value, 10);
      viewer.setAnimation(state.animIndex);
      const anim = viewer.character.cfg.anims[state.animIndex];
      $('#scrub').max = scrubMax(anim);
      $('#scrub').value = 0;
      renderAnimationTable();
      drawTimeline(currentPlayhead());
    });

    $('#play-btn').addEventListener('click', () => {
      if (viewer.player.playing) viewer.pause(); else viewer.play();
    });

    const scrub = $('#scrub');
    scrub.addEventListener('pointerdown', () => { state.scrubbing = true; });
    scrub.addEventListener('pointerup', () => { state.scrubbing = false; });
    scrub.addEventListener('input', () => {
      viewer.seek(parseFloat(scrub.value));
      if (!viewer.player.playing) syncPlayButton(false);
    });

    $('#speed').addEventListener('input', e => {
      const v = parseFloat(e.target.value);
      viewer.setSpeed(v);
      $('#speed-val').textContent = v.toFixed(1) + '×';
    });

    $('#tg-loop').addEventListener('change', e => {
      viewer.setForceLoop(e.target.checked);
      // toggling changes the playback range, so the scrub track changes with it
      $('#scrub').max = scrubMax(viewer.character.cfg.anims[state.animIndex]);
    });

    $('#tg-tags').addEventListener('change', e => viewer.setTags(e.target.checked));
    $('#tg-labels').addEventListener('change', e => viewer.setLabels(e.target.checked));
    $('#tg-wire').addEventListener('change', e => viewer.setWireframe(e.target.checked));
    $('#tg-normals').addEventListener('change', e => viewer.setNormals(e.target.checked));
    $('#tg-shade').addEventListener('change', e => viewer.setShading(e.target.checked));
    $('#tg-grid').addEventListener('change', e => viewer.setGrid(e.target.checked));

    $('#explode').addEventListener('input', e => {
      const v = parseFloat(e.target.value);
      viewer.setExplode(v);
      viewer.fitCamera(false);
      $('#explode-val').textContent = Math.round(v * 100) + '%';
    });

    for (const cb of $$('input[data-part]')) {
      cb.addEventListener('change', () => viewer.setPartVisible(cb.dataset.part, cb.checked));
    }

    $('#cam-reset').addEventListener('click', () => viewer.resetCamera());

    $('#pak-open').addEventListener('click', () => $('#pak-input').click());
    $('#pak-input').addEventListener('change', async e => {
      const file = e.target.files[0];
      e.target.value = '';          // allow re-opening the same file later
      if (file) await openPakFile(file);
    });
    $('#pak-char-select').addEventListener('change', e => {
      const entry = userChars.find(u => u.key === e.target.value);
      if (entry) loadCharacter(entry.char, entry.source);
    });

    $('#part-select').addEventListener('change', e => {
      state.part = e.target.value;
      renderLayout();
      renderSurfaces();
      renderTags();
    });

    timeline.addEventListener('click', onTimelineClick);
    window.addEventListener('resize', () => drawTimeline(currentPlayhead()));
  }

  function populateSkinSelect() {
    const sel = $('#skin-select');
    sel.innerHTML = '';
    for (const s of viewer.availableSkins) {
      const opt = document.createElement('option');
      opt.value = s;
      opt.textContent = s + '.skin';
      sel.appendChild(opt);
    }
    sel.value = state.skin;
  }

  function populateAnimSelect() {
    const sel = $('#anim-select');
    sel.innerHTML = '';
    const cfg = viewer.character.cfg;
    const gTorso = document.createElement('optgroup');
    gTorso.label = 'Torso animations → drive upper.md3';
    const gLegs = document.createElement('optgroup');
    gLegs.label = 'Leg animations → drive lower.md3';
    for (const a of cfg.anims) {
      const opt = document.createElement('option');
      opt.value = a.index;
      const bits = [a.numFrames + 'f', a.fps + 'fps'];
      if (a.loopFrames) bits.push('loop ' + a.loopFrames);
      if (a.reversed) bits.push('reversed');
      if (a.filledFromGesture) bits.push('copy of TORSO_GESTURE');
      opt.textContent = a.name + '  (' + bits.join(', ') + ')';
      (a.isLeg ? gLegs : gTorso).appendChild(opt);
    }
    sel.appendChild(gTorso);
    sel.appendChild(gLegs);
    sel.value = String(state.animIndex);
    $('#scrub').max = scrubMax(cfg.anims[state.animIndex]);
  }

  function syncPlayButton(playing) {
    $('#play-btn').textContent = playing ? '⏸ Pause' : '▶ Play';
  }

  /* ================================================================== */
  /* per-frame HUD + timeline playhead                                   */
  /* ================================================================== */

  // Range of the scrub track. Looping animations — and one-shots with Force loop
  // on — sweep 0…numFrames and touch the right edge at every wrap; a pure one-shot
  // ends at its last frame, so its track ends there too and the playhead reaches
  // the end instead of stopping one frame-unit short of it.
  function scrubMax(anim) {
    return viewer.effLoop(anim) > 0 ? anim.numFrames : anim.numFrames - 1;
  }

  function currentPlayhead() {
    const anim = viewer.character.cfg.anims[state.animIndex];
    if (!anim) return null;
    const { f } = MD3.animationFrameAt(anim, viewer.player.time, viewer.effLoop(anim));
    return { f, anim };
  }

  function onFrame(st) {
    const hud = $('#hud');
    const holdUpper = st.anim.isLeg && !st.anim.isDeath ? ' (holding TORSO_STAND)' : '';
    const holdLower = !st.anim.isLeg && !st.anim.isDeath ? ' (holding LEGS_IDLE)' : '';
    const chip = st.anim.isDeath ? ' <span class="tag-torso">torso + legs</span>'
      : (st.anim.isLeg ? ' <span class="tag-leg">legs</span>' : ' <span class="tag-torso">torso</span>');
    hud.innerHTML =
      '<div class="hud-title">' + esc(viewer.character.name) + ' · ' + esc(st.anim.name) + chip + '</div>' +
      '<div>upper.md3: frame <b>' + fmt(st.upperFrame, 1) + '</b> / ' + st.upperFrames + holdUpper + '</div>' +
      '<div>lower.md3: frame <b>' + fmt(st.lowerFrame, 1) + '</b> / ' + st.lowerFrames + holdLower + '</div>' +
      '<div class="hud-dim">' + (st.playing ? 'playing' : (st.finished ? 'stuck at last frame — Play restarts' : 'paused')) +
        ' · ' + st.anim.fps + ' fps · ' +
        (st.anim.loopFrames ? 'loops ' + st.anim.loopFrames + 'f'
          : (st.forceLoop ? 'looping (forced)' : 'one-shot')) + '</div>';

    if (!state.scrubbing) $('#scrub').value = st.f;
    drawTimeline({ f: st.f, anim: st.anim });
    renderAssemblyLive();
  }

  /* ================================================================== */
  /* documentation renderers                                             */
  /* ================================================================== */

  function renderAll() {
    renderIntro();
    renderLayout();
    renderSurfaces();
    renderTags();
    renderSkins();
    renderAnimation();
    renderAssembly();
    drawTimeline(currentPlayhead());
  }

  function model(part) { return viewer.character[part]; }

  /* ---- 1. intro ---- */

  function renderIntro() {
    const c = viewer.character;
    const rows = PARTS.map(p => {
      const m = model(p);
      return '<tr><td><code>' + PART_FILE[p] + '</code></td><td>' + m.byteLength.toLocaleString() + ' B</td>' +
        '<td>' + m.header.numFrames + '</td><td>' + m.header.numTags + '</td><td>' + m.header.numSurfaces + '</td></tr>';
    });
    rows.push('<tr><td><code>animation.cfg</code></td><td>' + c.cfg.raw.length + ' B</td><td colspan="3" class="dim">' + c.cfg.anims.length + ' animation entries, skip = ' + c.cfg.skip + '</td></tr>');
    rows.push('<tr><td><code>*.skin</code></td><td class="dim" colspan="4">' + Object.keys(c.skins).length + ' skin variants × 3 models — surface→texture maps</td></tr>');

    $('#intro-files').innerHTML =
      '<table><thead><tr><th>file</th><th>size</th><th>frames</th><th>tags</th><th>surfaces</th></tr></thead><tbody>' + rows.join('') + '</tbody></table>';
    $('#intro-name').textContent = c.upper.header.name;
  }

  /* ---- 2. file layout ---- */

  function renderLayout() {
    const m = model(state.part);
    const h = m.header;
    const fields = [
      [0,   'uint32',   'ident',       '0x33504449 &nbsp;<span class="dim">("IDP3")</span>'],
      [4,   'int32',    'version',     String(h.version)],
      [8,   'char[64]', 'name',        '<code>' + esc(h.name || '(empty)') + '</code>'],
      [72,  'int32',    'flags',       String(h.flags)],
      [76,  'int32',    'numFrames',   String(h.numFrames)],
      [80,  'int32',    'numTags',     String(h.numTags)],
      [84,  'int32',    'numSurfaces', String(h.numSurfaces)],
      [88,  'int32',    'numSkins',    String(h.numSkins)],
      [92,  'int32',    'ofsFrames',   String(h.ofsFrames)],
      [96,  'int32',    'ofsTags',     String(h.ofsTags)],
      [100, 'int32',    'ofsSurfaces', String(h.ofsSurfaces)],
      [104, 'int32',    'ofsEnd',      String(h.ofsEnd) + ' <span class="dim">(= file size)</span>']
    ];
    $('#layout-header-table').innerHTML =
      '<table><thead><tr><th>offset</th><th>type</th><th>field</th><th>value — ' + PART_FILE[state.part] + '</th></tr></thead><tbody>' +
      fields.map(f => '<tr><td class="num">' + f[0] + '</td><td class="dim">' + f[1] + '</td><td><code>' + f[2] + '</code></td><td>' + f[3] + '</td></tr>').join('') +
      '</tbody></table>';

    const lines = MD3.hexDump(m.headerBytes, 16);
    $('#layout-hex').innerHTML = lines.map(l =>
      '<span class="hexoff">' + String(l.offset).padStart(4, '0') + '</span>  ' +
      '<span class="hexbytes">' + l.hex + '</span>  <span class="hexascii">' + esc(l.ascii) + '</span>'
    ).join('\n');
  }

  /* ---- 3. surfaces & meshes ---- */

  function renderSurfaces() {
    const rows = [];
    for (const p of PARTS) {
      for (const s of model(p).surfaces) {
        const shaderNames = s.shaders.map(sh => sh.name ? esc(sh.name) : '<span class="dim">(empty)</span>').join(', ') || '<span class="dim">none</span>';
        rows.push('<tr><td><code>' + PART_FILE[p] + '</code></td><td><code>' + esc(s.name) + '</code></td>' +
          '<td class="num">' + s.numVerts + '</td><td class="num">' + s.numTriangles + '</td>' +
          '<td>' + shaderNames + '</td>' +
          '<td class="num dim">' + fmt(s.uvBounds.minU) + '…' + fmt(s.uvBounds.maxU) + ' / ' + fmt(s.uvBounds.minV) + '…' + fmt(s.uvBounds.maxV) + '</td></tr>');
      }
    }
    $('#surface-table').innerHTML =
      '<table><thead><tr><th>model</th><th>surface</th><th>verts</th><th>tris</th><th>shader name(s)</th><th>UV range (u / v)</th></tr></thead><tbody>' + rows.join('') + '</tbody></table>';

    // live decode demo: first vertex of the first surface of the selected part
    const m = model(state.part);
    const s = m.surfaces[0];
    const raw = s.firstVertRaw;
    const hex = raw.bytes.map(b => MD3.hexByte(b)).join(' ');
    const n = raw.normalRaw;
    const lat = (n >> 8) & 0xff, lng = n & 0xff;
    const nrm = MD3.decodeNormal(n);
    $('#vert-demo').innerHTML =
      '<div class="demo-row"><span class="dim">raw 8 bytes (xyz int16 ×3 + normal uint16):</span> <code>' + hex + '</code></div>' +
      '<div class="demo-row"><span class="dim">shorts:</span> <code>x=' + raw.xyz[0] + '  y=' + raw.xyz[1] + '  z=' + raw.xyz[2] + '  normal=0x' + MD3.hexByte(n >> 8) + MD3.hexByte(n & 0xff) + '</code></div>' +
      '<div class="demo-row"><span class="dim">position = short × 1/64:</span> <code>' + v3(raw.xyz.map(x => x / 64)) + '</code></div>' +
      '<div class="demo-row"><span class="dim">normal: lat=' + lat + '/256·2π, lng=' + lng + '/256·2π →</span> <code>' + v3(nrm) + '</code></div>';
  }

  /* ---- 4. tags ---- */

  function renderTags() {
    const m = model(state.part);
    const frameTags = m.tags[0] || [];
    const rows = frameTags.map((t, i) => {
      const role = TAG_ROLES[state.part + ':' + t.name];
      return '<tr data-tag="' + esc(t.name) + '" class="tagrow' + (state.selectedTag && state.selectedTag.tagName === t.name ? ' selected' : '') + '">' +
        '<td><code>' + esc(t.name) + '</code></td>' +
        '<td class="num">' + v3(t.origin) + '</td>' +
        '<td class="dim">' + (role ? role.attaches : '—') + '</td>' +
        '<td class="dim">' + (role ? role.ref : '') + '</td></tr>';
    });
    $('#tag-table').innerHTML =
      '<table><thead><tr><th>tag (frame 0)</th><th>origin</th><th>what it attaches</th><th>engine reference</th></tr></thead><tbody>' +
      (rows.join('') || '<tr><td colspan="4" class="dim">no tags</td></tr>') + '</tbody></table>';

    for (const tr of $('#tag-table').querySelectorAll('tr[data-tag]')) {
      tr.addEventListener('click', () => {
        const name = tr.dataset.tag;
        viewer.selectTag(VIS_KEY[state.part], name);
        renderTagDetail(name);
        renderTags();
      });
    }
    renderTagDetail(state.selectedTag ? state.selectedTag.tagName : null);
  }

  function renderTagDetail(tagName) {
    const el = $('#tag-detail');
    if (!tagName) {
      el.innerHTML = '<p class="dim">Click a tag row above — or a tag sphere in the viewport — to inspect it.</p>';
      return;
    }
    const m = model(state.part);
    const t = (m.tags[0] || []).find(x => x.name === tagName);
    if (!t) { el.innerHTML = '<p class="dim">tag not found</p>'; return; }
    const role = TAG_ROLES[state.part + ':' + tagName];
    el.innerHTML =
      '<h3><code>' + esc(t.name) + '</code> <span class="dim">in ' + PART_FILE[state.part] + ', frame 0</span></h3>' +
      '<table>' +
      '<tr><td>origin</td><td class="num">' + v3(t.origin) + '</td></tr>' +
      '<tr><td>axis[0] → X</td><td class="num">' + v3(t.axis[0]) + '</td></tr>' +
      '<tr><td>axis[1] → Y</td><td class="num">' + v3(t.axis[1]) + '</td></tr>' +
      '<tr><td>axis[2] → Z</td><td class="num">' + v3(t.axis[2]) + '</td></tr>' +
      (role ? '<tr><td>used by</td><td>' + role.attaches + ' <span class="dim">(' + role.ref + ')</span></td></tr>' : '') +
      '</table>' +
      '<p class="dim">The child model is placed with: <code>child.matrix = parent.matrix × translate(origin) × R(axis)</code>, ' +
      'where R has axis[0..2] as its columns. Tags exist <b>per frame</b> (' + m.header.numFrames + ' × ' + m.header.numTags +
      ' entries) — play an animation with tags on and watch them move.</p>';
  }

  function onSelectTag(ud) {
    state.selectedTag = ud ? { part: ud.part, tagName: ud.tagName } : null;
    if (ud) {
      // switch the inspector to the model that owns this tag
      state.part = ud.model;
      $('#part-select').value = ud.model;
      renderLayout(); renderSurfaces(); renderTags();
    } else {
      renderTags();
    }
  }

  /* ---- 5. shaders & skins ---- */

  function renderSkins() {
    const c = viewer.character;
    const skin = c.skins[state.skin] || c.skins['default'];
    const blocks = [];
    const mapRows = [];
    for (const p of PARTS) {
      const file = p + '_' + state.skin + '.skin';
      const parsed = skin[p];
      blocks.push('<div class="skinblock"><div class="skinname">' + file + '</div><pre>' + esc(parsed ? parsed.raw : '(missing)') + '</pre></div>');
      if (parsed) {
        for (const e of parsed.entries) {
          if (e.surface.includes('tag_')) {
            mapRows.push('<tr><td><code>' + PART_FILE[p] + '</code></td><td><code>' + esc(e.surface) + '</code></td><td colspan="2" class="dim">skipped by the engine (name contains "tag_")</td></tr>');
          } else {
            const resolved = e.texture ? MD3.resolvedPath(e.texture, viewer.source) : null;
            const expected = e.texture ? e.texture.replace(/^models\//, 'assets/') : null;
            const note = !resolved ? '<span class="dim">not loaded yet</span>'
              : (resolved === e.texture || resolved === expected)
                ? '<span class="dim">exact match</span>'
                : '<span class="dim">extension fallback → ' + esc(resolved) + '</span>';
            mapRows.push('<tr><td><code>' + PART_FILE[p] + '</code></td><td><code>' + esc(e.surface) + '</code></td><td><code>' + esc(e.texture || '?') + '</code></td><td>' + note + '</td></tr>');
          }
        }
      }
    }
    $('#skin-files').innerHTML = blocks.join('');
    $('#skin-map').innerHTML =
      '<table><thead><tr><th>model</th><th>surface</th><th>texture (as written in the .skin)</th><th>resolution</th></tr></thead><tbody>' + mapRows.join('') + '</tbody></table>';

    // shader names are empty in player models — show that live
    const shaderBits = PARTS.map(p => model(p).surfaces.map(s => s.shaders.map(sh => '"' + sh.name + '"').join('+')).join(', ')).join(' · ');
    $('#skin-shaders').innerHTML = 'md3Shader_t names in these files: <code>' + shaderBits + '</code> — empty strings, so the engine gets no texture from the MD3 itself.';
  }

  /* ---- 6. animation.cfg ---- */

  function renderAnimation() {
    const cfg = viewer.character.cfg;
    const P = cfg.params;
    const paramBits = [];
    if (P.sex) paramBits.push('sex = ' + P.sex);
    if (P.headoffset) paramBits.push('headoffset = ' + P.headoffset.join(' '));
    if (P.footsteps) paramBits.push('footsteps = ' + P.footsteps);
    if (P.fixedlegs) paramBits.push('fixedlegs');
    if (P.fixedtorso) paramBits.push('fixedtorso');
    $('#anim-params').innerHTML = paramBits.length ? 'Parameters: <code>' + paramBits.join('</code> · <code>') + '</code>' : 'No parameters.';

    const gesture = cfg.anims[MD3.TORSO_GESTURE];
    const walkcr = cfg.anims[MD3.LEGS_WALKCR];
    $('#anim-skip').innerHTML = gesture && walkcr
      ? 'The engine computes <code>skip = firstFrame(LEGS_WALKCR) − firstFrame(TORSO_GESTURE) = ' + walkcr.firstFrameRaw + ' − ' + gesture.firstFrameRaw + ' = <b>' + cfg.skip + '</b></code> and subtracts it from every leg animation, because <code>upper.md3</code> and <code>lower.md3</code> number their frames differently. Torso animations use the <b>raw</b> numbers against upper.md3; leg animations use the <b>adjusted</b> numbers against lower.md3.'
      : '';

    renderAnimationTable();
    $('#anim-raw').textContent = cfg.raw;
  }

  function renderAnimationTable() {
    const cfg = viewer.character.cfg;
    const rows = cfg.anims.map(a => {
      const notes = [];
      if (a.reversed) notes.push('reversed');
      if (a.filledFromGesture) notes.push('copy of TORSO_GESTURE');
      if (a.isDeath) notes.push('death');
      if (a.isFlag && !a.filledFromGesture) notes.push('flag');
      return '<tr data-anim="' + a.index + '" class="animrow' + (a.index === state.animIndex ? ' selected' : '') + '">' +
        '<td class="num dim">' + a.index + '</td>' +
        '<td><code>' + a.name + '</code></td>' +
        '<td class="num">' + a.firstFrameRaw + '</td>' +
        '<td class="num">' + (a.isLeg ? a.firstFrame : '<span class="dim">same</span>') + '</td>' +
        '<td class="num">' + a.numFrames + '</td>' +
        '<td class="num">' + (a.loopFrames || '<span class="dim">—</span>') + '</td>' +
        '<td class="num">' + a.fps + '</td>' +
        '<td><code class="dim">' + a.drives + '</code></td>' +
        '<td class="dim">' + notes.join(', ') + '</td></tr>';
    });
    $('#anim-table').innerHTML =
      '<table><thead><tr><th>#</th><th>name</th><th>firstFrame (raw)</th><th>firstFrame (leg-adj)</th><th>numFrames</th><th>loopFrames</th><th>fps</th><th>drives</th><th>notes</th></tr></thead><tbody>' + rows.join('') + '</tbody></table>';
    for (const tr of $('#anim-table').querySelectorAll('tr[data-anim]')) {
      tr.addEventListener('click', () => selectAnimation(parseInt(tr.dataset.anim, 10)));
    }
  }

  function selectAnimation(i) {
    state.animIndex = i;
    $('#anim-select').value = String(i);
    viewer.setAnimation(i);
    const anim = viewer.character.cfg.anims[i];
    $('#scrub').max = scrubMax(anim);
    $('#scrub').value = 0;
    renderAnimationTable();
    drawTimeline(currentPlayhead());
  }

  /* ---- timeline canvas ---- */

  const TL = { padL: 10, padR: 10, rowY: [30, 78], rowH: 30 };

  function drawTimeline(playhead) {
    if (!timeline || !viewer.character) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const cssW = timeline.parentElement.clientWidth - 4;
    const cssH = 122;
    if (timeline.width !== Math.round(cssW * dpr) || timeline.height !== Math.round(cssH * dpr)) {
      timeline.width = Math.round(cssW * dpr);
      timeline.height = Math.round(cssH * dpr);
      timeline.style.width = cssW + 'px';
      timeline.style.height = cssH + 'px';
    }
    const ctx = timeline.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssW, cssH);

    const cfg = viewer.character.cfg;
    const upperN = viewer.character.upper.header.numFrames;
    const lowerN = viewer.character.lower.header.numFrames;
    const maxN = Math.max(upperN, lowerN);
    const scale = (cssW - TL.padL - TL.padR) / maxN;
    const xOf = f => TL.padL + f * scale;

    // row labels + ruler
    ctx.font = '11px ui-monospace, monospace';
    ctx.fillStyle = '#8a92a6';
    ctx.fillText('upper.md3 — raw frame numbers (0…' + (upperN - 1) + ')', TL.padL, 18);
    ctx.fillText('lower.md3 — skip-adjusted frame numbers (0…' + (lowerN - 1) + ')', TL.padL, 66);
    ctx.strokeStyle = '#262b38';
    ctx.fillStyle = '#5b6478';
    ctx.font = '9px ui-monospace, monospace';
    for (let f = 0; f <= maxN; f += 25) {
      const x = xOf(f);
      ctx.beginPath(); ctx.moveTo(x, TL.rowY[0] + TL.rowH + 2); ctx.lineTo(x, TL.rowY[0] + TL.rowH + 6); ctx.stroke();
      ctx.fillText(String(f), x - 6, TL.rowY[0] + TL.rowH + 16);
    }

    // row backgrounds
    ctx.fillStyle = '#1a1e29';
    ctx.fillRect(TL.padL, TL.rowY[0], maxN * scale, TL.rowH);
    ctx.fillRect(TL.padL, TL.rowY[1], maxN * scale, TL.rowH);

    // unused leading region of lower.md3
    const firstLeg = cfg.anims[MD3.LEGS_WALKCR];
    if (firstLeg && firstLeg.firstFrame > 0) {
      ctx.fillStyle = '#20242f';
      ctx.fillRect(TL.padL, TL.rowY[1], firstLeg.firstFrame * scale, TL.rowH);
      ctx.fillStyle = '#5b6478';
      ctx.font = '9px ui-monospace, monospace';
      ctx.fillText('not referenced by any leg animation (shifted down by skip=' + cfg.skip + ')', TL.padL + 4, TL.rowY[1] + TL.rowH / 2 + 3);
    }

    // segments
    const colorOf = a => a.isDeath ? '#d95763' : a.isLeg ? '#58c46a' : (a.index >= MD3.TORSO_STAND ? '#7d8798' : '#e8722a');
    for (const a of cfg.anims) {
      const row = a.isLeg ? 1 : 0;
      const start = a.isLeg ? a.firstFrame : a.firstFrameRaw;
      const x = xOf(start), w = Math.max(a.numFrames * scale, 1.5);
      ctx.globalAlpha = a.filledFromGesture ? 0.45 : 1;
      ctx.fillStyle = colorOf(a);
      ctx.fillRect(x, TL.rowY[row], w, TL.rowH);
      ctx.globalAlpha = 1;
      if (a.index === state.animIndex) {
        ctx.strokeStyle = '#ffffff';
        ctx.lineWidth = 1.5;
        ctx.strokeRect(x - 0.5, TL.rowY[row] - 0.5, w + 1, TL.rowH + 1);
        ctx.lineWidth = 1;
      }
      // label if it fits
      ctx.font = '9px ui-monospace, monospace';
      const tw = ctx.measureText(a.name).width;
      if (w > tw + 8) {
        ctx.fillStyle = '#0c0e13';
        ctx.fillText(a.name, x + 4, TL.rowY[row] + TL.rowH / 2 + 3);
      }
    }

    // playhead — the rows are in ABSOLUTE frame numbers, so add the anim's start
    if (playhead) {
      const row = playhead.anim.isLeg ? 1 : 0;
      const start = playhead.anim.isLeg ? playhead.anim.firstFrame : playhead.anim.firstFrameRaw;
      const abs = start + playhead.f;
      const x = xOf(abs);
      ctx.strokeStyle = '#ffd24a';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(x, TL.rowY[row] - 4);
      ctx.lineTo(x, TL.rowY[row] + TL.rowH + 4);
      ctx.stroke();
      ctx.lineWidth = 1;
      ctx.font = '10px ui-monospace, monospace';
      const label = 'frame ' + abs.toFixed(1);
      const tw = ctx.measureText(label).width;
      let lx = x + 4;
      if (lx + tw + 6 > cssW - TL.padR) lx = x - tw - 6;
      ctx.fillStyle = 'rgba(8, 10, 14, 0.82)';
      ctx.fillRect(lx - 3, TL.rowY[row] + TL.rowH / 2 - 8, tw + 6, 16);
      ctx.fillStyle = '#ffd24a';
      ctx.fillText(label, lx, TL.rowY[row] + TL.rowH / 2 + 4);
    }
  }

  function onTimelineClick(e) {
    const rect = timeline.getBoundingClientRect();
    const x = e.clientX - rect.left, y = e.clientY - rect.top;
    const cfg = viewer.character.cfg;
    const maxN = Math.max(viewer.character.upper.header.numFrames, viewer.character.lower.header.numFrames);
    const scale = (rect.width - TL.padL - TL.padR) / maxN;
    const f = (x - TL.padL) / scale;
    if (f < 0) return;
    const row = y < (TL.rowY[0] + TL.rowH + TL.rowY[1]) / 2 ? 0 : 1;
    for (const a of cfg.anims) {
      if (a.isLeg !== (row === 1)) continue;
      const start = a.isLeg ? a.firstFrame : a.firstFrameRaw;
      if (f >= start && f < start + a.numFrames) { selectAnimation(a.index); return; }
    }
  }

  /* ---- 7. assembly ---- */

  function renderAssembly() {
    $('#assembly-live').innerHTML = '';
    renderAssemblyLive();
  }

  function renderAssemblyLive() {
    if (!viewer._torsoTrue || !viewer._headTrue) return;
    const torsoPos = new THREE.Vector3().setFromMatrixPosition(viewer._torsoTrue);
    const headPos = new THREE.Vector3().setFromMatrixPosition(viewer._headTrue);
    const el = $('#assembly-live');
    if (!el) return;
    el.innerHTML =
      '<div class="demo-row"><span class="dim">legs.md3 origin (entity):</span> <code>(0, 0, 0)</code></div>' +
      '<div class="demo-row"><span class="dim">torso world origin (via tag_torso):</span> <code>' + v3([torsoPos.x, torsoPos.y, torsoPos.z]) + '</code></div>' +
      '<div class="demo-row"><span class="dim">head world origin (via tag_head):</span> <code>' + v3([headPos.x, headPos.y, headPos.z]) + '</code></div>';
  }

  /* ================================================================== */

  document.addEventListener('DOMContentLoaded', init);
})();