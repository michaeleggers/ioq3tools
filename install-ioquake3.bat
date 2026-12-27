@echo off
REM =====================================================================
REM  install-ioquake3.bat
REM
REM  Windows version of install-ioquake3.sh
REM
REM  Builds ioquake3 from source, downloads the official 1.32 point
REM  release paks (pak1-pak8) and copies your retail pak0.pk3 into place.
REM
REM  Works on Windows 10 and newer. Uses PowerShell (built into Windows)
REM  for folder/file pickers, the MD5 check and unzip. Prompts run in
REM  the terminal; output of long-running steps goes to a log file.
REM
REM  Usage:  install-ioquake3.bat [--debug]
REM
REM  Debug mode keeps the source visible, builds with debug symbols and
REM  creates a VS Code project: open it, press F5 and step through the
REM  engine. Debugging uses the MSVC debugger (cppvsdbg) when building
REM  with Visual Studio, or gdb (cppdbg) when building with MinGW.
REM  When building with Visual Studio the build folder also holds a
REM  Visual Studio solution (ioq3.sln); the installer offers to open it
REM  if the Visual Studio IDE is installed (Build Tools alone has no IDE).
REM =====================================================================

setlocal EnableDelayedExpansion

title ioquake3 Installer

set "TITLE=ioquake3 Installer"
set "IOQ3_REPO=https://github.com/ioquake/ioq3.git"
set "PATCH_URL=https://files.ioquake3.org/quake3-latest-pk3s.zip"
set "DEMO_URL=https://pythno.org/blog/posts/quake3_modding_quickstart/q3arena_demo/pak0.pk3"
set "EULA_PAGE=https://ioquake3.org/extras/patch-data/"
set "RETAIL_PAK0_MD5=1197ca3df1e65f3c380f8abc10ca43bf"

set "LOG=%TEMP%\ioq3-install-%RANDOM%.log"

REM ---------------------------------------------------------------------
REM  Mode choice
REM ---------------------------------------------------------------------

set "DEBUG_MODE=0"
if "%~1"=="--debug" set "DEBUG_MODE=1"

if "%DEBUG_MODE%"=="1" goto mode_done
call :ask_choice "Which kind of install?" "Normal: just play the game" "Debug: visible source, debug build, VS Code project"
if errorlevel 1 set "DEBUG_MODE=1"
:mode_done

set "BUILD_TYPE=Debug"
if "%DEBUG_MODE%"=="0" set "BUILD_TYPE=Release"

echo.
echo This installer will:
echo.
echo   1. Build ioquake3 from source
echo   2. Download the Quake III 1.32 point release paks (pak1-pak8)
echo   3. Copy your retail pak0.pk3 from the Quake III Arena CD
echo.
echo You need your own pak0.pk3.

REM ---------------------------------------------------------------------
REM  License agreement for the patch data
REM ---------------------------------------------------------------------

echo.
echo The point release paks are id Software's property and are distributed
echo under their Limited Use Software License Agreement.
echo.
echo You can read it here:
echo %EULA_PAGE%
echo.
call :ask_yn "Do you agree to the id Software EULA?"
if errorlevel 1 (
    call :die "You must accept the EULA to download the patch data."
    exit /b 1
)

REM ---------------------------------------------------------------------
REM  Install location
REM ---------------------------------------------------------------------

call :pick_dir "Choose where to install ioquake3 (an ioquake3 folder is created inside)"
if not defined PICKED (
    call :die "No install folder selected."
    exit /b 1
)
set "PARENT=!PICKED!"
REM The folder dialog reports a drive root as "D:\" with a trailing
REM backslash. Appending "\ioquake3" would then give "D:\\ioquake3",
REM and dir /s will not search through a doubled backslash (the build
REM itself succeeds, but the binary search below comes up empty).
if "!PARENT:~-1!"=="\" set "PARENT=!PARENT:~0,-1!"
set "INSTALL_DIR=!PARENT!\ioquake3"
if "%DEBUG_MODE%"=="1" (
    set "SRC_DIR=!INSTALL_DIR!\source"
) else (
    set "SRC_DIR=!INSTALL_DIR!\.source\ioq3"
)
REM mkdir reports an error when the folder already exists; a re-run after
REM a failed install must work, so check for the folder instead of the
REM exit code.
mkdir "%INSTALL_DIR%\baseq3" >nul 2>&1
if not exist "%INSTALL_DIR%\baseq3" (
    call :die "Cannot create !INSTALL_DIR!"
    exit /b 1
)

