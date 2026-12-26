#!/usr/bin/env bash
# build-deb.sh: gera o pacote .deb do EdenVirt (arquitetura "all", Python do sistema).
#
# Segurança por Design
# - Privilégios: nenhum. Roda como usuário comum; os donos root:root dentro do pacote vêm de
#   `dpkg-deb --root-owner-group`, sem sudo e sem fakeroot. Recusa rodar como root.
# - Arquivos sensíveis: só lê o repositório e grava em dist/ e numa pasta temporária 700
#   (apagada ao sair). Não toca em /etc, /usr nem na sua instalação.
# - Mitigação: o pacote não tem script que crie rede, mexa em firewall ou ative serviço. O
#   postinst só recompila bytecode e recarrega o systemd; o edenvirt-net continua sendo rodado
#   por você com sudo. Permissões fixas (755 e 644), nada gravável por outros. Versão do
#   pyproject.toml, de __init__.py e do CHANGELOG precisam ser iguais, senão para. Saída
#   reproduzível (SOURCE_DATE_EPOCH vem da data da release no CHANGELOG).
# - Rollback: `sudo apt remove edenvirt` (ou `purge`); apague dist/ para descartar o build.
#
# Uso: packaging/build-deb.sh        gera dist/edenvirt_VERSAO_all.deb e dist/SHA256SUMS
#      EDENVIRT_DIST=PASTA ...       grava em outra pasta (os testes usam isto)
set -euo pipefail

readonly PROG="build-deb"
readonly PKG="edenvirt"
readonly MAINTAINER="EdenCore <github@edencore.com.br>"
readonly HOMEPAGE="https://github.com/edencoreoficial/edenvirt"

ROOT=""
STAGE=""
VERSION=""
EPOCH=""

log() { printf '[%s] %s\n' "${PROG}" "$*"; }
die() {
  printf '[%s] ERRO: %s\n' "${PROG}" "$*" >&2
  exit 1
}

cleanup() {
  [[ -n "${STAGE}" && -d "${STAGE}" ]] && rm -rf -- "${STAGE}"
  return 0
}

check_env() {
  [[ "$(id -u)" -ne 0 ]] || die "rode como usuário comum (o dpkg-deb já grava root:root no pacote)"
  command -v dpkg-deb >/dev/null 2>&1 || die "dpkg-deb não encontrado (pacote dpkg)"
  command -v gzip >/dev/null 2>&1 || die "gzip não encontrado"
  ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  [[ -f "${ROOT}/pyproject.toml" && -d "${ROOT}/src/edenvirt" ]] || die "rode dentro do repositório do edenvirt"
}

read_version() {
  local v_py v_init top
  v_py="$(sed -n 's/^version = "\(.*\)"$/\1/p' "${ROOT}/pyproject.toml" | head -n1)"
  v_init="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "${ROOT}/src/edenvirt/__init__.py" | head -n1)"
  [[ -n "${v_py}" ]] || die "não achei a versão no pyproject.toml"
  [[ "${v_py}" == "${v_init}" ]] || die "versão diferente: pyproject=${v_py}, __init__=${v_init}"
  [[ "${v_py}" =~ ^[0-9]+\.[0-9]+\.[0-9]+(\.dev[0-9]+)?$ ]] || die "versão '${v_py}' inválida (use X.Y.Z ou X.Y.Z.devN)"
  # "Não publicado" reúne mudanças que não alteram o pacote (CI, docs) e não conta como versão.
  top="$(sed -n -e '/^## \[Não publicado\]/d' -e 's/^## \[\(.*\)\].*/\1/p' "${ROOT}/CHANGELOG.md" | head -n1)"
  if [[ "${v_py}" == *.dev* ]]; then
    # Versão de desenvolvimento: o CHANGELOG ainda está em "Não lançado"; no Debian vira X.Y.Z~devN.
    [[ "${top}" == "Não lançado" ]] || die "versão ${v_py} em desenvolvimento, mas o topo do CHANGELOG é '${top}'"
    VERSION="${v_py/.dev/~dev}"
  else
    [[ "${v_py}" == "${top}" ]] || die "versão diferente: pyproject=${v_py}, CHANGELOG=${top}"
    VERSION="${v_py}"
  fi
}

release_epoch() {
  if [[ -n "${SOURCE_DATE_EPOCH:-}" ]]; then
    printf '%s' "${SOURCE_DATE_EPOCH}"
    return
  fi
  local day
  day="$(sed -n 's/^## \[[0-9][^]]*\] - \([0-9-]*\).*/\1/p' "${ROOT}/CHANGELOG.md" | head -n1)"
  [[ -n "${day}" ]] || die "não achei a data da última release no CHANGELOG"
  date -u -d "${day} 12:00:00" +%s
}

