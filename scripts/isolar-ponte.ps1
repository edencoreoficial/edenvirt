# Descobre qual ajuste faz a ponte receber DHCP. Cada rodada muda uma coisa so:
#   1: somente o calculo de checksum pela placa desligado
#   2: somente os filtros do VirtualBox/VMware desligados (na placa e na ponte)
#   3: nada mudado (controle: deve falhar)
# A internet cai por cerca de 3 minutos. Nao feche a janela antes de 'Resultado salvo'.
# Rode como administrador, sentado na maquina (nunca por acesso remoto).
# Se for interrompido, rode de novo com -Restaurar para devolver os ajustes da placa.
#requires -RunAsAdministrator
param(
    [switch]$Restaurar,
    [string]$Pasta = [Environment]::GetFolderPath('MyDocuments')
)
$ErrorActionPreference = 'Continue'
$filters = 'oracle_VBoxNetLwf', 'vmware_bridge'
$guidRe = '\{[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}'
$log = Join-Path $Pasta 'edenvirt-isolar-ponte.txt'
$stateFile = Join-Path $Pasta 'edenvirt-estado-placa.json'

function Get-BridgeGuid {
    foreach ($line in (netsh bridge list)) { if ($line -match $guidRe) { return $Matches[0] } }
}

function Get-BridgeNic {
    $guid = Get-BridgeGuid
    if ($guid) {
        Get-NetAdapter -IncludeHidden | Where-Object { $_.InterfaceGuid -eq $guid } |
            Select-Object -First 1
    }
}

function Wait-Card([string]$name) {
    for ($i = 0; $i -lt 30; $i++) {
        if ((Get-NetIPConfiguration -InterfaceAlias $name).IPv4DefaultGateway) { return $true }
        Start-Sleep -Seconds 2
    }
    "AVISO: a placa '$name' ainda nao voltou." | Out-Host
    return $false
}

# Devolve a placa ao que foi anotado antes do teste. So apaga o arquivo se conseguir.
function Restore-Card {
    if (-not (Test-Path $stateFile)) { return }
    $state = Get-Content $stateFile -Raw | ConvertFrom-Json
    $guid = Get-BridgeGuid
    if ($guid) { netsh bridge destroy $guid | Out-Host }
    $ok = $true
    try {
        foreach ($item in @($state.Offload)) {
            Set-NetAdapterAdvancedProperty -Name $state.Card -RegistryKeyword $item.Keyword `
                -RegistryValue $item.Value -ErrorAction Stop
        }
        foreach ($id in @($state.Filters)) {
            Enable-NetAdapterBinding -Name $state.Card -ComponentID $id -ErrorAction Stop
        }
    }
    catch { $ok = $false; "ERRO ao restaurar: $($_.Exception.Message)" | Out-Host }
    if ($ok) { Remove-Item $stateFile }
}

function Test-Round([string]$title, [bool]$noOffload, [bool]$noFilters) {
    Restore-Card
    if (Test-Path $stateFile) { throw 'Nao consegui restaurar a placa; parei aqui.' }
    $offload = @(Get-NetAdapterAdvancedProperty -Name $cardName |
        Where-Object { $_.RegistryKeyword -like '*ChecksumOffload*' } |
        ForEach-Object { @{ Keyword = $_.RegistryKeyword; Value = [string]$_.RegistryValue[0] } })
    $enabled = @(Get-NetAdapterBinding -Name $cardName |
        Where-Object { $_.Enabled -and $filters -contains $_.ComponentID } |
        ForEach-Object { $_.ComponentID })
    # anota antes de mexer, para -Restaurar funcionar mesmo se a janela for fechada
    @{ Card = $cardName; Offload = $offload; Filters = $enabled } |
        ConvertTo-Json -Depth 4 | Set-Content $stateFile

    if ($noOffload) {
        foreach ($item in $offload) {
            Set-NetAdapterAdvancedProperty -Name $cardName -RegistryKeyword $item.Keyword -RegistryValue '0'
        }
    }
    if ($noFilters) {
        foreach ($id in $enabled) { Disable-NetAdapterBinding -Name $cardName -ComponentID $id }
    }
    Start-Sleep -Seconds 5
    if (-not (Wait-Card $cardName)) { throw 'A placa sem a ponte ficou sem rede; parei aqui.' }

    netsh bridge create $cardGuid $tap.InterfaceGuid | Out-Host
    if ($noFilters) {
        Start-Sleep -Seconds 5
        $nic = Get-BridgeNic
        if ($nic) {
            foreach ($id in $filters) {
                Disable-NetAdapterBinding -Name $nic.Name -ComponentID $id -ErrorAction SilentlyContinue
            }
        }
    }
    $result = 'DHCP falhou'
    for ($seconds = 5; $seconds -le 30; $seconds += 5) {
        Start-Sleep -Seconds 5
        $nic = Get-BridgeNic
        $ip = ''
        $gw = ''
        if ($nic) {
            $ip = @(Get-NetIPAddress -InterfaceIndex $nic.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
                ForEach-Object { $_.IPAddress }) -join ','
            $gw = @(Get-NetRoute -InterfaceIndex $nic.ifIndex -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue |
                ForEach-Object { $_.NextHop }) -join ','
        }
        "$title : $seconds s de 30 | ipv4=$ip gateway=$gw" | Out-Host
        if ($gw -and $ip -and $ip -notlike '169.254.*') { $result = "DHCP OK em $seconds s"; break }
    }
    "RESULTADO $title : $result" | Out-Host
    Restore-Card
    Wait-Card $cardName | Out-Null
}

if ($Restaurar) {
    Restore-Card
    if (Test-Path $stateFile) { 'Nao foi possivel restaurar tudo.' } else { 'Placa restaurada.' }
    return
}

# uma execucao anterior interrompida pode ter deixado ajustes para tras
Restore-Card
$card = Get-NetIPConfiguration |
    Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.HardwareInterface } |
    Select-Object -First 1
if (-not $card) { throw 'Nenhuma placa fisica com gateway. Conecte o cabo e tente de novo.' }
if ($card.NetAdapter.MediaType -ne '802.3') { throw 'A placa com internet nao e cabeada.' }
$tap = Get-NetAdapter -Name 'EdenVirtTap' -ErrorAction SilentlyContinue
if (-not $tap) { throw 'Adaptador EdenVirtTap nao encontrado.' }
if (Get-BridgeGuid) { throw 'Ja existe uma ponte. Remova antes; este script nao mexe nela.' }
$cardName = $card.InterfaceAlias
$cardGuid = $card.NetAdapter.InterfaceGuid

Start-Transcript -Path $log -Force | Out-Null
try {
    Test-Round 'Rodada 1 (so sem checksum)' $true $false
    Test-Round 'Rodada 2 (so sem filtros)' $false $true
    Test-Round 'Rodada 3 (controle, nada mudado)' $false $false
}
finally {
    Restore-Card
    Stop-Transcript | Out-Null
    Select-String -Path $log -Pattern '^RESULTADO' | ForEach-Object { $_.Line }
    "Resultado salvo em $log"
}
