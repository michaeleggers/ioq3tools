#!/usr/bin/env bash
#
# install-ioquake3.sh
#
# Builds ioquake3 from source, downloads the official 1.32 point release
# paks (pak1-pak8) and copies your retail pak0.pk3 into place.
#
# Works on Linux (kdialog / zenity, or plain terminal as fallback)
# and macOS (native dialogs via osascript).
#
# Usage:  chmod +x install-ioquake3.sh && ./install-ioquake3.sh [--debug]
#
# Debug mode keeps the source visible, builds with debug symbols and
# creates a VS Code project: open it, press F5 and step through the engine.
#

set -u

TITLE="ioquake3 Installer"
IOQ3_REPO="https://github.com/ioquake/ioq3.git"
PATCH_URL="https://files.ioquake3.org/quake3-latest-pk3s.zip"
DEMO_URL="https://pythno.org/blog/posts/quake3_modding_quickstart/q3arena_demo/pak0.pk3"
EULA_PAGE="https://ioquake3.org/extras/patch-data/"
RETAIL_PAK0_MD5="1197ca3df1e65f3c380f8abc10ca43bf"

OS="$(uname -s)"
LOG="$(mktemp -t ioq3-install.XXXXXX)"

# ---------------------------------------------------------------------------
# Pick a GUI backend
# ---------------------------------------------------------------------------

GUI="tty"
if [ "$OS" = "Darwin" ]; then
    GUI="osascript"
elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    # Prefer kdialog on KDE, zenity everywhere else
    if [ "${XDG_CURRENT_DESKTOP:-}" = "KDE" ] && command -v kdialog >/dev/null 2>&1; then
        GUI="kdialog"
    elif command -v zenity >/dev/null 2>&1; then
        GUI="zenity"
    elif command -v kdialog >/dev/null 2>&1; then
        GUI="kdialog"
    fi
fi

# ---------------------------------------------------------------------------
# Dialog helpers
# ---------------------------------------------------------------------------

# osascript helper: passes the text as an argument, so no quote escaping needed
osa() {
    local script="$1"
    shift
    osascript - "$@" <<EOF
on run argv
$script
end run
EOF
}

msg_info() {
    echo "$1"
    case "$GUI" in
        osascript) osa 'display dialog (item 1 of argv) buttons {"OK"} default button "OK" with title (item 2 of argv)' "$1" "$TITLE" >/dev/null ;;
        zenity)    zenity --info --title "$TITLE" --width 450 --text "$1" ;;
        kdialog)   kdialog --title "$TITLE" --msgbox "$1" ;;
    esac
}

msg_error() {
    echo "ERROR: $1" >&2
    case "$GUI" in
        osascript) osa 'display dialog (item 1 of argv) buttons {"OK"} default button "OK" with icon stop with title (item 2 of argv)' "$1" "$TITLE" >/dev/null ;;
        zenity)    zenity --error --title "$TITLE" --width 450 --text "$1" ;;
        kdialog)   kdialog --title "$TITLE" --error "$1" ;;
    esac
}

die() {
    msg_error "$1

Log file: $LOG"
    exit 1
}

# Returns 0 for yes, 1 for no
ask_yesno() {
    local answer
    case "$GUI" in
        osascript)
            answer="$(osa 'button returned of (display dialog (item 1 of argv) buttons {"No", "Yes"} default button "Yes" with title (item 2 of argv))' "$1" "$TITLE" 2>/dev/null)"
            [ "$answer" = "Yes" ]
            ;;
        zenity)
            zenity --question --title "$TITLE" --width 450 --text "$1"
            ;;
        kdialog)
            kdialog --title "$TITLE" --yesno "$1"
            ;;
        *)
            printf '%s [y/N] ' "$1"
            read -r answer
            [ "$answer" = "y" ] || [ "$answer" = "Y" ]
            ;;
    esac
}

