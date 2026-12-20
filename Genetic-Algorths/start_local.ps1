<#
.SYNOPSIS
    Arranca el sistema AgentesGeneticos de forma nativa en Windows 10 (sin Docker ni SPADE).
.EXAMPLE
    .\start_local.ps1
    .\start_local.ps1 -Children 2 -Behaviors "low_profile,lab_artifact"
    .\start_local.ps1 -Demo -FaultArgs "--kill sphere:1 --duration 90"
#>
param(
    [int]$Children = 1,
    [string]$Behaviors = "low_profile",
    [switch]$Demo,
    [string]$FaultArgs = "--kill sphere:1 --duration 90",
    [string]$LogLevel = "INFO"
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectDir

# 1. Verificar o crear entorno virtual Python
$VenvPython = Join-Path $ProjectDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[1/3] Creando entorno virtual Python e instalando dependencias..." -ForegroundColor Cyan
    python -m venv .venv
    & $VenvPython -m pip install --upgrade pip
    & $VenvPython -m pip install -r requirements.txt
}

# 2. Variables de entorno locales (IPC por socket TCP loopback y logging)
$env:AGENTES_IPC_HOST = "127.0.0.1"
$env:AGENTES_IPC_PORT = "0"  # Puerto efimero asignado por Windows
$env:AGENTES_LOG_LEVEL = $LogLevel
$env:AGENTES_LOG_FILE = Join-Path $ProjectDir "logs\ejecucion.log"

$InjectorProc = $null
try {
    # 3. (Opcional) Lanzar inyector de fallos si se pide modo Demo
    if ($Demo) {
        Write-Host "[2/3] Iniciando fault_injector.py en segundo plano..." -ForegroundColor Yellow
        $InjectorCmd = "tools\fault_injector.py $FaultArgs"
        $InjectorProc = Start-Process -FilePath $VenvPython -ArgumentList $InjectorCmd `
            -WorkingDirectory $ProjectDir -PassThru -NoNewWindow
        Start-Sleep -Seconds 1
    }

    # 4. Arrancar Orquestador Principal (abre servidor TCP y lanza Spawners/Hijos)
    Write-Host "[3/3] Iniciando sistema multi-agente nativo (TCP loopback)..." -ForegroundColor Green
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
