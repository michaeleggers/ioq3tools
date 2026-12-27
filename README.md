# ioquake3 installer script for Linux/MacOS/Windows

## Why

I had written a [blogpost](https://pythno.org/blog/posts/quake3_modding_quickstart/)
on how to get started with modding Quake III Arena.
The Setup is not hard but I have found myself repeatedly doing the same steps
over and over again on different systems. Sometimes I also just take a break
from hacking and then I have to go through this all over again.
I still recommend reading the blogpost (if you want to mod the game) because
it explains *how* thinks work (it is not hard).

Of course, if you just want to play the game, this script is also handy.

## Prerequisites
You need to have installed **curl** and **cmake** on your system.
Usually curl is shipped with Linux/MacOS and even on Windows.
cmake has to be installed by yourself. Check out the
instructions for your system [here](https://cmake.org/download/).
On Linux and MacOS it is worth using your package manager or homebrew
respectively, though.  

Furthermore, if you want to debug the game using VScode you need to
install that as well.  

On Windows you also can debug using the Visual Studio IDE.

## How it works
This script downloads [ioquake3](https://github.com/ioquake/ioq3) sources, compiles them in either
Release or Debug mode, downloads the point 1.32 release patch paks
from [https://files.ioquake3.org/quake3-latest-pk3s.zip](https://files.ioquake3.org/quake3-latest-pk3s.zip)
and puts them in the local directory. 

### Retail vs. Demo
If you have a purchased QIII Arena game then you can select to install the pak0.pk3 from
your release version.

If you don't own the game you can select to install the demo version and the script
will automatically download the demo pak0.pk3 for you.

### Install in Debug mode
If you selected **Debug** mode the script also create a `.vscode` with `launch.json` and `tasks`
so you can hit `F5` immediately and debugging starts.

### Install in Release mode (I just want to play the game!)
If you selected the **Release** mode then you can just start the game as you would expect
and everything works. The paks are installed **local** to the game executables
and the game uses those by default because I have found it confusing if the gamedata
is located in a global directory instead. 

# Rig and animate characters in Blender using a Claude Skill and export via MD3 Export Plugin

### Blender add-on
`blender/q3_player_export` exports a rigged character as a Quake 3 player model (MD3 files, skins,
`animation.cfg`, packed as a `.pk3`). It needs Blender 4.4 or newer. To install it, open
*Edit > Preferences > Get Extensions > Install from Disk* and choose
`.claude/skills/quake3-character/assets/q3_player_export-1.2.0.zip`.
Usage is described in [its README](blender/q3_player_export/README.md).

After changing the source, rebuild the zip:
```
blender --command extension build --source-dir blender/q3_player_export --output-dir .claude/skills/quake3-character/assets
```

### Claude Code skill
`.claude/skills/quake3-character` rigs a humanoid mesh, creates all 25 player animations, exports the
`.pk3` and tests it in ioquake3. Start `claude` in this repository and ask for example:
*"make character.blend a Quake 3 player called gangster"*.
The character has to stand in a T- or A-pose and needs UVs and textures.
The result also contains a control rig to animate the character by hand (IK/FK switching, foot roll, hands that follow the gun):
see [controls.md](.claude/skills/quake3-character/references/controls.md). Its buttons are part of the Blender add-on above.
The in-game test also needs [gamescope](https://github.com/ValveSoftware/gamescope) (Linux) and Python with Pillow.

# How MD3 works website
`md3-explained/index.html` is an interactive page about the player model format.
You can edit tags, skins, `animation.cfg` and the raw bytes of a character and see the result, or open your own `.pk3`.

Host it yourself (locally) by just clicking the `index.html` or visit: [md3-explained](https://pythno.org/md3-explained).

The character comes from the Quake III Arena demo. It belongs to id Software and is not part of this repo, so build it once.
Download the [demo pak0.pk3](https://pythno.org/blog/posts/quake3_modding_quickstart/q3arena_demo/pak0.pk3) (46 MB), then:
```
cd md3-explained
python3 make_data.py /path/to/pak0.pk3
```
This creates `sarge.js`. Now open `index.html` in a browser, no server needed. More in [its README](md3-explained/README.md).

# Use of AI
A majority of this the code in this repo has been written by local AI (Qwen4) and bit of claude-code.
I value manual programming, though, and people (rightfully) may not feel ok using
this script because of AI usage. So I wanted to disclose it here.

