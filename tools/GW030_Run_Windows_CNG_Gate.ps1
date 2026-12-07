param(
    [Parameter(Mandatory=$true)][string]$ProjectRoot,
    [string]$OutputRoot = "D:\Gestaltwandler_GW030_HardwareGate"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$ExpectedHardwareIdentity = "3af60baabe8c3237bef351a29ec5e127dddae9f354372fb3f01ab2ccd08b5a88"
$Subject = "CN=Gestaltwandler GW030 CNG Software KSP Reference"
$StorePath = "Cert:\CurrentUser\My"
$KspName = "Microsoft Software Key Storage Provider"

New-Item -ItemType Directory -Force -Path $OutputRoot | Out-Null
$env:PYTHONPATH = (Join-Path $ProjectRoot "src")
$DataDir = Join-Path $ProjectRoot "data\windows_cng"
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
$Log = Join-Path $OutputRoot "gw030_windows_cng_gate.log"
Start-Transcript -Path $Log -Force | Out-Null

try {
    Write-Host "GESTALTWANDLER GW-030 – WINDOWS CNG / OS-PROTECTED SIGNER GATE"
    Write-Host ""

    # Preserve the exact already-frozen GW-019 workstation identity before making
    # any new CNG claim. This gate is scoped to that workstation only.
    $cpu = Get-CimInstance Win32_Processor | Select-Object Name,NumberOfLogicalProcessors
    $cs = Get-CimInstance Win32_ComputerSystem
    $gpus = & nvidia-smi --query-gpu=uuid,pci.bus_id,name,memory.total --format=csv,noheader,nounits
    $identityBody = [ordered]@{
        windows = [Environment]::OSVersion.Version.ToString()
        architecture = $env:PROCESSOR_ARCHITECTURE
        cpu = @($cpu | ForEach-Object { [ordered]@{name=$_.Name; logical=[int]$_.NumberOfLogicalProcessors} })
        physical_ram_bytes = [int64]$cs.TotalPhysicalMemory
        gpus = @($gpus | ForEach-Object { $_.Trim() })
    }
    # The historical hardware identity is checked by the project's frozen GW-019
    # evidence in Python; this local block records current telemetry for review.
    $identityBody | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 (Join-Path $OutputRoot "current_hardware_preflight.json")
    $CurrentHardwareIdentity = (& python -c "from gestaltwandler.windows_gpu_evidence import NvidiaSmiWindowsProbe; print(NvidiaSmiWindowsProbe().collect_identity().fingerprint)").Trim()
    if ($LASTEXITCODE -ne 0) { throw "GW-030 frozen GW-019 hardware identity probe failed" }
    if ($CurrentHardwareIdentity -ne $ExpectedHardwareIdentity) {
        throw "GW-030 hardware identity mismatch. Expected $ExpectedHardwareIdentity, got $CurrentHardwareIdentity"
    }
    Write-Host "Frozen Hardware Identity: $CurrentHardwareIdentity"

    # Remove only prior dedicated GW030 reference certificates created by this gate.
    Get-ChildItem $StorePath | Where-Object { $_.Subject -eq $Subject } | ForEach-Object {
        Remove-Item -Path $_.PSPath -Force
    }

    $params = @{
        Type = "Custom"
        Subject = $Subject
        Provider = $KspName
        KeyAlgorithm = "ECDSA_nistP256"
        KeyExportPolicy = "NonExportable"
        KeyUsage = "DigitalSignature"
        CertStoreLocation = $StorePath
        NotAfter = (Get-Date).AddDays(30)
        FriendlyName = "Gestaltwandler GW030 CNG Reference"
    }
    $cert = New-SelfSignedCertificate @params
    if (-not $cert.HasPrivateKey) { throw "GW-030 certificate has no private key" }

    $ecdsa = [System.Security.Cryptography.X509Certificates.ECDsaCertificateExtensions]::GetECDsaPrivateKey($cert)
    if ($null -eq $ecdsa) { throw "GW-030 certificate private ECDSA key unavailable" }
    if (-not ($ecdsa -is [System.Security.Cryptography.ECDsaCng])) {
        throw "GW-030 certificate is not backed by ECDsaCng"
    }
    $cngKey = $ecdsa.Key
    $exportAttemptSucceeded = $false
    try {
        $null = $ecdsa.ExportParameters($true)
        $exportAttemptSucceeded = $true
    } catch {
        $exportAttemptSucceeded = $false
    }

    $preflight = [ordered]@{
        schema = "gestaltwandler.gw030_windows_cng_preflight.v1"
        certificate_store = "CurrentUser/My"
        certificate_thumbprint = $cert.Thumbprint
        certificate_subject = $cert.Subject
        certificate_der_b64 = [Convert]::ToBase64String($cert.RawData)
        ksp_name = $cngKey.Provider.Provider
        key_name = $cngKey.KeyName
        dotnet_algorithm = $cngKey.Algorithm.Algorithm
        dotnet_algorithm_group = $cngKey.AlgorithmGroup.AlgorithmGroup
        dotnet_export_policy = $cngKey.ExportPolicy.ToString()
        dotnet_key_usage = $cngKey.KeyUsage.ToString()
        dotnet_private_export_attempt_succeeded = $exportAttemptSucceeded
        expected_frozen_workstation_hardware_identity = $ExpectedHardwareIdentity
        tpm_provider_claimed = $false
    }
    $PreflightPath = Join-Path $OutputRoot "windows_cng_preflight.json"
    $preflight | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 $PreflightPath

    $BindingPath = Join-Path $DataDir "provisioned_binding.json"
    & python -m gestaltwandler.windows_cng_probe --preflight $PreflightPath --output $BindingPath
    if ($LASTEXITCODE -ne 0) { throw "GW-030 NCrypt probe failed" }

    $RuntimePath = Join-Path $OutputRoot "windows_cng_runtime.json"
    $ValidationPath = Join-Path $OutputRoot "windows_cng_gate_validation.json"
    & python -m gestaltwandler.windows_cng_provider_cli `
        --project-root $ProjectRoot `
        --mode windows_cng `
        --output $RuntimePath `
        --validation-output $ValidationPath `
        --no-process-observation
    if ($LASTEXITCODE -ne 0) { throw "GW-030 Windows CNG runtime gate failed" }

    $validation = Get-Content $ValidationPath -Raw | ConvertFrom-Json
    if (-not $validation.valid) { throw "GW-030 Windows CNG validation returned valid=false" }
    if (-not $validation.non_exportable_policy_observed) { throw "GW-030 non-exportable policy not observed" }
    if ($validation.private_export_attempt_succeeded) { throw "GW-030 private export unexpectedly succeeded" }
    if (-not $validation.os_protected_private_key_verified) { throw "GW-030 OS-protected key handle not verified" }
    if ($validation.ksp_name -ne $KspName) { throw "GW-030 unexpected KSP" }

    Copy-Item $BindingPath (Join-Path $OutputRoot "provisioned_binding.json") -Force
    Copy-Item (Join-Path $ProjectRoot "config\windows_cng\policy.yaml") (Join-Path $OutputRoot "policy.yaml") -Force

    try { Stop-Transcript | Out-Null } catch {}
    $ReturnZip = Join-Path $OutputRoot "GW030_WINDOWS_CNG_RETURN.zip"
    if (Test-Path $ReturnZip) { Remove-Item $ReturnZip -Force }
    $files = @(
        (Join-Path $OutputRoot "windows_cng_preflight.json"),
        (Join-Path $OutputRoot "current_hardware_preflight.json"),
        (Join-Path $OutputRoot "provisioned_binding.json"),
        (Join-Path $OutputRoot "windows_cng_runtime.json"),
        (Join-Path $OutputRoot "windows_cng_gate_validation.json"),
        (Join-Path $OutputRoot "policy.yaml"),
        $Log
    )
    Compress-Archive -Path $files -DestinationPath $ReturnZip -Force

    Write-Host ""
    Write-Host "GW030_WINDOWS_CNG_GATE_COMPLETE"
    Write-Host "KSP: $($validation.ksp_name)"
    Write-Host "Certificate Store: $($validation.certificate_store)"
    Write-Host "Certificate Thumbprint: $($validation.certificate_thumbprint)"
    Write-Host "Public Key SHA-256: $($validation.public_key_sha256)"
    Write-Host "Non-exportable Policy: $($validation.non_exportable_policy_observed)"
    Write-Host "Private Export Attempt Succeeded: $($validation.private_export_attempt_succeeded)"
    Write-Host "OS-protected Key Handle Verified: $($validation.os_protected_private_key_verified)"
    Write-Host "TPM Backing Claimed: $($validation.tpm_backing_claimed)"
    Write-Host "Hardware Attestation Claimed: $($validation.hardware_attestation_claimed)"
    Write-Host "Dual Authorization Count: $($validation.dual_authorization_count)"
    Write-Host "Structural Fingerprint: $($validation.structural_fingerprint)"
    Write-Host ""
    Write-Host "UPLOAD THIS FILE BACK TO CHAT:"
    Write-Host $ReturnZip
}
finally {
    try { Stop-Transcript | Out-Null } catch {}
}
