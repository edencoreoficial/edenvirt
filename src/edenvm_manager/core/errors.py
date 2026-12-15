"""Exceções do edenvm-manager."""


class EdenVMError(Exception):
    """Base de todas as exceções do projeto."""


class ValidationError(EdenVMError, ValueError):
    """Entrada inválida (nome, caminho, tamanho, MAC, interface...)."""


class StoreError(EdenVMError):
    """Falha ao ler ou gravar a configuração de uma VM."""


class BackendError(EdenVMError):
    """Falha ao falar com QEMU, qemu-img ou o sistema."""


class QMPError(BackendError):
    """Falha de comunicação ou erro retornado pelo QMP."""
