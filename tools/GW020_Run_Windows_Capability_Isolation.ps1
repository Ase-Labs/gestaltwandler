param(
    [Parameter(Mandatory=$true)]
    [string]$ProjectRoot,
    [int]$Runs = 5
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path $ProjectRoot).Path
if (-not $ProjectRoot.StartsWith("D:\", [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "GW-020 verlangt ein Projekt-/Gate-Arbeitsverzeichnis auf D:\. Aktuell: $ProjectRoot"
}
if ($Runs -lt 5) { throw "GW-020 Windows Hardware Gate verlangt mindestens 5 Fresh-Process-Runs." }

$GateRoot = "D:\Gestaltwandler_GW020_HardwareGate"
$RunRoot = Join-Path $GateRoot "current"
$TempRoot = Join-Path $GateRoot "temp"
$CacheRoot = Join-Path $GateRoot "cache"
$ReturnRoot = Join-Path $GateRoot "return"
foreach ($clean in @($RunRoot,$ReturnRoot)) {
    if (Test-Path $clean) { Remove-Item -Recurse -Force $clean }
}
foreach ($p in @($GateRoot,$RunRoot,$TempRoot,$CacheRoot,$ReturnRoot)) { New-Item -ItemType Directory -Force -Path $p | Out-Null }

$env:TEMP = $TempRoot
$env:TMP = $TempRoot
$env:PIP_CACHE_DIR = $CacheRoot
$env:PYTHONPYCACHEPREFIX = Join-Path $CacheRoot "pycache"
$env:PYTHONPATH = Join-Path $ProjectRoot "src"

$EvidencePath = Join-Path $RunRoot "windows_capability_isolation_evidence.json"
$ValidationPath = Join-Path $RunRoot "windows_capability_isolation_validation.json"
$PreflightPath = Join-Path $RunRoot "hardware_preflight.txt"
$LogPath = Join-Path $RunRoot "gw020_windows_isolation_gate.log"
$FrozenHardwarePath = Join-Path $ProjectRoot "data\windows_gpu\windows_gpu_evidence.json"
if (-not (Test-Path $FrozenHardwarePath)) { throw "Frozen GW-019 hardware evidence missing: $FrozenHardwarePath" }
$Frozen = Get-Content -Raw $FrozenHardwarePath | ConvertFrom-Json
$ExpectedHardware = [string]$Frozen.hardware_identity_sha256
if ($ExpectedHardware.Length -ne 64) { throw "Invalid frozen GW-019 hardware identity." }

"GW-020 WINDOWS CAPABILITY ISOLATION PREFLIGHT" | Set-Content $PreflightPath
("Timestamp: " + (Get-Date).ToString("o")) | Add-Content $PreflightPath
("ProjectRoot: " + $ProjectRoot) | Add-Content $PreflightPath
("ExpectedHardwareIdentity: " + $ExpectedHardware) | Add-Content $PreflightPath
("Runs: " + $Runs) | Add-Content $PreflightPath
"" | Add-Content $PreflightPath
"Python:" | Add-Content $PreflightPath
(& python --version 2>&1 | Out-String) | Add-Content $PreflightPath
"NVIDIA:" | Add-Content $PreflightPath
(& nvidia-smi -L 2>&1 | Out-String) | Add-Content $PreflightPath

"=== GW-020 Windows Capability Isolation Gate ===" | Tee-Object -FilePath $LogPath
("ProjectRoot: " + $ProjectRoot) | Tee-Object -FilePath $LogPath -Append
("GateRoot: " + $GateRoot) | Tee-Object -FilePath $LogPath -Append
("Frozen Hardware Identity: " + $ExpectedHardware) | Tee-Object -FilePath $LogPath -Append

& python -m gestaltwandler.capability_isolation_cli `
    --project-root $ProjectRoot `
    --runs $Runs `
    --hardware-evidence $FrozenHardwarePath `
    --require-current-hardware-match `
    --output $EvidencePath 2>&1 | Tee-Object -FilePath $LogPath -Append
if ($LASTEXITCODE -ne 0) { throw "GW-020 isolation collection failed." }

& python -m gestaltwandler.capability_isolation_validate_cli `
    --evidence $EvidencePath `
    --minimum-distinct-runs 5 `
    --expected-hardware-identity $ExpectedHardware `
    --require-windows-working-set `
    --require-fresh-process-proof `
    --output $ValidationPath 2>&1 | Tee-Object -FilePath $LogPath -Append
if ($LASTEXITCODE -ne 0) { throw "GW-020 isolation validation failed." }

$Validation = Get-Content -Raw $ValidationPath | ConvertFrom-Json
if (-not $Validation.valid) { throw "GW-020 validator did not return valid=true." }

$EvidenceHash = (Get-FileHash -Algorithm SHA256 $EvidencePath).Hash.ToLowerInvariant()
$ValidationHash = (Get-FileHash -Algorithm SHA256 $ValidationPath).Hash.ToLowerInvariant()
("Evidence SHA-256: " + $EvidenceHash) | Tee-Object -FilePath $LogPath -Append
("Validation SHA-256: " + $ValidationHash) | Tee-Object -FilePath $LogPath -Append

Copy-Item -Force $EvidencePath (Join-Path $ReturnRoot "windows_capability_isolation_evidence.json")
Copy-Item -Force $ValidationPath (Join-Path $ReturnRoot "windows_capability_isolation_validation.json")
Copy-Item -Force $PreflightPath (Join-Path $ReturnRoot "hardware_preflight.txt")
Copy-Item -Force $LogPath (Join-Path $ReturnRoot "gw020_windows_isolation_gate.log")

$Manifest = [ordered]@{
    schema = "gestaltwandler.gw020_windows_isolation_return.v1"
    expected_hardware_identity_sha256 = $ExpectedHardware
    runs = $Runs
    evidence_sha256 = $EvidenceHash
    validation_sha256 = $ValidationHash
    valid = $true
}
$ManifestPath = Join-Path $ReturnRoot "return_manifest.json"
$Manifest | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 $ManifestPath

$ReturnZip = Join-Path $GateRoot "GW020_WINDOWS_CAPABILITY_ISOLATION_RETURN.zip"
if (Test-Path $ReturnZip) { Remove-Item -Force $ReturnZip }
Compress-Archive -Path (Join-Path $ReturnRoot "*") -DestinationPath $ReturnZip -Force

Write-Host ""
Write-Host "GW020_WINDOWS_CAPABILITY_ISOLATION_GATE_COMPLETE"
Write-Host "Hardware Identity: $ExpectedHardware"
Write-Host "Scope: $($Validation.scope_sha256)"
Write-Host "Structural Evidence: $($Validation.structure_fingerprint)"
Write-Host "Evidence: $($Validation.evidence_fingerprint)"
Write-Host "Return ZIP: $ReturnZip"
Write-Host "UPLOAD THIS FILE BACK TO CHAT: $ReturnZip"
