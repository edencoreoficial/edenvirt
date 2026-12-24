# Roteiro de teste da 1.4.0 (modo ponte no Linux)

Só publique a release com todos os itens marcados. Anote a saída do que falhar.

## Linux (VM de lab Debian com KVM)

Preparação no computador que roda o VirtualBox, com a VM de lab desligada:

```powershell
& "$env:ProgramFiles\Oracle\VirtualBox\VBoxManage.exe" modifyvm "edenvirt" --nic-promisc1 allow-all
```

- [ ] `packaging/build-deb.sh` gera o pacote
- [ ] `sudo apt install ./dist/edenvirt_1.4.0_all.deb` instala
- [ ] Nova VM com rede **Ponte** e um ISO; a janela "Ponte" abre
- [ ] **Ativar ponte** pede a senha de administrador e conclui
- [ ] Cancelar a senha mostra "a autorização foi cancelada ou recusada" e nada muda
- [ ] A VM liga e recebe IP da sua rede (`ip -br a` dentro dela)
- [ ] Outro equipamento da rede faz ping na VM
- [ ] Depois de `sudo reboot`, `systemctl status edenvirt-net.service` sem falha e a VM liga
- [ ] **Remover ponte** apaga a interface (`ip -br link` sem nome começando com `ev`)
- [ ] Sem agente gráfico (XFCE, `pkill -f polkit-mate`), a janela explica o que instalar
- [ ] Apagar uma VM em ponte pela janela oferece remover a ponte
- [ ] VM em NAT continua funcionando como antes

## Windows (fica para a próxima versão com instalador; a 1.4.0 publica só o `.deb`)

- [ ] `packaging\windows\build.ps1` gera o instalador, sem `dist\tap-windows6` novo
- [ ] Atualização "para todos os usuários" apaga `edenvirt-bridge.exe` e a pasta `tap`
- [ ] Não há botão **Ponte** nem a opção **Ponte** em **Nova VM** e **Editar**
- [ ] VM que estava em ponte não liga e a mensagem manda mudar para NAT
- [ ] VM em NAT liga e acessa a internet
