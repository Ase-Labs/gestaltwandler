param(
    [Parameter(Mandatory=$false)][string]$ProjectRoot = ".",
    [Parameter(Mandatory=$false)][int]$Runs = 5,
    [Parameter(Mandatory=$false)][string]$OutputRoot = "D:\Gestaltwandler_GW023_HardwareGate"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path $ProjectRoot).Path
$env:PYTHONPATH = (Join-Path $ProjectRoot "src") + [IO.Path]::PathSeparator + $env:PYTHONPATH
New-Item -ItemType Directory -Force -Path $OutputRoot | Out-Null
$RunDir = Join-Path $OutputRoot "runs"
if (Test-Path $RunDir) { Remove-Item -Recurse -Force $RunDir }
New-Item -ItemType Directory -Force -Path $RunDir | Out-Null
$Log = Join-Path $OutputRoot "gw023_hardware_gate.log"
$ValidationPath = Join-Path $OutputRoot "windows_physical_eviction_validation.json"

"GESTALTWANDLER GW-023 WINDOWS PHYSICAL EVICTION HARDWARE GATE" | Tee-Object -FilePath $Log
"Timestamp: $(Get-Date -Format o)" | Tee-Object -FilePath $Log -Append
"ProjectRoot: $ProjectRoot" | Tee-Object -FilePath $Log -Append
"Runs: $Runs" | Tee-Object -FilePath $Log -Append

$ExpectedHardwareIdentity = "3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88"
$ActualHardwareIdentity = (python -c "from gestaltwandler.windows_gpu_evidence import NvidiaSmiWindowsProbe; print(NvidiaSmiWindowsProbe().collect_identity().fingerprint)").Trim()
if ($LASTEXITCODE -ne 0) { throw "GW-023 could not collect frozen GW-019 hardware identity" }
if ($ActualHardwareIdentity -ne $ExpectedHardwareIdentity) {
    throw "GW-023 hardware identity mismatch. Expected $ExpectedHardwareIdentity, got $ActualHardwareIdentity"
}
"Hardware Identity: $ActualHardwareIdentity" | Tee-Object -FilePath $Log -Append

$Computer = Get-CimInstance Win32_ComputerSystem
$OS = Get-CimInstance Win32_OperatingSystem
$CPU = Get-CimInstance Win32_Processor
$Hardware = [ordered]@{
    os_caption = $OS.Caption
    os_version = $OS.Version
    os_build = $OS.BuildNumber
    architecture = $OS.OSArchitecture
    logical_processors = $Computer.NumberOfLogicalProcessors
    physical_memory_bytes = [int64]$Computer.TotalPhysicalMemory
    cpu = @($CPU | ForEach-Object { $_.Name.Trim() })
}
$Hardware | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 (Join-Path $OutputRoot "hardware_preflight.json")

for ($i = 1; $i -le $Runs; $i++) {
    $Out = Join-Path $RunDir ("run_{0:D2}.json" -f $i)
    "Run $i/$Runs -> $Out" | Tee-Object -FilePath $Log -Append
    python -m gestaltwandler.physical_eviction_cli --project-root $ProjectRoot --hardware-observe --output $Out | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "GW-023 run $i failed" }
}

# Fail closed: re-validate the entire returned evidence from raw JSON, including
# all nested GW-022/GW-023 receipts, checkpoint identity/state digest, exact
# artifact reload, unique worker nonces, Working Set presence and authority bounds.
python -m gestaltwandler.physical_eviction_validate `
    --project-root $ProjectRoot `
    --run-dir $RunDir `
    --runs $Runs `
    --hardware-identity $ActualHardwareIdentity `
    --output $ValidationPath | Out-Null
if ($LASTEXITCODE -ne 0) { throw "GW-023 hardware evidence validation failed" }

$Validation = Get-Content -Raw $ValidationPath | ConvertFrom-Json
if (-not $Validation.valid) { throw "GW-023 hardware validation did not return valid=true" }
if ($Validation.validated_runs -ne $Runs) { throw "GW-023 validated run count mismatch" }

$Manifest = [ordered]@{
    schema = "gestaltwandler.gw023_windows_physical_eviction_return.v2"
    runs = $Runs
    hardware_identity = $ActualHardwareIdentity
    structural_fingerprint = $Validation.structural_fingerprint
    validation_fingerprint = $Validation.fingerprint
    all_old_workers_terminated = $true
    all_old_workers_absent_after = $true
    all_state_restored = $true
    all_state_continued = $true
    all_workers_distinct_by_nonce = ($Validation.distinct_worker_nonces -eq (2 * $Runs))
    memory_reclaimed_bytes_claimed = $false
    physical_memory_reclamation_verified = $false
    note = "Worker process termination and process absence are verified. Working Set is observational evidence only; exact reclaimed bytes are intentionally not claimed."
}
$Manifest | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 (Join-Path $OutputRoot "gate_manifest.json")

$ReturnZip = Join-Path $OutputRoot "GW023_v0.23.1_WINDOWS_PHYSICAL_EVICTION_RETURN.zip"
if (Test-Path $ReturnZip) { Remove-Item -Force $ReturnZip }

"" | Tee-Object -FilePath $Log -Append
"GW023_V0231_WINDOWS_PHYSICAL_EVICTION_GATE_COMPLETE" | Tee-Object -FilePath $Log -Append
"Hardware Identity: $ActualHardwareIdentity" | Tee-Object -FilePath $Log -Append
"Structural Fingerprint: $($Validation.structural_fingerprint)" | Tee-Object -FilePath $Log -Append
"Validation Fingerprint: $($Validation.fingerprint)" | Tee-Object -FilePath $Log -Append
"Return ZIP: $ReturnZip" | Tee-Object -FilePath $Log -Append

Compress-Archive -Path `
    (Join-Path $OutputRoot "runs"), `
    (Join-Path $OutputRoot "hardware_preflight.json"), `
    (Join-Path $OutputRoot "windows_physical_eviction_validation.json"), `
    (Join-Path $OutputRoot "gate_manifest.json"), `
    $Log `
    -DestinationPath $ReturnZip -Force

Write-Host "GW023_V0231_WINDOWS_PHYSICAL_EVICTION_GATE_COMPLETE"
Write-Host "Hardware Identity: $ActualHardwareIdentity"
Write-Host "Structural Fingerprint: $($Validation.structural_fingerprint)"
Write-Host "Validation Fingerprint: $($Validation.fingerprint)"
Write-Host "Return ZIP: $ReturnZip"