REM ---------------------------------------------------------------------
REM  Retail pak0 or demo pak0
REM ---------------------------------------------------------------------

call :ask_choice "Install retail pak0 or demo pak0?" "Retail" "Demo"
set "USE_RETAIL_PAK0=1"
if errorlevel 1 set "USE_RETAIL_PAK0=0"

if not "%USE_RETAIL_PAK0%"=="1" goto demo_pak0

call :pick_file "Select pak0.pk3 from your Quake III Arena CD"
if defined PICKED set "PAK0=!PICKED!"
if not defined PAK0 set /p "PAK0=Type the full path to pak0.pk3: "
if not exist "!PAK0!" (
    call :die "File not found: !PAK0!"
    exit /b 1
)

call :md5 "!PAK0!"
if "!MD5!"=="%RETAIL_PAK0_MD5%" goto pak0_done
echo.
echo This pak0.pk3 does not match the known retail version (MD5 differs).
echo It may be damaged, a demo pak or a localized version.
call :ask_yn "Continue anyway?"
if errorlevel 1 (
    call :die "Aborted."
    exit /b 1
)
goto pak0_done

:demo_pak0
set "TMP_DEMO=%TEMP%\ioq3-demo-%RANDOM%"
mkdir "%TMP_DEMO%" >nul 2>&1
call :run_step "Downloading demo pak0..." curl -fL -o "%TMP_DEMO%\pak0.pk3" "%DEMO_URL%"
if errorlevel 1 (
    call :die "Downloading the demo pak0 failed."
    exit /b 1
)
set "PAK0=%TMP_DEMO%\pak0.pk3"

:pak0_done

REM ---------------------------------------------------------------------
REM  Dependencies
REM ---------------------------------------------------------------------

call :check_deps
if errorlevel 1 exit /b 1

REM ioquake3 bundles internal SDL2 binaries for Windows in
REM code\thirdparty, so no separate SDL2 download is needed. The build
REM copies SDL2.dll next to ioquake3.exe; the installer copies it on.

REM ---------------------------------------------------------------------
REM  Get source
REM ---------------------------------------------------------------------

if not exist "%SRC_DIR%\.git" goto clone_src
call :run_step "Updating ioquake3 source..." git -C "%SRC_DIR%" pull --ff-only
if errorlevel 1 (
    call :die "git pull failed."
    exit /b 1
)
goto src_done

:clone_src
mkdir "%INSTALL_DIR%\.source" >nul 2>&1
call :run_step "Downloading ioquake3 source..." git clone --depth 1 "%IOQ3_REPO%" "%SRC_DIR%"
if errorlevel 1 (
    call :die "git clone failed."
    exit /b 1
)

:src_done

REM ---------------------------------------------------------------------
REM  Build
REM ---------------------------------------------------------------------

REM Start from a clean build folder (a stale CMake cache breaks if the folder moved)
if exist "%SRC_DIR%\build" rmdir /s /q "%SRC_DIR%\build" >nul 2>&1

REM Each -D argument carries its own quotes: cmd splits unquoted "="
REM inside call arguments, which would hand cmake "CMAKE_EXPORT_..."
REM and "ON" as two separate arguments.
set CMAKE_ARGS="-DCMAKE_EXPORT_COMPILE_COMMANDS=ON"

REM The generator name contains spaces, so it must be expanded inside
REM quotes at the call site (!GEN_NAME! unquoted would split it into
REM separate arguments and cmake would only see the first word).
set "GEN_NAME=MinGW Makefiles"
set "GEN_EXTRA="
if "%COMPILER%"=="msvc" (
    set "GEN_NAME=!VS_GEN!"
    set "GEN_EXTRA=-A x64"
)
if "%COMPILER%"=="gcc" set CMAKE_ARGS=!CMAKE_ARGS! "-DCMAKE_BUILD_TYPE=!BUILD_TYPE!"

