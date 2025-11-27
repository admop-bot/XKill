@echo off
setlocal EnableDelayedExpansion

:: ================================
:: Config
:: ================================
set "TASKNAME=XKill"
set "EXE=%~dp0XKill.exe"
set "PY=%~dp0XKill.py"
set "DEV=%~dp0XKill_Dev.py"

:: App data folder for config
set "APPDATA_DIR=%APPDATA%\Windows_XKill"
set "CONFIG=%APPDATA_DIR%\config.ini"

:: Startup shortcut
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\XKill.lnk"

:: Make sure config folder exists
if not exist "%APPDATA_DIR%" (
    mkdir "%APPDATA_DIR%"
)

:: ================================
:: Pick file (priority: EXE > PY > DEV)
:: ================================
if exist "%EXE%" (
    set "RUN=%EXE%"
    set "RUNTYPE=exe"
) else if exist "%PY%" (
    set "RUN=%PY%"
    set "RUNTYPE=py"
) else if exist "%DEV%" (
    set "RUN=%DEV%"
    set "RUNTYPE=py"
) else (
    echo [!] Error: Could not find XKill.exe, XKill.py, or XKill_Dev.py.
    pause
    exit /b 1
)

:: ================================
:: Admin check
:: ================================
:CHECK_ADMIN
net session >nul 2>&1
if %errorlevel% equ 0 (
    goto :ADMIN_CONFIRMED
)

:: Attempt to elevate privileges using VBScript
echo Requesting administrative privileges...
echo Set UAC = CreateObject^("Shell.Application"^) > "%TEMP%\elevate.vbs"
echo UAC.ShellExecute "cmd.exe", "/c ""%~f0""", "", "runas", 1 >> "%TEMP%\elevate.vbs"
cscript //nologo "%TEMP%\elevate.vbs"
set "ELEVATE_ERROR=%ERRORLEVEL%"
del "%TEMP%\elevate.vbs" 2>nul
if %ELEVATE_ERROR% neq 0 (
    echo Administrative privileges were not granted.
    echo.
    echo [1] Try again
    echo [2] Exit
    set "ADMIN_CHOICE="
    set /p ADMIN_CHOICE=Enter your choice (1-2): 
    if "!ADMIN_CHOICE!"=="1" goto :CHECK_ADMIN
    if "!ADMIN_CHOICE!"=="2" (
        echo Exiting the tool.
        for /l %%i in (3,-1,1) do (
            echo Exiting in %%i...
            timeout /t 1 /nobreak >nul
        )
        exit /b 0
    )
    echo Invalid choice. Please enter 1 or 2.
    pause
    goto :CHECK_ADMIN
)

:ADMIN_CONFIRMED
echo ==========================================
echo   XKill Setup
echo ==========================================
echo.

:: ================================
:: Install / Uninstall
:: ================================
set /p CHOICE=Do you want to [I]nstall/Configure or [U]ninstall? (I/U): 
set "CHOICE=%CHOICE: =%"

if /i "%CHOICE%"=="I" goto :install
if /i "%CHOICE%"=="U" goto :uninstall

echo [*] Invalid choice. Please enter I or U.
pause
exit /b 1


:install
echo [*] Entered INSTALL section.

:: Handle config
if exist "%CONFIG%" (
    echo [*] Existing installation detected.
    for /f "tokens=2 delims==" %%a in ('findstr /i "hotkey" "%CONFIG%"') do set "CURRENT_HOTKEY=%%a"
    echo [*] Current hotkey is "!CURRENT_HOTKEY!".
)

set /p HOTKEY=Enter the hotkey for kill mode (default is alt+q): 
if not defined HOTKEY set "HOTKEY=alt+q"

:: Ask about hiding tray icon by default
set /p HIDE_TRAY=Do you want to hide the tray icon by default? (Y/N): 
set "HIDE_TRAY=%HIDE_TRAY: =%"
if /i "%HIDE_TRAY%"=="Y" (
    set "TRAYHIDDEN=True"
) else (
    set "TRAYHIDDEN=False"
)

(
    echo [settings]
    echo hotkey=%HOTKEY%
    echo TrayHidden=%TRAYHIDDEN%
) > "%CONFIG%"

echo [*] Saved config:
echo      Hotkey=%HOTKEY%
echo      TrayHidden=%TRAYHIDDEN%
echo.

:: ================================
:: Create scheduled task
:: ================================
echo [*] Creating scheduled task "%TASKNAME%"...

if /i "%RUNTYPE%"=="exe" (
    set "TASK_CMD=%RUN%"
) else (
    set "TASK_CMD=pythonw \"%RUN%\""
)

schtasks /create ^
  /tn "%TASKNAME%" ^
  /tr "\"!TASK_CMD!\"" ^
  /sc ONLOGON ^
  /rl HIGHEST ^
  /f

if %errorlevel%==0 (
    echo [*] Task created successfully.
    schtasks /run /tn "%TASKNAME%"
) else (
    echo [!] Failed to create task.
    pause
    exit /b 1
)
goto :done


:uninstall
echo [*] Uninstalling "%TASKNAME%"...
schtasks /delete /tn "%TASKNAME%" /f >nul 2>&1
if exist "%STARTUP%" del "%STARTUP%"
if exist "%CONFIG%" del "%CONFIG%"
echo [*] Uninstalled successfully.
goto :done


:done
echo.
echo [*] Setup complete.

set /p CHOICE=Do you want to Launch the XKill program? (Y/N)
set "CHOICE=%CHOICE: =%"

if /i "%CHOICE%"=="Y" goto :LaunchProgram
if /i "%CHOICE%"=="N" goto :Exit

echo [*] Invalid choice. Please enter Y or N.

:LaunchProgram
echo Launching XKill...
if /i "%RUNTYPE%"=="exe" (
    start "" "%EXE%"
) else (
    start "" pythonw "%RUN%"
)
exit /b 0

:Exit
exit /b 0
