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

## Use of AI
A majority of this script has been written by local AI (Qwen4) and bit of claude-code.
I value manual programming, though, and people (rightfully) may not feel ok using
this script because of AI usage. So I wanted to disclose it here.

