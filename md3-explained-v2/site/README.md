# MD3 — the Quake III model format, explained

An interactive, single-page explainer of the **MD3** model format (the format of
*Quake III Arena* and its derivatives), with a live 3D viewer that renders a real
player model extracted from the demo **`pak0.pk3`**.

Everything on the left-hand page is **parsed live in your browser** from the
binary assets — the same files the ioquake3 engine loads. There is no server-side
code, no build step, and no network dependency: three.js r128 is bundled locally
in `assets/js/`.

## Deploying it

The site is **purely static** — plain HTML/CSS/JS with no build step and no
server-side code. Deploy it by copying the `site/` folder into any web server's
document root (nginx, Apache, GitHub Pages, S3, …); all asset URLs are relative,
so it also works from a subpath like `https://example.com/md3/`.

The page fetches `.md3`, `.skin` and texture files, so it must be served over
HTTP(S) — opening `index.html` from `file://` shows an error banner instead,
because browsers block `fetch` of binary assets from local files. For a local
preview, any static file server works:

```sh
cd site
python3 -m http.server 8000   # or: npx serve, nginx, ...
# then open http://localhost:8000/
```

## Layout

- **Left column** — seven documentation sections, each with live values read from
  the loaded files:
  1. *What is MD3?* — file inventory of `models/players/grunt/` (sizes, frames, tags, surfaces)
  2. *File layout* — chunk diagram, `md3Header_t` field table and a live hex dump of the first 108 bytes; an inspector dropdown switches between `head.md3` / `upper.md3` / `lower.md3`
  3. *Surfaces & meshes* — per-surface vert/tri counts, shader names, UV ranges, and a step-by-step decode of vertex 0 (int16 × 1/64 positions, spherical normal encoding)
  4. *Tags* — tag table with origins and the engine code that uses each tag; click a row (or a tag sphere in the viewport) for the full `md3Tag_t` detail
  5. *Shaders & skins* — why `md3Shader_t` names are empty here, the raw `.skin` files, and a live surface→texture resolution table including the engine's extension fallback (`.tga` requested → `.jpg` shipped) and backslash→slash normalization of Windows-style texture paths
  6. *animation.cfg* — parameters, the `skip` computation, a clickable two-row timeline (upper.md3 raw frames / lower.md3 skip-adjusted frames) and the parsed entry table
  7. *Assembling a player* — the tag hierarchy, the `CG_PositionRotatedEntityOnTag` excerpt, and live world origins of the torso/head attachment chain
- **Right column** — the 3D viewport plus the controls under it. Wide layouts are an
  app shell: the page itself never scrolls — the doc column scrolls inside itself while
  the stage (viewport + controls) keeps the full window height, so the controls stay on
  screen at any scroll position (on very short windows the control block scrolls inside
  itself instead of being pushed off-screen). Below 1000px the columns stack and the page
  scrolls normally.

## Viewport controls