# Lançador mínimo: o código fica em /usr/lib/python3/dist-packages/edenvirt.
write_launcher() {
  local name="$1" target="$2" dir="$3"
  local path="${STAGE}${dir}/${name}"
  mkdir -p "${STAGE}${dir}"
  {
    printf '#!/usr/bin/python3\n'
    printf 'import sys\n\n'
    printf 'from %s import main\n\n' "${target%:*}"
    printf 'sys.exit(main())\n'
  } >"${path}"
  chmod 0755 "${path}"
}

stage_files() {
  local lib="${STAGE}/usr/lib/python3/dist-packages"
  mkdir -p "${lib}"
  cp -r "${ROOT}/src/edenvirt" "${lib}/edenvirt"
  find "${lib}/edenvirt" -name '__pycache__' -type d -prune -exec rm -rf {} +
  find "${lib}/edenvirt" -type d -exec chmod 0755 {} +
  find "${lib}/edenvirt" -type f -exec chmod 0644 {} +

  write_launcher edenvirt "edenvirt.cli.main:main" /usr/bin
  write_launcher edenvirtd "edenvirt.daemon.__main__:main" /usr/bin
  write_launcher edenvirt-gui "edenvirt.gui.app:main" /usr/bin

  install -D -m 0755 "${ROOT}/scripts/edenvirt-net" "${STAGE}/usr/sbin/edenvirt-net"
  # A unidade do repositório aponta para /usr/local/sbin (install.sh); no pacote é /usr/sbin.
  mkdir -p "${STAGE}/usr/lib/systemd/system"
  sed 's#/usr/local/sbin/edenvirt-net#/usr/sbin/edenvirt-net#' \
    "${ROOT}/packaging/edenvirt-net.service" >"${STAGE}/usr/lib/systemd/system/edenvirt-net.service"
  chmod 0644 "${STAGE}/usr/lib/systemd/system/edenvirt-net.service"
  grep -q '^ExecStart=/usr/sbin/edenvirt-net apply$' "${STAGE}/usr/lib/systemd/system/edenvirt-net.service" ||
    die "a unidade systemd não ficou com o caminho /usr/sbin"

  # Política do polkit: a interface gráfica pede a senha de administrador para a ponte.
  install -D -m 0644 "${ROOT}/packaging/br.com.edencore.edenvirt.policy" \
    "${STAGE}/usr/share/polkit-1/actions/br.com.edencore.edenvirt.policy"
  install -D -m 0644 "${ROOT}/packaging/edenvirt.desktop" "${STAGE}/usr/share/applications/edenvirt.desktop"
  stage_icons

  stage_man_pages

  local doc="${STAGE}/usr/share/doc/${PKG}"
  mkdir -p "${doc}/docs"
  install -m 0644 "${ROOT}/README.md" "${ROOT}/SECURITY.md" "${ROOT}/CONTRIBUTING.md" "${doc}/"
  install -m 0644 "${ROOT}"/docs/*.md "${doc}/docs/"
  gzip -9n -c "${ROOT}/CHANGELOG.md" >"${doc}/CHANGELOG.md.gz"
  chmod 0644 "${doc}/CHANGELOG.md.gz"
  write_debian_changelog "${doc}"
  write_copyright "${doc}"
  write_lintian_overrides
}

# O prerm desativa a unidade que o primeiro uso do edenvirt-net ativou em /etc. Os auxiliares
# do debhelper só desfazem ativações feitas por eles mesmos, por isso usamos o systemctl.
write_lintian_overrides() {
  local dir="${STAGE}/usr/share/lintian/overrides"
  mkdir -p "${dir}"
  printf '%s: maintainer-script-calls-systemctl [prerm:*]\n' "${PKG}" >"${dir}/${PKG}"
  chmod 0644 "${dir}/${PKG}"
}

# Ícone do menu e da barra de tarefas: os mesmos PNG que a GUI usa na janela, no tema hicolor.
stage_icons() {
  local size src
  for size in 16 32 48 64 128 256; do
    src="${ROOT}/src/edenvirt/gui/resources/icone-${size}.png"
    [[ -f "${src}" ]] || die "falta o ícone ${src}"
    install -D -m 0644 "${src}" "${STAGE}/usr/share/icons/hicolor/${size}x${size}/apps/edenvirt.png"
  done
}

stage_man_pages() {
  local page section
  for page in "${ROOT}"/packaging/man/*; do
    section="${page##*.}"
    mkdir -p "${STAGE}/usr/share/man/man${section}"
    gzip -9n -c "${page}" >"${STAGE}/usr/share/man/man${section}/$(basename "${page}").gz"
    chmod 0644 "${STAGE}/usr/share/man/man${section}/$(basename "${page}").gz"
  done
}

write_debian_changelog() {
  local doc="$1" when
  when="$(date -u -d "@${EPOCH}" '+%a, %d %b %Y %H:%M:%S +0000')"
  {
    printf '%s (%s) unstable; urgency=medium\n\n' "${PKG}" "${VERSION}"
    printf '  * Veja CHANGELOG.md.gz para as mudanças desta versão.\n\n'
    printf ' -- %s  %s\n' "${MAINTAINER}" "${when}"
  } | gzip -9n >"${doc}/changelog.gz"
  chmod 0644 "${doc}/changelog.gz"
}

write_copyright() {
  local doc="$1"
  {
    printf 'Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\n'
    printf 'Upstream-Name: %s\nSource: %s\n\n' "${PKG}" "${HOMEPAGE}"
    printf 'Files: *\nCopyright: 2026 EdenCore, property of Sagarys (CNPJ 54.443.672/0001-09)\n'
    printf 'License: MIT\n'
    printf 'Comment: The names and logos of EdenCore and EdenVirt belong to EdenCore,\n'
    printf ' property of Sagarys. They are not covered by the MIT license.\n\n'
    printf 'License: MIT\n'
    # O texto da licença vem do LICENSE do repositório, sem a primeira linha e sem o aviso de
    # marcas (que vai no campo Comment acima), no formato do Debian (linhas vazias viram " .").
    sed -e '/^---$/,$d' -e '1,/^$/d' "${ROOT}/LICENSE" | sed -e :a -e '/^\n*$/{$d;N;ba' -e '}' \
      | sed -e 's/^$/./' -e 's/^/ /'
  } >"${doc}/copyright"
  chmod 0644 "${doc}/copyright"
}

write_control() {
  local size
  size="$(du -sk "${STAGE}" | cut -f1)"
  mkdir -p "${STAGE}/DEBIAN"
  cat >"${STAGE}/DEBIAN/control" <<EOF
Package: ${PKG}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: all
Maintainer: ${MAINTAINER}
Installed-Size: ${size}
Depends: python3 (>= 3.11), qemu-system-x86, qemu-system-modules-spice, qemu-utils, ovmf, socat, iproute2
Recommends: python3-pyside6.qtcore, python3-pyside6.qtgui, python3-pyside6.qtwidgets, python3-pyside6.qtnetwork, python3-pyte, virt-viewer, pkexec, polkitd
Homepage: ${HOMEPAGE}
Description: gerenciador de máquinas virtuais sobre QEMU/KVM
 O EdenVirt cria e gerencia máquinas virtuais com QEMU/KVM, com interface
 gráfica e linha de comando: assistente de nova VM, snapshots, exportar e
 importar, console serial, redes internas e rede só com o computador
 (host-only).
 .
 O QEMU de cada VM roda sem root e com o sandbox ativo. Só o edenvirt-net, que
 prepara a rede (bridges, taps e o modo ponte), exige root: você o roda com sudo
 ou a interface gráfica pede a senha de administrador. Seu usuário precisa estar
 no grupo kvm.
EOF
  chmod 0644 "${STAGE}/DEBIAN/control"
  (cd "${STAGE}" && find usr -type f -print0 | sort -z | xargs -0 md5sum >DEBIAN/md5sums)
  chmod 0644 "${STAGE}/DEBIAN/md5sums"

  cat >"${STAGE}/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
    if command -v py3compile >/dev/null 2>&1; then
        py3compile -p edenvirt || true
    fi
    if [ -d /run/systemd/system ]; then
        systemctl daemon-reload >/dev/null 2>&1 || true
    fi
fi
exit 0
EOF
  cat >"${STAGE}/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
if command -v py3clean >/dev/null 2>&1; then
    py3clean -p edenvirt || true
fi
# Na remoção, desfaz a ativação que o primeiro uso do edenvirt-net criou em /etc,
# para não sobrar um link quebrado. Na atualização a unidade continua ativa.
case "$1" in
    remove|deconfigure)
        if [ -d /run/systemd/system ]; then
            systemctl disable edenvirt-net.service >/dev/null 2>&1 || true
        fi
        ;;
esac
exit 0
EOF
  cat >"${STAGE}/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ -d /run/systemd/system ]; then
    systemctl daemon-reload >/dev/null 2>&1 || true
fi
exit 0
EOF
  chmod 0755 "${STAGE}/DEBIAN/postinst" "${STAGE}/DEBIAN/prerm" "${STAGE}/DEBIAN/postrm"
}

main() {
  check_env
  read_version
  EPOCH="$(release_epoch)"
  export SOURCE_DATE_EPOCH="${EPOCH}"
  STAGE="$(mktemp -d)"
  chmod 0700 "${STAGE}"
  trap cleanup EXIT
  umask 022

  log "montando ${PKG} ${VERSION}"
  stage_files
  write_control

  local dist="${EDENVIRT_DIST:-${ROOT}/dist}"
  mkdir -p "${dist}"
  local out="${dist}/${PKG}_${VERSION}_all.deb"
  rm -f -- "${out}"
  chmod 0755 "${STAGE}"
  dpkg-deb --root-owner-group --build "${STAGE}" "${out}" >/dev/null
  (cd "${dist}" && sha256sum "$(basename "${out}")" >SHA256SUMS)
  log "pacote gerado: ${out}"
  log "SHA-256: $(cut -d' ' -f1 "${dist}/SHA256SUMS")"
}

main "$@"
