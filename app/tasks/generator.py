"""
tasks/generator.py

Генератор арифметических заданий 1–4 классов (ТЗ Этапа 3 §2): «Примеры»
(ввод только результата) и «Сравнение» (ввод знака).

GUI-независимый модуль без Qt и аудио — тестируется напрямую, как
dictation/queue_builder.py. Озвучка заданий — числа ЦИФРАМИ: фраза
для TTS передаётся как «Сколько будет: 5 плюс 3?», русский SAPI-голос
читает числа словами (решение этапа 0 §3.6; проверка голоса школы —
чек-лист этапа 6, fallback-пропись — только по её результату).

Ограничения (инварианты, проверяются тестами по 1000 заданий на класс):
- все операнды, промежуточные и окончательные результаты — целые и
  неотрицательные (никакого унарного минуса);
- деление — только без остатка (генератор строит a = b · q);
- ×/÷ — табличные (2 класс: на 2–5; 3–4: таблица 2–9), кроме сборных
  выражений 4 класса, где произведение ≤ 10 000;
- скобки: одна пара, порядок действий однозначен по записи; деление
  на выражение со скобками не генерируется;
- диапазоны по классам: 1 — 0–20, 2 — 0–100, 3 — 0–1000, 4 — 0–10 000;
- набор из 10 заданий — без дубликатов, типы заданий перемешаны
  (не 10 подряд одинаковых); в сравнении гарантированы все три исхода.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from recognition.math_table import math_speech

# Заданий в одной тренировке (ТЗ §2.3)
TASKS_PER_TRAINING = 10

# Максимальное число в диапазоне класса (ТЗ §2.1)
GRADE_LIMITS = {1: 20, 2: 100, 3: 1000, 4: 10000}

# Знаки в тексте заданий — те же глифы, что в мат-таблице (MATH_TABLE)
_MINUS = "−"
_TIMES = "×"
_DIVIDE = "÷"


@dataclass(frozen=True)
class Task:
    """Одно задание тренировки.

    prompt  — текст задания для экрана и БД (task_items.prompt):
              '5 + 3', '(3 − 1) + 5', '7 ? 4';
    correct — эталон ответа (task_items.correct): '8', '>';
    speech  — фраза озвучки для TTS (числа цифрами — SAPI читает их
              словами, знаки словами из MATH_PHRASES).

    Этап 4 (материалы предметов, ТЗ Этапа 4 §4.7):
    accepted — все допустимые эталоны ответа ('Тортила', 'Тортилла');
              пусто — только correct (арифметика этапа 3); в БД пишется
              первый эталон = correct, решено — по любому из accepted;
    kind     — тип материала: 'диктант' | 'вопрос' (слово диктанта не
              показывается на экране); арифметика — пустая строка.
    """
    prompt: str
    correct: str
    speech: str
    accepted: tuple[str, ...] = ()
    kind: str = ""


# ── Примеры: операнды и результаты — целые, неотрицательные ────────

def _mk_add(rng: random.Random, limit: int) -> tuple[str, str]:
    a = rng.randint(0, limit)
    b = rng.randint(0, limit - a)          # сумма не выходит за диапазон
    return f"{a} + {b}", str(a + b)


def _mk_sub(rng: random.Random, limit: int) -> tuple[str, str]:
    a = rng.randint(0, limit)
    b = rng.randint(0, a)                 # вычитаемое не больше уменьшаемого
    return f"{a} {_MINUS} {b}", str(a - b)


def _mk_mul(rng: random.Random, grade: int) -> tuple[str, str]:
    # 2 класс — таблицы на 2–5; 3–4 — табличные, таблица 2–9
    small_hi = 5 if grade == 2 else 9
    a = rng.randint(2, small_hi)
    b = rng.randint(2, 9)
    return f"{a} {_TIMES} {b}", str(a * b)


def _mk_div(rng: random.Random, grade: int) -> tuple[str, str]:
    # Обратное деление: делимое строится как произведение таблицы
    small_hi = 5 if grade == 2 else 9
    t = rng.randint(2, small_hi)
    q = rng.randint(2, 9)
    if rng.random() < 0.5:
        return f"{t * q} {_DIVIDE} {t}", str(q)     # 21 ÷ 3 = 7
    return f"{t * q} {_DIVIDE} {q}", str(t)          # 21 ÷ 7 = 3


def _split(rng: random.Random, total: int) -> tuple[int, int]:
    """a + b = total, оба слагаемых неотрицательные."""
    a = rng.randint(0, total)
    return a, total - a


def _mk_bracket(rng: random.Random, limit: int) -> tuple[str, str]:
    """Одна пара скобок, только ± (ТЗ §2.1, 3 класс; для 4 — те же
    формы в диапазоне до 10 000). Промежуточные результаты — внутри
    [0, limit] по построению, порядок действий однозначен по записи."""
    form = rng.randint(0, 5)
    if form == 0:      # a + (b − c)
        b = rng.randint(0, limit)
        c = rng.randint(0, b)
        a = rng.randint(0, limit - (b - c))
        return f"{a} + ({b} {_MINUS} {c})", str(a + b - c)
    if form == 1:      # a − (b − c)
        b = rng.randint(0, limit)
        c = rng.randint(0, b)
        a = rng.randint(b - c, limit)
        return f"{a} {_MINUS} ({b} {_MINUS} {c})", str(a - b + c)
    if form == 2:      # a − (b + c)
        s = rng.randint(0, limit)
        b, c = _split(rng, s)
        a = rng.randint(s, limit)
        return f"{a} {_MINUS} ({b} + {c})", str(a - s)
    if form == 3:      # (a + b) − c
        s = rng.randint(0, limit)
        a, b = _split(rng, s)
        c = rng.randint(0, s)
        return f"({a} + {b}) {_MINUS} {c}", str(s - c)
    if form == 4:      # (a − b) + c
        a = rng.randint(0, limit)
        b = rng.randint(0, a)
        c = rng.randint(0, limit - (a - b))
        return f"({a} {_MINUS} {b}) + {c}", str(a - b + c)
    # form == 5        # a + (b + c)
    s = rng.randint(0, limit)
    b, c = _split(rng, s)
    a = rng.randint(0, limit - s)
    return f"{a} + ({b} + {c})", str(a + s)


def _mk_compound(rng: random.Random, limit: int) -> tuple[str, str]:
    """Составное выражение 2–3 действий для 4 класса (ТЗ §2.1): × в
    сборных выражениях может быть не табличным, но произведение ≤ 10 000
    (многозначное × однозначное); деление остаётся табличным; деление
    на выражение со скобками не генерируется. Все промежуточные
    результаты — в [0, limit] по построению."""
    form = rng.randint(0, 8)
    if form == 0:      # a + b × c
        c = rng.randint(2, 9)
        b = rng.randint(2, min(999, limit // c))
        a = rng.randint(0, limit - b * c)
        return f"{a} + {b} {_TIMES} {c}", str(a + b * c)
    if form == 1:      # b × c − a
        c = rng.randint(2, 9)
        b = rng.randint(2, min(999, limit // c))
        a = rng.randint(0, b * c)
        return f"{b} {_TIMES} {c} {_MINUS} {a}", str(b * c - a)
    if form == 2:      # (a + b) × c
        c = rng.randint(2, 9)
        s = rng.randint(2, min(limit, limit // c))
        a, b = _split(rng, s)
        return f"({a} + {b}) {_TIMES} {c}", str(s * c)
    if form == 3:      # (a − b) × c + d
        c = rng.randint(2, 9)
        d = rng.randint(0, limit)                   # d ≤ limit, но сумма
        diff = rng.randint(0, min(limit, (limit - d) // c))
        a = rng.randint(diff, limit)
        b = a - diff
        return f"({a} {_MINUS} {b}) {_TIMES} {c} + {d}", str(diff * c + d)
    if form == 4:      # a ÷ b + c (деление табличное)
        t = rng.randint(2, 9)
        q = rng.randint(2, 9)
        c = rng.randint(0, limit - t * q)
        return f"{t * q} {_DIVIDE} {t} + {c}", str(q + c)
    if form == 5:      # a ÷ b − c
        t = rng.randint(2, 9)
        q = rng.randint(2, 9)
        c = rng.randint(0, q)
        return f"{t * q} {_DIVIDE} {t} {_MINUS} {c}", str(q - c)
    if form == 6:      # a + b × c − d (3 действия)
        c = rng.randint(2, 9)
        b = rng.randint(2, min(999, limit // c))
        a = rng.randint(0, limit - b * c)
        d = rng.randint(0, a + b * c)
        return f"{a} + {b} {_TIMES} {c} {_MINUS} {d}", str(a + b * c - d)
    if form == 7:      # a + b − c + d (3 действия, только ±)
        a = rng.randint(0, limit)
        b = rng.randint(0, limit - a)
        c = rng.randint(0, a + b)
        d = rng.randint(0, limit - (a + b - c))
        return f"{a} + {b} {_MINUS} {c} + {d}", str(a + b - c + d)
    # form == 8        # (a + b) × c − d (3 действия, скобки)
    c = rng.randint(2, 9)
    s = rng.randint(2, min(limit, limit // c))
    a, b = _split(rng, s)
    d = rng.randint(0, s * c)
    return f"({a} + {b}) {_TIMES} {c} {_MINUS} {d}", str(s * c - d)


def _example_speech(prompt: str) -> str:
    """Фраза озвучки примера: числа цифрами (SAPI читает словами),
    знаки словами из MATH_PHRASES; пробелы нормализуются — в промпте
    знаки обрамлены пробелами, а math_speech читает строку посимвольно
    (без нормализации выходили бы тройные пробелы)."""
    return " ".join(math_speech(prompt).split())


def _example_kinds(grade: int) -> list[str]:
    """Типы заданий класса; каждый гарантированно встречается в наборе."""
    if grade == 1:
        return ["add", "sub"]
    if grade == 2:
        return ["add", "sub", "mul", "div"]
    if grade == 3:
        return ["add", "sub", "mul", "div", "bracket"]
    return ["add", "sub", "mul", "div", "bracket", "compound"]


def _make_example(kind: str, grade: int, rng: random.Random) -> tuple[str, str]:
    limit = GRADE_LIMITS[grade]
    if kind == "add":
        return _mk_add(rng, limit)
    if kind == "sub":
        return _mk_sub(rng, limit)
    if kind == "mul":
        return _mk_mul(rng, grade)
    if kind == "div":
        return _mk_div(rng, grade)
    if kind == "bracket":
        return _mk_bracket(rng, limit)
    return _mk_compound(rng, limit)


def generate_examples(grade: int, count: int = TASKS_PER_TRAINING,
                      rng: random.Random | None = None) -> list[Task]:
    """Набор примеров класса: count заданий без дубликатов, типы
    перемешаны (каждый тип класса встречается хотя бы раз)."""
    if grade not in GRADE_LIMITS:
        raise ValueError(f"Класс должен быть 1..4, получен {grade}")
    rng = rng or random.Random()

    kinds = _example_kinds(grade)
    if count <= len(kinds):
        pool = kinds[:count]
    else:
        pool = kinds + [rng.choice(kinds) for _ in range(count - len(kinds))]
        rng.shuffle(pool)            # не 10 подряд одинаковых заданий

    tasks: list[Task] = []
    seen: set[str] = set()
    for kind in pool:
        prompt = correct = None
        for _ in range(200):         # без повторов в наборе
            p, c = _make_example(kind, grade, rng)
            if p not in seen:
                prompt, correct = p, c
                break
        assert prompt is not None, "не удалось собрать уникальное задание"
        seen.add(prompt)
        tasks.append(Task(
            prompt=prompt,
            correct=correct,
            speech=f"Сколько будет: {_example_speech(prompt)}?",
        ))
    return tasks


# ── Сравнение: все три исхода за серию, не подряд одинаковые ───────

def _spread_outcomes(count: int, rng: random.Random) -> list[str]:
    """Последовательность исходов: каждый из '<', '>', '=' встречается
    (при count ≥ 3), одинаковые не идут более двух подряд. Вперед всегда
    идёт символ с НАИБОЛЬШИМ остатком — иначе один из них скопится
    в конце серии (четыре подряд)."""
    symbols = ["<", ">", "="]
    if count < 3:
        return [rng.choice(symbols) for _ in range(count)]
    remaining = {s: count // 3 for s in symbols}
    for s in symbols[:count % 3]:
        remaining[s] += 1
    seq: list[str] = []
    prev1: str | None = None
    prev2: str | None = None
    for _ in range(count):
        allowed = [s for s in symbols if remaining[s] > 0]
        if prev1 is not None and prev2 == prev1:
            # третий одинаковый подряд запрещён — если это выполнимо
            if any(s != prev1 for s in allowed):
                allowed = [s for s in allowed if s != prev1]
        most = max(remaining[s] for s in allowed)
        s = rng.choice([s for s in allowed if remaining[s] == most])
        seq.append(s)
        remaining[s] -= 1
        prev2, prev1 = prev1, s
    return seq


def generate_comparison(grade: int, count: int = TASKS_PER_TRAINING,
                        rng: random.Random | None = None) -> list[Task]:
    """Набор пар на сравнение: числа из диапазона класса, все три
    исхода встречаются, пары не повторяются."""
    if grade not in GRADE_LIMITS:
        raise ValueError(f"Класс должен быть 1..4, получен {grade}")
    rng = rng or random.Random()
    limit = GRADE_LIMITS[grade]

    tasks: list[Task] = []
    seen: set[str] = set()
    for outcome in _spread_outcomes(count, rng):
        prompt = None
        for _ in range(200):         # без повторов в наборе
            if outcome == "=":
                a = rng.randint(0, limit)
                b = a
            elif outcome == "<":
                b = rng.randint(1, limit)
                a = rng.randint(0, b - 1)
            else:                    # ">"
                a = rng.randint(1, limit)
                b = rng.randint(0, a - 1)
            p = f"{a} ? {b}"
            if p not in seen:
                seen.add(p)
                prompt = p
                break
        assert prompt is not None, "не удалось собрать уникальную пару"
        tasks.append(Task(
            prompt=prompt,
            correct=outcome,
            # Числа подаются и озвучиваются целиком (ТЗ §2.2)
            speech=f"Сравните: {prompt.split(' ? ')[0]}"
                   f" и {prompt.split(' ? ')[1]}",
        ))
    return tasks
