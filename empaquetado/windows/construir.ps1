<#
.SYNOPSIS
    Construye el paquete portable con Python embebido y el instalador .exe de Parley para Windows 11.
.DESCRIPTION
    Reproducible y sin permisos de administrador. Lee la lista blanca de archivos y la versión
    fijada de Python embeddable desde empaquetado\windows\manifiesto.json, verifica su SHA-256,
    prepara una carpeta limpia de staging, pasa una prueba de humo con el Python embebido y,
    si Inno Setup 6 (ISCC.exe) está disponible, compila Parley-Setup-<version>.exe + su .sha256.
.PARAMETER Version
    Versión a empaquetar. Por defecto se lee de VERSION en la raíz del repositorio.
.PARAMETER PythonZip
    Ruta a un python-*-embed-amd64.zip ya descargado (se sigue verificando su SHA-256).
.PARAMETER SalidaDir
    Carpeta donde dejar staging, caché de descarga y el instalador resultante.
.PARAMETER InnoSetupExe
    Ruta explícita a ISCC.exe de Inno Setup 6.
.PARAMETER SoloStaging
    Solo prepara y valida el staging con Python embebido, sin invocar Inno Setup.
.PARAMETER CompilarInstalador
    Exige compilar el .exe con Inno Setup (falla si ISCC.exe no se encuentra).
#>
[CmdletBinding()]
param(
    [string]$Version = "",
    [string]$PythonZip = "",
    [string]$SalidaDir = "",
    [string]$InnoSetupExe = "",
    [switch]$SoloStaging,
    [switch]$CompilarInstalador
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$DirScript = Split-Path -Parent $MyInvocation.MyCommand.Path
$Raiz = (Resolve-Path (Join-Path $DirScript "..\..")).Path
$RutaManifiesto = Join-Path $DirScript "manifiesto.json"
$RutaIss = Join-Path $DirScript "parley.iss"

if (-not (Test-Path -LiteralPath $RutaManifiesto -PathType Leaf)) {
    throw "No se encontró el manifiesto en $RutaManifiesto"
}

$Manifiesto = Get-Content -LiteralPath $RutaManifiesto -Raw -Encoding UTF8 | ConvertFrom-Json

if (-not $Version) {
    $RutaVersion = Join-Path $Raiz "VERSION"
    if (-not (Test-Path -LiteralPath $RutaVersion -PathType Leaf)) {
        throw "No se encontró VERSION en $RutaVersion"
    }
    $Version = (Get-Content -LiteralPath $RutaVersion -Raw -Encoding UTF8).Trim()
}

if ($Version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.-]+)?$') {
    throw "Formato de versión no válido: $Version"
}

if (-not $SalidaDir) {
    $SalidaDir = Join-Path $DirScript "salida"
}
$SalidaDir = [System.IO.Path]::GetFullPath($SalidaDir)
$CacheDir = Join-Path $SalidaDir "cache"
$StagingDir = Join-Path $SalidaDir "staging"

New-Item -ItemType Directory -Force -Path $SalidaDir | Out-Null
New-Item -ItemType Directory -Force -Path $CacheDir | Out-Null

function Assert-Sha256 {
    param(
        [Parameter(Mandatory)][string]$Ruta,
        [Parameter(Mandatory)][string]$Esperado
    )
    $actual = (Get-FileHash -LiteralPath $Ruta -Algorithm SHA256).Hash.ToLowerInvariant()
    $esp = $Esperado.Trim().ToLowerInvariant()
    if ($actual -ne $esp) {
        throw "SHA-256 no coincide para ${Ruta}. Esperado: $esp. Recibido: $actual."
    }
}

function Find-Iscc {
    param([string]$Explicito)
    if ($Explicito) {
        if (-not (Test-Path -LiteralPath $Explicito -PathType Leaf)) {
            throw "No se encontró ISCC.exe en la ruta indicada: $Explicito"
        }
        return (Resolve-Path -LiteralPath $Explicito).Path
    }
    $enPath = Get-Command "ISCC.exe" -CommandType Application -ErrorAction SilentlyContinue
    if ($enPath) { return $enPath.Source }

    $candidatos = @(
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    )
    foreach ($ruta in $candidatos) {
        if ($ruta -and (Test-Path -LiteralPath $ruta -PathType Leaf)) {
            return $ruta
        }
    }
    return $null
}

# 1. Comprobar que el frontend Angular compilado está listo
$WebDist = Join-Path $Raiz "web\dist"
if (-not (Test-Path -LiteralPath (Join-Path $WebDist "index.html") -PathType Leaf)) {
    throw "Falta web\dist\index.html. Compila Angular antes (cd web && npm run build)."
}
$BundlesJs = @(Get-ChildItem -Path $WebDist -Filter "main-*.js" -File -ErrorAction SilentlyContinue)
if ($BundlesJs.Count -eq 0) {
    throw "Falta el bundle main-*.js en web\dist. Compila Angular antes (cd web && npm run build)."
}
if (-not (Test-Path -LiteralPath (Join-Path $WebDist "favicon.ico") -PathType Leaf)) {
    throw "Falta web\dist\favicon.ico (icono del instalador)."
}

