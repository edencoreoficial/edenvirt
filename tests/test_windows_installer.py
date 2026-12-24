"""Instalador do Windows: regras que dá para conferir no Linux, lendo o script do Inno Setup."""

from pathlib import Path

ISS = (Path(__file__).resolve().parents[1] / "packaging" / "windows" / "installer.iss").read_text()


def test_default_install_is_per_user_without_administrator():
    assert "PrivilegesRequired=lowest" in ISS
    assert "PrivilegesRequiredOverridesAllowed=dialog" in ISS
    # tudo que escreve na máquina fica preso ao modo "todos os usuários"
    for line in ISS.splitlines():
        if line.startswith("Root: HKLM") or 'edenvirt-bridge.exe"; DestDir' in line:
            assert "IsAdminInstallMode" in line


def test_bridge_files_only_go_to_the_all_users_install():
    assert 'Excludes: "\\edenvirt-bridge.exe,\\tap"' in ISS
    assert ISS.count("Check: IsAdminInstallMode") >= 2


def test_elevated_install_never_touches_an_old_per_user_install():
    assert "IsAdminInstallMode and RegKeyExists(HKCU, UninstallKey)" in ISS
    assert "unins000" not in ISS


def test_path_is_added_cleanly_and_removed_on_uninstall():
    # {olddata} deixaria ';;' quando o PATH antigo já terminasse em ';'
    assert "{olddata}" not in ISS
    assert "{code:PathWithApp|}" in ISS
    assert "procedure CurUninstallStepChanged" in ISS
    assert "RemoveFromPath(" in ISS
    assert "ChangesEnvironment=yes" in ISS


def test_uninstall_keeps_user_data():
    # as VMs ficam em %LOCALAPPDATA%\\edenvirt e não podem entrar em nenhuma regra de remoção
    assert "[UninstallDelete]" not in ISS
    assert "%LOCALAPPDATA%\\edenvirt" in ISS


def test_daemon_is_stopped_on_upgrade_and_uninstall():
    # o daemon não tem janela: sem isso o Restart Manager falha ao atualizar por cima
    assert "procedure StopEdenVirt" in ISS
    assert "/IM edenvirtd.exe" in ISS
    assert "CurPageID = wpReady" in ISS
    assert "CurUninstallStep = usUninstall" in ISS


def test_path_task_is_always_checked_by_default():
    # com checkedonce a caixa vinha desmarcada nas atualizações por cima
    assert "checkedonce" not in ISS


def test_bridge_is_only_packaged_when_asked_for():
    block = ISS.split("#ifdef WithBridge")[1].split("#else")
    assert 'edenvirt-bridge.exe"; DestDir' in block[0] and "tap\\*" in block[0]
    assert "[InstallDelete]" in block[1].split("#endif")[0]
    assert ISS.count('edenvirt-bridge.exe"; DestDir') == 1
