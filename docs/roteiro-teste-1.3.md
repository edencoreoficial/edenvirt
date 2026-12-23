# Roteiro de teste da 1.3.0 (compatibilidade de CPU por VM)

A 1.3.0 acrescenta uma opção por VM, desligada por padrão: **Compatibilidade de CPU (sem XSAVE)**.
Quem não liga a opção não vê diferença. O teste confere a opção no Windows (onde ela resolve o
travamento no logo) e que nada mudou no Linux. Um comando por bloco.

## Windows 10 e 11

Em um PowerShell **comum** (prompt terminando em `...\edenvirt-novo>`), na raiz do repositório.
Use uma janela nova, sem a variável `EDENVIRT_CPU` definida.

1. Conferir que a variável de diagnóstico não está ligada (a saída deve ser vazia):

```
$env:EDENVIRT_CPU
```

2. Encerrar o daemon antigo (as VMs não são afetadas):

```
Get-Process edenvirtd -ErrorAction SilentlyContinue | Stop-Process
```

3. Liberar scripts só nesta janela:

```
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
```

4. Gerar o instalador:

```
.\packaging\windows\build.ps1
```

5. Instalar por cima da versão anterior:

```
.\dist\EdenVirt-1.3.0-setup.exe
```

6. Abrir o EdenVirt e conferir a versão na barra de status: `edenvirtd 1.3.0 (aceleração whpx)`.

### Opção na VM com Windows 10 já instalada

7. Com a VM `win10-ltsc-teste` desligada, em **Editar**, ligue **Compatibilidade de CPU (sem XSAVE)**,
   com 2 CPUs, e salve. Conferir:

- [ ] O botão Salvar só liga depois de marcar a caixa; sem mudança aparece "Nenhuma alteração".
- [ ] Os detalhes da VM mostram `CPU: modo de compatibilidade (sem XSAVE)`.

8. Iniciar a VM e abrir a janela (**Mostrar**). Conferir:

- [ ] O Windows passa do logo e chega à tela de entrada, sem a janela "Not Responding".
- [ ] A lista mostra o estado `ligada`, e **Desligar** funciona.

9. Confirmar o argumento no QEMU em execução, sem expor mais nada:

```
(Get-CimInstance Win32_Process -Filter "Name='qemu-system-x86_64.exe'").CommandLine -split ' ' | Select-String '^host'
```

Esperado: `host,-xsave`.

### Nenhuma mudança sem a opção

10. Com a VM desligada, desligue a caixa em Editar e salve. Em `edenvirt show win10-ltsc-teste` a linha
    `CPU:` some. (Se quiser repetir o travamento, inicie e, se travar, encerre o QEMU com
    `Get-Process qemu-system-x86_64 | Stop-Process -Force`. Neste Ryzen o padrão travou.)

### CLI, exportar e importar (VM pequena)

11. Criar uma VM de teste com a opção:

```
edenvirt create compat-x --os windows --disk 1 --cpu-compat
```

12. Conferir a linha de CPU:

```
edenvirt show compat-x
```

13. Alternar a opção e ler o resultado de cada uma:

```
edenvirt edit compat-x --no-cpu-compat
```

```
edenvirt edit compat-x --cpu-compat
```

14. As duas opções juntas devem ser recusadas:

```
edenvirt edit compat-x --cpu-compat --no-cpu-compat
```

15. Exportar (a VM nunca ligou, então exporta só a configuração) e importar com outro nome:

```
edenvirt export compat-x "$env:USERPROFILE\Downloads\compat-x.evm"
```

```
edenvirt import "$env:USERPROFILE\Downloads\compat-x.evm" --name compat-y
```

16. Conferir que a cópia veio com a opção:

```
edenvirt show compat-y
```

17. Limpar as duas VMs de teste:

```
edenvirt delete compat-x --disk --yes
```

```
edenvirt delete compat-y --disk --yes
```

## Linux (lab Debian 13)

Antes de começar, confira a aceleração:

```
ls -l /dev/kvm
```

Se o arquivo não existir em uma VM de lab no VirtualBox sobre Windows:

- Sintoma: `/dev/kvm` ausente e `grep -cE 'vmx|svm' /proc/cpuinfo` retorna `0`.
- Causa raiz: o hipervisor do Windows ocupa a virtualização do processador e o VirtualBox não a
  repassa à VM (no `VBox.log` da VM aparece `fall back to NEM`).
- Ação corretiva: desligar o hipervisor só durante o teste, em PowerShell como administrador,
  com `bcdedit /set hypervisorlaunchtype off` e reiniciar; depois do teste voltar com
  `bcdedit /set hypervisorlaunchtype auto` e reiniciar. Enquanto está desligado, as proteções
  baseadas em virtualização, o WSL2 e a aceleração do EdenVirt no Windows não funcionam. Com
  BitLocker ativo, tenha a chave de recuperação antes.
- Prevenção: conferir `/dev/kvm` antes de começar o roteiro.

1. Atualizar o repositório do lab:

```
git -C ~/edenvirt pull
```

2. Suíte e estilo:

```
cd ~/edenvirt && python3 -m pytest -q
```

3. Gerar e instalar o pacote e encerrar o daemon antigo:

```
bash ~/edenvirt/packaging/build-deb.sh
```

```
sudo apt install --reinstall ~/edenvirt/dist/edenvirt_1.3.0_all.deb
```

```
lintian ~/edenvirt/dist/edenvirt_1.3.0_all.deb
```

```
pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'
```

4. Uma VM existente (da versão anterior) continua abrindo e iniciando sem mudança, e `edenvirt show`
   não mostra a linha `CPU:`.
5. Criar uma VM Linux com a opção e conferir o argumento:

```
edenvirt create compat-l --os linux --disk 1 --cpu-compat
```

```
edenvirt start compat-l
```

```
ps -o args= -C qemu-system-x86_64 | tr ' ' '\n' | grep -A1 '^-cpu$'
```

Esperado: `host,-xsave` com KVM.

6. Exportar, importar com outro nome e conferir `edenvirt show` da cópia (a linha `CPU:` aparece):

```
edenvirt stop compat-l --force --timeout 5
```

```
edenvirt export compat-l /tmp/compat-l.evm
```

```
edenvirt import /tmp/compat-l.evm --name compat-m
```

7. Limpar:

```
edenvirt delete compat-l --disk --yes
```

```
edenvirt delete compat-m --disk --yes
```

8. GUI: **Nova VM** e **Editar** mostram a caixa; o assistente a mostra em "Opções avançadas" e o
   resumo cita o modo de compatibilidade quando ligada; fechar as opções avançadas desliga a caixa.
