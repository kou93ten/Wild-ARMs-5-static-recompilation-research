@echo off
setlocal

rem Edit these settings, then double-click this file.
rem RENDERER: Exact (native exact-pixel 3D) or GS (integer-scaled comparison).
set "RENDERER=Exact"
rem START_MODE: Latest F5/F9 state, Title, or Report.
set "START_MODE=Latest"
rem CARD_MODE: Archive, Matching state card, Persistent raw card, or Source raw card.
set "CARD_MODE=Archive"
rem Set REPORT_PATH only for START_MODE=Report; SOURCE_CARD only for CARD_MODE=Source.
set "REPORT_PATH="
set "SOURCE_CARD="

rem ASPECT: 4:3, 16:10, 16:9, or 21:9.
set "ASPECT=16:9"
rem DISPLAY_MODE: Windowed, Borderless, or Fullscreen.
set "DISPLAY_MODE=Borderless"
rem Borderless uses the desktop size; these dimensions apply to the other modes.
set "WINDOW_WIDTH=2560"
set "WINDOW_HEIGHT=1440"
rem GS_SCALE: Auto (1x-4x by output height) or fixed 1 through 6.
set "GS_SCALE=Auto"
rem SCENE_GRID_SCALE: 0 for exact output size; 2 or 3 for diagnostic PS2 grid.
set "SCENE_GRID_SCALE=0"

cd /d "%~dp0"
set "TEST_ARG="
if /I "%~1"=="--dry-run" set "TEST_ARG=-DryRun"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\start_game.ps1" -Renderer "%RENDERER%" -StartMode "%START_MODE%" -CardMode "%CARD_MODE%" -ReportPath "%REPORT_PATH%" -SourceCard "%SOURCE_CARD%" -Aspect "%ASPECT%" -DisplayMode "%DISPLAY_MODE%" -WindowWidth %WINDOW_WIDTH% -WindowHeight %WINDOW_HEIGHT% -GSScale "%GS_SCALE%" -SceneGridScale %SCENE_GRID_SCALE% %TEST_ARG%
set "STATUS=%ERRORLEVEL%"
if not "%STATUS%"=="0" (
    echo.
    echo Launcher exited with code %STATUS%.
    pause
)
exit /b %STATUS%
