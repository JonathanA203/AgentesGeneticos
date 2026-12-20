<#
.SYNOPSIS
    Arranca el sistema AgentesGeneticos de forma nativa en Windows 10 (sin Docker ni SPADE).
    Compila automaticamente los binarios de Behaviour-EDR si faltan o si se pasa -Rebuild.
.EXAMPLE
    .\start_local.ps1
    .\start_local.ps1 -Rebuild -Behaviors "edr_noop,edr_check_binaries,edr_run_baseline,edr_run_direct_syscall"
    .\start_local.ps1 -Children 2 -Behaviors "low_profile,lab_artifact"
    .\start_local.ps1 -Demo -FaultArgs "--kill sphere:1 --duration 90"
#>
param(
    [int]$Children = 1,
    [string]$Behaviors = "low_profile",
    [switch]$Demo,
    [switch]$Rebuild,
    [string]$FaultArgs = "--kill sphere:1 --duration 90",
    [string]$LogLevel = "INFO"
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ProjectDir
Set-Location $ProjectDir

function Find-VcVars64 {
    $vswhereCandidates = @(
        (Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"),
        (Join-Path $env:ProgramFiles "Microsoft Visual Studio\Installer\vswhere.exe")
    ) | Where-Object { $_ -and (Test-Path $_) }

    foreach ($vswhere in $vswhereCandidates) {
        $installPath = & $vswhere -latest -products * `
            -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 `
            -property installationPath 2>$null | Select-Object -First 1
        if ($installPath) {
            $candidate = Join-Path $installPath.Trim() "VC\Auxiliary\Build\vcvars64.bat"
            if (Test-Path $candidate) { return $candidate }
        }
    }

    $roots = @($env:ProgramFiles, ${env:ProgramFiles(x86)}) | Where-Object { $_ }
    $years = @("2022", "2019", "2017")
    $editions = @("BuildTools", "Community", "Professional", "Enterprise")
    foreach ($root in $roots) {
        foreach ($year in $years) {
            foreach ($edition in $editions) {
                $candidate = Join-Path $root "Microsoft Visual Studio\$year\$edition\VC\Auxiliary\Build\vcvars64.bat"
                if (Test-Path $candidate) { return $candidate }
            }
        }
    }
    return $null
}

# 1. Compilar binarios de Behaviour-EDR si faltan o si se indico -Rebuild
$EdrDir = Join-Path $RepoRoot "Behaviour-EDR"
$OutDir = Join-Path $EdrDir "out"
$BuildScript = Join-Path $EdrDir "build\build_windows.bat"
$RequiredExes = @("baseline.exe", "direct_syscall.exe", "injector.exe")
$MissingExes = $RequiredExes | Where-Object { -not (Test-Path (Join-Path $OutDir $_)) }

if ($Rebuild -or $MissingExes.Count -gt 0) {
    if (-not (Test-Path $BuildScript)) {
        Write-Error "No se encontro el script de compilacion en '$BuildScript'."
        exit 1
    }

    $reason = if ($Rebuild) { "solicitado -Rebuild" } else { "faltan: $($MissingExes -join ', ')" }
    Write-Host "[1/4] Compilando binarios de Behaviour-EDR ($reason)..." -ForegroundColor Cyan

    $VcVars64 = Find-VcVars64
    if (-not $VcVars64) {
        Write-Error (
            "No se encontro vcvars64.bat (Visual Studio / Build Tools C++ x64).`n" +
            "Instala 'Visual Studio Build Tools' con la carga de trabajo 'Desarrollo para el escritorio con C++' " +
            "(componentes MSVC x64 y MASM) y vuelve a ejecutar este script."
        )
        exit 1
    }

    Write-Host "      Usando entorno: $VcVars64" -ForegroundColor DarkGray
    & cmd.exe /c "`"$VcVars64`" >nul && `"$BuildScript`""
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Fallo la compilacion de Behaviour-EDR (codigo $LASTEXITCODE)."
        exit $LASTEXITCODE
    }
}

# 2. Verificar o crear entorno virtual Python
$VenvPython = Join-Path $ProjectDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[2/4] Creando entorno virtual Python e instalando dependencias..." -ForegroundColor Cyan
    python -m venv .venv
    & $VenvPython -m pip install --upgrade pip
    & $VenvPython -m pip install -r requirements.txt
}

# 3. Variables de entorno locales (IPC por socket TCP loopback y logging)
$env:AGENTES_IPC_HOST = "127.0.0.1"
$env:AGENTES_IPC_PORT = "0"  # Puerto efimero asignado por Windows
$env:AGENTES_LOG_LEVEL = $LogLevel
$env:AGENTES_LOG_FILE = Join-Path $ProjectDir "logs\ejecucion.log"

$InjectorProc = $null
try {
    # 4. (Opcional) Lanzar inyector de fallos si se pide modo Demo
    if ($Demo) {
        Write-Host "[3/4] Iniciando fault_injector.py en segundo plano..." -ForegroundColor Yellow
        $InjectorCmd = "tools\fault_injector.py $FaultArgs"
        $InjectorProc = Start-Process -FilePath $VenvPython -ArgumentList $InjectorCmd `
            -WorkingDirectory $ProjectDir -PassThru -NoNewWindow
        Start-Sleep -Seconds 1
    }

    # 5. Arrancar Orquestador Principal (abre servidor TCP y lanza Spawners/Hijos)
    Write-Host "[4/4] Iniciando sistema multi-agente nativo (TCP loopback)..." -ForegroundColor Green
    $MainArgs = @("main.py", "--children", $Children, "--behaviors", $Behaviors)
    if ($Demo) { $MainArgs += "--demo" }

    & $VenvPython @MainArgs
}
finally {
    if ($InjectorProc -and -not $InjectorProc.HasExited) {
        Write-Host "Deteniendo fault_injector.py (PID $($InjectorProc.Id))..." -ForegroundColor DarkGray
        Stop-Process -Id $InjectorProc.Id -Force -ErrorAction SilentlyContinue
    }
}
