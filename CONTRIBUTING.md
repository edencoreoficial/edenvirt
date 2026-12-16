# Como contribuir

## Antes de abrir um PR

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt && pip install -e ".[gui]"
ruff format .
ruff check .
pytest
```

Os três precisam passar sem erro.

## Commits

Padrão Conventional Commits:

- `feat:` funcionalidade nova
- `fix:` correção de bug
- `docs:` documentação
- `refactor:` mudança interna sem alterar comportamento
- `security:` correção ou endurecimento de segurança

Toda mudança atualiza o `CHANGELOG.md`.

## Regras do código

- Python 3.11+, PEP 8, type hints, aprovação no `ruff`.
- Clareza vence esperteza: o código também é material didático.
- Todo módulo que mexe em arquivos, processos ou sockets começa com o bloco
  "Segurança por Design" (privilégios, arquivos sensíveis, mitigação).
- Toda entrada do usuário passa por `core/validation.py` antes de virar argumento.
- Nunca execute comandos por shell. Use lista de argumentos.
- Nunca inclua credenciais, chaves ou IPs reais em código, testes ou exemplos.
- Rodar duas vezes o mesmo comando não pode quebrar nada nem duplicar configuração.

## Release

Sem release sem: teste em VM de lab, `ruff` limpo e checklist de segurança do
[roteiro de teste](docs/roteiro-teste-lab.md).