# 2. Obtener y verificar Python embeddable
$PyVer = $Manifiesto.python_embeddable.version
$PyUrl = $Manifiesto.python_embeddable.url
$PySha = $Manifiesto.python_embeddable.sha256

if ($PythonZip) {
    if (-not (Test-Path -LiteralPath $PythonZip -PathType Leaf)) {
        throw "No existe el archivo indicado en -PythonZip: $PythonZip"
    }
    $RutaZipPy = (Resolve-Path -LiteralPath $PythonZip).Path
} else {
    $RutaZipPy = Join-Path $CacheDir ("python-{0}-embed-amd64.zip" -f $PyVer)
    $necesitaDescargar = $true
    if (Test-Path -LiteralPath $RutaZipPy -PathType Leaf) {
        try {
            Assert-Sha256 -Ruta $RutaZipPy -Esperado $PySha
            $necesitaDescargar = $false
            Write-Host "Usando Python embeddable en caché (SHA-256 verificado): $RutaZipPy"
        } catch {
            Write-Warning "La caché de Python embeddable no pasó la verificación SHA-256; se descargará de nuevo."
            Remove-Item -LiteralPath $RutaZipPy -Force
        }
    }
    if ($necesitaDescargar) {
        Write-Host "Descargando Python $PyVer embeddable desde $PyUrl ..."
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $tempZip = "$RutaZipPy.tmp"
        if (Test-Path -LiteralPath $tempZip) { Remove-Item -LiteralPath $tempZip -Force }
        Invoke-WebRequest -Uri $PyUrl -OutFile $tempZip -UseBasicParsing
        try {
            Assert-Sha256 -Ruta $tempZip -Esperado $PySha
        } catch {
            Remove-Item -LiteralPath $tempZip -Force -ErrorAction SilentlyContinue
            throw
        }
        Move-Item -LiteralPath $tempZip -Destination $RutaZipPy -Force
        Write-Host "Python $PyVer embeddable descargado y verificado (SHA-256 OK)."
    }
}
Assert-Sha256 -Ruta $RutaZipPy -Esperado $PySha

