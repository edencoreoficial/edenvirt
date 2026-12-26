#!/usr/bin/env bash
# Instalador do edenvirt para Debian, Ubuntu, Arch, Fedora e derivados.
#
# Segurança por Design
# - Privilégios: roda como usuário comum. O sudo é pedido só para o apt-get, o
#   pacman ou o dnf, e só se faltar pacote. O script recusa rodar como root.
# - Arquivos sensíveis: cria ~/.local/share/edenvirt (modo 700) com o
#   ambiente virtual Python e links simbólicos edenvirt e edenvirtd em ~/.local/bin.
#   Sem --net, não altera /etc, grupos nem serviços.
# - Mitigação: não adiciona o usuário ao grupo kvm sozinho (mostra o comando),
#   não baixa nada fora dos repositórios da distribuição e do projeto local.
# - Rollback: apt-get remove (ou pacman -Rs, dnf remove) dos pacotes listados, rm -rf do diretório do venv e
#   rm ~/.local/bin/edenvirt ~/.local/bin/edenvirtd ~/.local/bin/edenvirt-gui.
#
# Uso: ./install.sh [--gui] [--net]
#   --gui  instala também a interface gráfica (PySide6 no ambiente virtual e as
#          bibliotecas do sistema que o Qt precisa). Sem a opção, só CLI e daemon.
#   --net  instala o `edenvirt-net` (rede de laboratório com tap) em /usr/local/sbin
#          (root:root, 0755) e a unidade edenvirt-net.service em /etc/systemd/system,
#          com sudo, só para copiar esses dois arquivos. A unidade não é ativada aqui:
#          o `sudo edenvirt-net setup` a ativa. Rollback: sudo rm /usr/local/sbin/edenvirt-net
#          /etc/systemd/system/edenvirt-net.service e sudo systemctl daemon-reload.
#
# No Arch o script não roda `pacman -Sy` (atualização parcial quebra o sistema): se um
# pacote não for encontrado, atualize antes com `sudo pacman -Syu`.
#
# Idempotente: pode ser executado quantas vezes quiser.

set -euo pipefail

readonly APP="edenvirt"
readonly DEBIAN_PACKAGES=(qemu-system-x86 qemu-system-modules-spice qemu-utils ovmf virt-viewer python3 python3-venv)
readonly DEBIAN_GUI_PACKAGES=(libgl1 libegl1 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libfontconfig1 libdbus-1-3)
readonly ARCH_PACKAGES=(qemu-desktop qemu-img edk2-ovmf virt-viewer python socat)
readonly ARCH_GUI_PACKAGES=(libglvnd libxkbcommon libxkbcommon-x11 xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms xcb-util-renderutil fontconfig dbus)
readonly FEDORA_PACKAGES=(qemu-system-x86 qemu-img qemu-ui-spice-core qemu-char-spice qemu-device-display-virtio-vga qemu-device-display-virtio-gpu edk2-ovmf virt-viewer python3 socat)
readonly FEDORA_GUI_PACKAGES=(libglvnd-glx libglvnd-egl libxkbcommon libxkbcommon-x11 xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms xcb-util-renderutil fontconfig dbus-libs)
OS_FAMILY=""
WITH_GUI=0
WITH_NET=0
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_DIR
readonly DATA_DIR="${XDG_DATA_HOME:-${HOME}/.local/share}/${APP}"
readonly VENV_DIR="${DATA_DIR}/venv"
readonly BIN_DIR="${HOME}/.local/bin"

log() { printf '[%s] %s\n' "${APP}" "$*"; }
warn() { printf '[%s] AVISO: %s\n' "${APP}" "$*" >&2; }
die() {
  printf '[%s] ERRO: %s\n' "${APP}" "$*" >&2
  exit 1
}

parse_args() {
  local arg
  for arg in "$@"; do
    case "${arg}" in
      --gui) WITH_GUI=1 ;;
      --net) WITH_NET=1 ;;
      -h | --help)
        printf 'Uso: %s [--gui] [--net]\n' "$0"
        exit 0
        ;;
      *) die "opção desconhecida: ${arg}. Uso: $0 [--gui] [--net]" ;;
    esac
  done
}

check_not_root() {
  if [[ "$(id -u)" -eq 0 ]]; then
    die "não rode como root. Execute como usuário comum; o sudo é pedido só quando preciso."
  fi
}

check_os() {
  local release="$1"
  [[ -r "${release}" ]] || die "${release} não encontrado."
  local ID="" ID_LIKE="" PRETTY_NAME=""
  # shellcheck source=/dev/null
  . "${release}"
  case " ${ID} ${ID_LIKE} " in
    *" debian "* | *" ubuntu "*) OS_FAMILY="debian" ;;
    *" arch "*) OS_FAMILY="arch" ;;
    # RHEL e clones declaram "fedora" no ID_LIKE, mas ainda não são suportados.
    *" rhel "* | *" centos "*) die "${PRETTY_NAME:-RHEL e derivados} ainda não é suportado." ;;
    *" fedora "*) OS_FAMILY="fedora" ;;
    *) die "sistema não suportado (${PRETTY_NAME:-desconhecido}). Use Debian, Ubuntu, Arch, Fedora ou derivados." ;;
  esac
}

package_installed() {
  if [[ "${OS_FAMILY}" == "arch" ]]; then
    # -T considera o "provides": um pacote equivalente conta como instalado.
    pacman -T "$1" >/dev/null 2>&1
    return
  fi
  if [[ "${OS_FAMILY}" == "fedora" ]]; then
    rpm -q --whatprovides "$1" >/dev/null 2>&1
    return
  fi
  # shellcheck disable=SC2016
  dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q 'install ok installed'
}

