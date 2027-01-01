/*
 * viewer.js — three.js rendering of MD3 player models.
 *
 * Assembly mirrors cg_players.c / cg_ents.c:
 *   legs (lower.md3)  at the entity origin
 *   torso (upper.md3) attached via lower.md3's "tag_torso"
 *   head  (head.md3)  attached via upper.md3's "tag_head"
 *
 *   child.matrix = parent.matrix × translate(tag.origin) × R(tag.axis)
 *
 * where R(tag.axis) has the tag's axis[0..2] as its COLUMNS (the engine's
 * axis array is the transpose of the column-major rotation matrix — see
 * CG_PositionRotatedEntityOnTag + MatrixMultiply in q_math.c).
 *
 * World space is Quake 3's: right-handed, Z-UP. Triangles are wound CW around
 * the outward normal (verified empirically), so index order is reversed for
 * three.js front-face culling; decoded normals are used as-is.
 */

(() => {
  'use strict';

  const AXIS_COLORS = [0xff5555, 0x55ff88, 0x5599ff];   // X red, Y green, Z blue
  const TAG_COLOR = 0x35c4b5;
  const TAG_SELECTED = 0xffd24a;
  const TRIAD_LEN = 7;
  const EXPLODE_STEP = 18;

  /* ------------------------------------------------------------------ */
  /* minimal orbit controls (Z-up world)                                 */
  /* ------------------------------------------------------------------ */

  class Orbit {
    constructor(camera, dom) {
      this.camera = camera;
      this.dom = dom;
      this.target = new THREE.Vector3();
      this.radius = 120;
      this.theta = Math.PI / 5;          // azimuth around +Z
      this.phi = Math.PI / 2.6;          // polar angle from +Z
      this.minRadius = 8;
      this.maxRadius = 900;
      this._pointers = new Map();
      this._pinchDist = 0;
      this.moved = 0;

      dom.addEventListener('pointerdown', e => this._down(e));
      dom.addEventListener('pointermove', e => this._move(e));
      dom.addEventListener('pointerup', e => this._up(e));
      dom.addEventListener('pointercancel', e => this._up(e));
      dom.addEventListener('wheel', e => this._wheel(e), { passive: false });
      dom.addEventListener('contextmenu', e => e.preventDefault());
    }

    _down(e) {
      this.dom.setPointerCapture(e.pointerId);
      this._pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, button: e.button });
      this.moved = 0;
      if (this._pointers.size === 2) {
        const [a, b] = [...this._pointers.values()];
        this._pinchDist = Math.hypot(a.x - b.x, a.y - b.y);
      }
    }

    _move(e) {
      const p = this._pointers.get(e.pointerId);
      if (!p) return;
      const dx = e.clientX - p.x, dy = e.clientY - p.y;
      p.x = e.clientX; p.y = e.clientY;
      this.moved += Math.abs(dx) + Math.abs(dy);

      if (this._pointers.size === 2) {
        const [a, b] = [...this._pointers.values()];
        const d = Math.hypot(a.x - b.x, a.y - b.y);
        if (this._pinchDist > 0) {
          this.radius *= this._pinchDist / Math.max(d, 1);
          this.radius = THREE.MathUtils.clamp(this.radius, this.minRadius, this.maxRadius);
        }
        this._pinchDist = d;
        return;
      }

      const pan = p.button === 2 || p.button === 1 || e.shiftKey;
      if (pan) {
        const k = this.radius * 0.0012;
        const fwd = new THREE.Vector3().subVectors(this.target, this.camera.position).normalize();
        const right = new THREE.Vector3().crossVectors(fwd, new THREE.Vector3(0, 0, 1)).normalize();
        const up = new THREE.Vector3().crossVectors(right, fwd).normalize();
        this.target.addScaledVector(right, -dx * k);
        this.target.addScaledVector(up, dy * k);
      } else {
        this.theta -= dx * 0.006;
        this.phi -= dy * 0.006;
        this.phi = THREE.MathUtils.clamp(this.phi, 0.08, Math.PI - 0.08);
      }
    }

    _up(e) {
      this._pointers.delete(e.pointerId);
      if (this._pointers.size < 2) this._pinchDist = 0;
    }

    _wheel(e) {
      e.preventDefault();
      this.radius *= Math.pow(1.0015, e.deltaY);
      this.radius = THREE.MathUtils.clamp(this.radius, this.minRadius, this.maxRadius);
    }

    update() {
      const sinPhi = Math.sin(this.phi);
      this.camera.position.set(
        this.target.x + this.radius * sinPhi * Math.cos(this.theta),
        this.target.y + this.radius * sinPhi * Math.sin(this.theta),
        this.target.z + this.radius * Math.cos(this.phi)
      );
      this.camera.lookAt(this.target);
    }
  }

  /* ------------------------------------------------------------------ */
  /* tag math                                                            */
  /* ------------------------------------------------------------------ */

  function findTag(model, frame, name) {
    const list = model.tags[frame];
    if (!list) return null;
    for (const t of list) if (t.name === name) return t;
    return null;
  }

  // Lerp a tag between two frames like R_LerpTag (tr_model.c): interpolate
  // origin + axes, then re-orthonormalize with Gram-Schmidt.
  // The pair of absolute frames to interpolate between for a continuous playback
  // position `pos`: the next frame of THIS animation's playback cycle. Looping
  // animations wrap (last frame -> first frame of the loop tail) instead of
  // bleeding into the neighbouring animation's range; one-shots hold their last
  // frame unless looping is forced (then `loop` covers the whole range and the
  // pair wraps back to frame 0). Returns [f0, f1, frac].
  function cyclePair(pos, first, num, loop) {
    if (num <= 0) return [0, 0, 0];
    const k = Math.max(0, Math.min(num - 1, Math.floor(pos - first)));
    const frac = pos - first - k;
    const next = k + 1 < num ? k + 1 : (loop > 0 ? num - loop : num - 1);
    return [first + k, first + next, frac];
  }

  function getTagAt(model, f0, f1, frac, name) {
    const nf = model.header.numFrames;
    f0 = Math.max(0, Math.min(f0, nf - 1));
    f1 = Math.max(0, Math.min(f1, nf - 1));
    const t0 = findTag(model, f0, name);
    if (!t0) return null;
    if (frac <= 0 || f0 === f1) return t0;
    const t1 = findTag(model, f1, name);
    if (!t1) return t0;

    const lerp3 = (a, b) => [a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac, a[2] + (b[2] - a[2]) * frac];
    const origin = lerp3(t0.origin, t1.origin);
    let a0 = lerp3(t0.axis[0], t1.axis[0]);
    let a1 = lerp3(t0.axis[1], t1.axis[1]);
    // Gram-Schmidt
    let n = Math.hypot(a0[0], a0[1], a0[2]) || 1;
    a0 = [a0[0] / n, a0[1] / n, a0[2] / n];
    const d = a0[0] * a1[0] + a0[1] * a1[1] + a0[2] * a1[2];
    a1 = [a1[0] - d * a0[0], a1[1] - d * a0[1], a1[2] - d * a0[2]];
    n = Math.hypot(a1[0], a1[1], a1[2]) || 1;
    a1 = [a1[0] / n, a1[1] / n, a1[2] / n];
    const a2 = [
      a0[1] * a1[2] - a0[2] * a1[1],
      a0[2] * a1[0] - a0[0] * a1[2],
      a0[0] * a1[1] - a0[1] * a1[0]
    ];
    return { name, origin, axis: [a0, a1, a2] };
  }

  // Rotation matrix whose COLUMNS are the tag's axis vectors.
  function tagRotationMatrix(axis) {
    const m = new THREE.Matrix4();
    m.set(
      axis[0][0], axis[1][0], axis[2][0], 0,
      axis[0][1], axis[1][1], axis[2][1], 0,
      axis[0][2], axis[1][2], axis[2][2], 0,
      0, 0, 0, 1
    );
    return m;
  }

  // Full tag transform: T(origin) × R(axes)
  function tagMatrix(tag) {
    const m = tagRotationMatrix(tag.axis);
    m.setPosition(tag.origin[0], tag.origin[1], tag.origin[2]);
    return m;
  }

  /* ------------------------------------------------------------------ */
  /* label sprites                                                       */
  /* ------------------------------------------------------------------ */

  // The instance of each tag name the engine actually reads: tag_head and
  // tag_weapon from the torso model (cg_players.c:2574, cg_weapons.c:1252),
  // tag_torso from the legs model (cg_players.c:2348). The same name often
  // exists on a neighbouring model as well (head:tag_head, upper:tag_torso);
  // those duplicates sit at nearly the same world point, so labelling both
  // draws one text ghosted over the other at a slight screen offset. Only the
  // engine-read instance gets a label; the duplicate keeps its triad and
  // sphere so it stays inspectable.
  const LABELLED_TAGS = new Set(['upper:tag_head', 'upper:tag_weapon', 'lower:tag_torso']);

  // Where the label chip sits in the tag's OWN local frame, applied through the
  // tag matrix every frame, so the label tracks the tag's orientation and stays
  // beside the origin instead of floating above the tip of the blue (Z) arrow.
  const LABEL_LOCAL_OFFSET = new THREE.Vector3(-6, -6, 0);

  // scratch vectors for the per-frame tag vis update
  const _tv1 = new THREE.Vector3();
  const _tv2 = new THREE.Vector3();

  function makeLabel(text) {
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d');
    const font = '600 26px ui-monospace, SFMono-Regular, Menlo, monospace';
    ctx.font = font;
    const w = Math.ceil(ctx.measureText(text).width) + 22;
    const h = 40;
    canvas.width = w; canvas.height = h;
    ctx.font = font;
    ctx.fillStyle = 'rgba(8,10,14,0.75)';
    ctx.beginPath();
    ctx.roundRect ? ctx.roundRect(0, 0, w, h, 9) : ctx.rect(0, 0, w, h);
    ctx.fill();
    ctx.fillStyle = '#8ceade';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, w / 2, h / 2 + 1);
    const tex = new THREE.CanvasTexture(canvas);
    tex.encoding = THREE.sRGBEncoding;
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, depthWrite: false, transparent: true }));
    sprite.scale.set(w / 11, h / 11, 1);
    sprite.userData.baseScale = { w: w / 11, h: h / 11 };   // rescaled per frame to keep screen size
    sprite.renderOrder = 20;
    return sprite;
  }

  /* ------------------------------------------------------------------ */
  /* the viewer                                                          */
  /* ------------------------------------------------------------------ */

  class MD3Viewer {
    constructor(canvas) {
      this.canvas = canvas;
      this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      this.renderer.outputEncoding = THREE.sRGBEncoding;

      this.scene = new THREE.Scene();
      this.scene.background = new THREE.Color(0x11141a);
      this.scene.fog = new THREE.Fog(0x11141a, 320, 900);

      this.camera = new THREE.PerspectiveCamera(45, 1, 0.5, 3000);
      this.camera.up.set(0, 0, 1);                 // Quake 3 is Z-up
      this.controls = new Orbit(this.camera, canvas);

      const hemi = new THREE.HemisphereLight(0xa8bcd8, 0x3a3226, 0.85);
      this.scene.add(hemi);
      const key = new THREE.DirectionalLight(0xfff1de, 0.95);
      key.position.set(80, -110, 150);
      this.scene.add(key);
      const fill = new THREE.DirectionalLight(0x7f9fe8, 0.4);
      fill.position.set(-90, 70, 30);
      this.scene.add(fill);

      this.grid = new THREE.GridHelper(260, 52, 0x39415a, 0x222733);
      this.grid.rotation.x = Math.PI / 2;          // grid lies in the XY plane (Z-up)
      this.grid.material.transparent = true;
      this.grid.material.opacity = 0.55;
      this.scene.add(this.grid);

      // groups: meshes (explode-able) + tag visualizations (true attachment points)
      this.groups = {};
      this.tagVis = {};
      for (const part of ['legs', 'torso', 'head']) {
        const g = new THREE.Group();
        g.matrixAutoUpdate = false;
        this.scene.add(g);
        this.groups[part] = g;
      }
      for (const part of ['legs', 'torso', 'head']) {
        const g = new THREE.Group();
        g.matrixAutoUpdate = false;
        this.scene.add(g);
        this.tagVis[part] = { group: g, recs: [] };
      }

      this.character = null;
      this.surfaceRecs = [];
      this.tagSpheres = [];
      this.explode = 0;
      this.selectedTag = null;
      this.showTags = true;
      this.showLabels = true;
      this.showWireframe = false;
      this.showNormals = false;
      this.shading = true;      // UI option: lit shading on, or unlit texel colors
      this.partVisible = { head: true, torso: true, legs: true };
      this.player = { animIndex: MD3.LEGS_IDLE, time: 0, playing: true, speed: 1, finished: false };
      this.forceLoop = false;   // UI option: replay one-shot animations too
      this.lowerFrameFloat = 0;
      this.upperFrameFloat = 0;
      this._lastFrame = { legs: NaN, torso: NaN, head: NaN };
      this._legsPair = [0, 0, 0];   // [f0, f1, frac] interpolation pair per driven part
      this._torsoPair = [0, 0, 0];
      this.onFrame = null;          // callback for HUD / timeline
      this.onSelectTag = null;      // callback when a tag is clicked
      this.onPlayState = null;      // callback when play/pause state changes

      // tag picking
      this.raycaster = new THREE.Raycaster();
      canvas.addEventListener('pointerdown', e => { this._downPos = { x: e.clientX, y: e.clientY }; });
      canvas.addEventListener('pointerup', e => this._click(e));

      this._lastTime = performance.now();
      this._resize();
      window.addEventListener('resize', () => this._resize());
      if (window.ResizeObserver) {
        this._ro = new ResizeObserver(() => this._resize());
        this._ro.observe(canvas.parentElement || canvas);
      }
      this._animate = this._animate.bind(this);
      requestAnimationFrame(this._animate);
    }

    _resize() {
      const parent = this.canvas.parentElement;
      const w = Math.max(1, parent ? parent.clientWidth : this.canvas.clientWidth);
      const h = Math.max(1, parent ? parent.clientHeight : this.canvas.clientHeight);
      this.renderer.setSize(w, h, false);
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
    }

    _animate(now) {
      requestAnimationFrame(this._animate);
      const dt = Math.min(now - this._lastTime, 100);
      this._lastTime = now;
      // camera first: the tag vis scale (s = d / ref) must be derived from the
      // camera position this frame renders with — deriving it from the previous
      // frame's position shows the stale scale for one frame whenever a wheel
      // notch jumps the radius, which reads as a snap in the triads/labels.
      this.controls.update();
      if (this.character) this._updatePlayer(dt);
      this.renderer.render(this.scene, this.camera);
    }

    /* ---------------- character loading ---------------- */

    // `source` is { id, readBinary(rel), readText(rel), candidates(q3Path),
    // skinVariants() } — where the character's files come from: the extracted
    // assets/ tree (built-ins) or a user-opened .pk3 (see js/pak.js).
    async loadCharacter(name, source) {
      if (!source) throw new Error('loadCharacter needs a source provider');
      this._disposeCharacter();
      const [headBuf, upperBuf, lowerBuf, cfgText] = await Promise.all([
        source.readBinary('head.md3'),
        source.readBinary('upper.md3'),
        source.readBinary('lower.md3'),
        source.readText('animation.cfg')
      ]);

      const head = MD3.parseMD3(headBuf);
      const upper = MD3.parseMD3(upperBuf);
      const lower = MD3.parseMD3(lowerBuf);
      const cfg = MD3.parseAnimationCfg(cfgText);

      // load every skin file variant the source knows about (small text files)
      const skinVariants = await source.skinVariants();
      const skins = {};
      await Promise.all(skinVariants.map(async s => {
        const parts = {};
        let any = false;
        for (const part of ['head', 'upper', 'lower']) {
          try { parts[part] = MD3.parseSkinFile(await source.readText(`${part}_${s}.skin`)); any = true; }
          catch (e) { /* skin variant not present */ }
        }
        if (any) skins[s] = parts;
      }));

      this.source = source;
      this.character = { name, head, upper, lower, cfg, skins };
      this.availableSkins = skinVariants.filter(s => skins[s]);

      this._buildPart('head', head, this.groups.head, 'head');
      this._buildPart('upper', upper, this.groups.torso, 'torso');
      this._buildPart('lower', lower, this.groups.legs, 'legs');

      this._buildTagVis('head', head);
      this._buildTagVis('upper', upper);
      this._buildTagVis('lower', lower);

      this.player.animIndex = MD3.LEGS_IDLE;
      this.player.time = 0;
      this.player.playing = true;
      this.player.finished = false;
      this._lastFrame = { legs: NaN, torso: NaN, head: NaN };

      await this.setSkin('default');
      this._updatePlayer(0);
      this.fitCamera(true);
      return this.character;
    }

    _disposeCharacter() {
      if (!this.character) return;
      const detach = o => { if (o.parent) o.parent.remove(o); };
      for (const rec of this.surfaceRecs) {
        // detach first: disposing alone leaves the objects in the scene groups
        detach(rec.mesh);
        detach(rec.wire);
        if (rec.normalsLine) detach(rec.normalsLine);
        rec.mesh.geometry.dispose();
        rec.litMat.dispose();
        rec.flatMat.dispose();
        if (rec.wire) { rec.wire.material.dispose(); }
        if (rec.normalsLine) { rec.normalsLine.geometry.dispose(); rec.normalsLine.material.dispose(); }
      }
      for (const part of ['head', 'upper', 'lower']) {
        const vis = this.tagVis[part === 'head' ? 'head' : part === 'upper' ? 'torso' : 'legs'];
        for (const rec of vis.recs) {
          detach(rec.group);
          // the label is a sibling of the triad group, so the traverse below
          // never reaches it — dispose it here instead
          if (rec.label) {
            detach(rec.label);
            if (rec.label.material.map) rec.label.material.map.dispose();
            rec.label.material.dispose();
          }
          rec.group.traverse(o => {
            if (o.geometry) o.geometry.dispose();
            if (o.material) { if (o.material.map) o.material.map.dispose(); o.material.dispose(); }
          });
        }
        vis.recs = [];
      }
      this.surfaceRecs = [];
      this.tagSpheres = [];
      this.selectedTag = null;
      this.character = null;
    }

    _buildPart(partKey, model, group, partName) {
      for (const surface of model.surfaces) {
        const geom = new THREE.BufferGeometry();
        const posAttr = new THREE.BufferAttribute(new Float32Array(surface.numVerts * 3), 3);
        const norAttr = new THREE.BufferAttribute(new Float32Array(surface.numVerts * 3), 3);
        const uvAttr = new THREE.BufferAttribute(new Float32Array(surface.numVerts * 2), 2);
        for (let i = 0; i < surface.numVerts; i++) {
          uvAttr.setXY(i, surface.st[i][0], surface.st[i][1]);
        }
        // reverse winding: engine triangles are CW around the outward normal
        const idx = new Uint16Array(surface.numTriangles * 3);
        for (let t = 0; t < surface.numTriangles; t++) {
          const [a, b, c] = surface.triangles[t];
          idx[3 * t] = a; idx[3 * t + 1] = c; idx[3 * t + 2] = b;
        }
        geom.setAttribute('position', posAttr);
        geom.setAttribute('normal', norAttr);
        geom.setAttribute('uv', uvAttr);
        geom.setIndex(new THREE.BufferAttribute(idx, 1));

        const litMat = new THREE.MeshStandardMaterial({
          color: 0x9aa2b1,
          roughness: 0.82,
          metalness: 0.0,
          polygonOffset: true,
          polygonOffsetFactor: 1,
          polygonOffsetUnits: 1
        });
        // unlit variant for the Shading toggle: raw texel colors, no scene lights
        const flatMat = new THREE.MeshBasicMaterial({
          color: 0x9aa2b1,
          polygonOffset: true,
          polygonOffsetFactor: 1,
          polygonOffsetUnits: 1
        });
        const material = this.shading ? litMat : flatMat;
        const mesh = new THREE.Mesh(geom, material);
        mesh.matrixAutoUpdate = false;
        group.add(mesh);

        const wire = new THREE.Mesh(geom, new THREE.MeshBasicMaterial({
          wireframe: true, color: 0x7fe7db, transparent: true, opacity: 0.28, depthWrite: false
        }));
        wire.matrixAutoUpdate = false;
        wire.visible = this.showWireframe;
        group.add(wire);

        // normals visualization (built lazily on first show)
        const rec = { part: partName, partKey, surface, mesh, material, litMat, flatMat, wire, normalsLine: null, missing: false };
        this.surfaceRecs.push(rec);
        this._updateGeometry(rec, 0, 0, 0);
      }
    }

    _buildTagVis(partKey, model) {
      const visKey = partKey === 'head' ? 'head' : partKey === 'upper' ? 'torso' : 'legs';
      const vis = this.tagVis[visKey];
      const frameTags = model.tags[0] || [];
      for (const tag of frameTags) {
        const tg = new THREE.Group();
        tg.matrixAutoUpdate = false;

        for (let a = 0; a < 3; a++) {
          const dir = new THREE.Vector3();
          dir.setComponent(a, 1);
          const lineGeo = new THREE.BufferGeometry().setFromPoints([
            new THREE.Vector3(0, 0, 0), dir.clone().multiplyScalar(TRIAD_LEN)
          ]);
          tg.add(new THREE.Line(lineGeo, new THREE.LineBasicMaterial({
            color: AXIS_COLORS[a], depthTest: false, depthWrite: false, transparent: true
          })));
          const cone = new THREE.Mesh(
            new THREE.ConeGeometry(0.9, 2.6, 10),
            new THREE.MeshBasicMaterial({ color: AXIS_COLORS[a], depthTest: false, depthWrite: false, transparent: true })
          );
          cone.position.copy(dir).multiplyScalar(TRIAD_LEN);
          if (a === 0) cone.rotation.z = -Math.PI / 2;
          if (a === 2) cone.rotation.x = Math.PI / 2;
          tg.add(cone);
        }

        const sphere = new THREE.Mesh(
          new THREE.SphereGeometry(1.15, 14, 10),
          new THREE.MeshBasicMaterial({ color: TAG_COLOR, depthTest: false, depthWrite: false, transparent: true })
        );
        sphere.userData = { part: visKey, tagName: tag.name, model: partKey };
        tg.add(sphere);
        this.tagSpheres.push(sphere);
        // draw the whole tag vis (triad + origin sphere) over the model and the
        // grid: transparent pass with renderOrder 10; labels sit at 20, on top
        tg.traverse(o => { o.renderOrder = 10; });

        const label = LABELLED_TAGS.has(partKey + ':' + tag.name) ? makeLabel(tag.name) : null;
        if (label) vis.group.add(label);

        vis.group.add(tg);
        vis.recs.push({ group: tg, sphere, label, name: tag.name, part: visKey, model: partKey });
      }
    }

    /* ---------------- geometry updates ---------------- */

    _updateGeometry(rec, f0, f1, frac) {
      const s = rec.surface;
      const nf = s.numFrames;
      f0 = Math.max(0, Math.min(f0, nf - 1));
      f1 = Math.max(0, Math.min(f1, nf - 1));
      const pos = rec.mesh.geometry.attributes.position.array;
      const nor = rec.mesh.geometry.attributes.normal.array;
      const nv = s.numVerts;
      for (let i = 0; i < nv; i++) {
        const a = (f0 * nv + i) * 3;
        const b = (f1 * nv + i) * 3;
        const k = i * 3;
        pos[k]     = s.positions[a]     + (s.positions[b]     - s.positions[a])     * frac;
        pos[k + 1] = s.positions[a + 1] + (s.positions[b + 1] - s.positions[a + 1]) * frac;
        pos[k + 2] = s.positions[a + 2] + (s.positions[b + 2] - s.positions[a + 2]) * frac;
        let nx = s.normals[a]     + (s.normals[b]     - s.normals[a])     * frac;
        let ny = s.normals[a + 1] + (s.normals[b + 1] - s.normals[a + 1]) * frac;
        let nz = s.normals[a + 2] + (s.normals[b + 2] - s.normals[a + 2]) * frac;
        const inv = 1 / (Math.hypot(nx, ny, nz) || 1);
        nor[k] = nx * inv; nor[k + 1] = ny * inv; nor[k + 2] = nz * inv;
      }
      rec.mesh.geometry.attributes.position.needsUpdate = true;
      rec.mesh.geometry.attributes.normal.needsUpdate = true;
      if (rec.normalsLine && rec.normalsLine.visible) this._updateNormalsLine(rec);
    }

    _ensureNormalsLine(rec) {
      if (rec.normalsLine) return rec.normalsLine;
      const s = rec.surface;
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(s.numVerts * 2 * 3), 3));
      const line = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: 0xffb347 }));
      line.matrixAutoUpdate = false;
      line.visible = this.showNormals;
      this.groups[rec.part === 'head' ? 'head' : rec.part === 'torso' ? 'torso' : 'legs'].add(line);
      rec.normalsLine = line;
      return line;
    }

    _updateNormalsLine(rec) {
      const line = this._ensureNormalsLine(rec);
      const s = rec.surface;
      const pos = rec.mesh.geometry.attributes.position.array;
      const nor = rec.mesh.geometry.attributes.normal.array;
      const arr = line.geometry.attributes.position.array;
      const L = 3.2;
      for (let i = 0; i < s.numVerts; i++) {
        const k = i * 3, j = i * 6;
        arr[j] = pos[k]; arr[j + 1] = pos[k + 1]; arr[j + 2] = pos[k + 2];
        arr[j + 3] = pos[k] + nor[k] * L;
        arr[j + 4] = pos[k + 1] + nor[k + 1] * L;
        arr[j + 5] = pos[k + 2] + nor[k + 2] * L;
      }
      line.geometry.attributes.position.needsUpdate = true;
    }

    _setPartFrame(partName, f0, f1, frac) {
      const last = this._lastFrame[partName];
      if (last && last[0] === f0 && last[1] === f1 && last[2] === frac) return;
      this._lastFrame[partName] = [f0, f1, frac];
      for (const rec of this.surfaceRecs) {
        if (rec.part === partName) this._updateGeometry(rec, f0, f1, frac);
      }
    }

    /* ---------------- matrices ---------------- */

    _updateMatrices() {
      const { lower, upper } = this.character;
      const [l0, l1, lf] = this._legsPair;
      const tT = getTagAt(lower, l0, l1, lf, 'tag_torso');
      const torsoTrue = tT ? tagMatrix(tT) : new THREE.Matrix4();
      const [u0, u1, uf] = this._torsoPair;
      const tH = getTagAt(upper, u0, u1, uf, 'tag_head');
      const headTrue = tH ? torsoTrue.clone().multiply(tagMatrix(tH)) : torsoTrue.clone();
      this._torsoTrue = torsoTrue;
      this._headTrue = headTrue;

      const ex1 = new THREE.Matrix4().makeTranslation(0, 0, this.explode * EXPLODE_STEP);
      const ex2 = new THREE.Matrix4().makeTranslation(0, 0, this.explode * EXPLODE_STEP * 2);

      this.groups.legs.matrix.identity();
      this.groups.torso.matrix.copy(ex1).multiply(torsoTrue);
      this.groups.head.matrix.copy(ex2).multiply(headTrue);

      // the tag vis follows the same offset as the model part the tag belongs
      // to, so every tag stays at its original position on its model when the
      // explode slider moves that model (tag_torso on the legs, tag_head and
      // tag_weapon on the torso, the head.md3 tag_head on the head)
      this.tagVis.legs.group.matrix.copy(this.groups.legs.matrix);
      this.tagVis.torso.group.matrix.copy(this.groups.torso.matrix);
      this.tagVis.head.group.matrix.copy(this.groups.head.matrix);

      for (const g of Object.values(this.groups)) g.matrixWorldNeedsUpdate = true;
      for (const v of Object.values(this.tagVis)) v.group.matrixWorldNeedsUpdate = true;
      for (const rec of this.surfaceRecs) {
        rec.mesh.matrixWorldNeedsUpdate = true;
        rec.wire.matrixWorldNeedsUpdate = true;
        if (rec.normalsLine) rec.normalsLine.matrixWorldNeedsUpdate = true;
      }
      for (const vis of Object.values(this.tagVis)) {
        for (const rec of vis.recs) rec.group.matrixWorldNeedsUpdate = true;
      }
    }

    _updateTagVis() {
      for (const visKey of ['legs', 'torso', 'head']) {
        const vis = this.tagVis[visKey];
        const model = this.character[visKey === 'legs' ? 'lower' : visKey === 'torso' ? 'upper' : 'head'];
        const pair = visKey === 'legs' ? this._legsPair : visKey === 'torso' ? this._torsoPair : [0, 0, 0];
        for (const rec of vis.recs) {
          const t = getTagAt(model, pair[0], pair[1], pair[2], rec.name);
          if (!t) continue;
          // Constant SCREEN size: scale the triad (and the label, and the label's
          // offset from the origin) with the camera distance, s = d / ref. World
          // size grows linearly with d, so the projected size stays put on zoom.
          _tv1.set(t.origin[0], t.origin[1], t.origin[2]);
          _tv2.copy(_tv1).applyMatrix4(vis.group.matrix);
          const d = this.camera.position.distanceTo(_tv2);
          const s = d / (this._tagScaleRef || d);
          const R = tagRotationMatrix(t.axis);
          rec.group.position.copy(_tv1);
          rec.group.quaternion.setFromRotationMatrix(R);
          rec.group.scale.setScalar(s);
          rec.group.updateMatrix();
          // origin + R(tag) * LABEL_LOCAL_OFFSET * s: beside the origin in the tag frame
          if (rec.label) {
            const b = rec.label.userData.baseScale;
            rec.label.position.copy(LABEL_LOCAL_OFFSET).multiplyScalar(s).applyMatrix4(R).add(_tv1);
            rec.label.scale.set(b.w * s, b.h * s, 1);
          }
        }
      }
    }

    /* ---------------- animation ---------------- */

    _updatePlayer(dt) {
      const p = this.player;
      const cfg = this.character.cfg;
      const anim = cfg.anims[p.animIndex];
      if (!anim) return;
      if (p.playing) p.time += dt * p.speed;

      const { f, frame, frameLerp, stuck } = MD3.animationFrameAt(anim, p.time, this.effLoop(anim));
      if (stuck) {
        p.time = (anim.numFrames - 1) * frameLerp;
        if (p.playing) {
          p.playing = false;
          p.finished = true;
          if (this.onPlayState) this.onPlayState(false);
        }
      }

      const torsoHold = cfg.anims[MD3.TORSO_STAND] ? cfg.anims[MD3.TORSO_STAND].firstFrameRaw : 0;
      const legsHold = cfg.anims[MD3.LEGS_IDLE] ? cfg.anims[MD3.LEGS_IDLE].firstFrame : 0;

      // Death entries are torso-type in the cfg, but the server assigns the same
      // animation to legsAnim AND torsoAnim (g_combat.c) and the frame skip only
      // covers indices LEGS_WALKCR..TORSO_GETFLAG (cg_players.c), so the same raw
      // range plays on lower.md3 too — frames 0..89 there are the legs' collapsing
      // poses. Drive both models for those.
      const bothModels = anim.isDeath;
      if (anim.isLeg) {
        this.lowerFrameFloat = frame;
        this.upperFrameFloat = torsoHold;
      } else {
        this.upperFrameFloat = frame;
        this.lowerFrameFloat = bothModels ? frame : legsHold;
      }

      // Interpolate within the animation's own playback cycle: at the end of a
      // loop the pair wraps (LEGS_IDLE's last frame 173 -> its first frame 164)
      // instead of reaching into the neighbouring animation (174 = LEGS_IDLECR's
      // crouch), and a one-shot holds its last frame.
      this._legsPair = (anim.isLeg || bothModels)
        ? cyclePair(frame, anim.firstFrame, anim.numFrames, this.effLoop(anim))
        : [legsHold, legsHold, 0];
      this._torsoPair = (anim.isTorso || bothModels)
        ? cyclePair(frame, anim.firstFrame, anim.numFrames, this.effLoop(anim))
        : [torsoHold, torsoHold, 0];

      this._setPartFrame('legs', this._legsPair[0], this._legsPair[1], this._legsPair[2]);
      this._setPartFrame('torso', this._torsoPair[0], this._torsoPair[1], this._torsoPair[2]);
      this._setPartFrame('head', 0, 0, 0);
      this._updateMatrices();
      this._updateTagVis();

      if (this.onFrame) {
        this.onFrame({
          anim, f, frame,
          playing: p.playing, finished: p.finished, speed: p.speed,
          forceLoop: this.forceLoop,
          upperFrame: this.upperFrameFloat,
          lowerFrame: this.lowerFrameFloat,
          upperFrames: this.character.upper.header.numFrames,
          lowerFrames: this.character.lower.header.numFrames
        });
      }
    }

    setAnimation(index) {
      this.player.animIndex = index;
      this.player.time = 0;
      this.player.finished = false;
      // like the engine's CG_SetLerpFrameAnimation: switching animations
      // re-triggers playback from frame 0 — otherwise a one-shot that stuck at
      // its end frame (playing = false) leaves the new animation frozen at 0
      this.player.playing = true;
      this._lastFrame = { legs: NaN, torso: NaN, head: NaN };
      if (this.onPlayState) this.onPlayState(true);
    }

    // Loop frames used for playback: the animation's own loopFrames — or, when
    // the user forces looping, the whole range, so a one-shot replays from frame 0.
    effLoop(anim) {
      return anim.loopFrames > 0 ? anim.loopFrames : (this.forceLoop ? anim.numFrames : 0);
    }

    setForceLoop(on) {
      this.forceLoop = on;
      // a one-shot that already stuck at its end starts looping right away
      if (on && this.player.finished) {
        this.player.time = 0;
        this.player.finished = false;
        this.player.playing = true;
        if (this.onPlayState) this.onPlayState(true);
      }
    }

    play() {
      const anim = this.character.cfg.anims[this.player.animIndex];
      if (this.player.finished || (!this.effLoop(anim) && this.player.time >= (anim.numFrames - 1) * (1000 / anim.fps) - 1)) {
        this.player.time = 0;
      }
      this.player.finished = false;
      this.player.playing = true;
      if (this.onPlayState) this.onPlayState(true);
    }

    pause() {
      this.player.playing = false;
      if (this.onPlayState) this.onPlayState(false);
    }

    seek(f) {
      const anim = this.character.cfg.anims[this.player.animIndex];
      this.player.time = Math.max(0, f) * (1000 / anim.fps);
      this.player.finished = false;
    }

    setSpeed(s) { this.player.speed = s; }

    /* ---------------- skins ---------------- */

    async setSkin(skinName) {
      const skins = this.character.skins;
      const skin = skins[skinName] || skins['default'];
      if (!skin) return;
      this.currentSkin = skinName;
      for (const rec of this.surfaceRecs) {
        const partSkin = skin[rec.partKey];
        const texPath = partSkin ? partSkin.map[rec.surface.name.toLowerCase()] : null;
        let tex = null;
        if (texPath) {
          try { tex = await MD3.loadTexture(texPath, this.source); } catch (e) { tex = null; }
        }
        // both shading variants carry the same texture and base color
        for (const m of [rec.litMat, rec.flatMat]) {
          m.map = tex;
          m.color.set(tex ? 0xffffff : 0x9aa2b1);
          m.needsUpdate = true;
        }
        rec.missing = !tex;
      }
    }

    /* ---------------- display toggles ---------------- */

    setTags(on) {
      this.showTags = on;
      for (const part of ['head', 'torso', 'legs']) {
        this.tagVis[part].group.visible = on && this.partVisible[part];
      }
    }

    setLabels(on) {
      this.showLabels = on;
      for (const vis of Object.values(this.tagVis)) {
        for (const rec of vis.recs) if (rec.label) rec.label.visible = on;
      }
    }

    setWireframe(on) {
      this.showWireframe = on;
      for (const rec of this.surfaceRecs) rec.wire.visible = on;
    }

    setShading(on) {
      this.shading = on;
      for (const rec of this.surfaceRecs) {
        rec.material = on ? rec.litMat : rec.flatMat;
        rec.mesh.material = rec.material;
      }
    }

    setNormals(on) {
      this.showNormals = on;
      for (const rec of this.surfaceRecs) {
        if (on) {
          const line = this._ensureNormalsLine(rec);
          line.visible = true;
          this._updateNormalsLine(rec);
        } else if (rec.normalsLine) {
          rec.normalsLine.visible = false;
        }
      }
    }

    setGrid(on) { this.grid.visible = on; }

    setExplode(e) { this.explode = e; }

    setPartVisible(part, on) {
      this.partVisible[part] = on;
      this.groups[part].visible = on;
      this.tagVis[part].group.visible = on && this.showTags;
    }

    selectTag(part, tagName) {
      this.selectedTag = tagName ? { part, tagName } : null;
      for (const sphere of this.tagSpheres) {
        const sel = this.selectedTag && sphere.userData.part === part && sphere.userData.tagName === tagName;
        sphere.material.color.set(sel ? TAG_SELECTED : TAG_COLOR);
        sphere.scale.setScalar(sel ? 1.7 : 1);
      }
    }

    _click(e) {
      if (!this.character) return;
      const down = this._downPos;
      if (down && Math.abs(e.clientX - down.x) + Math.abs(e.clientY - down.y) > 6) return;  // was a drag
      if (!this.showTags) return;
      const rect = this.canvas.getBoundingClientRect();
      const ndc = new THREE.Vector2(
        ((e.clientX - rect.left) / rect.width) * 2 - 1,
        -((e.clientY - rect.top) / rect.height) * 2 + 1
      );
      this.raycaster.setFromCamera(ndc, this.camera);
      const hits = this.raycaster.intersectObjects(this.tagSpheres, false);
      if (hits.length) {
        const ud = hits[0].object.userData;
        this.selectTag(ud.part, ud.tagName);
        if (this.onSelectTag) this.onSelectTag(ud);
      } else {
        this.selectTag(null, null);
        if (this.onSelectTag) this.onSelectTag(null);
      }
    }

    /* ---------------- camera ---------------- */

    // applyAngles: reset the viewing angle too (initial load / Reset camera);
    // otherwise keep the user's orbit and only re-frame target + distance.
    fitCamera(applyAngles = false) {
      this._updateMatrices();
      const box = new THREE.Box3();
      const v = new THREE.Vector3();
      const ex1 = new THREE.Matrix4().makeTranslation(0, 0, this.explode * EXPLODE_STEP);
      const ex2 = new THREE.Matrix4().makeTranslation(0, 0, this.explode * EXPLODE_STEP * 2);
      const mats = {
        head: ex2.clone().multiply(this._headTrue),
        torso: ex1.clone().multiply(this._torsoTrue),
        legs: new THREE.Matrix4()
      };
      // bbox from the CURRENTLY displayed frames (frame 0 of lower.md3 is a
      // lying-down pose, so frame-0 vertices would mis-frame the camera)
      for (const rec of this.surfaceRecs) {
        const m = mats[rec.part];
        const pos = rec.mesh.geometry.attributes.position.array;
        for (let i = 0; i < rec.surface.numVerts; i++) {
          v.fromArray(pos, i * 3).applyMatrix4(m);
          box.expandByPoint(v);
        }
      }
      if (box.isEmpty()) return;
      const center = box.getCenter(new THREE.Vector3());
      const size = box.getSize(new THREE.Vector3());
      const radius = size.length() / 2;
      this.controls.target.copy(center);
      this.controls.radius = THREE.MathUtils.clamp(radius / Math.sin(THREE.MathUtils.degToRad(this.camera.fov / 2)) * 1.22, this.controls.minRadius, this.controls.maxRadius);
      // calibration for the constant-screen-size tag vis (s = d / ref)
      this._tagScaleRef = this.controls.radius;
      // debug: ?radius= moves the camera away from the fitted distance, so the
      // constant-screen-size behaviour can be checked headlessly
      const q0 = new URLSearchParams(location.search);
      if (q0.has('radius')) this.controls.radius = parseFloat(q0.get('radius')) || this.controls.radius;
      if (applyAngles) {
        // debug: ?theta=&phi= override the default viewing angle
        const q = new URLSearchParams(location.search);
        this.controls.theta = q.has('theta') ? parseFloat(q.get('theta')) : Math.PI / 5;
        this.controls.phi = q.has('phi') ? parseFloat(q.get('phi')) : Math.PI / 2.4;
      }
      this.grid.position.z = box.min.z;
      this.controls.update();
    }

    resetCamera() { this.fitCamera(true); }
  }

  window.MD3Viewer = MD3Viewer;
})();