call :run_step "Configuring build..." cmake -S "%SRC_DIR%" -B "%SRC_DIR%\build" -G "!GEN_NAME!" !GEN_EXTRA! !CMAKE_ARGS!
if errorlevel 1 (
    call :die "CMake configure failed. See the log file."
    exit /b 1
)

call :run_step "Compiling ioquake3 (this takes a few minutes)..." cmake --build "%SRC_DIR%\build" --config %BUILD_TYPE% --parallel
if errorlevel 1 (
    call :die "Compilation failed. See the log file."
    exit /b 1
)

REM ---------------------------------------------------------------------
REM  Install engine binaries
REM ---------------------------------------------------------------------

REM Only the engine and renderers are copied. The game code (qvm) comes
REM from the paks, so it stays compatible with pure servers. The menu is
REM the one exception, see "Menu fix" below.
set "BINDIR="
for /f "delims=" %%f in ('dir /b /s "%SRC_DIR%\build\ioquake3.exe" 2^>nul') do if not defined BINDIR set "BINDIR=%%~dpf"
if not defined BINDIR (
    call :die "Build finished but ioquake3.exe was not found."
    exit /b 1
)

for %%f in ("%BINDIR%ioquake3.exe" "%BINDIR%ioq3ded.exe") do (
    if exist "%%f" copy /y "%%f" "%INSTALL_DIR%\" >nul || (
        call :die "Copying the ioquake3 binaries failed."
        exit /b 1
    )
)
for %%f in ("%BINDIR%renderer_*.dll") do (
    if exist "%%f" copy /y "%%f" "%INSTALL_DIR%\" >nul || (
        call :die "Copying the renderers failed."
        exit /b 1
    )
)

REM The engine needs SDL2.dll next to it. The build copies it into the
REM output folder; the bundled copy in the source tree is the fallback.
set "SDL2DLL="
for /f "delims=" %%f in ('dir /b /s "%SRC_DIR%\build\SDL2.dll" 2^>nul') do if not defined SDL2DLL set "SDL2DLL=%%f"
if not defined SDL2DLL (
    for %%d in (win64 win32) do (
        if not defined SDL2DLL if exist "%SRC_DIR%\code\thirdparty\libs\%%d\SDL2.dll" set "SDL2DLL=%SRC_DIR%\code\thirdparty\libs\%%d\SDL2.dll"
    )
)
if defined SDL2DLL (
    copy /y "!SDL2DLL!" "%INSTALL_DIR%\" >nul || (
        call :die "Copying SDL2.dll failed."
        exit /b 1
    )
) else (
    call :die "SDL2.dll was not found after the build."
    exit /b 1
)

REM ---------------------------------------------------------------------
REM  Menu fix
REM ---------------------------------------------------------------------

REM The menu in id's pak8 (2002) shows the player models far too big above
REM 640x480. ioquake3 has fixed that, so pack its freshly built menu. "zz_"
REM sorts after pak8 and wins. On pure servers the game uses pak8's menu.
REM "--format=zip" needs its quotes, see CMAKE_ARGS above.
set "UI_PAK=%INSTALL_DIR%\baseq3\zz_ui_widescreen.pk3"
call :run_step "Packing the fixed menu..." cmake -E chdir "%SRC_DIR%\build\%BUILD_TYPE%\baseq3" cmake -E tar cf "!UI_PAK!" "--format=zip" vm/ui.qvm
if errorlevel 1 (
    del "!UI_PAK!" >nul 2>&1
    echo WARNING: could not pack the fixed menu; player models will look too big in the menu.
)

REM ---------------------------------------------------------------------
REM  Patch paks
REM ---------------------------------------------------------------------

set "TMP_DL=%TEMP%\ioq3-patch-%RANDOM%"
mkdir "%TMP_DL%" >nul 2>&1

call :run_step "Downloading point release paks..." curl -fL -o "%TMP_DL%\patch.zip" "%PATCH_URL%"
if errorlevel 1 (
    call :die "Downloading the patch data failed."
    exit /b 1
)

