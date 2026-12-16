"""Exceções do edenvirt."""


class EdenVirtError(Exception):
    """Base de todas as exceções do projeto."""


class ValidationError(EdenVirtError, ValueError):
    """Entrada inválida (nome, caminho, tamanho, MAC, interface...)."""


class StoreError(EdenVirtError):
    """Falha ao ler ou gravar a configuração de uma VM."""


class BackendError(EdenVirtError):
    """Falha ao falar com QEMU, qemu-img ou o sistema."""


class QMPError(BackendError):
    """Falha de comunicação ou erro retornado pelo QMP."""
