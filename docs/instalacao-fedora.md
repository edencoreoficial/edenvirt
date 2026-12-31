# Instalação no Fedora

A partir da 1.6.0, para Fedora 44 e 45. Testado em VM no Fedora 45; o 44 **ainda não foi testado
em VM** (passou só na verificação automática do GitHub Actions).
RHEL, AlmaLinux e Rocky não são suportados nesta versão.

## Opção 1: pacote (recomendada)

Baixe o `.rpm` da sua versão do Fedora e o `SHA256SUMS-fedora44` ou `SHA256SUMS-fedora45`.
Confira e só continue se a resposta for `OK`, porque o pacote não é assinado:

```bash
sha256sum -c SHA256SUMS-fedora45
```

```bash
sudo dnf install ./edenvirt-*.fc45.noarch.rpm
```

As dependências, inclusive a interface gráfica, são instaladas pelo `dnf`. O aviso
"ignorada a verificação de OpenPGP" é esperado, porque o pacote não é assinado.

## Remover

Remova antes as redes que você criou, porque desinstalar não as desfaz. Ponte: na interface,
selecione a VM, **Ponte**, **Remover ponte**. Host-only (troque NOME):

```bash
sudo edenvirt-net hostonly delete NOME
```

```bash
sudo dnf remove edenvirt
```

As VMs (`~/.local/share/edenvirt`), as configurações (`~/.config/edenvirt`) e o registro de
redes (`/etc/edenvirt/net.conf`) ficam. Se o pacote já foi removido e sobrou uma interface de
rede, ela some ao reiniciar o computador.

## Opção 2: install.sh (só para o seu usuário)

```bash
./install.sh --gui --net
```

Não misture o `install.sh` com o pacote na mesma máquina.

## SELinux e firewalld

O EdenVirt não desliga nem altera o SELinux e o firewalld, e você também não precisa. Se
algo falhar, envie a saída deste comando em uma issue:

```bash
sudo ausearch -m avc -ts recent
```

## Solução de problemas

**Sintoma:** `firmware UEFI (OVMF) não encontrado`.
**Causa raiz:** falta o pacote `edk2-ovmf`.
**Ação corretiva:** `sudo dnf install edk2-ovmf`.
**Prevenção:** instalar pelo `.rpm`, que já traz a dependência.

**Sintoma:** VM em ponte sem IP, com o Fedora rodando dentro de uma VM de lab.
**Causa raiz:** a placa virtual descarta quadros endereçados ao MAC da VM.
**Ação corretiva:** modo promíscuo liberado na placa virtual da VM de lab e, no Fedora,
`sudo ip link set PLACA promisc on`.
**Prevenção:** só em laboratório; desfazer com `promisc off`.
