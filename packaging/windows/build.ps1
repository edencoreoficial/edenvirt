<#
Gera o instalador do EdenVirt para Windows 10 e 11 (x64).
Rode em um PowerShell comum (NAO como administrador), a partir da raiz do repositório:
    powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1

O modo ponte no Windows ainda não funciona de forma confiável e fica fora do instalador.
Para desenvolvimento, em máquina de teste: acrescente -PonteExperimental.

Requisitos: Python 3.11 ou mais novo (python.org ou winget) e Inno Setup 6
(winget install --id JRSoftware.InnoSetup -e). O restante é instalado em um ambiente
virtual local (build\windows\venv), sem tocar no Python do sistema.

Segurança por Design: não precisa de privilégios; só escreve em build\ e dist\; as
dependências vêm de requirements-windows.txt com versões fixas; o firmware é conferido
por SHA-256 contra packaging\windows\firmware\SHA256SUMS antes de empacotar.
#>
param([switch]$PonteExperimental)
$ErrorActionPreference = "Stop"

$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $root

# Os runners Windows hospedados pelo GitHub rodam como administrador e são descartados ao
# fim do job. Só neles a trava é dispensada; em máquina própria ela continua valendo.
$hosted = $env:GITHUB_ACTIONS -eq "true" -and $env:RUNNER_ENVIRONMENT -eq "github-hosted"
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$admin = ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($admin -and -not $hosted) {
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

if ($PonteExperimental) {
    # Driver TAP oficial (GPLv2), usado pelo modo ponte: baixa e confere o SHA-256.
    $tapUrl = "https://github.com/OpenVPN/tap-windows6/releases/download/9.27.0/dist.win10.zip"
    $tapSha = "36e2609b7ceefedcb978ce5c48caf9e0e5af83423717c4e2e3c1d7ebca8f62a5"
    $tapZip = Join-Path $work "tap-windows6-9.27.0.zip"
    if (-not (Test-Path $tapZip)) { Invoke-WebRequest -UseBasicParsing $tapUrl -OutFile $tapZip }
    if ((Get-FileHash $tapZip -Algorithm SHA256).Hash.ToLower() -ne $tapSha) {
        Remove-Item -Force $tapZip
        throw "SHA-256 diferente no driver TAP baixado. Rode de novo."
    }
    $tapTemp = Join-Path $work "tap"
    Remove-Item -Recurse -Force $tapTemp -ErrorAction SilentlyContinue
    Expand-Archive -Path $tapZip -DestinationPath $tapTemp
    $tapDest = Join-Path $dist "edenvirt\tap"
    New-Item -ItemType Directory -Force $tapDest | Out-Null
    foreach ($name in "OemVista.inf", "tap0901.cat", "tap0901.sys", "devcon.exe") {
        Copy-Item (Join-Path $tapTemp "dist.win10\amd64\$name") $tapDest
    }
    Copy-Item packaging\windows\tap\COPYING, packaging\windows\tap\COPYRIGHT.GPL, packaging\windows\tap\README.md $tapDest
    # Código-fonte do driver: anexe este arquivo à release (exigência da GPLv2).
    New-Item -ItemType Directory -Force dist | Out-Null
    $tapSource = Join-Path $root "dist\tap-windows6-9.27.0-source.tar.gz"
    if (-not (Test-Path $tapSource)) {
        Invoke-WebRequest -UseBasicParsing "https://github.com/OpenVPN/tap-windows6/archive/refs/tags/9.27.0.tar.gz" -OutFile $tapSource
    }
} else {
    # Sem o configurador o EdenVirt não oferece a ponte.
    Remove-Item -Force (Join-Path $dist "edenvirt\edenvirt-bridge.exe")
}

$iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
if (-not $iscc) { $iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" }
if (-not (Test-Path $iscc)) { $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" }
if (-not (Test-Path $iscc)) { throw "Inno Setup nao encontrado. Instale: winget install --id JRSoftware.InnoSetup -e" }
New-Item -ItemType Directory -Force dist | Out-Null
$options = @("/DAppVersion=$version")
if ($PonteExperimental) { $options += "/DWithBridge=1" }
& $iscc @options packaging\windows\installer.iss

$setup = Join-Path $root "dist\EdenVirt-$version-setup.exe"
$hash = (Get-FileHash $setup -Algorithm SHA256).Hash.ToLower()
"$hash  EdenVirt-$version-setup.exe" | Set-Content -Encoding ascii (Join-Path $root "dist\SHA256SUMS-windows")
Write-Host "Pronto: $setup"
Write-Host "SHA-256: $hash"
