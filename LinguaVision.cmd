@echo off
setlocal
title LinguaVision AI
pushd "%~dp0"
if errorlevel 1 goto failed
if not exist "runtime\python\python.exe" goto missing
"%~dp0runtime\python\python.exe" -I -X utf8 -B -u "%~dp0portable_start.py" %*
if errorlevel 1 goto failed
popd
exit /b 0

:missing
echo Python fayllari topilmadi. Butun LinguaVision-Portable papkasini ko'chiring.
:failed
echo LinguaVision ishga tushmadi. Yuqoridagi xato ma'lumotini tekshiring.
pause
exit /b 1
