"""Instalador do Windows: regras que dá para conferir no Linux, lendo o script do Inno Setup."""

from pathlib import Path

WINDOWS = Path(__file__).resolve().parents[1] / "packaging" / "windows"
ISS = (WINDOWS / "installer.iss").read_text(encoding="utf-8")
BUILD = (WINDOWS / "build.ps1").read_text(encoding="utf-8")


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


def test_official_installer_ships_the_bridge_only_to_all_users():
    lines = [line for line in ISS.splitlines() if line.startswith("Source:")]
    bridge = [line for line in lines if "DestDir" in line and "Excludes" not in line]
    assert len(bridge) == 2  # configurador e driver
    assert all(line.endswith("Check: IsAdminInstallMode") for line in bridge)
    assert "WithBridge" not in ISS + BUILD and "PonteExperimental" not in BUILD
    assert "[InstallDelete]" not in ISS
