#!/usr/bin/env bash
# Teste de fumaça da CLI (edenvirt + edenvirtd) com QEMU/KVM real, para a VM de lab.
#
# Uso: scripts/lab_cli_smoke.sh      (com o ambiente virtual do projeto ativo)
#
# Segurança por Design
# - Privilégios: usuário comum no grupo kvm. Recusa rodar como root.
# - Arquivos sensíveis: cria e remove a VM "lab-cli" (config, disco, variáveis UEFI).
# - Mitigação: só mexe na VM "lab-cli". Ao terminar, mesmo com falha, desliga a VM e
#   apaga o que criou. Não toca em nenhuma outra VM do usuário.

set -euo pipefail

readonly NAME="lab-cli"
readonly EDENVIRT="${EDENVIRT:-edenvirt}"
failures=0

pass() { printf '[ok] %s\n' "$1"; }
fail() {
  printf '[FALHOU] %s\n' "$1"
  [[ -n "${2:-}" ]] && printf '         saída: %s\n' "$2"
  failures=$((failures + 1))
}

# run_ok "descrição" "trecho esperado na saída" comando...
run_ok() {
  local desc="$1" expected="$2" out
  shift 2
  if out="$("$@" 2>&1)" && [[ "${out}" == *"${expected}"* ]]; then
    pass "${desc}"
  else
    fail "${desc}" "${out}"
  fi
}

# run_fail "descrição" "trecho esperado no erro" comando...
run_fail() {
  local desc="$1" expected="$2" out
  shift 2
  if out="$("$@" 2>&1)"; then
    fail "${desc} (deveria ter falhado)" "${out}"
  elif [[ "${out}" == *"${expected}"* ]]; then
    pass "${desc}"
  else
    fail "${desc}" "${out}"
  fi
}

cleanup() {
  "${EDENVIRT}" stop "${NAME}" --force --timeout 3 >/dev/null 2>&1 || true
  "${EDENVIRT}" delete "${NAME}" --disk --yes >/dev/null 2>&1 || true
}

wait_daemon_gone() {
  local _
  for _ in $(seq 1 50); do
    pgrep -u "$(id -u)" -f 'edenvirt.daemon|bin/edenvirtd' >/dev/null || return 0
    sleep 0.2
  done
  return 1
}

main() {
  if [[ "$(id -u)" -eq 0 ]]; then
    echo "não rode como root." >&2
    exit 1
  fi
  command -v "${EDENVIRT}" >/dev/null || {
    echo "comando '${EDENVIRT}' não encontrado; ative o ambiente virtual do projeto." >&2
    exit 1
  }
  trap cleanup EXIT
  cleanup

  run_ok "versão" "edenvirt" "${EDENVIRT}" --version
  run_ok "criar VM" "criada" "${EDENVIRT}" create "${NAME}" --memory 1024 --cpus 1 --disk 5
  run_fail "criar de novo é recusado" "já existe" "${EDENVIRT}" create "${NAME}"
  run_fail "nome inválido é recusado" "nome inválido" "${EDENVIRT}" create "Nome Ruim"
  run_ok "VM aparece na lista, parada" "parada" "${EDENVIRT}" list
  run_ok "iniciar" "iniciada" "${EDENVIRT}" start "${NAME}"
  run_ok "iniciar de novo é idempotente" "já estava ligada" "${EDENVIRT}" start "${NAME}"
  run_ok "estado ligada" "ligada" "${EDENVIRT}" status "${NAME}"
  run_ok "pausar" "pausada" "${EDENVIRT}" pause "${NAME}"
  run_ok "estado pausada" "pausada" "${EDENVIRT}" status "${NAME}"
  run_ok "retomar" "retomada" "${EDENVIRT}" resume "${NAME}"
  run_fail "snapshot com a VM ligada é recusado" "desligue" \
    "${EDENVIRT}" snapshot create "${NAME}" s1

  local sock
  sock="${XDG_RUNTIME_DIR:?XDG_RUNTIME_DIR não definido}/edenvirt/edenvirtd.sock"
  if [[ "$(stat -c '%a' "${sock}")" == "600" ]]; then
    pass "socket do daemon com modo 600"
  else
    fail "socket do daemon com modo 600" "$(stat -c '%a' "${sock}")"
  fi

  pkill -TERM -u "$(id -u)" -f 'edenvirt.daemon|bin/edenvirtd' || true
  if wait_daemon_gone; then
    pass "daemon encerrou com SIGTERM"
  else
    fail "daemon encerrou com SIGTERM"
  fi
  run_ok "VM continua ligada sem o daemon (novo daemon sobe sozinho)" "ligada" \
    "${EDENVIRT}" status "${NAME}"

  # O guest sem sistema instalado pode ignorar o ACPI: nesse caso, força.
  if ! "${EDENVIRT}" stop "${NAME}" --timeout 5 >/dev/null 2>&1; then
    "${EDENVIRT}" stop "${NAME}" --force --timeout 5 >/dev/null 2>&1 || true
  fi
  run_ok "VM parada" "parada" "${EDENVIRT}" status "${NAME}"
  run_fail "console de VM parada é recusado" "não está em execução" "${EDENVIRT}" console "${NAME}"

  run_ok "criar snapshot" "criado" "${EDENVIRT}" snapshot create "${NAME}" s1
  run_ok "listar snapshot" "s1" "${EDENVIRT}" snapshot list "${NAME}"
  run_ok "restaurar snapshot" "restaurado" "${EDENVIRT}" snapshot apply "${NAME}" s1
  run_ok "remover snapshot" "removido" "${EDENVIRT}" snapshot delete "${NAME}" s1

  run_ok "apagar VM e disco" "disco também foi apagado" \
    "${EDENVIRT}" delete "${NAME}" --disk --yes
  run_fail "VM apagada não existe mais" "não encontrada" "${EDENVIRT}" status "${NAME}"

  echo
  if ((failures == 0)); then
    echo "Teste de fumaça da CLI concluído sem falhas."
  else
    echo "${failures} verificação(ões) falharam."
    exit 1
  fi
}

main "$@"