# 3. Preparar staging limpio según lista blanca
if (Test-Path -LiteralPath $StagingDir) {
    Remove-Item -LiteralPath $StagingDir -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $StagingDir | Out-Null

foreach ($rel in $Manifiesto.archivos) {
    $origen = Join-Path $Raiz $rel
    if (-not (Test-Path -LiteralPath $origen -PathType Leaf)) {
        throw "Falta archivo requerido por el manifiesto: $rel"
    }
    $destino = Join-Path $StagingDir $rel
    $padre = Split-Path -Parent $destino
    if (-not (Test-Path -LiteralPath $padre)) {
        New-Item -ItemType Directory -Force -Path $padre | Out-Null
    }
    Copy-Item -LiteralPath $origen -Destination $destino -Force
}

# Inno Setup 6 lee como ANSI un .txt sin BOM; se guarda el EULA de staging con BOM UTF-8
# para que la pantalla de aceptación muestre bien tildes y símbolos (el LICENSE del repo no cambia).
$licenciaStaging = Join-Path $StagingDir "LICENSE"
$textoLicencia = [System.IO.File]::ReadAllText($licenciaStaging, (New-Object System.Text.UTF8Encoding($false)))
[System.IO.File]::WriteAllText($licenciaStaging, $textoLicencia, (New-Object System.Text.UTF8Encoding($true)))

foreach ($carpeta in $Manifiesto.carpetas) {
    $origen = Join-Path $Raiz $carpeta
    if (-not (Test-Path -LiteralPath $origen -PathType Container)) {
        throw "Falta carpeta requerida por el manifiesto: $carpeta"
    }
    $destino = Join-Path $StagingDir $carpeta
    New-Item -ItemType Directory -Force -Path $destino | Out-Null
    Get-ChildItem -LiteralPath $origen -Recurse -Force | ForEach-Object {
        $relHijo = $_.FullName.Substring($origen.Length).TrimStart('\', '/')
        if ($relHijo -match '(^|[\\/])__pycache__([\\/]|$)' -or $relHijo -like '*.pyc') {
            return
        }
        $destHijo = Join-Path $destino $relHijo
        if ($_.PSIsContainer) {
            New-Item -ItemType Directory -Force -Path $destHijo | Out-Null
        } else {
            $padreHijo = Split-Path -Parent $destHijo
            if (-not (Test-Path -LiteralPath $padreHijo)) {
                New-Item -ItemType Directory -Force -Path $padreHijo | Out-Null
            }
            Copy-Item -LiteralPath $_.FullName -Destination $destHijo -Force
        }
    }
}

# 4. Extraer Python embebido y exponer la raíz de Parley en su ._pth
$PythonDir = Join-Path $StagingDir "python"
New-Item -ItemType Directory -Force -Path $PythonDir | Out-Null
Expand-Archive -LiteralPath $RutaZipPy -DestinationPath $PythonDir -Force

$PthFiles = @(Get-ChildItem -Path $PythonDir -Filter "python*._pth" -File)
if ($PthFiles.Count -eq 0) {
    throw "No se encontró el archivo python*._pth dentro de $PythonDir"
}
foreach ($pth in $PthFiles) {
    $lineas = @(Get-Content -LiteralPath $pth.FullName -Encoding ASCII)
    if ($lineas -notcontains "..") {
        $lineas = @("..") + $lineas
        Set-Content -LiteralPath $pth.FullName -Value $lineas -Encoding ASCII
    }
}

# 5. Crear wrapper parley.cmd que apunta siempre al Python embebido
$WrapperCmd = Join-Path $StagingDir "parley.cmd"
@"
@echo off
"%~dp0python\python.exe" "%~dp0parley.py" %*
"@ | Set-Content -LiteralPath $WrapperCmd -Encoding ASCII

# 6. Prueba de humo con el Python embebido
$PyExe = Join-Path $PythonDir "python.exe"
$PyWExe = Join-Path $PythonDir "pythonw.exe"
if (-not (Test-Path -LiteralPath $PyExe -PathType Leaf) -or -not (Test-Path -LiteralPath $PyWExe -PathType Leaf)) {
    throw "El paquete Python embebido no contiene python.exe y pythonw.exe en $PythonDir"
}

Write-Host "Ejecutando prueba de humo con Python embebido..."
$codigoHumo = @"
import importlib, pathlib, sys
modulos = [
    'servidor', 'parley', 'procesos', 'instalador_ias', 'recursos',
    'documentos', 'extractores', 'importar_web', 'actualizador', 'licencia'
]
for m in modulos:
    importlib.import_module(m)
print('Imports OK:', len(modulos), 'Python', sys.version.split()[0])
"@
& $PyExe -c $codigoHumo
if ($LASTEXITCODE -ne 0) {
    throw "La prueba de importación con Python embebido falló (código $LASTEXITCODE)."
}

$envAnterior = $env:CHAT_IAS_SIN_AVISOS
try {
    $env:CHAT_IAS_SIN_AVISOS = "1"
    & $WrapperCmd diagnostico | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "parley.cmd diagnostico falló con código $LASTEXITCODE."
    }
} finally {
    $env:CHAT_IAS_SIN_AVISOS = $envAnterior
}
Write-Host "Staging listo y verificado en: $StagingDir"

if ($SoloStaging) {
    exit 0
}

# 7. Compilar instalador .exe con Inno Setup 6
$Iscc = Find-Iscc -Explicito $InnoSetupExe
if (-not $Iscc) {
    if ($CompilarInstalador) {
        throw "No se encontró Inno Setup 6 (ISCC.exe). Instálalo (winget install JRSoftware.InnoSetup o choco install innosetup) o usa -SoloStaging."
    }
    Write-Warning "No se encontró ISCC.exe; se omite la compilación del .exe (staging preparado en $StagingDir)."
    exit 0
}

if (-not (Test-Path -LiteralPath $RutaIss -PathType Leaf)) {
    throw "No se encontró el script de Inno Setup en $RutaIss"
}

Write-Host "Compilando instalador con Inno Setup ($Iscc)..."
& $Iscc `
    "/DAppVersion=$Version" `
    "/DStagingDir=$StagingDir" `
    "/DOutputDir=$SalidaDir" `
    $RutaIss
if ($LASTEXITCODE -ne 0) {
    throw "ISCC.exe falló con código $LASTEXITCODE."
}

$NombreExe = "Parley-Setup-$Version.exe"
$RutaExe = Join-Path $SalidaDir $NombreExe
if (-not (Test-Path -LiteralPath $RutaExe -PathType Leaf)) {
    throw "ISCC.exe terminó sin generar $RutaExe"
}

$HashExe = (Get-FileHash -LiteralPath $RutaExe -Algorithm SHA256).Hash.ToLowerInvariant()
$RutaSha = "$RutaExe.sha256"
"$HashExe  $NombreExe" | Set-Content -LiteralPath $RutaSha -Encoding ASCII

Write-Host ""
Write-Host "Instalador generado: $RutaExe"
Write-Host "SHA-256:             $HashExe"
Write-Host "Archivo hash:        $RutaSha"
