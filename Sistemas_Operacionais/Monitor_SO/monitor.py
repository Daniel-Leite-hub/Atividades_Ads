"""
Implementação de um Monitor de Sistemas Operacionais usando Semáforos
(Semântica de Hoare — signal-and-wait).

Referências clássicas:
- C. A. R. Hoare (1974), "Monitors: An Operating System Structuring Concept".
- Silberschatz, Galvin & Gagne, "Operating System Concepts" (Implementação de
  Monitores com Semáforos).

Componentes internos do Monitor:
- `_mutex` (Semaphore(1)): garante exclusão mútua na entrada do monitor.
- `_next` (Semaphore(0)) e `_next_count`: fila urgente para threads que
  chamaram `signal()` e cederam controle imediatamente à thread acordada.
- `ConditionVariable`: encapsula uma fila de espera (`_sem` e `_count`)
  associada a uma condição lógica dentro do monitor.
"""

from __future__ import annotations

from contextlib import contextmanager
from functools import wraps
import threading
from typing import Any, Callable, Iterator, TypeVar

F = TypeVar("F", bound=Callable[..., Any])


class ConditionVariable:
    """Variável de condição vinculada a um Monitor (semântica de Hoare)."""

    def __init__(self, monitor: Monitor, name: str = "") -> None:
        self._monitor = monitor
        self._name = name or "cond"
        self._sem = threading.Semaphore(0)
        self._count = 0

    @property
    def name(self) -> str:
        return self._name

    @property
    def waiting_count(self) -> int:
        """Quantidade de threads atualmente bloqueadas nesta condição."""
        self._monitor._assert_owner("waiting_count")
        return self._count

    def empty(self) -> bool:
        """Retorna True se nenhuma thread estiver esperando nesta condição."""
        self._monitor._assert_owner("empty()")
        return self._count == 0

    def wait(self) -> None:
        """
        Suspende a thread atual na fila desta variável de condição e libera
        o acesso ao monitor (priorizando a fila urgente `_next`).
        """
        tid = self._monitor._assert_owner("wait()")
        saved_depth = self._monitor._recursion_depth

        self._count += 1
        self._monitor._owner = None
        self._monitor._recursion_depth = 0

        # Libera o monitor: dá prioridade a quem está na fila urgente (_next)
        if self._monitor._next_count > 0:
            self._monitor._next.release()
        else:
            self._monitor._mutex.release()

        # Bloqueia até ser acordada por signal() / broadcast()
        self._sem.acquire()

        # Controle transferido diretamente pela thread sinalizadora (Hoare)
        self._monitor._owner = tid
        self._monitor._recursion_depth = saved_depth
        self._count -= 1

    def signal(self) -> None:
        """
        Acorda exatamente uma thread bloqueada nesta condição (se houver).

        Na semântica de Hoare (signal-and-wait), a thread sinalizadora transfere
        imediatamente a exclusão mútua à thread acordada e aguarda na fila
        urgente `_next` até que a thread acordada saia do monitor ou execute
        outro `wait()`.
        """
        tid = self._monitor._assert_owner("signal()")

        if self._count > 0:
            saved_depth = self._monitor._recursion_depth
            self._monitor._next_count += 1
            self._monitor._owner = None
            self._monitor._recursion_depth = 0

            # Acorda uma thread esperando nesta condição e entra na fila urgente
            self._sem.release()
            self._monitor._next.acquire()

            # Retoma o controle exclusivo do monitor
            self._monitor._owner = tid
            self._monitor._recursion_depth = saved_depth
            self._monitor._next_count -= 1

    def broadcast(self) -> None:
        """
        Acorda todas as threads que estavam bloqueadas nesta condição no
        momento da chamada (uma por vez, preservando a exclusão mútua).
        """
        self._monitor._assert_owner("broadcast()")
        waiters = self._count
        for _ in range(waiters):
            if self._count > 0:
                self.signal()


class Monitor:
    """
    Classe base para criação de monitores de sincronização.

    Subclasses encapsulam o estado compartilhado (atributos privados), criam
    variáveis de condição via `self.new_condition()` e protegem seus métodos
    públicos com o decorador `@synchronized` (ou `with self.critical_section():`).
    """

    def __init__(self) -> None:
        self._mutex = threading.Semaphore(1)
        self._next = threading.Semaphore(0)
        self._next_count = 0
        self._owner: int | None = None
        self._recursion_depth = 0

    def new_condition(self, name: str = "") -> ConditionVariable:
        """Cria uma nova variável de condição associada a este monitor."""
        return ConditionVariable(self, name=name)

    def _assert_owner(self, operation: str) -> int:
        tid = threading.get_ident()
        if self._owner != tid:
            raise RuntimeError(
                f"Operação '{operation}' só pode ser executada dentro do monitor "
                f"(use @synchronized ou 'with monitor.critical_section():')."
            )
        return tid

    def _enter(self) -> None:
        tid = threading.get_ident()
        # Suporte a reentrância (método sincronizado chamando outro método do mesmo monitor)
        if self._owner == tid:
            self._recursion_depth += 1
            return

        self._mutex.acquire()
        self._owner = tid
        self._recursion_depth = 1

    def _exit(self) -> None:
        self._assert_owner("exit")
        self._recursion_depth -= 1
        if self._recursion_depth > 0:
            return

        self._owner = None
        # Prioriza threads que cederam controle via signal() (fila urgente)
        if self._next_count > 0:
            self._next.release()
        else:
            self._mutex.release()

    @contextmanager
    def critical_section(self) -> Iterator[None]:
        """Context manager para entrar e sair do monitor com segurança."""
        self._enter()
        try:
            yield
        finally:
            self._exit()


def synchronized(method: F) -> F:
    """
    Decorador para procedimentos de um Monitor.
    Garante entrada exclusiva no monitor e liberação segura mesmo em exceções.
    """

    @wraps(method)
    def wrapper(self: Monitor, *args: Any, **kwargs: Any) -> Any:
        if not isinstance(self, Monitor):
            raise TypeError("@synchronized só pode ser usado em métodos de Monitor.")
        with self.critical_section():
            return method(self, *args, **kwargs)

    return wrapper  # type: ignore[return-value]
