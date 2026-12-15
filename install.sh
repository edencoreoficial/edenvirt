#!/usr/bin/env bash
# Instalador do edenvm-manager para Debian e Ubuntu.
#
# Segurança por Design
# - Privilégios: roda como usuário comum. O sudo é pedido só para o apt-get, e só
#   se faltar pacote. O script recusa rodar como root.
# - Arquivos sensíveis: cria ~/.local/share/edenvm-manager (modo 700) com o
#   ambiente virtual Python e links simbólicos edenvm e edenvmd em ~/.local/bin.
#   Não altera /etc, grupos nem serviços.
# - Mitigação: não adiciona o usuário ao grupo kvm sozinho (mostra o comando),
#   não baixa nada fora dos repositórios da distribuição e do projeto local.
# - Rollback: apt-get remove dos pacotes listados, rm -rf do diretório do venv e
#   rm ~/.local/bin/edenvm ~/.local/bin/edenvmd.
#
# Idempotente: pode ser executado quantas vezes quiser.

set -euo pipefail

readonly APP="edenvm-manager"
readonly REQUIRED_PACKAGES=(qemu-system-x86 qemu-system-modules-spice qemu-utils ovmf virt-viewer python3 python3-venv)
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

check_not_root() {
  if [[ "$(id -u)" -eq 0 ]]; then
    die "não rode como root. Execute como usuário comum; o sudo é pedido só quando preciso."
  fi
}

check_os() {
  [[ -r /etc/os-release ]] || die "/etc/os-release não encontrado."
  # shellcheck source=/dev/null
  . /etc/os-release
  case "${ID:-}:${ID_LIKE:-}" in
    *debian* | *ubuntu*) ;;
    *) die "sistema não suportado (${PRETTY_NAME:-desconhecido}). Use Debian ou Ubuntu." ;;
  esac
}

package_installed() {
  # shellcheck disable=SC2016
  dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q 'install ok installed'
}

install_packages() {
  local missing=()
  local pkg
  for pkg in "${REQUIRED_PACKAGES[@]}"; do
    package_installed "${pkg}" || missing+=("${pkg}")
  done

  if ((${#missing[@]} == 0)); then
    log "pacotes do sistema já instalados."
    return
  fi

  command -v sudo >/dev/null 2>&1 || die "sudo não encontrado. Instale manualmente: ${missing[*]}"
  log "instalando pacotes: ${missing[*]}"
  sudo apt-get install -y "${missing[@]}"
}

setup_venv() {
  mkdir -p "${DATA_DIR}"
  chmod 700 "${DATA_DIR}"

  if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
    log "criando ambiente virtual em ${VENV_DIR}"
    python3 -m venv "${VENV_DIR}"
  fi

  log "instalando o ${APP} no ambiente virtual"
  "${VENV_DIR}/bin/pip" install --quiet --upgrade "${SCRIPT_DIR}"
}

link_commands() {
  mkdir -p "${BIN_DIR}"
  local cmd
  for cmd in edenvm edenvmd; do
    if [[ -e "${BIN_DIR}/${cmd}" && ! -L "${BIN_DIR}/${cmd}" ]]; then
      warn "${BIN_DIR}/${cmd} já existe e não é um link; não vou sobrescrever."
      continue
    fi
    ln -sfn "${VENV_DIR}/bin/${cmd}" "${BIN_DIR}/${cmd}"
  done
  log "comandos edenvm e edenvmd em ${BIN_DIR}."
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
  if [[ " $(id -nG) " != *" kvm "* ]]; then
    warn "seu usuário não está no grupo kvm. Execute: sudo usermod -aG kvm \"\$USER\""
    warn "depois saia da sessão e entre de novo."
    return
  fi
  log "acesso ao KVM confirmado."
}

main() {
  check_not_root
  check_os
  install_packages
  setup_venv
  link_commands
  check_kvm
  log "instalação concluída."
}

main "$@"
