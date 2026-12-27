param(
    [Parameter(Mandatory=$true)][string]$BackupFile,
    [string]$Container = "careeros-postgres",
    [string]$User = "careeros",
    [Parameter(Mandatory=$true)][string]$TargetDatabase,
    [switch]$ConfirmRestore
)

$ErrorActionPreference = "Stop"
if (-not (Test-Path $BackupFile)) { throw "Backup file not found: $BackupFile" }
if (-not $ConfirmRestore) {
    throw "Refusing to restore without explicit -ConfirmRestore switch (target: $TargetDatabase)."
}

$ChecksumFile = "${BackupFile}.sha256"
if (Test-Path $ChecksumFile) {
    $Expected = ((Get-Content $ChecksumFile) -split "\s+")[0].ToUpper()
    $Actual = (Get-FileHash -Path $BackupFile -Algorithm SHA256).Hash.ToUpper()
    if ($Expected -ne $Actual) { throw "Checksum mismatch! expected=$Expected actual=$Actual" }
    Write-Host "[CAREEROS] SHA-256 checksum verified."
}

Write-Host "[CAREEROS] Restoring $BackupFile into database '$TargetDatabase' in container '$Container'..."
docker cp $BackupFile "${Container}:/tmp/careeros_restore.dump"
if ($LASTEXITCODE -ne 0) { throw "docker cp into container failed" }

try {
    docker exec $Container pg_restore -U $User -d $TargetDatabase --no-owner --no-acl "/tmp/careeros_restore.dump"
    if ($LASTEXITCODE -ne 0) { throw "pg_restore failed for target database $TargetDatabase" }
    Write-Host "[CAREEROS] Restore completed cleanly into $TargetDatabase."
} finally {
    docker exec $Container rm -f "/tmp/careeros_restore.dump" | Out-Null
}

