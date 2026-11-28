# Documentação Técnica — Monitor de Sistemas Operacionais

- **Disciplina:** Sistemas Operacionais
- **Curso:** Análise e Desenvolvimento de Sistemas (ADS) — IFPI (Campus Teresina Central)
- **Linguagem:** Python 3 (somente biblioteca padrão: `threading`, `collections`, `contextlib`, `functools`, `unittest`)
- **Modelo de Sincronização:** Monitor de Hoare (*signal-and-wait*) implementado sobre Semáforos

---

## Sumário

1. [Fundamentação Teórica](#1-fundamentação-teórica)
2. [Construção do Monitor com Semáforos (Semântica de Hoare)](#2-construção-do-monitor-com-semáforos-semântica-de-hoare)
3. [Comparativo: Semântica de Hoare vs. Semântica de Mesa](#3-comparativo-semântica-de-hoare-vs-semântica-de-mesa)
4. [Arquitetura e Referência da API](#4-arquitetura-e-referência-da-api)
5. [Estudos de Caso Clássicos](#5-estudos-de-caso-clássicos)
6. [Estratégia de Testes e Verificação de Invariantes](#6-estratégia-de-testes-e-verificação-de-invariantes)
7. [Referências Bibliográficas](#7-referências-bibliográficas)

---

## 1. Fundamentação Teórica

### 1.1 O problema da sincronização de baixo nível

Em sistemas concorrentes, múltiplas threads ou processos acessam recursos compartilhados simultaneamente. Primitivas de baixo nível como **semáforos** são poderosas, mas suscetíveis a erros sutis de programação quando manipuladas diretamente pelo desenvolvedor:

- Inverter a ordem de `wait(mutex)` e `signal(mutex)` pode quebrar a exclusão mútua;
- Esquecer um `signal()` (por exemplo, em um `return` antecipado ou exceção) causa **deadlock** permanente;
- Usar `wait()` no semáforo errado gera condições de corrida (*race conditions*) difíceis de reproduzir.

### 1.2 O conceito de Monitor

Proposto por **Per Brinch Hansen (1973)** e formalizado por **C. A. R. Hoare (1974)**, o **Monitor** é um Tipo Abstrato de Dados (TAD) de sincronização que encapsula, em uma única unidade estrutural:

1. **Dados compartilhados privados**: acessíveis exclusivamente pelos procedimentos declarados no monitor;
2. **Procedimentos sincronizados**: cuja execução é garantidamente mutuamente exclusiva (no máximo uma thread executa dentro do monitor em qualquer instante);
3. **Variáveis de condição (*condition variables*)**: filas associadas a predicados lógicos que permitem a uma thread suspender-se temporariamente (liberando o monitor) até que outra thread altere o estado e a notifique.

```mermaid
flowchart TB
    subgraph ENTRADA["Fila de Entrada do Monitor"]
        E1["Thread A aguardando _mutex"]
        E2["Thread B aguardando _mutex"]
    end

    subgraph MONITOR["Monitor (Exclusão Mútua Estrita)"]
        STATE["Estado Compartilhado Privado"]
        PROC["Procedimento @synchronized em execução (máx. 1 thread)"]
        URGENT["Fila Urgente (_next, _next_count)"]
        subgraph CONDS["Variáveis de Condição"]
            C1["Condição X (_sem, _count)"]
            C2["Condição Y (_sem, _count)"]
        end
    end

    ENTRADA -->|"acquire(_mutex)"| PROC
    PROC <--> STATE
    PROC -->|"x.wait() libera monitor"| C1
    PROC -->|"x.signal() transfere controle"| URGENT
    C1 -->|"acorda imediatamente"| PROC
    URGENT -->|"prioridade na saída/wait"| PROC
```

---

## 2. Construção do Monitor com Semáforos (Semântica de Hoare)

A implementação em [`monitor.py`](../monitor.py) segue fielmente a construção clássica apresentada por **Silberschatz, Galvin & Gagne** (baseada no artigo original de Hoare):

### 2.1 Estruturas internas

- `_mutex = Semaphore(1)`: semáforo binário que protege a entrada do monitor.
- `_next = Semaphore(0)` e `_next_count = 0`: semáforo e contador da **fila urgente**, onde aguardam as threads que executaram `signal()`.
- Para cada `ConditionVariable`:
  - `_sem = Semaphore(0)`: semáforo onde as threads bloqueiam em `wait()`.
  - `_count = 0`: quantidade de threads atualmente esperando nessa condição.
- Controle adicional de segurança:
  - `_owner`: identificador (`threading.get_ident()`) da thread atualmente dentro do monitor.
  - `_recursion_depth`: contador para permitir **reentrância** (quando um método `@synchronized` chama outro método `@synchronized` do mesmo monitor sem provocar autodeadlock).

### 2.2 Protocolo das operações

1. **Entrada (`_enter`)**:
   - Se `_owner == tid`, apenas incrementa `_recursion_depth` e retorna.
   - Caso contrário, executa `_mutex.acquire()`, define `_owner = tid` e `_recursion_depth = 1`.

2. **Saída (`_exit`)** — sempre executada em bloco `try...finally`:
   - Decrementa `_recursion_depth`; se ainda for `> 0`, apenas retorna.
   - Define `_owner = None`.
   - Se `_next_count > 0`, executa `_next.release()` (devolve o controle à fila urgente); caso contrário, executa `_mutex.release()`.

3. **Espera (`cond.wait()`)**:
   - Valida posse do monitor (`_assert_owner`), salva `_recursion_depth`, incrementa `cond._count` e limpa `_owner`/`_recursion_depth`.
   - Libera o monitor priorizando a fila urgente (`_next.release()` se `_next_count > 0`, senão `_mutex.release()`).
   - Bloqueia em `cond._sem.acquire()`.
   - Ao acordar, recebe a posse diretamente da thread sinalizadora, restaura `_owner`/`_recursion_depth` e decrementa `cond._count`.

4. **Sinalização (`cond.signal()`)**:
   - Valida posse do monitor.
   - Se `cond._count == 0`, não tem efeito (em monitores, `signal()` não é acumulado, ao contrário de semáforos).
   - Se `cond._count > 0`:
     - Salva `_recursion_depth`, incrementa `_next_count` e limpa `_owner`/`_recursion_depth`.
     - Executa `cond._sem.release()` para acordar uma thread esperando em `cond`.
     - Bloqueia imediatamente em `_next.acquire()`, transferindo a exclusão mútua à thread acordada.
     - Quando a thread acordada sai do monitor (ou executa outro `wait()`), a sinalizadora acorda de `_next.acquire()`, restaura `_owner`/`_recursion_depth` e decrementa `_next_count`.

5. **Difusão (`cond.broadcast()`)**:
   - Registra `waiters = cond._count` no instante da chamada e executa `cond.signal()` até `waiters` vezes (enquanto `cond._count > 0`). O limite fixo `waiters` evita laços infinitos caso uma thread acordada volte a chamar `wait()` na mesma condição.

### 2.3 Diagrama de Sequência — Semântica *signal-and-wait*

```mermaid
sequenceDiagram
    participant T1 as Thread 1 (Waiter)
    participant MON as Monitor (_mutex / _next)
    participant T2 as Thread 2 (Signaler)
    participant T3 as Thread 3 (Externa)

    T1->>MON: _enter() -> acquire(_mutex)
    T1->>MON: cond.wait() -> _count++, release(_mutex), bloqueia em _sem
    T2->>MON: _enter() -> acquire(_mutex)
    T3->>MON: _enter() -> bloqueia em _mutex
    T2->>MON: cond.signal() -> _next_count++, release(_sem), bloqueia em _next
    MON-->>T1: Transfere exclusão mútua imediatamente
    Note over T1: Executa seção crítica com condição garantida
    T1->>MON: _exit() -> _next_count > 0 -> release(_next)
    MON-->>T2: Retoma controle ANTES da Thread 3
    T2->>MON: _exit() -> _next_count == 0 -> release(_mutex)
    MON-->>T3: Entra no monitor
```

### 2.4 Ausência de *lost wakeups*

Mesmo se uma thread em `wait()` for preemptada pelo escalonador do SO exatamente entre liberar `_mutex` e chamar `_sem.acquire()`, outra thread que chamar `signal()` encontrará `_count > 0` e incrementará `_sem` de `0` para `1`. Como `_sem` é um semáforo (que acumula permissões), quando a primeira thread executar `_sem.acquire()`, ela consumirá imediatamente a permissão sem bloquear indefinidamente.

---

## 3. Comparativo: Semântica de Hoare vs. Semântica de Mesa

| Critério | Semântica de Hoare (*signal-and-wait*) | Semântica de Mesa (*signal-and-continue*) |
|---|---|---|
| Comportamento do `signal()` | Transfere o controle imediatamente para a thread acordada; a sinalizadora espera na fila urgente `_next`. | A sinalizadora continua executando até sair do monitor; a acordada volta à fila de entrada `_mutex`. |
| Teste da condição | Um `if` é suficiente, pois nenhuma outra thread executa entre o `signal()` e a retomada do `wait()`. | Exige obrigatoriamente um laço `while`, pois outra thread pode alterar o estado antes da acordada readquirir o lock. |
| Exemplos clássicos | Hoare (1974), literatura de SO (Silberschatz). | POSIX `pthread_cond_t`, Java `synchronized`/`wait`/`notify`, Python `threading.Condition`, C++ `std::condition_variable`. |
| Custo de escalonamento | Mais trocas de contexto imediatas por sinalização. | Menos trocas de contexto (preferida em implementações de produção). |
| Suporte a protocolos com guarda de justiça | Permite acordar lotes com condição de justiça sem reavaliação espúria (ex.: `start_read` em Leitores/Escritores). | Requer variáveis de estado extras (como contadores de turno/geração) para manter justiça sob `while`. |

---

## 4. Arquitetura e Referência da API

### 4.1 `monitor.py`

#### Classe `Monitor`

| Método | Descrição |
|---|---|
| `new_condition(name: str = "") -> ConditionVariable` | Cria e vincula uma variável de condição ao monitor. |
| `critical_section() -> ContextManager[None]` | Context manager para delimitar entrada e saída seguras do monitor. |
| `_enter()` / `_exit()` | Métodos internos que gerenciam `_mutex`, `_next`, `_owner` e `_recursion_depth`. |

#### Classe `ConditionVariable`

| Método / Propriedade | Requisito | Descrição |
|---|---|---|
| `wait()` | Posse do monitor | Libera o monitor e suspende a thread até receber `signal()` ou `broadcast()`. |
| `signal()` | Posse do monitor | Acorda uma thread esperando na condição e cede o controle (Hoare). |
| `broadcast()` | Posse do monitor | Acorda todas as threads atualmente esperando na condição. |
| `empty() -> bool` | Posse do monitor | Retorna `True` se não houver threads aguardando nesta condição. |
| `waiting_count -> int` | Posse do monitor | Retorna o número de threads aguardando nesta condição. |

> Chamar qualquer operação de `ConditionVariable` fora do monitor lança `RuntimeError`.

#### Decorador `@synchronized`

Envolve métodos de subclasses de `Monitor` com `with self.critical_section():`, garantindo exclusão mútua e liberação automática mesmo quando uma exceção é lançada.

---

## 5. Estudos de Caso Clássicos

### 5.1 Produtor-Consumidor com Buffer Limitado ([`bounded_buffer.py`](../bounded_buffer.py))

A classe `BoundedBufferMonitor[T]` implementa uma fila FIFO limitada com duas variáveis de condição:

- `_not_full`: produtores aguardam quando `len(_buffer) == _capacity`.
- `_not_empty`: consumidores aguardam quando `len(_buffer) == 0`.

**Invariantes mantidos:**
1. `0 <= len(_buffer) <= _capacity` em qualquer instante;
2. Nenhum item é perdido ou duplicado;
3. A ordem FIFO é preservada no consumo;
4. Embora `if` seja suficiente na semântica de Hoare, `put()` e `get()` utilizam `while` como prática defensiva sem perda de comportamento.

**Operações públicas:** `put(item, producer_name)`, `get(consumer_name)`, `size()`, `stats()`.

### 5.2 Leitores e Escritores sem *Starvation* ([`readers_writers.py`](../readers_writers.py))

A classe `ReadersWritersMonitor` coordena o acesso concorrente a um recurso externo (a leitura e a escrita acontecem **fora** do monitor para permitir leitores paralelos):

- **Múltiplos leitores simultâneos**: `start_read()` incrementa `_active_readers` e chama `_can_read.signal()` em cascata para liberar imediatamente todos os leitores do lote atual.
- **Escrita estritamente exclusiva**: `start_write()` aguarda em `_can_write` enquanto houver escritor ativo ou qualquer leitor ativo (`_writing or _active_readers > 0`).
- **Prevenção de *starvation* (justiça)**:
  - Novos leitores que chegam enquanto há escritores esperando (`not _can_write.empty()`) aguardam em `_can_read`, evitando inanição de escritores.
  - Ao terminar uma escrita (`end_write()`), se houver leitores aguardando (`not _can_read.empty()`), o turno é passado aos leitores, evitando inanição de leitores.
  - Em `start_read()`, utiliza-se `if self._writing or not self._can_write.empty():` (e não `while`), aproveitando a garantia de transferência direta de Hoare para que o lote de leitores liberado por `end_write()` possa prosseguir mesmo que outros escritores ainda aguardem sua próxima vez em `_can_write`.

**Operações públicas:** `start_read()`, `end_read()`, `start_write()`, `end_write()`, `read_lock()`, `write_lock()`, `snapshot()`.

---

## 6. Estratégia de Testes e Verificação de Invariantes

A suíte [`test_monitor.py`](../test_monitor.py) valida 8 propriedades críticas sob execução concorrente real:

| Teste | Propriedade Validada |
|---|---|
| `test_mutual_exclusion_under_stress` | 12 threads × 250 incrementos com `time.sleep(0)` forçando preempção: `max_concurrent == 1` e soma exata `3000`. |
| `test_hoare_signal_and_wait_semantics` | Verifica a sequência exata `[waiter:before_wait, signaler:before_signal, waiter:after_wait, signaler:after_signal]`, comprovando que a thread acordada roda antes da sinalizadora continuar. |
| `test_urgent_queue_has_priority_over_entry_queue` | Comprova que a sinalizadora na fila urgente (`_next`) retoma o monitor antes de uma thread externa aguardando em `_mutex`. |
| `test_condition_methods_require_monitor_ownership` | Verifica que `wait()`, `signal()`, `broadcast()` e `empty()` fora do monitor lançam `RuntimeError`. |
| `test_reentrancy_and_exception_safety` | Valida chamada reentrante (`outer()` chamando `inner()`) e liberação do lock após exceção sem provocar deadlock. |
| `test_broadcast_wakes_all_waiting_threads` | Garante que 8 threads bloqueadas em um portão sejam todas acordadas corretamente por `broadcast()`. |
| `test_producers_consumers_stress` | 5 produtores × 80 itens e 5 consumidores em buffer de capacidade 4: 400 itens conservados sem perdas, duplicações, violações de capacidade ou deadlocks. |
| `test_exclusive_writes_and_concurrent_reads` | 6 leitores (180 leituras) e 3 escritores (45 escritas): zero sobreposição entre leitores e escritores, zero escrita concorrente e confirmação de paralelismo real entre leitores (`max_concurrent_readers >= 2`). |

### Execução

```bash
python -m unittest test_monitor.py -v
python demo.py
```

---

## 7. Referências Bibliográficas

1. **HOARE, C. A. R.** *Monitors: An Operating System Structuring Concept*. Communications of the ACM, v. 17, n. 10, p. 549–557, out. 1974.
2. **BRINCH HANSEN, P.** *Operating System Principles*. Englewood Cliffs: Prentice-Hall, 1973.
3. **SILBERSCHATZ, A.; GALVIN, P. B.; GAGNE, G.** *Operating System Concepts* (*Fundamentos de Sistemas Operacionais*). 9ª/10ª ed. Wiley / LTC.
4. **TANENBAUM, A. S.; BOS, H.** *Modern Operating Systems* (*Sistemas Operacionais Modernos*). 4ª ed. Pearson, 2015.
5. **LAMPSON, B. W.; REDELL, D. D.** *Experience with Processes and Monitors in Mesa*. Communications of the ACM, v. 23, n. 2, p. 105–117, fev. 1980.
