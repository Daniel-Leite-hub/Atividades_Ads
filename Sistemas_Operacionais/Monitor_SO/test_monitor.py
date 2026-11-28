"""
Suíte de testes automatizados para validar as propriedades fundamentais do
Monitor de Sistemas Operacionais:
1. Exclusão mútua estrita
2. Semântica de Hoare (signal-and-wait)
3. Prioridade da fila urgente (_next) sobre a fila de entrada (_mutex)
4. Proteção contra uso indevido fora do monitor
5. Segurança em exceções e reentrância
6. Testes de estresse para BoundedBufferMonitor e ReadersWritersMonitor
"""

from __future__ import annotations

import threading
import time
import unittest

from bounded_buffer import BoundedBufferMonitor
from monitor import Monitor, synchronized
from readers_writers import ReadersWritersMonitor


class TestMonitorCore(unittest.TestCase):
    def test_mutual_exclusion_under_stress(self) -> None:
        """Nenhuma duas threads podem executar simultaneamente dentro do monitor."""

        class CounterMonitor(Monitor):
            def __init__(self) -> None:
                super().__init__()
                self.in_critical = 0
                self.max_concurrent = 0
                self.counter = 0

            @synchronized
            def increment(self) -> None:
                self.in_critical += 1
                if self.in_critical > self.max_concurrent:
                    self.max_concurrent = self.in_critical
                # Pequeno yield para maximizar chance de intercalação
                current = self.counter
                time.sleep(0)
                self.counter = current + 1
                self.in_critical -= 1

        mon = CounterMonitor()
        num_threads = 12
        increments_per_thread = 250

        def worker() -> None:
            for _ in range(increments_per_thread):
                mon.increment()

        threads = [threading.Thread(target=worker) for _ in range(num_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(mon.max_concurrent, 1)
        self.assertEqual(mon.counter, num_threads * increments_per_thread)

    def test_hoare_signal_and_wait_semantics(self) -> None:
        """
        Verifica a semântica de Hoare: ao chamar `signal()`, a thread acordada
        executa IMEDIATAMENTE antes que a thread sinalizadora continue após o signal().
        """

        class HoareProbeMonitor(Monitor):
            def __init__(self) -> None:
                super().__init__()
                self.cond = self.new_condition("probe")
                self.events: list[str] = []
                self.waiter_ready = threading.Event()

            @synchronized
            def wait_step(self) -> None:
                self.events.append("waiter:before_wait")
                self.waiter_ready.set()
                self.cond.wait()
                self.events.append("waiter:after_wait")

            @synchronized
            def signal_step(self) -> None:
                self.events.append("signaler:before_signal")
                self.cond.signal()
                self.events.append("signaler:after_signal")

        mon = HoareProbeMonitor()
        t_waiter = threading.Thread(target=mon.wait_step)
        t_waiter.start()

        self.assertTrue(mon.waiter_ready.wait(timeout=2.0))
        # Garante que a thread waiter já liberou o monitor e bloqueou em cond.wait()
        time.sleep(0.05)

        t_signaler = threading.Thread(target=mon.signal_step)
        t_signaler.start()

        t_waiter.join(timeout=2.0)
        t_signaler.join(timeout=2.0)

        self.assertEqual(
            mon.events,
            [
                "waiter:before_wait",
                "signaler:before_signal",
                "waiter:after_wait",
                "signaler:after_signal",
            ],
        )

    def test_urgent_queue_has_priority_over_entry_queue(self) -> None:
        """
        Verifica que quando a thread acordada sai do monitor, o controle retorna
        para a thread na fila urgente (_next) ANTES de uma thread externa na fila
        de entrada (_mutex).
        """

        class PriorityMonitor(Monitor):
            def __init__(self) -> None:
                super().__init__()
                self.cond = self.new_condition("prio")
                self.events: list[str] = []
                self.waiter_entered = threading.Event()
                self.waiter_resumed = threading.Event()
                self.allow_waiter_exit = threading.Event()

            @synchronized
            def waiter(self) -> None:
                self.waiter_entered.set()
                self.cond.wait()
                self.events.append("waiter:resumed")
                self.waiter_resumed.set()
                # Mantém o monitor ocupado enquanto a thread externa enfileira em _mutex
                self.allow_waiter_exit.wait(timeout=2.0)
                self.events.append("waiter:exiting")

            @synchronized
            def signaler(self) -> None:
                self.events.append("signaler:signaling")
                self.cond.signal()
                self.events.append("signaler:resumed_from_urgent")

            @synchronized
            def external_entry(self) -> None:
                self.events.append("external:entered")

        mon = PriorityMonitor()
        t_waiter = threading.Thread(target=mon.waiter)
        t_waiter.start()
        self.assertTrue(mon.waiter_entered.wait(timeout=2.0))
        time.sleep(0.05)

        t_signaler = threading.Thread(target=mon.signaler)
        t_signaler.start()
        self.assertTrue(mon.waiter_resumed.wait(timeout=2.0))

        # Inicia thread externa que ficará bloqueada em _mutex
        t_external = threading.Thread(target=mon.external_entry)
        t_external.start()
        time.sleep(0.05)

        # Agora libera a thread acordada para sair do monitor
        mon.allow_waiter_exit.set()

        t_waiter.join(timeout=2.0)
        t_signaler.join(timeout=2.0)
        t_external.join(timeout=2.0)

        self.assertEqual(
            mon.events,
            [
                "signaler:signaling",
                "waiter:resumed",
                "waiter:exiting",
                "signaler:resumed_from_urgent",
                "external:entered",
            ],
        )

    def test_condition_methods_require_monitor_ownership(self) -> None:
        mon = Monitor()
        cond = mon.new_condition("c")

        with self.assertRaises(RuntimeError):
            cond.wait()
        with self.assertRaises(RuntimeError):
            cond.signal()
        with self.assertRaises(RuntimeError):
            cond.broadcast()
        with self.assertRaises(RuntimeError):
            cond.empty()

    def test_reentrancy_and_exception_safety(self) -> None:
        class ReentrantMonitor(Monitor):
            def __init__(self) -> None:
                super().__init__()
                self.value = 0

            @synchronized
            def outer(self, fail: bool = False) -> int:
                self.inner()
                if fail:
                    raise ValueError("erro simulado")
                return self.value

            @synchronized
            def inner(self) -> None:
                self.value += 1

        mon = ReentrantMonitor()
        self.assertEqual(mon.outer(fail=False), 1)

        with self.assertRaises(ValueError):
            mon.outer(fail=True)

        # Após exceção, outra thread precisa conseguir entrar sem deadlock
        entered = threading.Event()

        def next_caller() -> None:
            mon.outer(fail=False)
            entered.set()

        t = threading.Thread(target=next_caller)
        t.start()
        t.join(timeout=2.0)
        self.assertTrue(entered.is_set())
        self.assertEqual(mon.value, 3)

    def test_broadcast_wakes_all_waiting_threads(self) -> None:
        class GateMonitor(Monitor):
            def __init__(self) -> None:
                super().__init__()
                self.open = False
                self.opened_cond = self.new_condition("opened")
                self.passed = 0

            @synchronized
            def await_open(self) -> None:
                while not self.open:
                    self.opened_cond.wait()
                self.passed += 1

            @synchronized
            def open_gate(self) -> None:
                self.open = True
                self.opened_cond.broadcast()

        gate = GateMonitor()
        num_waiters = 8
        threads = [threading.Thread(target=gate.await_open) for _ in range(num_waiters)]
        for t in threads:
            t.start()

        # Aguarda todas estacionarem na condição
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            with gate.critical_section():
                if gate.opened_cond.waiting_count == num_waiters:
                    break
            time.sleep(0.01)

        gate.open_gate()
        for t in threads:
            t.join(timeout=2.0)
            self.assertFalse(t.is_alive())

        self.assertEqual(gate.passed, num_waiters)


class TestBoundedBufferMonitor(unittest.TestCase):
    def test_producers_consumers_stress(self) -> None:
        capacity = 4
        num_producers = 5
        num_consumers = 5
        items_per_producer = 80
        total_items = num_producers * items_per_producer

        buf: BoundedBufferMonitor[tuple[int, int]] = BoundedBufferMonitor(capacity=capacity)
        consumed: list[tuple[int, int]] = []
        consumed_lock = threading.Lock()
        invariant_violations: list[int] = []

        def producer(pid: int) -> None:
            for i in range(items_per_producer):
                buf.put((pid, i))
                sz = buf.size()
                if not (0 <= sz <= capacity):
                    invariant_violations.append(sz)

        def consumer() -> None:
            for _ in range(total_items // num_consumers):
                item = buf.get()
                with consumed_lock:
                    consumed.append(item)

        threads = [
            *[threading.Thread(target=producer, args=(p,)) for p in range(num_producers)],
            *[threading.Thread(target=consumer) for _ in range(num_consumers)],
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)
            self.assertFalse(t.is_alive(), "Possível deadlock detectado no BoundedBufferMonitor!")

        expected = {(p, i) for p in range(num_producers) for i in range(items_per_producer)}
        self.assertEqual(len(invariant_violations), 0)
        self.assertEqual(len(consumed), total_items)
        self.assertEqual(set(consumed), expected)
        self.assertEqual(buf.size(), 0)


class TestReadersWritersMonitor(unittest.TestCase):
    def test_exclusive_writes_and_concurrent_reads(self) -> None:
        rw = ReadersWritersMonitor()
        state_lock = threading.Lock()
        active_readers = 0
        active_writers = 0
        max_concurrent_readers = 0
        violations: list[str] = []
        writes_completed = 0
        reads_completed = 0

        def reader() -> None:
            nonlocal active_readers, max_concurrent_readers, reads_completed
            for _ in range(30):
                with rw.read_lock():
                    with state_lock:
                        active_readers += 1
                        if active_readers > max_concurrent_readers:
                            max_concurrent_readers = active_readers
                        if active_writers > 0:
                            violations.append(
                                f"Leitor ativo com {active_writers} escritor(es)!"
                            )
                    time.sleep(0.001)
                    with state_lock:
                        active_readers -= 1
                        reads_completed += 1

        def writer() -> None:
            nonlocal active_writers, writes_completed
            for _ in range(15):
                with rw.write_lock():
                    with state_lock:
                        active_writers += 1
                        if active_writers > 1 or active_readers > 0:
                            violations.append(
                                f"Violação de exclusividade na escrita: "
                                f"writers={active_writers}, readers={active_readers}"
                            )
                    time.sleep(0.001)
                    with state_lock:
                        active_writers -= 1
                        writes_completed += 1

        threads = [
            *[threading.Thread(target=reader) for _ in range(6)],
            *[threading.Thread(target=writer) for _ in range(3)],
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15.0)
            self.assertFalse(t.is_alive(), "Possível deadlock no ReadersWritersMonitor!")

        self.assertEqual(violations, [])
        self.assertEqual(reads_completed, 6 * 30)
        self.assertEqual(writes_completed, 3 * 15)
        self.assertGreaterEqual(max_concurrent_readers, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
