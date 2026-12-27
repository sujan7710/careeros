param(
    [string]$Container = "careeros-postgres",
    [string]$Database = "careeros",
    [string]$User = "careeros",
    [string]$BackupDir = "backups",
    [int]$RetentionDays = 14
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$OutFile = Join-Path $BackupDir "careeros_${Database}_${Timestamp}.dump"

Write-Host "[CAREEROS] Creating compressed pg_dump backup: $OutFile"
docker exec $Container pg_dump -U $User -d $Database -Fc --no-owner --no-acl -f "/tmp/careeros_backup.dump"
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed inside container $Container" }

docker cp "${Container}:/tmp/careeros_backup.dump" $OutFile
if ($LASTEXITCODE -ne 0) { throw "docker cp failed" }
docker exec $Container rm -f "/tmp/careeros_backup.dump" | Out-Null

$Size = (Get-Item $OutFile).Length
if ($Size -le 0) { throw "Backup file is empty: $OutFile" }

# SHA-256 checksum for integrity verification
$Hash = (Get-FileHash -Path $OutFile -Algorithm SHA256).Hash
Set-Content -Path "${OutFile}.sha256" -Value "$Hash  $(Split-Path $OutFile -Leaf)"

# Retention pruning
$Cutoff = (Get-Date).AddDays(-$RetentionDays)
Get-ChildItem -Path $BackupDir -Filter "careeros_${Database}_*.dump*" |
    Where-Object { $_.LastWriteTime -lt $Cutoff } |
    Remove-Item -Force

Write-Host "[CAREEROS] Backup OK ($Size bytes, SHA256=$Hash)"
Write-Output $OutFile

