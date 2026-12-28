"""Trava de arquivo entre processos para execuções de paper trading."""
from __future__ import annotations

import fcntl
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


class LockAlreadyHeldError(RuntimeError):
    """Lançada quando outro processo já detém a trava do recurso."""


@contextmanager
def file_lock(lock_path: Path, *, blocking: bool = False) -> Iterator[Path]:
    """Adquire trava exclusiva (fcntl.flock) em `lock_path` e libera ao sair."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o644)
    flags = fcntl.LOCK_EX if blocking else (fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        try:
            fcntl.flock(fd, flags)
        except BlockingIOError as exc:
            raise LockAlreadyHeldError(
                f"Execução concorrente bloqueada: trava já ativa em {lock_path}"
            ) from exc
        os.ftruncate(fd, 0)
        os.write(fd, f"{os.getpid()}\n".encode("ascii"))
        yield lock_path
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