| control | what it does |
|---|---|
| character buttons | reload `grunt` / `major` / `sarge` / `visor` from the pk3 assets |
| open .pk3 / .pak | parse a pak file you choose, in the browser (`js/pak.js` reads the ZIP central directory and inflates entries with `DecompressionStream`); every directory under `models/players/` that has `head.md3`, `upper.md3`, `lower.md3` and `animation.cfg` becomes selectable in the dropdown next to the button — the first character loads immediately — and everything (models, skins, textures) is then read from that pak; re-opening the same pak replaces its entries instead of stacking duplicates |
| skin dropdown | swap `*.skin` variants live (incl. the TGA-textured `stripe` set) |
| animation dropdown | pick any of the 31 `animation.cfg` entries; torso anims drive `upper.md3` (legs hold `LEGS_IDLE`), leg anims drive `lower.md3` (torso holds `TORSO_STAND`) |
| play / scrub / speed | playback with the engine's loop & "stuck at the end" semantics; scrubbing seeks. Selecting an animation (dropdown, timeline or table row) restarts playback from frame 0 |
| force loop | checkbox: replay one-shot animations (`loopFrames 0`) from frame 0 as well, overriding the engine's "stuck at the end" semantics; the HUD then reads "looping (forced)" |
| tags / labels | show or hide the tag triads (X red, Y green, Z blue) and their labels; triads sit at the *true* attachment points and move with the animation, and each label sits beside its origin in the tag's local frame. A tag name that exists on two models (`tag_head` on head+torso, `tag_torso` on torso+legs) gets one label only — on the instance the engine reads it from — so the text never ghosts over itself; the duplicate keeps its triad and sphere. Triads and labels keep a constant on-screen size at any zoom and are always drawn on top of the model and grid (depth test off, drawn after the scene) |
| wireframe / normals | triangle overlay and per-vertex normal lines |
| shading | on (default): lit PBR shading (`MeshStandardMaterial` + scene lights); off: unlit (`MeshBasicMaterial`) — raw texture colors with no light response, handy for judging the skin textures themselves |
| grid | ground grid at the feet |
| explode | pulls head/torso apart along +Z; each tag triad stays at its attachment point on the model it belongs to (tag_torso on the legs, tag_head/tag_weapon on the torso), so the separated parts still show where they re-connect |
| parts checkboxes | show/hide head, torso, legs individually |
| reset camera | re-frame the model |

Mouse: drag = orbit, wheel = zoom, right/middle drag or shift-drag = pan,
two-finger pinch = zoom. Click a tag sphere to inspect that tag in section 4.

One-shot animations (attacks, gestures, deaths) play once and then stick at their
last frame, exactly like `CG_RunLerpFrame`; the HUD says so and **Play** restarts
them. Looping animations cycle their last `loopFrames` frames forever; the frame
interpolation wraps inside that cycle (the last frame blends into the first), so a
loop never samples a frame belonging to the neighbouring animation and never
pauses at the wrap point.

## How the rendering mirrors the engine

- struct layouts: `code/qcommon/qfiles.h`
- model loading + normal decode: `code/renderergl2/tr_model.c`
- tag attachment math: `code/cgame/cg_ents.c` + `code/qcommon/q_math.c`
- playback (lerp, loop, stuck, reversed): `code/cgame/cg_players.c` (`CG_RunLerpFrame`)
- skin parsing: `code/renderergl2/tr_image.c` (`RE_RegisterSkin`)
- texture extension fallback: `code/renderergl2/tr_image.c` (`R_LoadImage`)
- TGA decoding: `code/renderercommon/tr_image_tga.c`
- animation index names: `code/game/bg_public.h`

World space is Quake 3's (right-handed, **Z-up**); triangles are wound clockwise
around the outward normal, so the viewer reverses each triangle's index order for
three.js; UVs use `flipY = false` because Q3 samples v=0 at the top image row.

## Assets

`assets/players/<character>/` holds the files extracted from `pak0.pk3`
(`head.md3`, `upper.md3`, `lower.md3`, `animation.cfg`, the `*.skin` variants and
their textures). `assets/paks/zz_amazon.pk3` is a test pak with a single character
(`amazon`) for the "open your own pak" feature. The ioquake3 source tree used for
verification lives in `../source/`.

## Debug URL parameters

Handy for testing or for linking a specific state (all optional):

- `?char=grunt|major|sarge|visor` — start with a different character
- `?pak=assets/paks/zz_amazon.pk3` — load a pak over HTTP (same code path as the file
  picker, minus the picker) and start with its first character, or with `?char=` if it
  is one of the pak's characters
- `?skin=stripe` — start with a different skin
- `?anim=15` — start with a different animation (index into `animation.cfg`)
- `?time=1200` — start that animation 1200 ms in (useful for inspecting a pose)
- `?paused=1` — freeze playback at `?time` (combine with `?time` to inspect one exact frame)
- `?only=head|torso|legs` — show a single model part
- `?explode=0..1` — start exploded
- `?theta=&phi=` — override the default viewing angles (radians)
- `?wire=1`, `?normals=1` — start with wireframe / normals on
- `?section=sec-animation` — show a single documentation section from its top