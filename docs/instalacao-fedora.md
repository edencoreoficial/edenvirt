# Instalação no Fedora

Em desenvolvimento (1.6.0). Para Fedora 44 e 45. **Ainda não testado em VM.**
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

As dependências, inclusive a interface gráfica, são instaladas pelo `dnf`. Remoção:
`sudo dnf remove edenvirt`.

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
