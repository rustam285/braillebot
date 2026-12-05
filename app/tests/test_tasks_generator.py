"""
Генератор арифметических заданий (tasks/generator.py, ТЗ Этапа 3 §2):
по 1000 заданий на каждый класс и на каждый вид — все ограничения п. 2.1
(целые, неотрицательные, деление без остатка, табличные ×/÷, скобки
однозначны, диапазоны по классам), наборы из 10 без дубликатов, разумное
распределение типов; сравнение — все три исхода в наборе, не подряд
одинаковые. Модуль GUI-независимый — Qt не нужен (как queue_builder).
"""

import ast
import random

import pytest

from tasks.generator import (
    GRADE_LIMITS, TASKS_PER_TRAINING, Task,
    generate_comparison, generate_examples,
)

_SETS = 100   # 100 наборов по 10 = 1000 заданий на класс и вид


# ── Разбор выражения задания ───────────────────────────────────────

def _to_python(prompt: str) -> str:
    return prompt.replace("×", "*").replace("÷", "/").replace("−", "-")


def _op_count(node) -> int:
    """Число операций в выражении."""
    if isinstance(node, ast.BinOp):
        return 1 + _op_count(node.left) + _op_count(node.right)
    return 0


def _eval_node(node, limit: int, prompt: str) -> int:
    """Значение подвыражения + инварианты: целые, неотрицательные,
    в диапазоне класса, деление без остатка, никаких унарных операций."""
    if isinstance(node, ast.Constant):
        assert isinstance(node.value, int), f"нецелое число: {prompt}"
        assert 0 <= node.value <= limit, f"операнд вне диапазона: {prompt}"
        return node.value
    assert isinstance(node, ast.BinOp), f"унарная операция в {prompt}"
    assert isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)), \
        f"посторонняя операция в {prompt}"
    left = _eval_node(node.left, limit, prompt)
    right = _eval_node(node.right, limit, prompt)
    if isinstance(node.op, ast.Div):
        assert left % right == 0, f"деление с остатком: {prompt}"
        value = left // right
    elif isinstance(node.op, ast.Add):
        value = left + right
    elif isinstance(node.op, ast.Sub):
        value = left - right
    else:
        value = left * right
    assert 0 <= value <= limit, \
        f"промежуточный/итоговый результат вне [0, {limit}]: {prompt}"
    return value


def _parse(prompt: str):
    return ast.parse(_to_python(prompt), mode="eval").body


def _ops_of(prompt: str) -> list[str]:
    """Операторы в порядке появления ('+', '−', '×', '÷')."""
    return [ch for ch in prompt if ch in "+−×÷"]


def _is_compound(prompt: str) -> bool:
    """Составное выражение 4 класса: 2 действия с ×/÷ или 3 действия."""
    ops = _ops_of(prompt)
    return len(ops) >= 3 or (len(ops) == 2 and ("×" in ops or "÷" in ops))


def _check_mult(node, grade: int, prompt: str):
    if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Mult):
        return
    factors = []
    for side in (node.left, node.right):
        if isinstance(side, ast.Constant):
            factors.append(side.value)
    if grade == 2:
        # таблица на 2–5: меньший множитель 2..5, больший ≤ 9
        assert len(factors) == 2 and min(factors) >= 2 and max(factors) <= 9
        assert min(factors) <= 5, f"вне таблиц 2-5: {prompt}"
    elif grade == 3:
        assert len(factors) == 2, f"нетабличное умножение в 3 классе: {prompt}"
        assert all(2 <= f <= 9 for f in factors), prompt
    elif grade == 4:
        # простое табличное умножение — обе константы 2..9; в сборных
        # произведение ≤ 10 000 уже проверено диапазоном в _eval_node
        if _op_count(_parse(prompt)) == 1:
            assert len(factors) == 2 and all(2 <= f <= 9 for f in factors), \
                prompt
    _check_mult(node.left, grade, prompt)
    _check_mult(node.right, grade, prompt)


def _check_div(node, grade: int, prompt: str):
    if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Div):
        return
    assert isinstance(node.right, ast.Constant), \
        f"деление не на число: {prompt}"
    right = node.right.value
    left = _eval_node(node.left, GRADE_LIMITS[grade], prompt)
    quotient = left // right
    assert 2 <= right <= 9, f"нетабличный делитель: {prompt}"
    assert 2 <= quotient <= 9, f"нетабличное частное: {prompt}"
    if grade == 2:
        assert min(right, quotient) <= 5, f"вне таблиц 2-5: {prompt}"
        assert left <= 45, prompt
    _check_div(node.left, grade, prompt)
    _check_div(node.right, grade, prompt)


