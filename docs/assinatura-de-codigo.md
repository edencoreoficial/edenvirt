# Política de assinatura de código

**Estado atual:** os instaladores do EdenVirt **ainda não são assinados**. Confira sempre o
SHA-256 publicado na release. Esta política passa a valer quando a assinatura for ativada.

## O que será assinado

Somente os binários do EdenVirt gerados pelo workflow `build` deste repositório, a partir de
uma tag de versão. Nada compilado em computador pessoal é assinado. Componentes de terceiros
(driver TAP-Windows6) mantêm a assinatura do próprio autor.

## Papéis

| Papel | Quem |
|-------|------|
| Autor (commits) | [@edencoreoficial](https://github.com/edencoreoficial) |
| Revisor (contribuições externas) | [@edencoreoficial](https://github.com/edencoreoficial) |
| Aprovador (cada assinatura) | [@edencoreoficial](https://github.com/edencoreoficial) |

Contas com acesso de escrita usam autenticação em dois fatores.

## Privacidade

O EdenVirt não coleta, não envia e não vende dados. Não há telemetria nem atualização
automática. O programa e o daemon conversam só dentro do próprio computador. O tráfego das
VMs é o que o sistema instalado nelas gerar.

## Desinstalação

Windows: Configurações > Aplicativos > EdenVirt > Desinstalar. Linux:
`sudo apt remove edenvirt`. As VMs e os discos são mantidos.
