@echo off
title Monitor PC - clave
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do echo Direccion:%%a
echo Clave: & type "%USERPROFILE%\.monitorpc\clave.txt"
echo.
pause
