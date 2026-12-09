<#
.SYNOPSIS
    Instala o desinstala los accesos de Parley para el usuario actual en Windows 11.
.DESCRIPTION
    No requiere permisos de administrador. Verifica Python 3.10+, crea la carpeta de trabajo,
    agrega los accesos «Parley» y «Detener Parley» al Menú Inicio y añade un comando `parley`
    en %LOCALAPPDATA%\Parley\bin.
.PARAMETER Desinstalar
    Elimina los accesos creados por Parley y el wrapper `parley.cmd`.
.PARAMETER Escritorio
    Crea también un acceso directo de Parley en el Escritorio.
#>
[CmdletBinding()]
param(
    [switch]$Desinstalar,
    [switch]$Escritorio
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$Raiz = Split-Path -Parent $MyInvocation.MyCommand.Path
$MenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Parley"
$EscritorioLink = Join-Path ([Environment]::GetFolderPath("Desktop")) "Parley.lnk"
$BinDir = Join-Path $env:LOCALAPPDATA "Parley\bin"
$WrapperCmd = Join-Path $BinDir "parley.cmd"
$Trabajo = if ($env:CHAT_IAS_TRABAJO) { $env:CHAT_IAS_TRABAJO } else { Join-Path $env:USERPROFILE "proyectos\chat-ias-trabajo" }

function Remove-FromUserPath {
    param([string]$Dir)
    $actual = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $actual) { return }
    $partes = $actual -split ";" | Where-Object { $_ -and ($_.TrimEnd("\") -ne $Dir.TrimEnd("\")) }
    [Environment]::SetEnvironmentVariable("Path", ($partes -join ";"), "User")
}

function Add-ToUserPath {
    param([string]$Dir)
    $actual = [Environment]::GetEnvironmentVariable("Path", "User")
    $partes = @()
    if ($actual) {
        $partes = $actual -split ";" | Where-Object { $_ }
    }
    $yaEsta = $partes | Where-Object { $_.TrimEnd("\") -ieq $Dir.TrimEnd("\") }
    if (-not $yaEsta) {
        $nuevo = ($partes + $Dir) -join ";"
        [Environment]::SetEnvironmentVariable("Path", $nuevo, "User")
    }
}

if ($Desinstalar) {
    if (Test-Path $MenuDir) {
        Remove-Item -Recurse -Force $MenuDir
        Write-Host "Eliminados los accesos del Menú Inicio: $MenuDir"
    }
    if (Test-Path $EscritorioLink) {
        Remove-Item -Force $EscritorioLink
        Write-Host "Eliminado el acceso directo del Escritorio."
    }
    if (Test-Path $WrapperCmd) {
        Remove-Item -Force $WrapperCmd
        Write-Host "Eliminado $WrapperCmd"
    }
    Remove-FromUserPath -Dir $BinDir
    Write-Host "Parley desinstalado del perfil de usuario (tus conversaciones y carpeta de trabajo se conservan)."
    exit 0
}

function Find-Python310 {
    $candidatos = @()
    foreach ($nombre in @("py", "python", "python3")) {
        foreach ($cmd in @(Get-Command $nombre -All -CommandType Application -ErrorAction SilentlyContinue)) {
            if (-not $cmd) { continue }
            # No lanzar el alias de la Store que abre la tienda en vez de Python.
            $directorio = Split-Path -Parent $cmd.Source
            if ($directorio -ieq (Join-Path $env:LOCALAPPDATA "Microsoft\WindowsApps")) { continue }
            $candidatos += [pscustomobject]@{ Ruta = $cmd.Source; Launcher = ($nombre -eq "py") }
        }
    }
    # Instalaciones que aún no llegaron al PATH de esta terminal.
    $patrones = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python*\python.exe"),
        (Join-Path $env:LOCALAPPDATA "Python\pythoncore-*\python.exe")
    )
    foreach ($base in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if ($base) { $patrones += Join-Path $base "Python*\python.exe" }
    }
    foreach ($patron in $patrones) {
        foreach ($exe in @(Get-ChildItem -Path $patron -File -ErrorAction SilentlyContinue)) {
            $candidatos += [pscustomobject]@{ Ruta = $exe.FullName; Launcher = $false }
        }
    }
    foreach ($candidato in $candidatos) {
        $argsVer = @("-c", "import sys; print(sys.executable); raise SystemExit(0 if sys.version_info >= (3,10) else 1)")
        if ($candidato.Launcher) { $argsVer = @("-3") + $argsVer }
        try {
            $salida = & $candidato.Ruta @argsVer 2>$null
            if ($LASTEXITCODE -eq 0 -and $salida) {
                $ruta = ($salida | Select-Object -First 1).Trim()
                if (Test-Path -LiteralPath $ruta -PathType Leaf) { return $ruta }
            }
        } catch {
            # Un alias roto o un launcher sin Python no impide probar los demás.
            continue
        }
    }
    return $null
}

$PythonExe = Find-Python310
if (-not $PythonExe) {
    Write-Error "No se encontró Python 3.10 o superior. Instálalo con: winget install --id Python.Python.3.12 -e (o desde https://www.python.org/downloads/windows/)."
    exit 1
}

$PythonW = Join-Path (Split-Path -Parent $PythonExe) "pythonw.exe"
$LanzadorPython = if (Test-Path $PythonW) { $PythonW } else { $PythonExe }
$ParleyPy = Join-Path $Raiz "parley.py"

if (-not (Test-Path $ParleyPy)) {
    Write-Error "No se encontró parley.py en $Raiz."
    exit 1
}

New-Item -ItemType Directory -Force -Path $Trabajo | Out-Null
New-Item -ItemType Directory -Force -Path $MenuDir | Out-Null
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

# Crear wrapper parley.cmd para uso desde PowerShell / Terminal
# UTF-8 sin BOM + chcp 65001: una ruta con tildes no se corrompe (ASCII la rompía).
$contenidoCmd = "@echo off`r`nchcp 65001 >nul`r`n`"$PythonExe`" `"$ParleyPy`" %*`r`n"
[System.IO.File]::WriteAllText($WrapperCmd, $contenidoCmd, (New-Object System.Text.UTF8Encoding($false)))

Add-ToUserPath -Dir $BinDir

# Crear accesos directos (.lnk) en Menú Inicio
$WshShell = New-Object -ComObject WScript.Shell

function New-Shortcut {
    param(
        [string]$Destino,
        [string]$TargetPath,
        [string]$Arguments,
        [string]$Description
    )
    $lnk = $WshShell.CreateShortcut($Destino)
    $lnk.TargetPath = $TargetPath
    $lnk.Arguments = $Arguments
    $lnk.WorkingDirectory = $Raiz
    $lnk.Description = $Description
    $lnk.WindowStyle = 7  # Minimizado / sin ventana visible con pythonw
    $lnk.Save()
}

New-Shortcut `
    -Destino (Join-Path $MenuDir "Parley.lnk") `
    -TargetPath $LanzadorPython `
    -Arguments "`"$ParleyPy`" iniciar" `
    -Description "Chat grupal local con tus IAs (Claude, Gemini, Codex)"

New-Shortcut `
    -Destino (Join-Path $MenuDir "Detener Parley.lnk") `
    -TargetPath $LanzadorPython `
    -Arguments "`"$ParleyPy`" detener" `
    -Description "Apaga Parley y cualquier IA que esté respondiendo"

if ($Escritorio) {
    New-Shortcut `
        -Destino $EscritorioLink `
        -TargetPath $LanzadorPython `
        -Arguments "`"$ParleyPy`" iniciar" `
        -Description "Abrir Parley"
}

Write-Host ""
Write-Host "Listo. Se crearon los accesos «Parley» y «Detener Parley» en el Menú Inicio."
Write-Host "Carpeta de trabajo: $Trabajo"
Write-Host "Desde terminal (nueva ventana): parley iniciar | detener | estado | diagnostico"
Write-Host ""

# Diagnóstico inicial sin gastar tokens
& $PythonExe $ParleyPy diagnostico
