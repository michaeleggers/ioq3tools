# How MD3 works

An interactive page about the Quake III Arena player model format.

`sarge.js`, the character, is not in git because it contains id Software's files. Build it once from the
[demo pak0.pk3](https://pythno.org/blog/posts/quake3_modding_quickstart/q3arena_demo/pak0.pk3) (46 MB):

```
python3 make_data.py /path/to/pak0.pk3
```

Then open `index.html`. No server is needed.

| File | What |
|---|---|
| `md3.js` | the format: MD3, `.skin`, `animation.cfg`, tags, pk3. Follows id's GPL source, no drawing |
| `app.js` | the page: state, WebGL 2 drawing, controls |
| `sarge.js` | Sarge and the machine gun from the demo `pak0.pk3`, unchanged, as base64. Not in git, see above |
| `fonts/` | Barlow, Barlow Condensed, JetBrains Mono (SIL Open Font License), served locally, no request to Google |

To put it online, copy `index.html`, `style.css`, the three `.js` files and `fonts/` into one folder.

Edits never touch the originals: the page copies the original bytes, writes all changes into the copy and parses it again.
Shader scripts are not interpreted; the two that Sarge's `krusade` skin needs are built in.
The game assets belong to id Software.
