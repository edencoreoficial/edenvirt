# Roteiro de teste em VM de lab

Nenhuma release sai sem este roteiro concluído. Cada bloco diz em qual terminal rodar.

## 0. Preparar a VM de lab

**Terminal da máquina host** (a que hospeda a VM de lab).

Crie uma VM Debian 13 estável limpa, com 4 vCPUs, 8 GB de RAM e 40 GB de disco. Ela
precisa de virtualização aninhada, porque o KVM vai rodar dentro dela.

No VirtualBox, com a VM de lab desligada:

```bash
VBoxManage modifyvm "NOME_DA_VM_DE_LAB" --nested-hw-virt on
```

**Terminal da VM de lab.** Confirme o suporte:

```bash
grep -cE 'vmx|svm' /proc/cpuinfo
```

Esperado: um número maior que 0. Se for 0, a virtualização aninhada não está ativa.

## 1. Instalação em sistema limpo

**Terminal da VM de lab:**

```bash
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/edencoreoficial/edenvm-manager.git
cd edenvm-manager
./install.sh
```

Esperado: termina com "instalação concluída" e um aviso sobre o grupo `kvm`.

Adicione o usuário ao grupo e renove a sessão:

```bash
sudo usermod -aG kvm "$USER"
```

Saia da sessão e entre de novo (ou reinicie a VM). Depois confira:

```bash
id -nG | tr ' ' '\n' | grep -x kvm
ls -l /dev/kvm
```

Esperado: imprime `kvm` e o dispositivo existe.

Rode o instalador uma segunda vez para testar idempotência:

```bash
cd ~/edenvm-manager && ./install.sh
```

Esperado: "pacotes do sistema já instalados" e "acesso ao KVM confirmado", sem erro.

## 2. Testes automatizados e qualidade

**Terminal da VM de lab**, dentro de `~/edenvm-manager`:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt && pip install -e .
pytest
ruff check .
```

Esperado: todos os testes passam e o ruff termina com "All checks passed!".

Se o `shellcheck` estiver disponível:

```bash
sudo apt-get install -y shellcheck && shellcheck install.sh
```

Esperado: nenhuma saída.

## 3. Teste de fumaça com KVM real

**Terminal da VM de lab**, com o ambiente virtual ativo:

```bash
python scripts/lab_smoke.py
```

Esperado: linhas `[ok]` para configuração, início, idempotência, sockets, pausa,
retomada, desligamento e snapshots, terminando em "Teste de fumaça concluído sem falhas."
Em qualquer falha o script limpa o que criou.

Com uma ISO, para ver o boot de verdade (use uma ISO sua, em caminho absoluto):

```bash
python scripts/lab_smoke.py --iso /caminho/absoluto/debian-13-netinst.iso
```

## 4. Console da VM

**Terminal da VM de lab.** Precisa de ambiente gráfico na VM de lab (ou X11 forwarding).
Inicie uma VM de teste com ISO e abra o console:

```bash
python - <<'PY'
from edenvm_manager.backend import runtime
from edenvm_manager.backend.layout import VMRuntime
from edenvm_manager.backend.qemu import BackendSettings, find_ovmf
from edenvm_manager.core import paths
from edenvm_manager.core.models import VMConfig

settings = BackendSettings(accel="kvm", ovmf=find_ovmf())
vm = VMConfig.create("teste-console", "linux", 2048, 2, 10,
                     data_root=paths.data_dir(), iso="/caminho/absoluto/debian-13-netinst.iso")
rt = VMRuntime.for_vm(vm.name, runtime_root=paths.runtime_dir(), data_root=paths.data_dir())
runtime.start(vm, rt, settings)
print("pronto")
PY
remote-viewer spice+unix://$XDG_RUNTIME_DIR/edenvm-manager/teste-console/spice.sock
```

Esperado: a janela do instalador do Debian aparece. Ao terminar, desligue e apague:

```bash
python - <<'PY'
import shutil
from edenvm_manager.backend import runtime
from edenvm_manager.backend.layout import VMRuntime
from edenvm_manager.core import paths

