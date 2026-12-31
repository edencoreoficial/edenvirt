# Diagnostico da ponte no Windows: monta a ponte duas vezes, captura os pacotes DHCP de cada
# componente de rede (pktmon) e desfaz tudo.
#   Rodada 1: como esta.
#   Rodada 2: sem os filtros do VirtualBox/VMware e sem calculo de checksum pela placa; se o
#             DHCP falhar, poe um IP fixo temporario na ponte e testa o roteador.
#
# A INTERNET DESTE COMPUTADOR CAI POR ATE 3 MINUTOS. Nao aperte Ctrl+C: espere o
# 'Resultado salvo'. Feche downloads e reunioes antes.
# Rode em um PowerShell como administrador, sentado na maquina (nunca por acesso remoto).
# Grava em Documentos: edenvirt-diagnostico-ponte.txt e edenvirt-ponte-rodada*.txt. Eles
# contem enderecos da sua rede local: confira antes de compartilhar.
# Remove os filtros do pktmon que ja existirem.
#requires -RunAsAdministrator
$ErrorActionPreference = 'Continue'
$filters = 'oracle_VBoxNetLwf', 'vmware_bridge'
$log = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'edenvirt-diagnostico-ponte.txt'

$card = Get-NetIPConfiguration |
    Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.HardwareInterface } |
    Select-Object -First 1
if (-not $card) { throw 'Nenhuma placa fisica com gateway. Conecte o cabo e tente de novo.' }
if ($card.NetAdapter.MediaType -ne '802.3') { throw 'A placa com internet nao e cabeada.' }
$tap = Get-NetAdapter -Name 'EdenVirtTap' -ErrorAction SilentlyContinue
if (-not $tap) { throw 'Adaptador EdenVirtTap nao encontrado.' }
$guidRe = '\{[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}'
if ((netsh bridge list | Out-String) -match $guidRe) {
    throw 'Ja existe uma ponte neste computador. Remova antes; este script nao mexe nela.'
}
$cardName = $card.InterfaceAlias
$cardGuid = $card.NetAdapter.InterfaceGuid

function Write-State([string]$title) {
    "=== $title ($(Get-Date -Format T))"
    netsh bridge list
    netsh bridge show adapter
    Get-NetAdapter |
        Format-Table Name, InterfaceDescription, Status, MacAddress, InterfaceGuid -AutoSize |
        Out-String -Width 200
    Get-NetIPConfiguration | Format-Table InterfaceAlias,
        @{ n = 'IPv4'; e = { $_.IPv4Address.IPAddress } },
        @{ n = 'Gateway'; e = { $_.IPv4DefaultGateway.NextHop } } -AutoSize | Out-String -Width 200
}

# A ponte e reconhecida pelo GUID que o netsh informa, nao pelo nome do adaptador.
function Get-BridgeState {
    $guid = $null
    foreach ($line in (netsh bridge list)) { if ($line -match $guidRe) { $guid = $Matches[0] } }
    if (-not $guid) { return @{ Text = 'netsh nao mostra ponte'; Ok = $false } }
    $nic = Get-NetAdapter -IncludeHidden | Where-Object { $_.InterfaceGuid -eq $guid } |
        Select-Object -First 1
    if (-not $nic) { return @{ Text = "ponte $guid sem adaptador"; Ok = $false } }
    $ip = @(Get-NetIPAddress -InterfaceIndex $nic.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        ForEach-Object { $_.IPAddress }) -join ','
    $gw = @(Get-NetRoute -InterfaceIndex $nic.ifIndex -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue |
        ForEach-Object { $_.NextHop }) -join ','
    $text = "status=$($nic.Status) mac=$($nic.MacAddress) ipv4=$ip gateway=$gw"
    return @{ Text = $text; Ok = [bool]($gw -and $ip -and $ip -notlike '169.254.*') }
}

function Get-BridgeNic {
    foreach ($line in (netsh bridge list)) {
        if ($line -match $guidRe) {
            $guid = $Matches[0]
            return Get-NetAdapter -IncludeHidden | Where-Object { $_.InterfaceGuid -eq $guid } |
                Select-Object -First 1
        }
    }
}

function Disable-Filters([string]$name) {
    foreach ($id in $filters) {
        Disable-NetAdapterBinding -Name $name -ComponentID $id -ErrorAction SilentlyContinue
    }
}

