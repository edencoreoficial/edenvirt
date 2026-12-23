"""Instalador do Windows: regras que dá para conferir no Linux, lendo o script do Inno Setup."""

from pathlib import Path

ISS = (Path(__file__).resolve().parents[1] / "packaging" / "windows" / "installer.iss").read_text()


def test_per_user_without_administrator():
    assert "PrivilegesRequired=lowest" in ISS
    assert "HKLM" not in ISS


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
    assert "{localappdata}\\edenvirt" in ISS


def test_daemon_is_stopped_on_upgrade_and_uninstall():
    # o daemon não tem janela: sem isso o Restart Manager falha ao atualizar por cima
    assert "procedure StopEdenVirt" in ISS
    assert "/IM edenvirtd.exe" in ISS
    assert "CurPageID = wpReady" in ISS
    assert "CurUninstallStep = usUninstall" in ISS


def test_path_task_is_always_checked_by_default():
    # com checkedonce a caixa vinha desmarcada nas atualizações por cima
    assert "checkedonce" not in ISS