set "PS_ZIP=%TMP_DL%\patch.zip"
set "PS_DEST=%TMP_DL%\unpacked"
call :run_step "Unpacking point release paks..." powershell -NoProfile -Command "Expand-Archive -LiteralPath $env:PS_ZIP -DestinationPath $env:PS_DEST -Force"
if errorlevel 1 (
    call :die "Unpacking the patch data failed."
    exit /b 1
)

REM Copy baseq3/pak1..pak8 wherever they are inside the zip. The zip
REM ships them in lowercase, which is what the engine expects.
set "COPIED=0"
for /f "delims=" %%f in ('dir /b /s "%TMP_DL%\unpacked\*.pk3" 2^>nul ^| findstr /i /c:"\baseq3\pak"') do (
    if /i not "%%~nxf"=="pak0.pk3" (
        copy /y "%%f" "%INSTALL_DIR%\baseq3\" >nul
        set /a COPIED+=1
    )
)
if !COPIED! LSS 8 (
    call :die "Expected pak1-pak8 in the patch zip, found !COPIED!."
    exit /b 1
)

REM Keep the license next to the data
for /f "delims=" %%f in ('dir /b /s "%TMP_DL%\unpacked" 2^>nul ^| findstr /i /r "eula license"') do (
    copy /y "%%f" "%INSTALL_DIR%\" >nul 2>&1
)
rmdir /s /q "%TMP_DL%" >nul 2>&1

REM ---------------------------------------------------------------------
REM  Retail or demo pak0 (always lowercase: pak0.pk3)
REM ---------------------------------------------------------------------

copy /y "!PAK0!" "%INSTALL_DIR%\baseq3\pak0.pk3" >nul || (
    call :die "Copying pak0.pk3 failed."
    exit /b 1
)
if exist "%TMP_DEMO%" rmdir /s /q "%TMP_DEMO%" >nul 2>&1

REM ---------------------------------------------------------------------
REM  Debug setup
REM ---------------------------------------------------------------------

if not "%DEBUG_MODE%"=="1" goto skip_debug

call :link_paks_into_build
call :write_vscode_project

:skip_debug

REM ---------------------------------------------------------------------
REM  Desktop launcher
REM ---------------------------------------------------------------------

set "DESKTOP_LAUNCHER=0"
call :ask_choice "Create a desktop launcher (clickable icon)?" "Yes" "No"
if errorlevel 1 goto skip_launcher

set "DESKTOP_LAUNCHER=1"
set "PS_TARGET=!INSTALL_DIR!\ioquake3.exe"
set "PS_WORKDIR=!INSTALL_DIR!"
set "PS_ICON=!SRC_DIR!\misc\windows\quake3.ico"
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $lnk = $ws.CreateShortcut([Environment]::GetFolderPath('Desktop') + '\ioquake3.lnk'); $lnk.TargetPath = $env:PS_TARGET; $lnk.WorkingDirectory = $env:PS_WORKDIR; if (Test-Path $env:PS_ICON) { $lnk.IconLocation = $env:PS_ICON }; $lnk.Save()" >nul 2>&1

:skip_launcher

REM ---------------------------------------------------------------------
REM  Done
REM ---------------------------------------------------------------------

echo.
echo ioquake3 is installed in:
echo !INSTALL_DIR!
if "%DESKTOP_LAUNCHER%"=="1" (
    echo Start it from the desktop icon, or with:
    echo     !INSTALL_DIR!\ioquake3.exe
) else (
    echo Start it with:
    echo     !INSTALL_DIR!\ioquake3.exe
)

if not "%DEBUG_MODE%"=="1" goto done_msg

echo.
echo Debug setup:
echo.
echo   Source code: !SRC_DIR!
if "%COMPILER%"=="msvc" echo   Visual Studio solution: !SRC_DIR!\build\ioq3.sln
echo.
echo   Open that folder in VS Code and press F5. It rebuilds the
echo   changed files and starts the game in the debugger.
echo.
echo   The game runs windowed, and the game code (code/game, code/cgame,
echo   code/q3_ui) is loaded as native libraries, so breakpoints work
echo   there too.
echo.
echo   Good first breakpoint: main() in code/sys/sys_main.c
echo.
where code >nul 2>&1
if errorlevel 1 goto offer_vs_ide
call :ask_yn "Open the source in VS Code now?"
if errorlevel 1 goto offer_vs_ide
start "" code "!SRC_DIR!"