# Two-button choice. Returns 0 for the first option, 1 for the second.
# Usage: ask_choice "Question" "Option A" "Option B"
ask_choice() {
    local answer
    case "$GUI" in
        osascript)
            answer="$(osa 'button returned of (display dialog (item 1 of argv) buttons {(item 3 of argv), (item 2 of argv)} default button (item 2 of argv) with title (item 4 of argv))' "$1" "$2" "$3" "$TITLE" 2>/dev/null)"
            [ "$answer" = "$2" ]
            ;;
        zenity)
            zenity --question --title "$TITLE" --width 450 --text "$1" \
                   --ok-label "$2" --cancel-label "$3"
            ;;
        kdialog)
            kdialog --title "$TITLE" --yesno "$1" --yes-label "$2" --no-label "$3"
            ;;
        *)
            printf '%s\n  1) %s\n  2) %s\nChoice [1]: ' "$1" "$2" "$3"
            read -r answer
            [ "$answer" != "2" ]
            ;;
    esac
}

# Prints the chosen path, returns non-zero on cancel
pick_file() {
    local path
    case "$GUI" in
        osascript) osa 'POSIX path of (choose file with prompt (item 1 of argv))' "$1" 2>/dev/null ;;
        zenity)    zenity --file-selection --title "$1" --file-filter "pk3 files | *.pk3 *.PK3" ;;
        kdialog)   kdialog --title "$1" --getopenfilename "$HOME" "*.pk3 *.PK3" ;;
        *)
            printf '%s: ' "$1" >&2
            read -r path
            [ -n "$path" ] && echo "$path"
            ;;
    esac
}

pick_dir() {
    local path
    case "$GUI" in
        osascript) osa 'POSIX path of (choose folder with prompt (item 1 of argv))' "$1" 2>/dev/null ;;
        zenity)    zenity --file-selection --directory --title "$1" ;;
        kdialog)   kdialog --title "$1" --getexistingdirectory "$HOME" ;;
        *)
            printf '%s: ' "$1" >&2
            read -r path
            [ -n "$path" ] && echo "$path"
            ;;
    esac
}

# Runs a command while showing a busy indicator. Output goes to the log.
# Usage: run_step "Description" command args...
run_step() {
    local desc="$1"
    shift
    local status_file
    status_file="$(mktemp)"

    echo "==> $desc"
    echo "==> $desc" >>"$LOG"

    case "$GUI" in
        zenity)
            {
                "$@" >>"$LOG" 2>&1
                echo $? >"$status_file"
                echo 100
            } | zenity --progress --pulsate --auto-close --no-cancel \
                       --title "$TITLE" --width 400 --text "$desc"
            ;;
        kdialog)
            local ref
            ref="$(kdialog --title "$TITLE" --progressbar "$desc" 0)"
            "$@" >>"$LOG" 2>&1
            echo $? >"$status_file"
            # ref is "<dbus service> <object path>"
            set -- $ref
            busctl --user call "$1" "$2" org.kde.kdialog.ProgressDialog close >/dev/null 2>&1 \
                || qdbus "$1" "$2" close >/dev/null 2>&1 \
                || true
            ;;
        osascript)
            osa 'display notification (item 1 of argv) with title (item 2 of argv)' "$desc" "$TITLE" >/dev/null 2>&1
            "$@" >>"$LOG" 2>&1
            echo $? >"$status_file"
            ;;
        *)
            "$@" >>"$LOG" 2>&1
            echo $? >"$status_file"
            ;;
    esac

    local rc
    rc="$(cat "$status_file")"
    rm -f "$status_file"
    return "$rc"
}

cpu_count() {
    if [ "$OS" = "Darwin" ]; then
        sysctl -n hw.ncpu
    else
        nproc 2>/dev/null || echo 2
    fi
}

md5_of() {
    if command -v md5sum >/dev/null 2>&1; then
        md5sum "$1" | cut -d' ' -f1
    else
        md5 -q "$1"
    fi
}

# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------

have_sdl2() {
    if command -v pkg-config >/dev/null 2>&1 && pkg-config --exists sdl2; then
        return 0
    fi
    for f in /usr/include/SDL2/SDL.h /usr/local/include/SDL2/SDL.h; do
        if [ -f "$f" ]; then
            return 0
        fi
    done
    return 1
}