rt = VMRuntime.for_vm("teste-console", runtime_root=paths.runtime_dir(), data_root=paths.data_dir())
runtime.stop(rt, timeout=5, force=True)
shutil.rmtree(paths.data_dir() / "vms" / "teste-console", ignore_errors=True)
PY
```

## 5. Comportamento em falha

**Terminal da VM de lab**, com o ambiente virtual ativo.

**5.1 Processo do QEMU morto à força** (simula queda do serviço). Inicie a VM do passo 4
e, em outro terminal:

```bash
kill -9 "$(cat "$XDG_RUNTIME_DIR/edenvm-manager/teste-console/qemu.pid")"
```

Depois, no Python, `runtime.status(rt)` deve retornar `stopped`, e `runtime.start(...)`
deve subir a VM de novo sem erro (limpa pidfile e sockets velhos).

**5.2 Interface bridge inexistente:**

```bash
python - <<'PY'
from edenvm_manager.backend import runtime
from edenvm_manager.backend.layout import VMRuntime
from edenvm_manager.backend.qemu import BackendSettings, find_ovmf
from edenvm_manager.core import paths
from edenvm_manager.core.errors import BackendError
from edenvm_manager.core.models import VMConfig

settings = BackendSettings(accel="kvm", ovmf=find_ovmf())
vm = VMConfig.create("teste-bridge", "linux", 1024, 1, 5, data_root=paths.data_dir(),
                     network_mode="bridge", bridge="br-nao-existe")
rt = VMRuntime.for_vm(vm.name, runtime_root=paths.runtime_dir(), data_root=paths.data_dir())
try:
    runtime.start(vm, rt, settings)
except BackendError as exc:
    print("falhou como esperado:", exc)
PY
```

Esperado: `BackendError` com o fim do log do QEMU (algo como `bridge helper failed`), sem
processo nem socket para trás. Só o `qemu.log` fica, para diagnóstico.

**5.3 Configuração corrompida e rollback:**

```bash
python - <<'PY'
from edenvm_manager.core import paths
from edenvm_manager.core.errors import StoreError
from edenvm_manager.core.models import VMConfig
from edenvm_manager.core.store import VMStore

store = VMStore(paths.config_dir())
vm = VMConfig.create("teste-cfg", "linux", 1024, 1, 5, data_root=paths.data_dir())
store.save(vm)
store.save(VMConfig.from_dict({**vm.to_dict(), "memory_mb": 2048}), overwrite=True)
store.path_for("teste-cfg").write_text("lixo ===")
try:
    store.load("teste-cfg")
except StoreError as exc:
    print("erro esperado:", exc)
print("memória após rollback:", store.rollback("teste-cfg").memory_mb)
store.delete("teste-cfg")
PY
```

Esperado: mensagem de configuração corrompida e depois `memória após rollback: 1024`.

**5.4 Disco bloqueado por VM ligada** (snapshot a quente deve ser recusado). Com a VM do
passo 4 ligada:

```bash
qemu-img snapshot -c x ~/.local/share/edenvm-manager/vms/teste-console/disk.qcow2
```

Esperado: erro `Failed to get "write" lock`. Isso confirma que o disco está protegido.

## 6. Checklist de segurança antes de release

- [ ] Nenhuma credencial, chave ou IP real no código ou nos exemplos
- [ ] Privilégios mínimos: nada roda como root, só acesso a `/dev/kvm`
- [ ] Entradas validadas (nome com vírgula ou `../` é recusado, testes passam)
- [ ] Backup e rollback testados (passo 5.3)
- [ ] Testado em instalação limpa de Debian estável (passos 1 a 3)
- [ ] Comportamento em falha testado (passo 5)
- [ ] Permissões conferidas:

```bash
stat -c '%a %n' ~/.config/edenvm-manager ~/.config/edenvm-manager/vms/* \
  ~/.local/state/edenvm-manager/* "$XDG_RUNTIME_DIR"/edenvm-manager 2>/dev/null
```

Esperado: `700` nos diretórios e `600` nos arquivos. Os sockets do QEMU aparecem como `755`,
o que é normal: quem protege o acesso é o diretório `700` que os contém.

- [ ] Sandbox do QEMU ativo (com uma VM ligada):

```bash
tr '\0' '\n' < "/proc/$(cat "$XDG_RUNTIME_DIR/edenvm-manager/teste-console/qemu.pid")/cmdline" | grep -A1 -x -- -sandbox
```

Esperado: a linha seguinte começa com `on,obsolete=deny`.