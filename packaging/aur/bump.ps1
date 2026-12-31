param(
  [Parameter(Mandatory = $true)][string]$Version,
  [string]$Sha256,
  [switch]$DryRun
)
# Actualiza pkgver y la suma del .deb en PKGBUILD y .SRCINFO.
#   .\bump.ps1 -Version 0.10.13
# La suma se pide a la API de GitHub (usa la credencial de git); si no hay red,
# pásala a mano con -Sha256.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$pkgbuildPath = Join-Path $root "streamrecorder-bin\PKGBUILD"
$srcinfoPath = Join-Path $root "streamrecorder-bin\.SRCINFO"

if (-not $Sha256) {
  $cred = ("protocol=https`nhost=github.com`n`n" | git credential fill) -split "`n"
  $token = ($cred | Where-Object { $_ -like "password=*" }) -replace "^password=", ""
  if (-not $token) { throw "No GitHub token; pass -Sha256 manually." }
  $h = @{ Authorization = "Bearer $token"; Accept = "application/vnd.github+json"; "User-Agent" = "StreamRecorder" }
  $all = Invoke-RestMethod "https://api.github.com/repos/StreamRecorderApp/StreamRecorder/releases?per_page=50" -Headers $h
  $rel = $all | Where-Object { $_.tag_name -eq $Version } | Select-Object -First 1
  if (-not $rel) { throw "Release $Version not found (is it still a draft without a tag?)" }
  $asset = $rel.assets | Where-Object { $_.name -eq "StreamRecorder_${Version}_amd64.deb" }
  if (-not $asset) { throw "Release $Version has no StreamRecorder_${Version}_amd64.deb" }
  $Sha256 = ($asset.digest -replace "^sha256:", "")
}

if ($Sha256 -notmatch "^[0-9a-f]{64}$") { throw "Invalid sha256: $Sha256" }

# Arch no admite guiones en pkgver; la etiqueta real del release va en _tag (PKGBUILD)
# y en la URL de source_x86_64 (.SRCINFO).
$newPkgver = $Version -replace "-", "."

function Update-Pkgbuild([string]$Path, [string]$OldPkgver, [string]$OldTag, [string]$OldSum) {
  $text = Get-Content $Path -Raw
  $next = $text.Replace("pkgver=$OldPkgver", "pkgver=$newPkgver").Replace("_tag=$OldTag", "_tag=$Version")
  $next = $next.Replace($OldTag, $Version)
  $next = $next -replace "sha256sums_x86_64=\('?[0-9a-f]{64}'?\)", "sha256sums_x86_64=('$Sha256')"
  return $next
}

function Update-Srcinfo([string]$Path, [string]$OldPkgver, [string]$OldTag, [string]$OldSum) {
  $text = Get-Content $Path -Raw
  $next = $text.Replace("pkgver = $OldPkgver", "pkgver = $newPkgver").Replace($OldTag, $Version)
  $next = $next -replace "sha256sums_x86_64 = [0-9a-f]{64}", "sha256sums_x86_64 = $Sha256"
  return $next
}

$pkgbuild = Get-Content $pkgbuildPath -Raw
$oldPkgver = ([regex]::Match($pkgbuild, "pkgver=([^\r\n]+)")).Groups[1].Value
$oldTag = ([regex]::Match($pkgbuild, "_tag=([^\r\n]+)")).Groups[1].Value
$oldSum = ([regex]::Match($pkgbuild, "sha256sums_x86_64=\('([0-9a-f]{64})'\)")).Groups[1].Value
if (-not $oldPkgver) { throw "pkgver not found in PKGBUILD" }
if (-not $oldTag) { throw "_tag not found in PKGBUILD" }

"$oldTag ($oldPkgver) -> $Version ($newPkgver)"
"sha256 $oldSum -> $Sha256"

$newPkgbuild = Update-Pkgbuild $pkgbuildPath $oldPkgver $oldTag $oldSum
$newSrcinfo = Update-Srcinfo $srcinfoPath $oldPkgver $oldTag $oldSum

if ($DryRun) {
  "--- PKGBUILD (dry run) ---"
  $newPkgbuild
  exit 0
}

Set-Content -Path $pkgbuildPath -Value $newPkgbuild -NoNewline
Set-Content -Path $srcinfoPath -Value $newSrcinfo -NoNewline
"Updated $pkgbuildPath and $srcinfoPath"