def _check_example_set(tasks: list[Task], grade: int):
    prompts = [t.prompt for t in tasks]
    assert len(tasks) == TASKS_PER_TRAINING
    assert len(set(prompts)) == TASKS_PER_TRAINING, "дубликаты в наборе"

    # каждый тип класса встречается — распределение не «10 подряд»
    assert any(_ops_of(p) == ["+"] for p in prompts), "нет сложения"
    assert any(_ops_of(p) == ["−"] for p in prompts), "нет вычитания"
    if grade >= 2:
        assert any(_ops_of(p) == ["×"] for p in prompts), "нет умножения"
        assert any(_ops_of(p) == ["÷"] for p in prompts), "нет деления"
    if grade >= 3:
        assert any("(" in p for p in prompts), "нет скобок"
    if grade == 4:
        assert any(_is_compound(p) for p in prompts), "нет составных"

    for task in tasks:
        # в тексте — только числа, скобки и знаки действий
        assert all(ch.isdigit() or ch in " +−×÷()" for ch in task.prompt)
        assert "(" not in task.prompt or "÷ (" not in task.prompt, \
            "деление на выражение со скобками"
        assert task.prompt.count("(") <= 1, "больше одной пары скобок"
        assert task.prompt.count("(") == task.prompt.count(")"), \
            "незакрытая скобка"

        tree = _parse(task.prompt)
        limit = GRADE_LIMITS[grade]
        value = _eval_node(tree, limit, task.prompt)
        assert task.correct == str(value), \
            f"эталон не совпадает со значением: {task.prompt}"
        if grade == 1:
            assert set(_ops_of(task.prompt)) <= {"+", "−"}, \
                "в 1 классе только сложение и вычитание"
        if grade == 2:
            assert "(" not in task.prompt, "скобки только с 3 класса"
        _check_mult(tree, grade, task.prompt)
        _check_div(tree, grade, task.prompt)

        # озвучка: числа цифрами, знаки словами — глифов в речи нет
        assert task.speech.startswith("Сколько будет: ")
        assert task.speech.endswith("?")
        assert "  " not in task.speech, "двойные пробелы в озвучке"
        assert not any(ch in task.speech for ch in "+−×÷()")
        for number in [n for n in task.prompt.split() if n.isdigit()]:
            assert number in task.speech


# ── Примеры: 1000 заданий на класс ────────────────────────────────

@pytest.mark.parametrize("grade", [1, 2, 3, 4])
def test_thousand_examples_per_grade(grade):
    total = 0
    for i in range(_SETS):
        tasks = generate_examples(grade, rng=random.Random(grade * 1000 + i))
        _check_example_set(tasks, grade)
        total += len(tasks)
    assert total == 1000


def test_example_errors_on_bad_grade():
    with pytest.raises(ValueError):
        generate_examples(5)
    with pytest.raises(ValueError):
        generate_examples(0)


def test_example_small_count():
    """Меньше типов, чем в наборе: не падает, без дубликатов."""
    tasks = generate_examples(1, count=1, rng=random.Random(7))
    assert len(tasks) == 1 and isinstance(tasks[0], Task)
    tasks = generate_examples(3, count=2, rng=random.Random(7))
    assert len({t.prompt for t in tasks}) == 2


# ── Сравнение: 1000 пар на класс ─────────────────────────────────

def _check_comparison_set(tasks: list[Task], grade: int):
    prompts = [t.prompt for t in tasks]
    assert len(tasks) == TASKS_PER_TRAINING
    assert len(set(prompts)) == TASKS_PER_TRAINING, "дубликаты в наборе"

    limit = GRADE_LIMITS[grade]
    outcomes = []
    for task in tasks:
        left, right = task.prompt.split(" ? ")
        a, b = int(left), int(right)
        assert 0 <= a <= limit and 0 <= b <= limit, "вне диапазона класса"
        expected = "<" if a < b else (">" if a > b else "=")
        assert task.correct == expected
        outcomes.append(task.correct)
        assert task.speech == f"Сравните: {left} и {right}"

    # все три исхода встречаются (ТЗ §2.2)
    assert set(outcomes) == {"<", ">", "="}
    # не подряд одинаковые: максимум две одинаковые подряд
    for i in range(2, len(outcomes)):
        assert not (outcomes[i] == outcomes[i - 1] == outcomes[i - 2]), \
            f"три одинаковых исхода подряд: {outcomes}"


@pytest.mark.parametrize("grade", [1, 2, 3, 4])
def test_thousand_comparisons_per_grade(grade):
    total = 0
    for i in range(_SETS):
        tasks = generate_comparison(
            grade, rng=random.Random(grade * 1000 + i))
        _check_comparison_set(tasks, grade)
        total += len(tasks)
    assert total == 1000


def test_comparison_all_outcomes_in_small_set():
    tasks = generate_comparison(2, count=3, rng=random.Random(1))
    assert sorted(t.correct for t in tasks) == ["<", "=", ">"]


def test_comparison_errors_on_bad_grade():
    with pytest.raises(ValueError):
        generate_comparison(5)