:offer_vs_ide
REM With MSVC the CMake build folder holds a Visual Studio solution. Offer
REM it too, but only when the IDE is installed: Build Tools generate the
REM .sln yet cannot open it.
if not "%COMPILER%"=="msvc" goto done_msg
set "VSLN="
for /f "delims=" %%f in ('dir /b /s "%SRC_DIR%\build\*.sln" 2^>nul') do if not defined VSLN set "VSLN=%%f"
if not defined VSLN goto done_msg
set "VSDEVEN="
if defined VSWHERE for /f "usebackq delims=" %%p in (`"%VSWHERE%" -latest -products * -property installationPath`) do set "VSDEVEN=%%p\Common7\IDE\devenv.exe"
if not exist "!VSDEVEN!" (
    echo.
    echo The Visual Studio solution needs the Visual Studio IDE to open;
    echo only Build Tools are installed, which cannot open it.
    goto done_msg
)
echo.
call :ask_yn "Open the solution in Visual Studio now?"
if errorlevel 1 goto done_msg
start "" "!VSDEVEN!" "!VSLN!"

:done_msg

del "%LOG%" >nul 2>&1
pause
exit /b 0


REM =====================================================================
REM  Subroutines
REM =====================================================================

REM Ask a yes/no question. Returns 0 for yes, 1 for no.
:ask_yn
set "ANS="
set /p "ANS=%~1 [y/N] "
if /i "%ANS%"=="y" exit /b 0
exit /b 1

REM Two-option choice. Returns 0 for the first option, 1 for the second.
:ask_choice
echo.
echo %~1
echo   1) %~2
echo   2) %~3
set "ANS="
set /p "ANS=Choice [1]: "
if "%ANS%"=="2" exit /b 1
exit /b 0

REM Sets PICKED to the chosen folder (empty on cancel)
REM User data (prompt, output path) goes through environment variables so
REM spaces, apostrophes and parentheses in it cannot scramble the PS code.
:pick_dir
set "PICKED="
set "TMPF=%TEMP%\ioq3-pickdir-%RANDOM%.txt"
set "PS_PROMPT=%~1"
set "PS_TMPF=%TMPF%"
powershell -NoProfile -Command "Add-Type -AssemblyName System.Windows.Forms; $d = New-Object System.Windows.Forms.FolderBrowserDialog; $d.Description = $env:PS_PROMPT; if ($d.ShowDialog() -eq 'OK') { $d.SelectedPath | Out-File -FilePath $env:PS_TMPF -Encoding ascii -NoNewline }"
if exist "%TMPF%" set /p PICKED=<"%TMPF%"
del "%TMPF%" >nul 2>&1
exit /b 0

REM Sets PICKED to the chosen file (empty on cancel)
:pick_file
set "PICKED="
set "TMPF=%TEMP%\ioq3-pickfile-%RANDOM%.txt"
set "PS_PROMPT=%~1"
set "PS_TMPF=%TMPF%"
powershell -NoProfile -Command "Add-Type -AssemblyName System.Windows.Forms; $f = New-Object System.Windows.Forms.OpenFileDialog; $f.Title = $env:PS_PROMPT; $f.Filter = 'Quake 3 pak files (*.pk3)|*.pk3|All files (*.*)|*.*'; if ($f.ShowDialog() -eq 'OK') { $f.FileName | Out-File -FilePath $env:PS_TMPF -Encoding ascii -NoNewline }"
if exist "%TMPF%" set /p PICKED=<"%TMPF%"
del "%TMPF%" >nul 2>&1
exit /b 0

REM Sets MD5 to the file's MD5 hash (lowercase)
:md5
set "MD5="
set "PS_FILE=%~1"
for /f "usebackq" %%h in (`powershell -NoProfile -Command "(Get-FileHash -Algorithm MD5 -LiteralPath $env:PS_FILE).Hash.ToLower()"`) do set "MD5=%%h"
exit /b 0