check_deps_linux() {
    local missing=""
    for cmd in git cmake cc make curl unzip; do
        if ! command -v "$cmd" >/dev/null 2>&1; then
            missing="$missing $cmd"
        fi
    done
    if ! have_sdl2; then
        missing="$missing SDL2-dev"
    fi
    if [ "$DEBUG_MODE" = "1" ] && ! command -v gdb >/dev/null 2>&1; then
        missing="$missing gdb"
    fi

    if [ -z "$missing" ]; then
        return 0
    fi

    local pm="" pkgs=""
    if command -v dnf >/dev/null 2>&1; then
        pm="dnf install -y"
        pkgs="git cmake gcc gcc-c++ make SDL2-devel curl unzip"
    elif command -v apt-get >/dev/null 2>&1; then
        pm="apt-get install -y"
        pkgs="git cmake build-essential libsdl2-dev curl unzip"
    elif command -v pacman >/dev/null 2>&1; then
        pm="pacman -S --needed --noconfirm"
        pkgs="git cmake base-devel sdl2 curl unzip"
    elif command -v zypper >/dev/null 2>&1; then
        pm="zypper install -y"
        pkgs="git cmake gcc gcc-c++ make libSDL2-devel curl unzip"
    else
        die "Missing:$missing
Please install these with your package manager and run the installer again."
    fi

    if [ "$DEBUG_MODE" = "1" ]; then
        pkgs="$pkgs gdb"
    fi

    if ! ask_yesno "Missing build dependencies:$missing

Install them now with:
sudo $pm $pkgs"; then
        die "Cannot continue without the build dependencies."
    fi

    # pkexec gives a graphical password prompt, sudo needs a terminal
    if [ "$GUI" != "tty" ] && command -v pkexec >/dev/null 2>&1; then
        pkexec $pm $pkgs >>"$LOG" 2>&1 || die "Installing dependencies failed."
    else
        sudo $pm $pkgs || die "Installing dependencies failed."
    fi
}

check_deps_macos() {
    if ! xcode-select -p >/dev/null 2>&1; then
        xcode-select --install >/dev/null 2>&1
        die "The Xcode Command Line Tools are being installed.
Run this installer again when that is finished."
    fi

    if ! command -v cmake >/dev/null 2>&1; then
        if command -v brew >/dev/null 2>&1; then
            if ask_yesno "CMake is missing. Install it with Homebrew (brew install cmake)?"; then
                run_step "Installing CMake..." brew install cmake || die "brew install cmake failed."
            else
                die "Cannot continue without CMake."
            fi
        else
            die "CMake is missing. Install Homebrew (https://brew.sh) and run:
brew install cmake
or get CMake from https://cmake.org/download/"
        fi
    fi
}

# ---------------------------------------------------------------------------
# VS Code project (debug mode)
# ---------------------------------------------------------------------------

