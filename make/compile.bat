@echo off
setlocal
pushd "%~dp0" || exit /b 1
uv run --locked python -m nuitka --standalone --enable-plugins=pyside6 --output-dir=output --output-filename=IVW_Omicron.exe --windows-icon-from-ico=pw.ico --main=..\MainEntrance.py
if errorlevel 1 goto fail
xcopy "..\assets" "output\MainEntrance.dist\assets\" /E /I /Y
if errorlevel 1 goto fail
popd
exit /b 0
:fail
popd
exit /b 1
