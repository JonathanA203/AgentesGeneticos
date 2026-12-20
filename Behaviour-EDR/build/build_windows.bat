@echo off
REM Ejecutar desde "x64 Native Tools Command Prompt for VS"
cd /d %~dp0..
if not exist out mkdir out

echo [1/4] Compilando baseline...
cl /nologo /O2 src\baseline.c /Fe:out\baseline.exe
if errorlevel 1 goto :error

echo [2/4] Ensamblando stub syscall...
ml64 /c /nologo /Foout\syscall_stub.obj src\syscall_stub.asm
if errorlevel 1 goto :error

echo [3/4] Compilando direct_syscall...
cl /nologo /O2 src\direct_syscall.c out\syscall_stub.obj /Fe:out\direct_syscall.exe
if errorlevel 1 goto :error

echo [4/4] Compilando injector combinado...
cl /nologo /O2 src\injector.c /Fe:out\injector.exe
if errorlevel 1 goto :error

echo.
echo Compilacion completa. Binarios en out\
goto :eof

:error
echo ERROR en la compilacion.
exit /b 1