write_vscode_project() {
    local vsdir="$SRC_DIR/.vscode"
    mkdir -p "$vsdir"

    # Engine arguments for debugging:
    #  - windowed and no mouse grab, sometimes useful if you don't
    #    want the mouse to be captured all the time you hover over
    #    the quake 3 window. Turned off (0) by default.
    #  - vm_* 0 loads the game code as native libraries, so you can
    #    step into cgame / game / ui as well
    #  - fs_homepath points at build/Debug, so stale paks in the user's
    #    home folder (~/Library/Application Support/Quake3 or ~/.q3a)
    #    can't override the ones linked into the build. Name and value
    #    must be separate args: the engine quotes any arg with a space.
    local args='"+set", "r_fullscreen", "0",
                "+set", "in_nograb", "0",
                "+set", "sv_pure", "0",
                "+set", "vm_game", "0",
                "+set", "vm_cgame", "0",
                "+set", "vm_ui", "0",
                "+set", "fs_homepath", "${workspaceFolder}/build/Debug"'

    local program debugger_block extensions
    if [ "$OS" = "Darwin" ]; then
        program='${workspaceFolder}/build/Debug/ioquake3.app/Contents/MacOS/ioquake3'
        # sourceLanguages: the engine is C. Without it CodeLLDB assumes C++
        # and stops in __cxa_throw on exceptions Apple's GL driver throws.
        debugger_block='"type": "lldb",
            "sourceLanguages": ["c"],'
        extensions='"vadimcn.vscode-lldb", "ms-vscode.cpptools"'
    else
        program='${workspaceFolder}/build/Debug/ioquake3'
        debugger_block='"type": "cppdbg",
            "MIMode": "gdb",
            "setupCommands": [
                { "text": "-enable-pretty-printing", "ignoreFailures": true }
            ],'
        extensions='"ms-vscode.cpptools"'
    fi

    cat >"$vsdir/launch.json" <<JSON
{
    "version": "0.2.0",
    "configurations": [
        {
            "name": "Debug ioquake3",
            $debugger_block
            "request": "launch",
            "program": "$program",
            "args": [
                $args
            ],
            "cwd": "\${workspaceFolder}/build/Debug",
            "preLaunchTask": "Build ioquake3 (Debug)"
        }
    ]
}
JSON

    cat >"$vsdir/tasks.json" <<'JSON'
{
    "version": "2.0.0",
    "tasks": [
        {
            "label": "Build ioquake3 (Debug)",
            "type": "shell",
            "command": "cmake",
            "args": ["--build", "${workspaceFolder}/build", "--parallel"],
            "group": { "kind": "build", "isDefault": true },
            "problemMatcher": ["$gcc"]
        }
    ]
}
JSON

    cat >"$vsdir/settings.json" <<'JSON'
{
    "C_Cpp.default.compileCommands": "${workspaceFolder}/build/compile_commands.json",
    "cmake.configureOnOpen": false
}
JSON

    cat >"$vsdir/extensions.json" <<JSON
{
    "recommendations": [ $extensions ]
}
JSON
}

# The debugger starts the freshly built binary in build/Debug, so the game
# data has to be visible there too. Symlinks keep it in one place.
link_paks_into_build() {
    local target="$OUT/baseq3"
    mkdir -p "$target"
    for pak in "$INSTALL_DIR"/baseq3/pak*.pk3; do
        ln -sf "$pak" "$target/$(basename "$pak")"
    done
}

