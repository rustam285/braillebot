"""
tasks — задания по математике (этап 3 ТЗ).

generator.py — GUI-независимый генератор примеров и сравнений 1–4
классов (без повторов, табличные ×/÷, скобки однозначны);
module.py — машина тренировки: 3 попытки на задание, оценка 2–5,
сохранение в task_results/task_items/task_attempts (модель этапа 2).
"""

from .generator import (
    GRADE_LIMITS,
    TASKS_PER_TRAINING,
    Task,
    generate_comparison,
    generate_examples,
)
from .module import TaskModule, answer_is_correct

__all__ = [
    "GRADE_LIMITS",
    "TASKS_PER_TRAINING",
    "Task",
    "generate_comparison",
    "generate_examples",
    "TaskModule",
    "answer_is_correct",
]
