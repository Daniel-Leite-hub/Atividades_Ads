# Monitor em Sistemas Operacionais (Python — Semântica de Hoare)

Atividade da disciplina **Sistemas Operacionais** — Graduação em **Análise e Desenvolvimento de Sistemas (ADS) — IFPI (Campus Teresina Central)**.

Este projeto implementa, do zero, um **Monitor de sincronização de Sistemas Operacionais** construído a partir de **semáforos** (`threading.Semaphore`), seguindo o modelo clássico de **C. A. R. Hoare (1974)** e **Silberschatz (*Operating System Concepts*)**, acompanhado de dois problemas clássicos de concorrência, demonstração prática e suíte de testes automatizados.

> 📖 **Documentação técnica e teórica completa:** acesse [docs/DOCUMENTACAO.md](docs/DOCUMENTACAO.md) para consultar a fundamentação teórica, diagramas de arquitetura e sequência, análise Hoare vs. Mesa, referência completa da API e detalhamento dos testes.

---

## 🎯 Objetivos da Atividade

- Implementar o mecanismo interno de um **Monitor** utilizando primitivas de baixo nível (semáforos), sem depender de monitores nativos da linguagem.
- Garantir **exclusão mútua automática** na entrada e saída dos procedimentos do monitor (inclusive diante de exceções e chamadas reentrantes).
- Implementar **variáveis de condição** (`wait`, `signal`, `broadcast`, `empty`) com **fila urgente** (`_next`), reproduzindo a semântica **Hoare (*signal-and-wait*)**.
- Aplicar o monitor na resolução de dois problemas clássicos de Sistemas Operacionais:
  1. **Produtor-Consumidor com Buffer Limitado** (`BoundedBufferMonitor`);
  2. **Leitores e Escritores livre de *starvation*** (`ReadersWritersMonitor`).
- Validar rigorosamente as propriedades de sincronização com testes unitários e de estresse concorrente.

---

## 🧱 Arquitetura Resumida

```mermaid
flowchart LR
    T["Threads externas"] --> M["Fila de entrada<br/>_mutex = Semaphore(1)"]
    M --> BODY["Região Crítica do Monitor<br/>(apenas 1 thread ativa)"]
    BODY -->|"cond.wait()"| CV["Variável de Condição<br/>_sem = Semaphore(0)"]
    CV -->|"cond.signal()"| BODY
    BODY -->|"signal() pausa sinalizadora"| U["Fila urgente<br/>_next = Semaphore(0)"]
    U -->|"Prioridade na saída/wait"| BODY
```

| Componente | Responsabilidade |
|---|---|
| `_mutex` (`Semaphore(1)`) | Garante exclusão mútua para threads que tentam entrar no monitor. |
| `_next` (`Semaphore(0)`) + `_next_count` | Fila urgente da semântica de Hoare: mantém threads que chamaram `signal()` e têm prioridade ao retomar o monitor. |
| `ConditionVariable` | Fila de espera associada a uma condição lógica (`wait`, `signal`, `broadcast`, `empty`, `waiting_count`). |
| `@synchronized` / `critical_section()` | Automatiza entrada/saída segura do monitor, com reentrância e proteção `try...finally`. |

---

## 📂 Estrutura de Arquivos

```text
Monitor_SO/
├── docs/
│   └── DOCUMENTACAO.md   # Documentação teórica, diagramas, API e análise de testes
├── monitor.py            # Núcleo do Monitor (Monitor, ConditionVariable, @synchronized)
├── bounded_buffer.py     # Estudo de caso 1: Produtor-Consumidor (Buffer Limitado)
├── readers_writers.py    # Estudo de caso 2: Leitores e Escritores (sem starvation)
├── demo.py               # Simulação prática com log temporal dos eventos
├── test_monitor.py       # Suíte de testes unitários e de estresse concorrente (8 testes)
├── .gitignore
└── README.md
```

---

## ⚙️ Pré-requisitos

- **Python 3.10+** (utiliza apenas a biblioteca padrão — **zero dependências externas**).

---

## ▶️ Como Executar

### 1. Executar a demonstração prática

```bash
python demo.py
```

A demonstração executa dois cenários com timestamps em milissegundos:
- **Demo 1 (Produtor-Consumidor)**: 2 produtores e 2 consumidores compartilhando um buffer de capacidade 3, evidenciando bloqueios em `wait(not_full)` e retomada imediata após `signal()`.
- **Demo 2 (Leitores e Escritores)**: 3 leitores e 2 escritores compartilhando um documento versionado, evidenciando leituras simultâneas (`leitores_ativos > 1`) e escritas estritamente exclusivas (`leitores_ativos = 0, escrevendo = True`).

### 2. Executar a suíte de testes automatizados

```bash
python -m unittest test_monitor.py -v
```

Saída esperada:

```text
test_producers_consumers_stress ... ok
test_broadcast_wakes_all_waiting_threads ... ok
test_condition_methods_require_monitor_ownership ... ok
test_hoare_signal_and_wait_semantics ... ok
test_mutual_exclusion_under_stress ... ok
test_reentrancy_and_exception_safety ... ok
test_urgent_queue_has_priority_over_entry_queue ... ok
test_exclusive_writes_and_concurrent_reads ... ok

Ran 8 tests in ~0.35s — OK
```

---

## 🔍 Exemplo de Uso do Monitor

```python
from monitor import Monitor, synchronized


class ContadorSincronizado(Monitor):
    def __init__(self) -> None:
        super().__init__()
        self._valor = 0
        self._nao_zero = self.new_condition("nao_zero")

    @synchronized
    def incrementar(self) -> None:
        self._valor += 1
        self._nao_zero.signal()

    @synchronized
    def decrementar(self) -> int:
        while self._valor == 0:
            self._nao_zero.wait()
        self._valor -= 1
        return self._valor
```

---

## 📚 Referências

- **HOARE, C. A. R.** *Monitors: An Operating System Structuring Concept*. Communications of the ACM, v. 17, n. 10, p. 549–557, 1974.
- **SILBERSCHATZ, A.; GALVIN, P. B.; GAGNE, G.** *Fundamentos de Sistemas Operacionais*. LTC.
- **TANENBAUM, A. S.; BOS, H.** *Sistemas Operacionais Modernos*. Pearson.
