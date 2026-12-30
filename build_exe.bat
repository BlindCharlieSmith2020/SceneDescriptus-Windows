@echo off
REM Developer only: build dist\SceneDescriptus.exe (single file, GUI).
REM Charlie does not need this - he just double-clicks the .exe.
setlocal
cd /d %~dp0
if not exist .venv\Scripts\python.exe (
  py -3 -m venv .venv || goto :fail
)
.venv\Scripts\python.exe -m pip install --upgrade pip || goto :fail
.venv\Scripts\python.exe -m pip install -r requirements-build.txt || goto :fail
.venv\Scripts\python.exe -m pytest tests -q || goto :fail
.venv\Scripts\python.exe -m PyInstaller SceneDescriptus.spec --noconfirm --clean || goto :fail
echo Built: dist\SceneDescriptus.exe
pause
exit /b 0
:fail
echo Build failed. Read the error above.
pause
exit /b 1
