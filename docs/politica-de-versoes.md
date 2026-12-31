# Política de versões

O EdenVirt usa [SemVer](https://semver.org/lang/pt-BR/): `MAIOR.MENOR.CORREÇÃO`.

- **CORREÇÃO** (1.0.1): conserta defeitos, sem mudar o que é estável.
- **MENOR** (1.1.0): acrescenta recursos de forma compatível.
- **MAIOR** (2.0.0): só ela pode quebrar o que é estável, e vem com guia de migração.

## O que é estável a partir da 1.0.0

- Os comandos da CLI e suas opções (`edenvirt --help`), os códigos de saída e a saída `--json`
  onde existe.
- O arquivo `.evm`: versões 1 e 2 continuam legíveis; uma versão nova do formato nunca apaga a
  leitura das anteriores.
- A configuração das VMs (`~/.config/edenvirt/vms/NOME.toml`): VMs criadas em uma versão 1.x
  abrem nas seguintes sem migração.
- O registro de redes `/etc/edenvirt/net.conf` e os comandos do `edenvirt-net`.
- Os métodos da API do daemon descritos em [api-daemon.md](api-daemon.md).

## O que pode mudar sem aviso de versão maior

- Textos de mensagens e a aparência da GUI.
- Detalhes internos do código (módulos Python) e a linha de comando do QEMU, desde que o
  sandbox completo continue ativo.
- O que está marcado como obsoleto: a opção `--bridge` do modo ponte antigo só recusa e é removida na 2.0.0 (o modo
  `bridge` novo, sem essa opção, é suportado).

## Segurança

Correções de segurança saem como versão de correção e entram no CHANGELOG na seção
**Segurança**. Como reportar uma vulnerabilidade: [SECURITY.md](../SECURITY.md).

## Sistemas suportados

Linux desktop (Debian e derivados; Arch a partir da 1.5.0; Fedora a partir da 1.6.0) e Windows 10 e 11 (a partir da
1.2.0). O macOS em Apple Silicon está previsto para a 1.9.0 e só entra depois de testado.
