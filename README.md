# AgentesGeneticos

Sistema multi-agente nativo para Windows 10 con algoritmos genéticos (**DEAP**), supervisión de procesos hijo e integración de comportamientos de laboratorio con **Behaviour-EDR**.

## Estructura del repositorio

- `Genetic-Algorths/`: Orquestador principal (`main.py`), algoritmo genético (`genetic.py`), procesos hijo independientes (`child_main.py`), monitoreo de recursos y comunicación nativa sobre **sockets TCP loopback (`127.0.0.1`) + NDJSON** (sin Docker ni servidor XMPP). Ver [Genetic-Algorths/README.md](Genetic-Algorths/README.md).
- `Behaviour-EDR/`: PoC en C/MASM x64 para Windows 10 (*Direct Syscalls* y *Process Injection*). Ver [Behaviour-EDR/README.md](Behaviour-EDR/README.md).

## Puesta en marcha rápida en Windows 10

1. *(Opcional, si usas comportamientos `edr_*`)* Compila los binarios desde **x64 Native Tools Command Prompt for VS**:
   ```bat
   cd Behaviour-EDR
   build\build_windows.bat
   ```
2. Ejecuta el sistema multi-agente desde PowerShell:
   ```powershell
   cd Genetic-Algorths
   .\start_local.ps1
   ```
