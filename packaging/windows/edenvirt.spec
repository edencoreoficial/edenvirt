# PyInstaller: gera uma pasta com edenvirt.exe (CLI), edenvirtd.exe (daemon) e
# edenvirt-gui.exe (janela), mais o edenvirt-bridge.exe (configurador da ponte). Rode pelo build.ps1, a partir da raiz do repositório.
# O firmware UEFI entra em "firmware" dentro do pacote; ele fica FORA de src/edenvirt para
# o pacote .deb do Linux não carregá-lo.
from pathlib import Path

root = Path(SPECPATH).resolve().parents[1]
here = Path(SPECPATH).resolve()
firmware = [(f"firmware/{p.name}", str(p), "DATA") for p in sorted((here / "firmware").glob("*.fd"))]
if len(firmware) != 2:
    raise SystemExit("faltam OVMF_CODE_4M.fd e OVMF_VARS_4M.fd em packaging/windows/firmware")

icon = str(here.parent / "icons" / "edenvirt.ico")
# Logos e ícones da janela: ficam ao lado do código da GUI (edenvirt/gui/resources).
gui_resources = [(str(root / "src" / "edenvirt" / "gui" / "resources"), "edenvirt/gui/resources")]

common = dict(pathex=[str(root / "src")], noarchive=False)

cli = Analysis([str(here / "entry_cli.py")], **common)
daemon = Analysis([str(here / "entry_daemon.py")], **common)
gui = Analysis(
    [str(here / "entry_gui.py")],
    datas=gui_resources,
    excludes=["PySide6.QtWebEngineCore", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.Qt3DCore"],
    **common,
)

# Configurador da ponte: o único que roda como administrador (pede o UAC pelo manifesto).
bridge = Analysis([str(here / "entry_bridge.py")], **common)

MERGE(
    (cli, "edenvirt", "edenvirt"),
    (daemon, "edenvirtd", "edenvirtd"),
    (gui, "edenvirt-gui", "edenvirt-gui"),
    (bridge, "edenvirt-bridge", "edenvirt-bridge"),
)

exes = [
    EXE(PYZ(cli.pure), cli.scripts, [], exclude_binaries=True, name="edenvirt", console=True, icon=icon),
    EXE(PYZ(daemon.pure), daemon.scripts, [], exclude_binaries=True, name="edenvirtd", console=True, icon=icon),
    EXE(PYZ(gui.pure), gui.scripts, [], exclude_binaries=True, name="edenvirt-gui", console=False, icon=icon),
    EXE(PYZ(bridge.pure), bridge.scripts, [], exclude_binaries=True, name="edenvirt-bridge", console=False, uac_admin=True, icon=icon),
]

COLLECT(
    *exes,
    cli.binaries, cli.datas,
    daemon.binaries, daemon.datas,
    gui.binaries, gui.datas,
    bridge.binaries, bridge.datas,
    firmware,
    strip=False,
    upx=False,
    name="edenvirt",
)