REM Detects the compiler. Sets COMPILER (msvc or gcc) and VS_GEN (the
REM full CMake generator name, e.g. "Visual Studio 17 2022").
:detect_compiler
set "COMPILER="
set "VS_GEN="
set "VS_PATH="
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" goto detect_gcc
for /f "usebackq delims=" %%p in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VS_PATH=%%p"
if defined VS_PATH (
    set "COMPILER=msvc"
    set "VS_VER="
    for /f "usebackq" %%v in (`"%VSWHERE%" -latest -property installationVersion`) do set "VS_VER=%%v"
    REM The generator name needs both the major version and the year:
    REM VS2022 is "Visual Studio 17 2022", VS2019 is "Visual Studio 16 2019"
    if "!VS_VER:~0,2!"=="16" (
        set "VS_GEN=Visual Studio 16 2019"
    ) else (
        set "VS_GEN=Visual Studio 17 2022"
    )
    exit /b 0
)
:detect_gcc
where gcc >nul 2>&1 && (
    set "COMPILER=gcc"
    exit /b 0
)
exit /b 1

REM Checks for git, cmake, curl and a compiler. Offers to install the
REM missing ones with winget. Sets COMPILER and VS_GEN.
:check_deps
call :detect_compiler
set "MISSING="
where git >nul 2>&1   || set "MISSING=!MISSING! git"
where cmake >nul 2>&1 || set "MISSING=!MISSING! cmake"
where curl >nul 2>&1  || set "MISSING=!MISSING! curl"
if not defined COMPILER set "MISSING=!MISSING! a C compiler"
if not defined MISSING exit /b 0

echo.
echo Missing build dependencies:!MISSING!
echo.
where winget >nul 2>&1
if errorlevel 1 (
    call :die "Please install the missing tools with your package manager and run the installer again."
    exit /b 1
)
call :ask_yn "Install the missing tools now with winget?"
if errorlevel 1 (
    call :die "Cannot continue without the build dependencies."
    exit /b 1
)

where git >nul 2>&1   || winget install --id Git.Git -e --source winget
where cmake >nul 2>&1 || winget install --id Kitware.CMake -e --source winget
if not defined COMPILER (
    echo.
    echo Installing Visual Studio Build Tools with the C++ workload. This takes a while.
    echo.
    winget install --id Microsoft.VisualStudio.2022.BuildTools --override "--quiet --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
    call :detect_compiler
)

if not defined COMPILER (
    call :die "The C++ compiler is still missing. Install Visual Studio with the C++ workload, or MinGW-w64, and run the installer again."
    exit /b 1
)

REM winget puts new tools on PATH only in new shells
where git >nul 2>&1
where cmake >nul 2>&1
if errorlevel 1 (
    call :die "Tools were installed, but this terminal does not see them yet. Open a new terminal and run the installer again."
    exit /b 1
)
exit /b 0


REM The debugger starts the freshly built binary in the build folder, so
REM the game data has to be visible there too. Copies keep it in sync.
:link_paks_into_build
set "TARGET=!BINDIR!\baseq3"
mkdir "!TARGET!" >nul 2>&1
copy /y "%INSTALL_DIR%\baseq3\*.pk3" "!TARGET\" >nul 2>&1
exit /b 0

REM Creates the VS Code project for debug mode
:write_vscode_project
set "VSDIR=!SRC_DIR!\.vscode"
mkdir "!VSDIR!" >nul 2>&1

REM Forward slashes: JSON paths, and VS Code resolves them on Windows too
set "BUILD_SUB=build/Debug"
if not "%COMPILER%"=="msvc" set "BUILD_SUB=build"

