"""
Demonstração prática do Monitor de Sistemas Operacionais em dois cenários clássicos:
1. Produtor-Consumidor com Buffer Limitado (BoundedBufferMonitor)
2. Leitores e Escritores (ReadersWritersMonitor)
"""

from __future__ import annotations

import random
import sys
import threading
import time

from bounded_buffer import BoundedBufferMonitor
from readers_writers import ReadersWritersMonitor


def _configure_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")


def demo_bounded_buffer() -> None:
    print("=" * 72)
    print("DEMO 1: PRODUTOR-CONSUMIDOR (BUFFER LIMITADO COM MONITOR DE HOARE)")
    print("=" * 72)

    capacity = 3
    num_producers = 2
    num_consumers = 2
    items_per_producer = 5
    total_items = num_producers * items_per_producer

    print_lock = threading.Lock()
    start_time = time.perf_counter()

    def log(msg: str) -> None:
        elapsed = (time.perf_counter() - start_time) * 1000
        with print_lock:
            print(f"{elapsed:7.1f} ms | {msg}")

    buffer: BoundedBufferMonitor[str] = BoundedBufferMonitor(
        capacity=capacity,
        on_event=log,
    )

    produced_items: list[str] = []
    consumed_items: list[str] = []
    lists_lock = threading.Lock()

    def producer(pid: int) -> None:
        name = f"Produtor-{pid}"
        for seq in range(1, items_per_producer + 1):
            time.sleep(random.uniform(0.01, 0.04))
            item = f"P{pid}-item{seq}"
            buffer.put(item, producer_name=name)
            with lists_lock:
                produced_items.append(item)

    def consumer(cid: int) -> None:
        name = f"Consumidor-{cid}"
        items_to_take = total_items // num_consumers
        for _ in range(items_to_take):
            time.sleep(random.uniform(0.02, 0.06))
            item = buffer.get(consumer_name=name)
            with lists_lock:
                consumed_items.append(item)

    threads = [
        *[threading.Thread(target=producer, args=(i,)) for i in range(1, num_producers + 1)],
        *[threading.Thread(target=consumer, args=(i,)) for i in range(1, num_consumers + 1)],
    ]

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    stats = buffer.stats()
    assert sorted(produced_items) == sorted(consumed_items)
    assert stats["current_size"] == 0

    print("-" * 72)
    print(
        f"Resumo: produzidos={stats['total_produced']}, consumidos={stats['total_consumed']}, "
        f"bloqueios_produtor={stats['producer_waits']}, bloqueios_consumidor={stats['consumer_waits']}"
    )
    print("Integridade verificada: todos os itens produzidos foram consumidos sem perdas.")
    print()


def demo_readers_writers() -> None:
    print("=" * 72)
    print("DEMO 2: LEITORES E ESCRITORES (MONITOR JUSTO / SEM STARVATION)")
    print("=" * 72)

    rw = ReadersWritersMonitor()
    shared_document = {"version": 0, "content": "inicial"}
    print_lock = threading.Lock()
    start_time = time.perf_counter()

    def log(msg: str) -> None:
        elapsed = (time.perf_counter() - start_time) * 1000
        with print_lock:
            print(f"{elapsed:7.1f} ms | {msg}")

    def reader(rid: int) -> None:
        for _ in range(3):
            time.sleep(random.uniform(0.01, 0.03))
            with rw.read_lock():
                active_r, writing = rw.snapshot()
                log(
                    f"[Leitor-{rid}] Lendo v{shared_document['version']} "
                    f"({shared_document['content']!r}) | leitores_ativos={active_r}, escrevendo={writing}"
                )
                time.sleep(0.02)

    def writer(wid: int) -> None:
        for step in range(1, 3):
            time.sleep(random.uniform(0.015, 0.04))
            with rw.write_lock():
                shared_document["version"] += 1
                shared_document["content"] = f"atualizado-por-W{wid}-#{step}"
                active_r, writing = rw.snapshot()
                log(
                    f"[Escritor-{wid}] Escreveu v{shared_document['version']} "
                    f"({shared_document['content']!r}) | leitores_ativos={active_r}, escrevendo={writing}"
                )
                time.sleep(0.025)

    threads = [
        *[threading.Thread(target=reader, args=(i,)) for i in range(1, 4)],
        *[threading.Thread(target=writer, args=(i,)) for i in range(1, 3)],
    ]

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print("-" * 72)
    print(f"Versão final do documento: v{shared_document['version']} ({shared_document['content']!r})")
    print()


if __name__ == "__main__":
    _configure_stdout()
    random.seed(42)
    demo_bounded_buffer()
    demo_readers_writers()