open_in_vscode() {
    if command -v code >/dev/null 2>&1; then
        if ask_yesno "Open the source in VS Code now?
(The debugger extension is installed if missing.)"; then
            if [ "$OS" = "Darwin" ]; then
                code --install-extension vadimcn.vscode-lldb >>"$LOG" 2>&1
            fi
            code --install-extension ms-vscode.cpptools >>"$LOG" 2>&1
            code "$SRC_DIR" >/dev/null 2>&1 &
        fi
    elif [ "$OS" = "Darwin" ] && [ -d "/Applications/Visual Studio Code.app" ]; then
        if ask_yesno "Open the source in VS Code now?"; then
            open -a "Visual Studio Code" "$SRC_DIR"
        fi
    fi
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

DEBUG_MODE=0
if [ "${1:-}" = "--debug" ]; then
    DEBUG_MODE=1
elif ! ask_choice "Which kind of install?

Normal: just play the game.
Debug: visible source code, debug build and a VS Code project (press F5 to debug)." "Normal" "Debug"; then
    DEBUG_MODE=1
fi

if [ "$DEBUG_MODE" = "1" ]; then
    BUILD_TYPE="Debug"
else
    BUILD_TYPE="Release"
fi

msg_info "This installer will:

1. Build ioquake3 from source
2. Download the Quake III 1.32 point release paks (pak1-pak8)
3. Copy your retail pak0.pk3 from the Quake III Arena CD

You need your own pak0.pk3."

# --- License agreement for the patch data ---
if ! ask_yesno "The point release paks are id Software's property and are distributed under their Limited Use Software License Agreement.

You can read it here:
$EULA_PAGE

Do you agree to the id Software EULA?"; then
    die "You must accept the EULA to download the patch data."
fi

# --- Install location ---
PARENT="$(pick_dir "Choose where to install ioquake3 (a folder 'ioquake3' is created inside)")" \
    || die "No install folder selected."
INSTALL_DIR="${PARENT%/}/ioquake3"
if [ "$DEBUG_MODE" = "1" ]; then
    SRC_DIR="$INSTALL_DIR/source"
else
    SRC_DIR="$INSTALL_DIR/.source/ioq3"
fi
mkdir -p "$INSTALL_DIR/baseq3" || die "Cannot create $INSTALL_DIR"

# --- Retail pak0 or demo pak0 ---
USE_RETAIL_PAK0=0
if ask_choice "Install retail pak0 or demo pak0?
    " "Retail" "Demo"; then
    USE_RETAIL_PAK0=1
fi

# Use retail pak0
if [ "$USE_RETAIL_PAK0" = "1" ]; then
    PAK0="$(pick_file "Select pak0.pk3 from your Quake III Arena CD")" || die "No pak0.pk3 selected."
    [ -f "$PAK0" ] || die "File not found: $PAK0"

    PAK0_MD5="$(md5_of "$PAK0")"
    if [ "$PAK0_MD5" != "$RETAIL_PAK0_MD5" ]; then
        if ! ask_yesno "This pak0.pk3 does not match the known retail version (MD5 differs).
    It may be damaged, a demo pak or a localized version.

    Continue anyway?"; then
            die "Aborted."
        fi
    fi
else # use demo pak0
    TMP_DL="$(mktemp -d)"
    run_step "Downloading demo pak0..." \
        curl -fL -o "$TMP_DL/pak0.pk3" "$DEMO_URL" \
        || die "Downloading the demo pak0 failed."

    # Copy pak0 to baseq3
    name="pak0.pk3"
    echo "${name} is going to be copied to ${INSTALL_DIR}/baseq3/${name}"
    # cp "$TMP_DL/$name" "$INSTALL_DIR/baseq3/$name" || die "Copying $name failed."
    PAK0="$TMP_DL/$name"
fi # USE_RETIAL_PAK0 = 1


# --- Dependencies ---
if [ "$OS" = "Darwin" ]; then
    check_deps_macos
else
    check_deps_linux
fi

# --- Get source ---
if [ -d "$SRC_DIR/.git" ]; then
    # Undo the old macOS patch below, so a pull is not blocked by local changes
    git -C "$SRC_DIR" checkout -- cmake/platforms/macos.cmake 2>/dev/null
    run_step "Updating ioquake3 source..." git -C "$SRC_DIR" pull --ff-only \
        || die "git pull failed."
else
    mkdir -p "$(dirname "$SRC_DIR")"
    run_step "Downloading ioquake3 source..." git clone --depth 1 "$IOQ3_REPO" "$SRC_DIR" \
        || die "git clone failed."
fi

# --- Old macOS adaptation ---
# ioq3 builds universal (arm64 + x86_64) and targets macOS 11. Older systems
# cannot do that: their clang rejects -mmacosx-version-min=11.0, and CMake's
# multi-arch handling then stops on an empty CMAKE_OSX_SYSROOT. Patch the
# platform file down to this machine. Both values are set with a plain set(),
# so -D on the command line cannot override them. clang also does not always
# find the SDK by itself, so it is passed explicitly. The bundled SDL2 dylib
# is built for macOS 11 as well, and loading it crashes the objc runtime on
# older systems, so the system SDL2 is used instead.
CMAKE_EXTRA=""
if [ "$OS" = "Darwin" ]; then
    MACOS_VERSION="$(sw_vers -productVersion 2>/dev/null)"
    MACOS_MAJOR="${MACOS_VERSION%%.*}"
    if [ -n "$MACOS_MAJOR" ] && [ "$MACOS_MAJOR" -lt 11 ]; then
        MACOS_CMAKE="$SRC_DIR/cmake/platforms/macos.cmake"
        DEPLOY_TARGET="${MACOS_VERSION%.*}"
        NATIVE_ARCH="$(uname -m)"

        if [ -f "$MACOS_CMAKE" ]; then
            # [(] and [)] instead of \( \): BSD sed reads the backslash form as a group
            sed -i.bak "s/^[[:space:]]*set[(]CMAKE_OSX_DEPLOYMENT_TARGET[[:space:]].*[)]$/set(CMAKE_OSX_DEPLOYMENT_TARGET ${DEPLOY_TARGET})/" "$MACOS_CMAKE"
            sed -i.bak "s/^[[:space:]]*set[(]CMAKE_OSX_ARCHITECTURES[[:space:]].*[)]$/set(CMAKE_OSX_ARCHITECTURES ${NATIVE_ARCH})/" "$MACOS_CMAKE"
            rm -f "$MACOS_CMAKE.bak"
        fi

        if ! grep -q "set(CMAKE_OSX_DEPLOYMENT_TARGET ${DEPLOY_TARGET})" "$MACOS_CMAKE"; then
            die "Could not adapt the build for macOS $MACOS_VERSION.
ioq3 needs macOS 11 or newer, this machine has $MACOS_VERSION."
        fi

        SDK_PATH="$(xcrun --show-sdk-path 2>/dev/null)"
        if [ -z "$SDK_PATH" ]; then
            # xcrun does not always report the SDK, look for it instead
            DEV_ROOT="$(xcode-select -p 2>/dev/null)"
            for d in "$DEV_ROOT"/SDKs/MacOSX*.sdk \
                     "$DEV_ROOT"/Platforms/MacOSX.platform/Developer/SDKs/MacOSX*.sdk; do
                [ -d "$d" ] && SDK_PATH="$d"
            done
        fi
        [ -n "$SDK_PATH" ] || die "Could not find the macOS SDK."

        CMAKE_EXTRA="-DCMAKE_OSX_SYSROOT=$SDK_PATH -DUSE_INTERNAL_SDL=OFF"
        echo "Adapting the build for macOS $MACOS_VERSION: arch $NATIVE_ARCH, target $DEPLOY_TARGET"
    fi
fi

# --- Build ---
# Start from a clean build folder (a stale CMake cache breaks if the folder moved)
rm -rf "$SRC_DIR/build"

run_step "Configuring build... cmake -S $SRC_DIR -B $SRC_DIR/build -DCMAKE_BUILD_TYPE=$BUILD_TYPE -DCMAKE_EXPORT_COMPILE_COMMANDS=ON $CMAKE_EXTRA" \
    cmake -S "$SRC_DIR" -B "$SRC_DIR/build" -DCMAKE_BUILD_TYPE="$BUILD_TYPE" \
          -DCMAKE_EXPORT_COMPILE_COMMANDS=ON $CMAKE_EXTRA \
    || die "CMake configure failed."

run_step "Compiling ioquake3 (this takes a few minutes)..." \
    cmake --build "$SRC_DIR/build" --parallel "$(cpu_count)" \
    || die "Compilation failed."

# --- Install engine binaries ---
# Only the engine and renderers are copied. The game code (qvm) comes from
# the paks, so it stays compatible with pure servers. The menu is the one
# exception, see "Menu fix" below.
OUT="$SRC_DIR/build/$BUILD_TYPE"
[ -d "$OUT" ] || OUT="$SRC_DIR/build"

if [ "$OS" = "Darwin" ]; then
    APP="$(find "$SRC_DIR/build" -maxdepth 2 -name "ioquake3.app" -type d | head -n 1)"
    [ -n "$APP" ] || die "Build finished but ioquake3.app was not found."
    rm -rf "$INSTALL_DIR/ioquake3.app"
    cp -R "$APP" "$INSTALL_DIR/" || die "Copying ioquake3.app failed."
else
    [ -f "$OUT/ioquake3" ] || die "Build finished but the ioquake3 binary was not found."
    for f in "$OUT"/ioquake3 "$OUT"/ioq3ded "$OUT"/renderer_*.so; do
        if [ -f "$f" ]; then
            cp "$f" "$INSTALL_DIR/" || die "Copying $f failed."
        fi
    done
fi

# --- Menu fix ---
# The menu in id's pak8 (2002) shows the player models far too big above
# 640x480. ioquake3 has fixed that, so pack its freshly built menu. "zz_"
# sorts after pak8 and wins. On pure servers the game uses pak8's menu.
UI_PAK="$INSTALL_DIR/baseq3/zz_ui_widescreen.pk3"
run_step "Packing the fixed menu..." \
    cmake -E chdir "$SRC_DIR/build/$BUILD_TYPE/baseq3" \
    cmake -E tar cf "$UI_PAK" --format=zip vm/ui.qvm \
    || { rm -f "$UI_PAK"; echo "WARNING: could not pack the fixed menu; player models will look too big in the menu."; }

# --- Patch paks ---
TMP_DL="$(mktemp -d)"
run_step "Downloading point release paks..." \
    curl -fL -o "$TMP_DL/patch.zip" "$PATCH_URL" \
    || die "Downloading the patch data failed."

run_step "Unpacking point release paks..." \
    unzip -o -q "$TMP_DL/patch.zip" -d "$TMP_DL/unpacked" \
    || die "Unpacking the patch data failed."

# Copy baseq3/pak1..pak8 wherever they are inside the zip
copied=0
while IFS= read -r f; do
    name="$(basename "$f" | tr '[:upper:]' '[:lower:]')"
    if [ "$name" != "pak0.pk3" ]; then
        cp "$f" "$INSTALL_DIR/baseq3/$name" || die "Copying $name failed."
        echo "copy ${f} to ${INSTALL_DIR}/baseq3/${name}"
        copied=$((copied + 1))
    fi
done < <(find "$TMP_DL/unpacked" -ipath "*baseq3/pak*.pk3")
[ "$copied" -ge 8 ] || die "Expected pak1-pak8 in the patch zip, found $copied."

# Keep the license next to the data
while IFS= read -r f; do
    cp "$f" "$INSTALL_DIR/" 2>/dev/null
done < <(find "$TMP_DL/unpacked" -type f \( -iname "*eula*" -o -iname "*license*" \))
rm -rf "$TMP_DL"

# --- Retail pak0 (always lowercase, Linux is case-sensitive) ---
cp "$PAK0" "$INSTALL_DIR/baseq3/pak0.pk3" || die "Copying pak0.pk3 failed."

# --- Debug setup ---
if [ "$DEBUG_MODE" = "1" ]; then
    link_paks_into_build
    write_vscode_project
fi

# --- Linux desktop launcher ---
if [ "$OS" = "Linux" ]; then

DESKTOP_LAUNCHER=0
if ask_choice "Create desktop launcher (clickable icon)?
Yes: Create desktop launcher
No:  Don't create desktop launcher" "Yes" "No"; then
    DESKTOP_LAUNCHER=1
fi

if [ "$DESKTOP_LAUNCHER" = "1" ]; then
    APPS="$HOME/.local/share/applications"
    mkdir -p "$APPS"
    cat >"$APPS/ioquake3.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=ioquake3
Comment=Quake III Arena
Exec="$INSTALL_DIR/ioquake3"
Path=$INSTALL_DIR
Icon=$SRC_DIR/misc/quake3.svg
Terminal=false
Categories=Game;ActionGame;
EOF
fi
fi

# --- Done ---
if [ "$OS" = "Darwin" ]; then
    START="Start it with:
$INSTALL_DIR/ioquake3.app"
else
    if [ "$DESKTOP_LAUNCHER" = "1" ]; then
        START="Start it from your application menu, or with:
    $INSTALL_DIR/ioquake3"
        else
        START="Start it with: $INSTALL_DIR/ioquake3"
    fi
fi

msg_info "ioquake3 is installed in:
$INSTALL_DIR

$START"

if [ "$DEBUG_MODE" = "1" ]; then
    msg_info "Debug setup:

Source code: $SRC_DIR

Open that folder in VS Code and press F5. It rebuilds the
changed files and starts the game in the debugger.

The game runs windowed without grabbing the mouse, and the
game code (code/game, code/cgame, code/q3_ui) is loaded as
native libraries, so breakpoints work there too.

Good first breakpoint: main() in code/sys/sys_main.c"
    open_in_vscode
fi

rm -f "$LOG"
exit 0