REM Engine arguments for debugging:
REM  - sv_pure 0 so the modified game code can be loaded
REM  - vm_* 0 loads the game code as native libraries, so you can
REM    step into cgame / game / ui as well
REM  - fs_homepath points at the build folder, so stale paks in the
REM    user's home folder can't override the ones linked into the build
> "!VSDIR!\launch.json" echo {
>>"!VSDIR!\launch.json" echo     "version": "0.2.0",
>>"!VSDIR!\launch.json" echo     "configurations": [
>>"!VSDIR!\launch.json" echo         {
>>"!VSDIR!\launch.json" echo             "name": "Debug ioquake3",
if "%COMPILER%"=="msvc" (
    >>"!VSDIR!\launch.json" echo             "type": "cppvsdbg",
) else (
    >>"!VSDIR!\launch.json" echo             "type": "cppdbg",
    >>"!VSDIR!\launch.json" echo             "MIMode": "gdb",
)
>>"!VSDIR!\launch.json" echo             "request": "launch",
>>"!VSDIR!\launch.json" echo             "program": "${workspaceFolder}/%BUILD_SUB%/ioquake3.exe",
>>"!VSDIR!\launch.json" echo             "args": [
>>"!VSDIR!\launch.json" echo                 "+set", "r_fullscreen", "0",
>>"!VSDIR!\launch.json" echo                 "+set", "sv_pure", "0",
>>"!VSDIR!\launch.json" echo                 "+set", "vm_game", "0",
>>"!VSDIR!\launch.json" echo                 "+set", "vm_cgame", "0",
>>"!VSDIR!\launch.json" echo                 "+set", "vm_ui", "0",
>>"!VSDIR!\launch.json" echo                 "+set", "fs_homepath", "${workspaceFolder}/%BUILD_SUB%",
>>"!VSDIR!\launch.json" echo                 "+set", "fs_basepath", "${workspaceFolder}/../",
>>"!VSDIR!\launch.json" echo             ],
>>"!VSDIR!\launch.json" echo             "cwd": "${workspaceFolder}/%BUILD_SUB%",
>>"!VSDIR!\launch.json" echo             "preLaunchTask": "Build ioquake3 (Debug)"
>>"!VSDIR!\launch.json" echo         }
>>"!VSDIR!\launch.json" echo     ]
>>"!VSDIR!\launch.json" echo }

> "!VSDIR!\tasks.json" echo {
>>"!VSDIR!\tasks.json" echo     "version": "2.0.0",
>>"!VSDIR!\tasks.json" echo     "tasks": [
>>"!VSDIR!\tasks.json" echo         {
>>"!VSDIR!\tasks.json" echo             "label": "Build ioquake3 (Debug)",
>>"!VSDIR!\tasks.json" echo             "type": "shell",
>>"!VSDIR!\tasks.json" echo             "command": "cmake",
if "%COMPILER%"=="msvc" (
    >>"!VSDIR!\tasks.json" echo             "args": ["--build", "${workspaceFolder}/build", "--config", "Debug", "--parallel"],
) else (
    >>"!VSDIR!\tasks.json" echo             "args": ["--build", "${workspaceFolder}/build", "--parallel"],
)
>>"!VSDIR!\tasks.json" echo             "group": { "kind": "build", "isDefault": true },
>>"!VSDIR!\tasks.json" echo             "problemMatcher": []
>>"!VSDIR!\tasks.json" echo         }
>>"!VSDIR!\tasks.json" echo     ]
>>"!VSDIR!\tasks.json" echo }

> "!VSDIR!\settings.json" echo {
>>"!VSDIR!\settings.json" echo     "C_Cpp.default.compileCommands": "${workspaceFolder}/build/compile_commands.json",
>>"!VSDIR!\settings.json" echo     "cmake.configureOnOpen": false
>>"!VSDIR!\settings.json" echo }

> "!VSDIR!\extensions.json" echo {
>>"!VSDIR!\extensions.json" echo     "recommendations": [ "ms-vscode.cpptools" ]
>>"!VSDIR!\extensions.json" echo }
exit /b 0

REM Runs a command and logs its output. Usage: call :run_step "Description" command args...
:run_step
setlocal EnableDelayedExpansion
set "DESC=%~1"
set "ARGS="
shift
:rs_collect
if "%~1"=="" goto rs_run
if defined ARGS (set "ARGS=!ARGS! %1") else set "ARGS=%1"
shift
goto rs_collect
:rs_run
REM The caret escapes the ">" so cmd does not parse "==>" as a redirect
echo ==^> %DESC%
>>"%LOG%" echo ==^> %DESC%
>>"%LOG%" echo $ %ARGS%
%ARGS% >>"%LOG%" 2>&1
set "RC=%errorlevel%"
endlocal & exit /b %RC%

:die
echo.
echo ERROR: %~1
echo Log file: %LOG%
pause
exit /b 1
