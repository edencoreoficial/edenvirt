"""Assistente "Nova VM": passos, sugestões por tipo, avisos de host e redes novas."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication, QWizard  # noqa: E402

from edenvirt.gui import logic  # noqa: E402
from edenvirt.gui import wizard as wiz  # noqa: E402
from edenvirt.gui.wizard import NewVMWizard  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def make(qapp, names=(), taps=None, networks=None, host=(16384, 8), hostonly=None):
    wiz.host_resources = lambda: host  # fixa o computador para o teste não depender do lab
    wizard = NewVMWizard(set(names), None, taps, networks, hostonly)
    wizard.restart()
    return wizard


def next_enabled(wizard):
    return wizard.button(QWizard.WizardButton.NextButton).isEnabled()


def go_next(wizard):
    assert next_enabled(wizard)
    wizard.next()


@pytest.fixture(autouse=True)
def _restore_host():
    original = wiz.host_resources
    yield
    wiz.host_resources = original


# -- lógica sem Qt ----------------------------------------------------------------
def test_wizard_uses_classic_style_so_text_follows_the_palette(qapp):
    # No Windows o estilo Aero deixava a página branca e o texto (claro, no tema escuro) sumia.
    assert make(qapp).wizardStyle() == QWizard.WizardStyle.ClassicStyle


def test_profiles_cover_os_types_and_are_valid():
    from edenvirt.core.validation import OS_TYPES

    assert {p.os_type for p in logic.PROFILES} == set(OS_TYPES)
    assert logic.DEFAULT_PROFILE in logic.PROFILE_BY_KEY
    for p in logic.PROFILES:
        params, errors = logic.validate_new_vm(
            name="vm-x",
            os_type=p.os_type,
            memory_mb=p.memory_mb,
            cpus=p.cpus,
            disk_gb=p.disk_gb,
        )
        assert errors == {} and params["os_type"] == p.os_type
    assert "TPM" in logic.PROFILE_BY_KEY["windows"].description


def test_resource_warnings():
    assert logic.resource_warnings(2048, 2, 16384, 8) == []
    assert "75%" in logic.resource_warnings(13000, 2, 16384, 8)[0]
    assert "não vai ligar" in logic.resource_warnings(20000, 2, 16384, 8)[0]
    assert "CPUs" in logic.resource_warnings(2048, 16, 16384, 8)[0]
    assert logic.resource_warnings(99999, 99, 0, 0) == []  # host desconhecido: sem aviso


def test_host_resources_is_sane():
    memory, cpus = logic.host_resources()
    assert memory >= 0 and cpus >= 0


# -- fluxo do assistente ------------------------------------------------------------
def test_wizard_full_flow_with_defaults(qapp):
    wizard = make(qapp)
    assert wizard.profile_key() == "linux-server"
    go_next(wizard)  # tipo -> nome
    assert not next_enabled(wizard)
    wizard.name_page.name.setText("minha-vm")
    go_next(wizard)  # nome -> recursos
    r = wizard.resources_page
    assert (r.memory.value(), r.cpus.value(), r.disk.value()) == (2048, 2, 20)
    go_next(wizard)  # recursos -> rede
    go_next(wizard)  # rede -> resumo
    assert "Nome: minha-vm" in wizard.summary_page.text.text()
    assert wizard.button(QWizard.WizardButton.FinishButton).isEnabled()
    params = wizard.params()
    assert params["name"] == "minha-vm" and params["os_type"] == "linux"
    assert params["network_mode"] == "nat" and params["uefi"] is True
    assert "internal" not in params and wizard.new_networks() == []
    assert wizard.start_after() is False


def test_profile_sets_suggestions_and_keeps_user_edits(qapp):
    wizard = make(qapp)
    wizard.profile_page.radios["windows"].setChecked(True)
    go_next(wizard)
    wizard.name_page.name.setText("win")
    go_next(wizard)
    r = wizard.resources_page
    assert (r.memory.value(), r.cpus.value(), r.disk.value()) == (4096, 2, 64)
    r.memory.setValue(8192)
    wizard.back()
    go_next(wizard)  # voltou e avançou sem trocar o tipo: mantém 8192
    assert r.memory.value() == 8192
    wizard.back()
    wizard.back()
    wizard.profile_page.radios["other"].setChecked(True)
    go_next(wizard)
    go_next(wizard)
    assert (r.memory.value(), r.cpus.value(), r.disk.value()) == (1024, 1, 10)
    assert wizard.params()["os_type"] == "other"


def test_name_page_blocks_invalid_and_duplicate(qapp, tmp_path):
    wizard = make(qapp, names={"existente"})
    go_next(wizard)
    page = wizard.name_page
    assert not next_enabled(wizard) and page.message.text() == ""
    page.name.setText("Inválido!")
    assert not next_enabled(wizard) and "nome inválido" in page.message.text()
    page.name.setText("existente")
    assert not next_enabled(wizard) and "já existe" in page.message.text()
    page.name.setText("nova")
    assert next_enabled(wizard) and page.message.text() == ""
    page.iso.setText(str(tmp_path / "faltando.iso"))
    assert not next_enabled(wizard) and "ISO não encontrada" in page.message.text()
    iso = tmp_path / "ok.iso"
    iso.write_bytes(b"x")
    page.iso.setText(str(iso))
    assert next_enabled(wizard)
    assert wizard.params()["iso"] == str(iso)


def test_resources_warn_but_do_not_block(qapp):
    wizard = make(qapp, host=(4096, 2))
    go_next(wizard)
    wizard.name_page.name.setText("pesada")
    go_next(wizard)
    r = wizard.resources_page
    r.memory.setValue(3500)
    r.cpus.setValue(4)
    text = r.warnings.text()
    assert "75%" in text and "CPUs" in text
    assert next_enabled(wizard)


def test_network_defaults_hidden_and_advanced_resets(qapp):
    wizard = make(qapp, taps=["tap-lab"], networks=["lab1"])
    go_next(wizard)
    wizard.name_page.name.setText("rede")
    go_next(wizard)
    go_next(wizard)
    page = wizard.network_page
    assert page.box.isHidden() and page.network.currentData() == "nat"
    page.advanced.setChecked(True)
    assert not page.box.isHidden()
    page.network.setCurrentIndex(page.network.findData("tap"))
    assert page.tap.isEnabled() and wizard.params()["tap"] == "tap-lab"
    page.internal.setCurrentIndex(page.internal.findData("lab1"))
    page.firmware.setCurrentIndex(1)
    params = wizard.params()
    assert params["internal"] == "lab1" and params["uefi"] is False
    page.advanced.setChecked(False)  # fechar volta ao padrão
    params = wizard.params()
    assert params["network_mode"] == "nat" and "internal" not in params and params["uefi"] is True


def test_network_none_needs_internal_and_tap_needs_tap(qapp):
    wizard = make(qapp)
    go_next(wizard)
    wizard.name_page.name.setText("rede")
    go_next(wizard)
    go_next(wizard)
    page = wizard.network_page
    page.advanced.setChecked(True)
    page.network.setCurrentIndex(page.network.findData("none"))
    assert not next_enabled(wizard) and "rede interna" in page.message.text()
    page.network.setCurrentIndex(page.network.findData("tap"))
    assert not next_enabled(wizard) and "tap" in page.message.text()


def test_new_internal_network_is_created_only_if_chosen(qapp, monkeypatch):
    wizard = make(qapp, networks=["lab1"])
    go_next(wizard)
    wizard.name_page.name.setText("rede")
    go_next(wizard)
    go_next(wizard)
    page = wizard.network_page
    page.advanced.setChecked(True)
    monkeypatch.setattr(wiz.QInputDialog, "getText", staticmethod(lambda *a, **k: ("nova", True)))
    page._new_internal()
    assert wizard.params()["internal"] == "nova" and wizard.new_networks() == ["nova"]
    page.internal.setCurrentIndex(page.internal.findData("lab1"))
    assert wizard.new_networks() == []
    monkeypatch.setattr(wiz.QInputDialog, "getText", staticmethod(lambda *a, **k: ("../x", True)))
    page._new_internal()
    assert "nome inválido" in page.message.text()


def test_start_after_and_params_refuses_invalid(qapp):
    wizard = make(qapp)
    with pytest.raises(ValueError, match="inválido"):
        wizard.params()
    go_next(wizard)
    wizard.name_page.name.setText("liga")
    go_next(wizard)
    go_next(wizard)
    go_next(wizard)
    wizard.summary_page.start.setChecked(True)
    assert wizard.start_after() is True


def test_suggestions_shrink_on_a_small_computer(qapp):
    wizard = make(qapp, host=(1973, 2))
    wizard.profile_page.radios["windows"].setChecked(True)
    go_next(wizard)
    wizard.name_page.name.setText("win")
    go_next(wizard)
    r = wizard.resources_page
    assert (r.memory.value(), r.cpus.value(), r.disk.value()) == (768, 2, 64)
    assert r.warnings.text() == "" and next_enabled(wizard)
    r.memory.setValue(4096)  # o usuário pode subir: aparece o aviso
    assert "não vai ligar" in r.warnings.text()


def test_hostonly_network_choice_and_summary(qapp):
    wizard = make(qapp, hostonly=["lab", "dev"])
    go_next(wizard)
    wizard.name_page.name.setText("ho")
    go_next(wizard)
    go_next(wizard)
    page = wizard.network_page
    page.advanced.setChecked(True)
    assert not page.hostonly.isEnabled()
    page.network.setCurrentIndex(page.network.findData("hostonly"))
    assert page.hostonly.isEnabled() and next_enabled(wizard)
    page.hostonly.setCurrentIndex(page.hostonly.findData("dev"))
    params = wizard.params()
    assert params["network_mode"] == "hostonly" and params["hostonly"] == "dev"
    go_next(wizard)
    assert (
        "host-only" in wizard.summary_page.text.text()
        and "(dev)" in wizard.summary_page.text.text()
    )
    wizard.back()
    page.advanced.setChecked(False)  # fechar volta ao padrão
    assert wizard.params()["network_mode"] == "nat" and "hostonly" not in wizard.params()


def test_hostonly_without_networks_explains_how_to_create(qapp):
    wizard = make(qapp)
    go_next(wizard)
    wizard.name_page.name.setText("ho")
    go_next(wizard)
    go_next(wizard)
    page = wizard.network_page
    page.advanced.setChecked(True)
    page.network.setCurrentIndex(page.network.findData("hostonly"))
    assert not next_enabled(wizard) and "hostonly create" in page.message.text()


def test_cpu_compat_option_in_advanced_and_summary(qapp):
    wizard = make(qapp)
    go_next(wizard)
    wizard.name_page.name.setText("w10")
    go_next(wizard)
    go_next(wizard)
    page = wizard.network_page
    assert "cpu_compat" not in wizard.params()
    page.advanced.setChecked(True)
    page.cpu_compat.setChecked(True)
    assert wizard.params()["cpu_compat"] is True
    go_next(wizard)
    assert "sem XSAVE" in wizard.summary_page.text.text()
    wizard.back()
    page.advanced.setChecked(False)  # fechar as opções volta ao padrão
    assert not page.cpu_compat.isChecked() and "cpu_compat" not in wizard.params()
