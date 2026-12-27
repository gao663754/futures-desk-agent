@echo off
setlocal
cd /d "%~dp0"
set "GIT=C:\Users\97577\.workbuddy\binaries\PortableGit\versions\1.2.0\cmd\git.exe"
if not exist "%GIT%" set "GIT=git"

echo Push target: https://github.com/gao663754/futures-desk-agent.git (force overwrite main)
echo.
echo Step 1: GitHub -> Settings -> Developer settings -> Personal access tokens -> Tokens (classic)
echo Step 2: Generate new token (classic), check scope [repo], Generate, copy the token (ghp_...)
echo Step 3: Paste the token below (right-click to paste), then press Enter.
echo.
set /p TOKEN=Token: 
if "%TOKEN%"=="" goto fail

"%GIT%" push -f https://x-access-token:%TOKEN%@github.com/gao663754/futures-desk-agent.git main:main
if errorlevel 1 goto fail
echo.
echo Done: https://github.com/gao663754/futures-desk-agent
pause
exit /b 0

:fail
echo.
echo Push failed. Check token (ghp_...), scope repo, expiry.
pause
exit /b 1
