# Pacote RPM do EdenVirt para Fedora, montado a partir deste repositório.
#
# Segurança por Design
# - Privilégios: o `rpmbuild` roda como usuário comum. O sudo é pedido só pelo dnf, para
#   instalar o pacote e as dependências.
# - Arquivos sensíveis: nenhum é criado na instalação. O /etc/edenvirt/net.conf só passa
#   a existir se você rodar o edenvirt-net.
# - Mitigação: não baixa nada e a instalação não cria rede, não mexe no firewalld, no
#   SELinux nem ativa serviço. O código fica em /usr/lib/edenvirt (root:root) e o
#   edenvirt-net em /usr/bin, que é o caminho autorizado pela política do polkit.
# - Rollback: sudo dnf remove edenvirt
#
# Uso (na raiz do repositório):
#   rpmbuild -bb --define "srcroot $PWD" packaging/rpm/edenvirt.spec

%global debug_package %{nil}
%global libroot %{_prefix}/lib/edenvirt

Name:           edenvirt
Version:        1.7.0~dev0
Release:        1%{?dist}
Summary:        Gerenciador de máquinas virtuais da EdenCore sobre QEMU/KVM
License:        MIT
URL:            https://github.com/edencoreoficial/edenvirt
BuildArch:      noarch

BuildRequires:  python3
Requires:       python3 >= 3.11
Requires:       qemu-system-x86
Requires:       qemu-img
Requires:       qemu-ui-spice-core
Requires:       qemu-char-spice
Requires:       qemu-device-display-virtio-vga
Requires:       qemu-device-display-virtio-gpu
Requires:       edk2-ovmf
Requires:       socat
Requires:       iproute
Recommends:     python3-pyside6
Recommends:     python3-pyte
Recommends:     virt-viewer
Recommends:     polkit

%description
O EdenVirt cria e gerencia máquinas virtuais com QEMU/KVM, com interface gráfica e
linha de comando: assistente de nova VM, snapshots, exportar e importar, console
serial, redes internas, host-only e ponte. O QEMU de cada VM roda sem root e com o
sandbox ativo. Só o edenvirt-net, que prepara a rede, exige root.

%install
root="%{srcroot}"
lib="%{buildroot}%{libroot}"
install -d "${lib}" "%{buildroot}%{_bindir}"
cp -r "${root}/src/edenvirt" "${lib}/edenvirt"
find "${lib}" -name '__pycache__' -type d -prune -exec rm -rf {} +
find "${lib}" -type d -exec chmod 0755 {} +
find "${lib}" -type f -exec chmod 0644 {} +
python3 -m compileall -q -s "%{buildroot}" -p / "${lib}"

for entry in edenvirt:edenvirt.cli.main edenvirtd:edenvirt.daemon.__main__ edenvirt-gui:edenvirt.gui.app; do
  printf '#!/usr/bin/python3\nimport os\nimport sys\n\nsys.path.insert(0, "%%s")\nos.environ["PYTHONPATH"] = "%%s"\n\nfrom %%s import main\n\nsys.exit(main())\n' \
    "%{libroot}" "%{libroot}" "${entry#*:}" >"%{buildroot}%{_bindir}/${entry%%%%:*}"
  chmod 0755 "%{buildroot}%{_bindir}/${entry%%%%:*}"
done
install -m 0755 "${root}/scripts/edenvirt-net" "%{buildroot}%{_bindir}/edenvirt-net"

# No repositório a unidade e a política apontam para os caminhos do install.sh e do .deb.
install -d "%{buildroot}%{_prefix}/lib/systemd/system" "%{buildroot}%{_datadir}/polkit-1/actions"
sed 's#/usr/local/sbin/edenvirt-net#%{_bindir}/edenvirt-net#' \
  "${root}/packaging/edenvirt-net.service" >"%{buildroot}%{_prefix}/lib/systemd/system/edenvirt-net.service"
sed 's#/usr/sbin/edenvirt-net#%{_bindir}/edenvirt-net#g' \
  "${root}/packaging/br.com.edencore.edenvirt.policy" \
  >"%{buildroot}%{_datadir}/polkit-1/actions/br.com.edencore.edenvirt.policy"
chmod 0644 "%{buildroot}%{_prefix}/lib/systemd/system/edenvirt-net.service" \
  "%{buildroot}%{_datadir}/polkit-1/actions/br.com.edencore.edenvirt.policy"

install -Dm0644 "${root}/packaging/edenvirt.desktop" "%{buildroot}%{_datadir}/applications/edenvirt.desktop"
for size in 16 32 48 64 128 256; do
  install -Dm0644 "${root}/src/edenvirt/gui/resources/icone-${size}.png" \
    "%{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/edenvirt.png"
done
for page in "${root}"/packaging/man/*; do
  install -Dm0644 "${page}" "%{buildroot}%{_mandir}/man${page##*.}/$(basename "${page}")"
done

install -Dm0644 "${root}/LICENSE" "%{buildroot}%{_datadir}/licenses/%{name}/LICENSE"
install -Dm0644 -t "%{buildroot}%{_datadir}/doc/%{name}" \
  "${root}/README.md" "${root}/SECURITY.md" "${root}/CHANGELOG.md" "${root}/CONTRIBUTING.md"
install -Dm0644 -t "%{buildroot}%{_datadir}/doc/%{name}/docs" "${root}"/docs/*.md

%preun
# Na remoção (não na atualização), desfaz a ativação que o primeiro uso criou em /etc.
if [ "$1" -eq 0 ] && [ -d /run/systemd/system ]; then
  systemctl disable edenvirt-net.service >/dev/null 2>&1 || :
fi

%postun
if [ -d /run/systemd/system ]; then
  systemctl daemon-reload >/dev/null 2>&1 || :
fi

%files
%{_bindir}/edenvirt
%{_bindir}/edenvirtd
%{_bindir}/edenvirt-gui
%{_bindir}/edenvirt-net
%{libroot}
%{_prefix}/lib/systemd/system/edenvirt-net.service
%{_datadir}/polkit-1/actions/br.com.edencore.edenvirt.policy
%{_datadir}/applications/edenvirt.desktop
%{_datadir}/icons/hicolor/*/apps/edenvirt.png
%{_mandir}/man*/edenvirt*
%{_datadir}/licenses/%{name}
%{_datadir}/doc/%{name}
