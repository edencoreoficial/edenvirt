<#
Gera o instalador do EdenVirt para Windows 10 e 11 (x64).
Rode em um PowerShell comum (NAO como administrador), a partir da raiz do repositório:
    powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1

Requisitos: Python 3.11 ou mais novo (python.org ou winget) e Inno Setup 6
(winget install --id JRSoftware.InnoSetup -e). O restante é instalado em um ambiente
virtual local (build\windows\venv), sem tocar no Python do sistema.

Segurança por Design: não precisa de privilégios; só escreve em build\ e dist\; as
dependências vêm de requirements-windows.txt com versões fixas; o firmware é conferido
por SHA-256 contra packaging\windows\firmware\SHA256SUMS antes de empacotar.
#>
$ErrorActionPreference = "Stop"

$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $root

$id = [Security.Principal.WindowsIdentity]::GetCurrent()
if (([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Rode em um PowerShell comum, nao como administrador."
}

$version = (Select-String -Path "pyproject.toml" -Pattern '^version = "(.+)"').Matches[0].Groups[1].Value
Write-Host "EdenVirt $version"

# Firmware: confere o par e as somas.
$fw = Join-Path $root "packaging\windows\firmware"
$sums = Join-Path $fw "SHA256SUMS"
if (-not (Test-Path $sums)) { throw "Falta $sums (veja packaging\windows\firmware\README.md)." }
foreach ($line in Get-Content $sums) {
    if ($line.Trim() -eq "") { continue }
    $expected, $name = $line -split "\s+", 2
    $file = Join-Path $fw $name.Trim().TrimStart("*")
    if (-not (Test-Path $file)) { throw "Firmware ausente: $file" }
    $actual = (Get-FileHash $file -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $expected.ToLower()) { throw "SHA-256 diferente em $file" }
}

$work = Join-Path $root "build\windows"
$venv = Join-Path $work "venv"
if (-not (Test-Path $venv)) { python -m venv $venv }
$py = Join-Path $venv "Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r packaging\windows\requirements-windows.txt
& $py -m pip install --no-deps .

$dist = Join-Path $work "dist"
Remove-Item -Recurse -Force $dist, (Join-Path $work "work") -ErrorAction SilentlyContinue
& $py -m PyInstaller --noconfirm --distpath $dist --workpath (Join-Path $work "work") packaging\windows\edenvirt.spec

$iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
if (-not $iscc) { $iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" }
if (-not (Test-Path $iscc)) { throw "Inno Setup nao encontrado. Instale: winget install --id JRSoftware.InnoSetup -e" }
New-Item -ItemType Directory -Force dist | Out-Null
& $iscc "/DAppVersion=$version" packaging\windows\installer.iss

$setup = Join-Path $root "dist\EdenVirt-$version-setup.exe"
$hash = (Get-FileHash $setup -Algorithm SHA256).Hash.ToLower()
"$hash  EdenVirt-$version-setup.exe" | Set-Content -Encoding ascii (Join-Path $root "dist\SHA256SUMS-windows")
Write-Host "Pronto: $setup"
Write-Host "SHA-256: $hash"
