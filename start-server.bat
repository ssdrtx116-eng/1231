@echo off
chcp 65001 >nul
set "SERVER_DIR=%~dp0server"
set "JAVA_EXE=C:\Users\artur\AppData\Roaming\.tlauncher\starter\jre_default\jre-21.0.11-windows-x64\bin\java.exe"
set "INSTALLER_URL=https://maven.neoforged.net/releases/net/neoforged/neoforge/1.21.1-21.1.248/neoforge-1.21.1-21.1.248-installer.jar"

if not exist "%SERVER_DIR%" mkdir "%SERVER_DIR%"

cd /d "%SERVER_DIR%"

if not exist "neoforge-1.21.1-21.1.248-installer.jar" (
    echo Downloading NeoForge installer...
    curl -L -o "neoforge-1.21.1-21.1.248-installer.jar" "%INSTALLER_URL%"
    if errorlevel 1 (
        echo Failed to download. Get manually from https://neoforged.net/downloads/
        pause
        exit /b 1
    )
)

if not exist "libraries" (
    echo Installing NeoForge server...
    "%JAVA_EXE%" -jar "neoforge-1.21.1-21.1.248-installer.jar" --installServer
    if errorlevel 1 (
        echo Install failed
        pause
        exit /b 1
    )
)

echo Copying mods and configs...
set "MODS_SRC=C:\Users\artur\AppData\Roaming\.minecraft\versions\1231231\mods"
set "CONFIG_SRC=C:\Users\artur\AppData\Roaming\.minecraft\versions\1231231\config"
set "DEFAULT_CONFIG_SRC=C:\Users\artur\AppData\Roaming\.minecraft\versions\1231231\defaultconfigs"

if exist "%MODS_SRC%" (
    if not exist "mods" mkdir mods
    xcopy /Y /E "%MODS_SRC%\*" "mods\"
)

if exist "%CONFIG_SRC%" (
    if not exist "config" mkdir config
    xcopy /Y /E "%CONFIG_SRC%\*" "config\"
)

if exist "%DEFAULT_CONFIG_SRC%" (
    if not exist "defaultconfigs" mkdir defaultconfigs
    xcopy /Y /E "%DEFAULT_CONFIG_SRC%\*" "defaultconfigs\"
)

echo Accepting EULA...
echo eula=true > eula.txt

echo Starting server...
"%JAVA_EXE%" -Xmx4G -jar "neoforge-1.21.1-21.1.248-server.jar" nogui