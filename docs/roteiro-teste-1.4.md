# Roteiro de teste da 1.4.0 (modo ponte)

Só publique a release com todos os itens marcados. Anote a saída do que falhar.

## Linux (VM de lab Debian com KVM)

Preparação no computador que roda o VirtualBox, com a VM de lab desligada:

```powershell
& "$env:ProgramFiles\Oracle\VirtualBox\VBoxManage.exe" modifyvm "edenvirt" --nic-promisc1 allow-all
```

- [ ] `packaging/build-deb.sh` gera o pacote
- [ ] `sudo apt install ./dist/edenvirt_1.4.0~dev0_all.deb` instala
- [ ] Nova VM com rede **Ponte** e um ISO; a janela "Ponte" abre
- [ ] **Ativar ponte** pede a senha de administrador e conclui
- [ ] Cancelar a senha mostra "a autorização foi cancelada ou recusada" e nada muda
- [ ] A VM liga e recebe IP da sua rede (`ip -br a` dentro dela)
- [ ] Outro equipamento da rede faz ping na VM
- [ ] Depois de `sudo reboot`, `sudo edenvirt-net bridged list` mostra a ponte e a VM liga
- [ ] **Remover ponte** apaga a interface (`ip -br link` sem nome começando com `ev`)
- [ ] Apagar uma VM em ponte pela janela oferece remover a ponte
- [ ] VM em NAT continua funcionando como antes

## Windows (instalação para todos os usuários)

Antes: desinstale o EdenVirt atual (as VMs são mantidas) e, se você montou a Ponte de Rede à
mão nos testes, apague-a em "Conexões de Rede".

- [ ] `packaging\windows\build.ps1` gera o instalador
- [ ] O instalador pergunta "só para mim" ou "todos os usuários"
- [ ] "Todos os usuários" instala em `C:\Program Files\EdenVirt`
- [ ] Botão **Ponte** habilitado; **Configurar** pede o UAC uma vez
- [ ] Depois de Configurar, `ping -n 4 1.1.1.1` no computador responde; se a ponte não receber
      IP, ela é desfeita sozinha em cerca de um minuto, com aviso, e o `ping` volta
- [ ] Depois: `EdenVirtTap` e "Ponte de Rede" aparecem em "Conexões de Rede"
- [ ] A internet do computador continua funcionando
- [ ] A VM em ponte recebe IP da rede
- [ ] Duas VMs em ponte ao mesmo tempo (configurar 2) recebem IPs diferentes
- [ ] Terceira VM em ponte é recusada com a mensagem de adaptadores em uso
- [ ] **Desligar**: a VM não liga e a mensagem manda ligar a ponte; **Ligar** resolve
- [ ] Depois de reiniciar o computador, a VM em ponte liga e recebe IP
- [ ] **Remover ponte** apaga os adaptadores; OpenVPN, VMware e VirtualBox continuam intactos
- [ ] Desinstalar com a ponte configurada remove adaptadores e ponte
- [ ] "Só para mim": botão Ponte desabilitado, com a explicação ao passar o mouse

### Segurança (PowerShell comum, sem administrador)

Os dois comandos precisam falhar com "Acesso negado":

```powershell
Set-Content "C:\Program Files\EdenVirt\teste.txt" "x"
```

```powershell
Set-Content "C:\Program Files\EdenVirt\tap\OemVista.inf" "x"
```

Parâmetro inválido: aceite o UAC; o código impresso deve ser 2 e nada muda na rede.

```powershell
(Start-Process "C:\Program Files\EdenVirt\edenvirt-bridge.exe" -ArgumentList "status" -Verb RunAs -Wait -PassThru).ExitCode
```
