"""
Problema clássico de Sistemas Operacionais: Leitores e Escritores (livre de
inanição/starvation) implementado com o Monitor de Hoare.

Observação importante:
A leitura e a escrita do recurso real acontecem FORA do monitor para permitir
múltiplos leitores simultâneos. O monitor coordena apenas os protocolos de
entrada e saída (`start_read`, `end_read`, `start_write`, `end_write`).
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from monitor import Monitor, synchronized


class ReadersWritersMonitor(Monitor):
    """
    Coordena acesso concorrente a um recurso compartilhado:
    - Múltiplos leitores podem ler ao mesmo tempo.
    - Escritores têm acesso estritamente exclusivo (0 leitores e 0 outros escritores).
    - Alternância justa: impede inanição (starvation) tanto de leitores quanto
      de escritores.
    """

    def __init__(self) -> None:
        super().__init__()
        self._active_readers = 0
        self._writing = False
        self._can_read = self.new_condition("can_read")
        self._can_write = self.new_condition("can_write")

    @synchronized
    def start_read(self) -> None:
        """Solicita permissão de leitura."""
        # Se há escritor ativo OU há escritores na fila, o leitor aguarda para
        # evitar starvation de escritores.
        # Nota sobre semântica de Hoare: aqui usamos 'if' (e não 'while'), pois
        # quando end_write() acorda explicitamente a fila de leitores, o turno
        # pertence ao lote de leitores mesmo que ainda existam outros escritores
        # aguardando em _can_write.
        if self._writing or not self._can_write.empty():
            self._can_read.wait()

        self._active_readers += 1
        # Acordar em cascata: libera todos os leitores do lote para lerem em paralelo
        self._can_read.signal()

    @synchronized
    def end_read(self) -> None:
        """Finaliza a leitura e acorda um escritor se este era o último leitor."""
        if self._active_readers <= 0:
            raise RuntimeError("end_read() chamado sem leitor ativo.")
        self._active_readers -= 1
        if self._active_readers == 0:
            self._can_write.signal()

    @synchronized
    def start_write(self) -> None:
        """Solicita acesso exclusivo de escrita."""
        while self._writing or self._active_readers > 0:
            self._can_write.wait()
        self._writing = True

    @synchronized
    def end_write(self) -> None:
        """Libera a escrita, dando preferência a leitores que estavam aguardando."""
        if not self._writing:
            raise RuntimeError("end_write() chamado sem escritor ativo.")
        self._writing = False
        if not self._can_read.empty():
            self._can_read.signal()
        else:
            self._can_write.signal()

    @contextmanager
    def read_lock(self) -> Iterator[None]:
        """Context manager conveniente para seções de leitura."""
        self.start_read()
        try:
            yield
        finally:
            self.end_read()

    @contextmanager
    def write_lock(self) -> Iterator[None]:
        """Context manager conveniente para seções de escrita."""
        self.start_write()
        try:
            yield
        finally:
            self.end_write()

    @synchronized
    def snapshot(self) -> tuple[int, bool]:
        """Retorna (leitores_ativos, escrevendo)."""
        return (self._active_readers, self._writing)