pkg_install() {
  command -v sudo >/dev/null 2>&1 || die "sudo não encontrado. Instale manualmente: $*"
  log "instalando pacotes: $*"
  if [[ "${OS_FAMILY}" == "arch" ]]; then
    sudo pacman -S --needed "$@" ||
      die "o pacman falhou. Se o pacote não foi encontrado, rode 'sudo pacman -Syu' e tente de novo."
  elif [[ "${OS_FAMILY}" == "fedora" ]]; then
    sudo dnf install -y "$@"
  else
    sudo apt-get install -y "$@"
  fi
}

install_packages() {
  local missing=() wanted=() pkg
  if [[ "${OS_FAMILY}" == "arch" ]]; then
    wanted=("${ARCH_PACKAGES[@]}")
    ((WITH_GUI == 0)) || wanted+=("${ARCH_GUI_PACKAGES[@]}")
  elif [[ "${OS_FAMILY}" == "fedora" ]]; then
    wanted=("${FEDORA_PACKAGES[@]}")
    ((WITH_GUI == 0)) || wanted+=("${FEDORA_GUI_PACKAGES[@]}")
  else
    wanted=("${DEBIAN_PACKAGES[@]}")
    ((WITH_GUI == 0)) || wanted+=("${DEBIAN_GUI_PACKAGES[@]}")
  fi
  for pkg in "${wanted[@]}"; do
    package_installed "${pkg}" || missing+=("${pkg}")
  done

  if ((${#missing[@]} == 0)); then
    log "pacotes do sistema já instalados."
    return
  fi
  pkg_install "${missing[@]}"
}

setup_venv() {
  mkdir -p "${DATA_DIR}"
  chmod 700 "${DATA_DIR}"

  if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
    log "criando ambiente virtual em ${VENV_DIR}"
    python3 -m venv "${VENV_DIR}"
  fi

  if ((WITH_GUI == 1)); then
    log "instalando o ${APP} com a interface gráfica no ambiente virtual"
    "${VENV_DIR}/bin/pip" install --quiet --upgrade "${SCRIPT_DIR}[gui]"
  else
    log "instalando o ${APP} no ambiente virtual"
    "${VENV_DIR}/bin/pip" install --quiet --upgrade "${SCRIPT_DIR}"
  fi
}

link_commands() {
  mkdir -p "${BIN_DIR}"
  local cmd
  for cmd in edenvirt edenvirtd edenvirt-gui; do
    if [[ -e "${BIN_DIR}/${cmd}" && ! -L "${BIN_DIR}/${cmd}" ]]; then
      warn "${BIN_DIR}/${cmd} já existe e não é um link; não vou sobrescrever."
      continue
    fi
    ln -sfn "${VENV_DIR}/bin/${cmd}" "${BIN_DIR}/${cmd}"
  done
  log "comandos edenvirt, edenvirtd e edenvirt-gui em ${BIN_DIR}."
  if [[ ":${PATH}:" != *":${BIN_DIR}:"* ]]; then
    warn "${BIN_DIR} não está no PATH. Adicione ao seu ~/.profile e abra uma nova sessão:"
    warn "  export PATH=\"\${HOME}/.local/bin:\${PATH}\""
  fi
}

check_kvm() {
  if [[ ! -e /dev/kvm ]]; then
    warn "/dev/kvm não existe. Ative a virtualização na BIOS (ou a virtualização aninhada, se for VM)."
    return
  fi
  # No Arch o /dev/kvm é 666: o que vale é o acesso, não o grupo.
  if [[ ! -r /dev/kvm || ! -w /dev/kvm ]]; then
    warn "seu usuário não acessa o /dev/kvm. Execute: sudo usermod -aG kvm \"\$USER\""
    warn "depois saia da sessão e entre de novo."
    return
  fi
  log "acesso ao KVM confirmado."
}

install_net() {
  [[ "${WITH_NET}" -eq 1 ]] || return 0
  local script="${SCRIPT_DIR}/scripts/edenvirt-net"
  local unit="${SCRIPT_DIR}/packaging/edenvirt-net.service"
  [[ -f "${script}" && -f "${unit}" ]] || die "arquivos do edenvirt-net não encontrados em ${SCRIPT_DIR}"
  command -v sudo >/dev/null 2>&1 || die "preciso do sudo para instalar o edenvirt-net"
  local iproute="iproute2"
  [[ "${OS_FAMILY}" != "fedora" ]] || iproute="iproute"
  command -v ip >/dev/null 2>&1 || pkg_install "${iproute}"
  log "instalando edenvirt-net em /usr/local/sbin (root:root) e a unidade systemd..."
  sudo install -m 0755 -o root -g root "${script}" /usr/local/sbin/edenvirt-net
  sudo install -m 0644 -o root -g root "${unit}" /etc/systemd/system/edenvirt-net.service
  sudo systemctl daemon-reload
  log "edenvirt-net instalado. Para criar a rede de laboratório: sudo edenvirt-net setup"
}

# Só avisa: não move nem apaga nada de uma instalação com o nome antigo (edenvm-manager).
warn_old_install() {
  local old
  for old in "${HOME}/.config/edenvm-manager" "${HOME}/.local/share/edenvm-manager" \
    "${HOME}/.local/bin/edenvm"; do
    if [[ -e "${old}" ]]; then
      warn "encontrei dados ou comandos do nome antigo (edenvm-manager) em ${old}."
      warn "veja docs/migracao-edenvirt.md para migrar com segurança."
      return 0
    fi
  done
}

main() {
  parse_args "$@"
  check_not_root
  check_os /etc/os-release
  install_packages
  setup_venv
  link_commands
  check_kvm
  install_net
  warn_old_install
  log "instalação concluída."
}

# Só executa quando chamado direto; os testes carregam as funções com `source`.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
