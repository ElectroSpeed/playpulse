# ===========================================================================
# PlayPulse - installation de l'environnement sur un nouveau poste Windows
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
# Prerequis : Python 3.12, Docker Desktop (demarre), Git for Windows (Git Bash).
# ===========================================================================
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)          # racine du depot

function Step($msg) { Write-Host "`n[setup] $msg" -ForegroundColor Cyan }

Step "Verification de Python"
$version = (python --version) 2>&1
Write-Host "  $version"
if ($version -notmatch "Python 3\.1[2-9]") { Write-Warning "Python 3.12 recommande (versions testees)." }

# Chemin trop long -> les extensions du driver Cassandra ne se chargent pas (limite Windows de 260 caracteres)
if ((Get-Location).Path.Length -gt 80) { Write-Warning "Chemin long : placez le projet dans un dossier court (ex. C:\Users\<vous>\Projets\playpulse)." }

Step "Creation de l'environnement virtuel .venv"
if (-not (Test-Path .venv)) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip --quiet
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt --quiet
& .\.venv\Scripts\python.exe -c "from cassandra.cluster import Cluster; import pandas, sklearn, folium, flask; print('  dependances OK')"

Step "Verification de Docker"
docker info --format "  Docker {{.ServerVersion}}, {{.NCPU}} CPU, {{.MemTotal}} octets de RAM" 2>$null
if ($LASTEXITCODE -ne 0) { Write-Warning "Docker ne repond pas : demarrez Docker Desktop puis relancez ce script." ; exit 1 }
docker pull cassandra:5.0.9

Step "Termine. Etapes suivantes :"
Write-Host "  .\.venv\Scripts\Activate.ps1"
Write-Host "  (Git Bash) ./scripts/cluster.sh"
Write-Host "  python ingest/seed.py --reset"
Write-Host "  puis l'ordre d'execution du README."
