# Roteiro de teste da 1.2.1 (identidade visual)

A 1.2.1 não muda comportamento: só o logo da EdenCore e o símbolo do EdenVirt no topo da
janela, o ícone do EdenVirt e a entrada do menu. O teste confere o que é visual nos dois sistemas e, de passagem, que nada
quebrou. Um comando por linha, cada um no seu bloco.

## Windows 10 e 11

Em um PowerShell **comum** (prompt terminando em `...\edenvirt-novo>`), na raiz do repositório.

1. Liberar scripts só nesta janela:

```
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
```

2. Gerar o instalador:

```
.\packaging\windows\build.ps1
```

3. Instalar por cima da versão anterior (a lista de passos do instalador é a de sempre):

```
.\dist\EdenVirt-1.2.1.dev1-setup.exe
```

4. Conferir, marcando cada item:

- [ ] O arquivo do instalador mostra o ícone verde com o EV no Explorer.
- [ ] Os três executáveis (`edenvirt.exe`, `edenvirtd.exe`, `edenvirt-gui.exe`) em
      `%LOCALAPPDATA%\Programs\EdenVirt` mostram o mesmo ícone.
- [ ] Menu Iniciar: o atalho "EdenVirt" mostra o ícone.
- [ ] Configurações, Aplicativos, Aplicativos instalados: o EdenVirt aparece com o ícone.
- [ ] Ao abrir a janela, a barra de título e a barra de tarefas mostram o ícone.
- [ ] No topo da janela aparecem o logo da EdenCore, uma linha fina, o símbolo verde do EdenVirt e o nome EdenVirt.
- [ ] Tema escuro: o logo aparece **claro** e legível. Tema claro: aparece **escuro** e legível.
- [ ] Com a janela aberta, troque o tema do Windows (Configurações, Personalização, Cores). O
      logo troca sozinho, sem reabrir.
- [ ] Tela com escala de 150% ou 200%: o logo não fica pixelado.
- [ ] Regressão: Nova VM abre uma vez só (clique 4 vezes seguidas), a lista atualiza e a barra de
      status mostra `edenvirtd 1.2.1.dev1 (aceleração whpx)`.

5. Conferir a versão instalada:

```
edenvirt --version
```

Esperado: `edenvirt 1.2.1.dev1`.

## Linux (lab Debian 13)

1. Atualizar o repositório do lab e entrar nele:

```
git -C ~/edenvirt pull
```

2. Gerar o pacote (como usuário comum):

```
~/edenvirt/packaging/build-deb.sh
```

3. Verificar o pacote:

```
lintian ~/edenvirt/dist/edenvirt_1.2.1~dev1_all.deb
```

Esperado: nenhuma linha de erro ou aviso.

4. Instalar por cima da 1.2.0:

```
sudo apt install ~/edenvirt/dist/edenvirt_1.2.1~dev1_all.deb
```

5. Conferir que os ícones foram instalados:

```
ls /usr/share/icons/hicolor/48x48/apps/edenvirt.png
```

6. Abrir a GUI pelo xrdp (túnel por SSH, como nos testes anteriores) e marcar:

- [ ] O menu de aplicativos (Sistema) mostra "EdenVirt" com o ícone do hexágono EV branco no quadrado verde, não o
      ícone genérico de computador.
- [ ] A janela mostra o ícone na barra de título e na lista de janelas do painel.
- [ ] No topo, logo da EdenCore e nome EdenVirt, legíveis no tema do XFCE (claro ou escuro).
- [ ] Mude o tema do XFCE (Aparência) com a janela aberta: o logo troca sozinho.
- [ ] Regressão: `edenvirt --version` mostra `edenvirt 1.2.1~dev1` pelo pacote e uma VM
      simples liga, aparece como "executando" e desliga.

## Critério de aprovação

Todos os itens acima marcados nos dois sistemas, `lintian` limpo, suíte de testes verde como
`root` e como usuário comum, e a checagem de marcas de IA sem resultado. Só então a versão
vira `1.2.1`, com `CHANGELOG.md` datado, e sai a release.
