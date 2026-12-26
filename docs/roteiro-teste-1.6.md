# Roteiro de teste 1.6: Fedora

Executado em 2026-12-26 numa VM Fedora 45 (VirtualBox, 8 GB, 4 CPUs, virtualização aninhada,
SELinux em `Enforcing`), com o pacote 1.6.0.dev0 do GitHub Actions. O código é o da 1.6.0; só o
número da versão mudou depois.

| Item | Resultado |
|------|-----------|
| Instalação do `.rpm` com `dnf` | ok |
| VM UEFI, console SPICE, `accel=kvm` | ok |
| NAT: DHCP e ping externo | ok |
| Rede interna entre duas VMs | ok |
| Snapshot, exportar, importar e ligar a cópia | ok |
| Interface gráfica | ok |
| Host-only nos dois sentidos, inclusive após reiniciar | ok |
| Ponte pela interface, com senha do polkit | ok (exigiu `promisc on` no Fedora dentro do VirtualBox) |
| `ausearch -m avc -ts today` | sem bloqueios |
| `dnf remove` | programa removido, VMs preservadas |

Não testado: Fedora 44 em VM, Fedora em hardware físico e `install.sh` no Fedora.

Para repetir, siga [instalacao-fedora.md](instalacao-fedora.md) e os comandos de
[uso-cli.md](uso-cli.md).
