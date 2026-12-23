# Driver TAP-Windows6 (modo ponte no Windows)

O instalador para todos os usuários leva o driver oficial **tap-windows6 9.27.0** (amd64),
sem modificação, usado pelo modo ponte.

- Autor: OpenVPN Inc.
- Licença: GPL versão 2 (`COPYING` e `COPYRIGHT.GPL` nesta pasta). A licença MIT do EdenVirt
  não se aplica a estes arquivos.
- Binários: https://github.com/OpenVPN/tap-windows6/releases/download/9.27.0/dist.win10.zip
- Código-fonte: https://github.com/OpenVPN/tap-windows6/archive/refs/tags/9.27.0.tar.gz
  (também anexado a cada release do EdenVirt que leva o driver).

Os binários não ficam neste repositório: o `build.ps1` os baixa e confere o SHA-256.
