param(
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
    [int]$Runs = 5
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path $ProjectRoot).Path
$OutputDir = Join-Path $ProjectRoot "data\windows_gpu"
$EvidenceFile = Join-Path $OutputDir "windows_gpu_evidence.json"
$ValidationFile = Join-Path $OutputDir "windows_gpu_validation.json"
$LogFile = Join-Path $OutputDir "gw019_hardware_gate.log"
$PreflightFile = Join-Path $OutputDir "hardware_preflight.txt"
$ReturnZip = Join-Path $ProjectRoot "GW019_WINDOWS_GPU_EVIDENCE_RETURN.zip"

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
if (Test-Path $EvidenceFile) { Remove-Item -Force $EvidenceFile }
if (Test-Path $ValidationFile) { Remove-Item -Force $ValidationFile }
if (Test-Path $ReturnZip) { Remove-Item -Force $ReturnZip }

Start-Transcript -Path $LogFile -Force | Out-Null
try {
    Write-Host "=== GESTALTWANDLER GW-019 WINDOWS / GPU HARDWARE GATE ==="
    Write-Host "ProjectRoot: $ProjectRoot"
    Write-Host "Runs: $Runs"

    if ($env:OS -ne "Windows_NT") {
        throw "GW-019 hardware gate must run on Windows."
    }

    $PythonCmd = Get-Command python -ErrorAction Stop
    $Python = $PythonCmd.Source
    $NvidiaCmd = Get-Command nvidia-smi -ErrorAction Stop
    $NvidiaSmi = $NvidiaCmd.Source

    $PythonVersion = (& $Python -c "import sys; print(sys.version); print(sys.executable)") -join [Environment]::NewLine
    $NvidiaInfo = (& $NvidiaSmi) -join [Environment]::NewLine
    $NvidiaList = (& $NvidiaSmi -L) -join [Environment]::NewLine

    @(
        "Timestamp: $(Get-Date -Format o)"
        "PowerShell: $($PSVersionTable.PSVersion)"
        "Windows: $([System.Environment]::OSVersion.VersionString)"
        "Python:"
        $PythonVersion
        ""
        "nvidia-smi -L:"
        $NvidiaList
        ""
        "nvidia-smi:"
        $NvidiaInfo
    ) | Set-Content -Encoding UTF8 $PreflightFile

    & $Python -c "import sys; assert sys.version_info >= (3,11); print('Python version: OK')"
    if ($LASTEXITCODE -ne 0) {
        throw "Python >=3.11 is required."
    }

    $DepsDir = Join-Path $ProjectRoot ".gw019_deps"
    & $Python -c "import pydantic, yaml; print('Python dependencies: OK')"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "pydantic/PyYAML missing. Installing them locally into $DepsDir ..."
        New-Item -ItemType Directory -Force -Path $DepsDir | Out-Null
        & $Python -m pip install --disable-pip-version-check --target $DepsDir "pydantic>=2.7,<3" "PyYAML>=6.0,<7"
        if ($LASTEXITCODE -ne 0) {
            throw "Could not install the two GW-019 Python dependencies into $DepsDir."
        }
        $env:PYTHONPATH = "$DepsDir;$((Join-Path $ProjectRoot 'src'))"
    }
    else {
        $env:PYTHONPATH = (Join-Path $ProjectRoot "src")
    }
    Push-Location $ProjectRoot
    try {
        & $Python -m gestaltwandler.windows_gpu_evidence_cli collect `
            --project-root $ProjectRoot `
            --runs $Runs `
            --process-sampling-interval-us 500 `
            --gpu-sampling-interval-ms 50 `
            --output $EvidenceFile
        if ($LASTEXITCODE -ne 0) { throw "GW-019 collection failed with exit code $LASTEXITCODE" }

        & $Python -m gestaltwandler.windows_gpu_evidence_cli validate `
            --input $EvidenceFile `
            --output $ValidationFile
        if ($LASTEXITCODE -ne 0) { throw "GW-019 validation failed with exit code $LASTEXITCODE" }
    }
    finally {
        Pop-Location
    }

    $EvidenceHash = (Get-FileHash -Algorithm SHA256 $EvidenceFile).Hash.ToLowerInvariant()
    $ValidationHash = (Get-FileHash -Algorithm SHA256 $ValidationFile).Hash.ToLowerInvariant()

    Write-Host ""
    Write-Host "GW019_HARDWARE_GATE_COMPLETE"
    Write-Host "Evidence SHA-256: $EvidenceHash"
    Write-Host "Validation SHA-256: $ValidationHash"
    Write-Host "Evidence: $EvidenceFile"
    Write-Host "Validation: $ValidationFile"
}
finally {
    Stop-Transcript | Out-Null
}

Compress-Archive -Force -Path @($EvidenceFile, $ValidationFile, $LogFile, $PreflightFile) -DestinationPath $ReturnZip
$ReturnHash = (Get-FileHash -Algorithm SHA256 $ReturnZip).Hash.ToLowerInvariant()
Write-Host "Return ZIP: $ReturnZip"
Write-Host "Return ZIP SHA-256: $ReturnHash"
Write-Host "UPLOAD THIS FILE BACK TO CHAT: $ReturnZip"
