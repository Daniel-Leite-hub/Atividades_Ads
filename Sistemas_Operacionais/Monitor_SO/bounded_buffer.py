"""
Problema clássico de Sistemas Operacionais: Produtor-Consumidor com Buffer Limitado
implementado com o Monitor de Hoare.
"""

from __future__ import annotations

from collections import deque
from typing import Callable, Generic, TypeVar

from monitor import Monitor, synchronized

T = TypeVar("T")


class BoundedBufferMonitor(Monitor, Generic[T]):
    """
    Buffer circular limitado protegido por Monitor.

    Invariantes garantidos:
    - 0 <= len(_buffer) <= _capacity em qualquer instante.
    - Produtores bloqueiam em `_not_full` quando o buffer está cheio.
    - Consumidores bloqueiam em `_not_empty` quando o buffer está vazio.
    """

    def __init__(
        self,
        capacity: int,
        on_event: Callable[[str], None] | None = None,
    ) -> None:
        if capacity <= 0:
            raise ValueError("A capacidade do buffer deve ser maior que zero.")
        super().__init__()
        self._capacity = capacity
        self._buffer: deque[T] = deque()
        self._not_full = self.new_condition("not_full")
        self._not_empty = self.new_condition("not_empty")
        self._on_event = on_event

        # Estatísticas internas (acessadas apenas dentro do monitor)
        self._total_produced = 0
        self._total_consumed = 0
        self._producer_waits = 0
        self._consumer_waits = 0

    def _emit(self, message: str) -> None:
        if self._on_event is not None:
            self._on_event(message)

    @property
    def capacity(self) -> int:
        return self._capacity

    @synchronized
    def put(self, item: T, producer_name: str = "Produtor") -> None:
        """Insere um item no buffer, aguardando se estiver cheio."""
        # Na semântica de Hoare um 'if' seria suficiente, pois o controle é
        # transferido imediatamente ao acordar. Usar 'while' funciona da mesma
        # forma e ainda protege de modo defensivo como na semântica de Mesa.
        while len(self._buffer) == self._capacity:
            self._producer_waits += 1
            self._emit(
                f"[{producer_name}] Buffer cheio ({len(self._buffer)}/{self._capacity}) -> wait(not_full)"
            )
            self._not_full.wait()

        self._buffer.append(item)
        self._total_produced += 1
        self._emit(
            f"[{producer_name}] Produziu {item!r} | buffer={len(self._buffer)}/{self._capacity}"
        )

        # Sinaliza um consumidor aguardando que o buffer deixe de estar vazio
        self._not_empty.signal()

    @synchronized
    def get(self, consumer_name: str = "Consumidor") -> T:
        """Remove e retorna o próximo item (FIFO), aguardando se estiver vazio."""
        while len(self._buffer) == 0:
            self._consumer_waits += 1
            self._emit(f"[{consumer_name}] Buffer vazio (0/{self._capacity}) -> wait(not_empty)")
            self._not_empty.wait()

        item = self._buffer.popleft()
        self._total_consumed += 1
        self._emit(
            f"[{consumer_name}] Consumiu {item!r} | buffer={len(self._buffer)}/{self._capacity}"
        )

        # Sinaliza um produtor aguardando espaço disponível no buffer
        self._not_full.signal()
        return item

    @synchronized
    def size(self) -> int:
        return len(self._buffer)

    @synchronized
    def stats(self) -> dict[str, int]:
        return {
            "capacity": self._capacity,
            "current_size": len(self._buffer),
            "total_produced": self._total_produced,
            "total_consumed": self._total_consumed,
            "producer_waits": self._producer_waits,
            "consumer_waits": self._consumer_waits,
        }
