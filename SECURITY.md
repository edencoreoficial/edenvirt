# Política de segurança

## Como reportar uma vulnerabilidade

Não abra uma issue pública. Use o relato privado do GitHub: na página do repositório,
aba **Security**, botão **Report a vulnerability**.

Inclua a versão, o sistema operacional, os passos para reproduzir e o impacto que você
observou. Não inclua credenciais, chaves ou dados reais de clientes.

## O que esperar

- Confirmação de recebimento.
- Avaliação e correção conforme a gravidade.
- Crédito no CHANGELOG, se você quiser.

## Escopo

Um gerenciador de VMs é superfície de ataque crítica. São de interesse especial:
injeção de argumentos no QEMU, travessia de diretório, permissões de sockets e
arquivos, e qualquer caminho que exija privilégio além do acesso a `/dev/kvm`. Também o
`edenvirt-net` (Linux), que roda como root para configurar rede. O serviço de boot
fica restrito a `CAP_NET_ADMIN` e `CAP_CHOWN` (entregar o dispositivo da ponte ao dono
da VM). O `edenvirt-bridge.exe`
(Windows), que roda elevado pelo UAC e só vai na instalação para todos os usuários.

## Agradecimentos

Quem reportou falhas de forma responsável:

| Pesquisador | Achados | Corrigido em |
|---|---|---|
| Marcos Silva Maia, [RED HACKER CYBERSECURITY](https://www.linkedin.com/company/145592011/) ([@sdmasmf](https://github.com/sdmasmf)) | Execução de código pela pasta atual, `.evm` esparso, conexões sem autenticação | 1.4.1 |

## Versões suportadas

Apenas a versão mais recente.