# Com IP fixo: se o roteador responder, a ponte trafega e o problema esta so no DHCP.
function Test-Static {
    $nic = Get-BridgeNic
    if (-not $nic) { return 'IP fixo: sem adaptador da ponte' }
    try {
        Set-NetIPInterface -InterfaceIndex $nic.ifIndex -AddressFamily IPv4 -Dhcp Disabled -ErrorAction Stop
        New-NetIPAddress -InterfaceIndex $nic.ifIndex -IPAddress $address -PrefixLength $prefix `
            -DefaultGateway $gateway -ErrorAction Stop | Out-Null
    } catch { return "IP fixo: nao foi aplicado ($($_.Exception.Message))" }
    Start-Sleep -Seconds 8
    $ping = Test-Connection -ComputerName $gateway -Count 4 -Quiet
    # o roteador pode ignorar ping: o MAC na tabela ARP tambem prova que ele respondeu
    $arp = Get-NetNeighbor -InterfaceIndex $nic.ifIndex -IPAddress $gateway -ErrorAction SilentlyContinue |
        Where-Object { $_.LinkLayerAddress -notmatch '^(00-){5}00$' -and $_.State -ne 'Unreachable' }
    return "IP fixo: ping=$ping arp=$([bool]$arp)"
}

function Test-Bridge([string]$title, [string]$capture, [bool]$tweak) {
    Write-State "$title : antes"
    pktmon filter remove
    pktmon filter add DHCP -p 67
    pktmon start --capture --pkt-size 0 --file-name "$capture.etl"
    netsh bridge create $cardGuid $tap.InterfaceGuid
    if ($tweak) {
        Start-Sleep -Seconds 5
        $nic = Get-BridgeNic
        if ($nic) { Disable-Filters $nic.Name }
    }
    $result = 'DHCP falhou'
    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ($clock.Elapsed.TotalSeconds -lt 45) {
        Start-Sleep -Seconds 5
        $state = Get-BridgeState
        $seconds = [int]$clock.Elapsed.TotalSeconds
        "$title : $seconds s de 45 (espere, nao aperte Ctrl+C) | $($state.Text)"
        if ($state.Ok) { $result = "DHCP OK em $seconds s"; break }
    }
    Write-State "$title : com a ponte"
    pktmon counters
    pktmon stop
    pktmon etl2txt "$capture.etl" --out "$capture.txt"
    if ($tweak -and $result -eq 'DHCP falhou') { $result = "$result; $(Test-Static)" }
    "RESULTADO $title : $result"
    Remove-Bridge
}

function Remove-Bridge {
    foreach ($line in (netsh bridge list)) {
        if ($line -match $guidRe) { netsh bridge destroy $Matches[0] }
    }
    for ($i = 1; $i -le 30; $i++) {
        if ((Get-NetIPConfiguration -InterfaceAlias $cardName).IPv4DefaultGateway) { return }
        Start-Sleep -Seconds 2
    }
    "AVISO: a placa '$cardName' ainda nao voltou."
}

$enabled = @(Get-NetAdapterBinding -Name $cardName |
    Where-Object { $_.Enabled -and $filters -contains $_.ComponentID } |
    ForEach-Object { $_.ComponentID })

$docs = [Environment]::GetFolderPath('MyDocuments')
$address = $card.IPv4Address[0].IPAddress
$prefix = $card.IPv4Address[0].PrefixLength
$gateway = $card.IPv4DefaultGateway[0].NextHop
$offload = @()
Start-Transcript -Path $log -Force | Out-Null
try {
    "Placa: $cardName $cardGuid | filtros de terceiros ativos: $($enabled -join ', ')"
    Test-Bridge 'Rodada 1 (como esta)' (Join-Path $docs 'edenvirt-ponte-rodada1') $false | Out-Host
    Disable-Filters $cardName
    $offload = @(Get-NetAdapterAdvancedProperty -Name $cardName |
        Where-Object { $_.RegistryKeyword -like '*ChecksumOffload*' -and $_.RegistryValue -ne '0' })
    foreach ($item in $offload) {
        Set-NetAdapterAdvancedProperty -Name $cardName -RegistryKeyword $item.RegistryKeyword -RegistryValue 0
    }
    Start-Sleep -Seconds 10
    Test-Bridge 'Rodada 2 (sem filtros e sem checksum na placa)' (Join-Path $docs 'edenvirt-ponte-rodada2') $true | Out-Host
}
finally {
    pktmon stop 2>&1 | Out-Null
    pktmon filter remove | Out-Null
    Remove-Bridge | Out-Host
    foreach ($item in $offload) {
        Set-NetAdapterAdvancedProperty -Name $cardName -RegistryKeyword $item.RegistryKeyword `
            -RegistryValue $item.RegistryValue
    }
    foreach ($id in $enabled) { Enable-NetAdapterBinding -Name $cardName -ComponentID $id }
    Write-State 'Final (restaurado)' | Out-Host
    Stop-Transcript | Out-Null
    Select-String -Path $log -Pattern '^RESULTADO' | ForEach-Object { $_.Line }
    "Resultado salvo em $log"
}
