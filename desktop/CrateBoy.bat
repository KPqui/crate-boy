@echo off
title Crate Boy
cd /d "%~dp0"
rem ------------------------------------------------------------------
rem  Crate Boy launcher. Put this file in its own folder and double-click.
rem  Every start it fetches the newest app from GitHub (KPqui/crate-boy).
rem  Your data (IN, OUT) is never touched by updates.
rem ------------------------------------------------------------------
echo.
echo   CRATE BOY
echo   Checking for updates...
rem A newer version is only installed after you say Yes in the pop-up (the window itself starts minimised). The very first install just installs.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; try { $z=Join-Path $env:TEMP 'crateboy_main.zip'; $x=Join-Path $env:TEMP 'crateboy_main'; if (Test-Path $x) { Remove-Item $x -Recurse -Force }; Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/KPqui/crate-boy/archive/refs/heads/main.zip' -OutFile $z -TimeoutSec 60; Expand-Archive -Path $z -DestinationPath $x -Force; $src=Join-Path $x 'crate-boy-main\desktop\app'; $new=(Get-Content (Join-Path $src 'VERSION') -Raw).Trim(); $vf=Join-Path (Get-Location) 'app\VERSION'; $old=''; if (Test-Path $vf) { $old=(Get-Content $vf -Raw).Trim() }; if ($new -eq $old) { Write-Host ('  Up to date (' + $old + ')'); exit 0 }; if ($old) { Write-Host ''; Write-Host ('  NEW VERSION ' + $new + '   (you have ' + $old + ')'); $w=Join-Path $src 'WHATSNEW'; if (Test-Path $w) { $n=(Get-Content $w -TotalCount 1); Write-Host ('  ' + $n) }; $q='Version ' + $new + ' is out (you have ' + $old + ').' + [char]10 + [char]10 + $n + [char]10 + [char]10 + 'Update now? No answer in 60 seconds keeps what you have.'; $a=(New-Object -ComObject WScript.Shell).Popup($q, 60, 'Crate Boy update', 4+32+256+4096); if ($a -ne 6) { Write-Host ('  Keeping ' + $old); exit 0 } }; exit 10 } catch { Write-Host '  Could not reach GitHub - starting the version you have.' }"
if not errorlevel 10 goto checked
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; try { $d=Join-Path (Join-Path $env:TEMP 'crateboy_main') 'crate-boy-main\desktop'; New-Item -ItemType Directory -Force -Path 'app' | Out-Null; Get-ChildItem -Path (Join-Path $d 'app') | Copy-Item -Destination 'app' -Recurse -Force; Copy-Item (Join-Path $d 'CrateBoy.bat') 'CrateBoy.new.bat' -Force; Write-Host ('  Updated to ' + (Get-Content (Join-Path $d 'app\VERSION') -Raw).Trim()) } catch { Write-Host ('  The update did not work: ' + $_) }"
:checked
if not exist "app\server.py" (
  echo.
  echo   Could not download Crate Boy. Check the internet connection and try again.
  pause
  exit /b 1
)
for %%d in (IN OUT) do if not exist "%%d" mkdir "%%d"

cd /d "%~dp0app"
set "VENV=%~dp0app\.venv"
if not exist "%VENV%\Scripts\pythonw.exe" goto setup
fc /b "requirements.txt" "%VENV%\.req" >nul 2>nul
if errorlevel 1 goto deps
goto run

:setup
echo.
echo   First start: setting things up once. This takes a few minutes. Keep this window open.
echo.
set "PY="
for %%v in (3.12 3.13 3.11 3.10) do (
  if not defined PY (
    py -%%v -c "import sys" >nul 2>nul && set "PY=py -%%v"
  )
)
for %%v in (312 313 311 310) do (
  if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%v\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python%%v\python.exe"
)
if not defined PY (
  echo   No suitable Python found. Installing Python 3.12 with winget...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12"
  if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not defined PY (
  echo.
  echo   Could not install Python 3.12 automatically.
  echo   Please install it from python.org, then double-click CrateBoy.bat again.
  pause
  exit /b 1
)
echo   Using %PY%
if exist "%VENV%" rmdir /s /q "%VENV%"
%PY% -m venv "%VENV%"
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip

:deps
echo   Installing / updating the parts Crate Boy needs...
"%VENV%\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo   Installing failed. The error is shown above.
  echo   Take a screenshot of this window and keep it. Your music and data are not changed.
  pause
  exit /b 1
)
copy /y "requirements.txt" "%VENV%\.req" >nul

:run
start "" "%VENV%\Scripts\pythonw.exe" server.py
cd /d "%~dp0"
rem a "Crate Boy" shortcut with the icon, to pin to the taskbar or drag to the desktop
if not exist "Crate Boy.lnk" powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path (Get-Location) 'Crate Boy.lnk')); $s.TargetPath=(Join-Path (Get-Location) 'CrateBoy.bat'); $s.WorkingDirectory=(Get-Location).Path; $s.IconLocation=(Join-Path (Get-Location) 'app\crateboy.ico'); $s.WindowStyle=7; $s.Save()" >nul 2>nul
if exist "CrateBoy.new.bat" (
  fc /b "CrateBoy.new.bat" "CrateBoy.bat" >nul 2>nul && del "CrateBoy.new.bat"
  if exist "CrateBoy.new.bat" start "" /min cmd /c "timeout /t 2 >nul & move /y CrateBoy.new.bat CrateBoy.bat >nul"
)
exit
