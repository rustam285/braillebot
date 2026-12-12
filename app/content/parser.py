"""
content/parser.py

Чтение материалов предметов из файла Excel по шаблону (ТЗ Этапа 4 §1)
и сбор тренировки из строк темы (ТЗ §4.4).

GUI-независимый модуль (как tasks/generator.py): без Qt, аудио и БД —
тестируется напрямую. Файл читает openpyxl (чистый Python, этап 4:
зависимость зафиксирована в app/requirements.txt).

Колонки шаблона (первая строка листа — заголовки, лист один):
    Класс | Предмет | Тема | Тип | Текст | Ответы

Правила валидации строки (нарушение = строка отклоняется с номером
строки Excel и причиной; остальные строки загружаются):
- «Класс» — целое от 1 до 11;
- «Предмет», «Тема», «Текст» — непустые;
- «Тип» — ровно «диктант» или «вопрос»;
- слово диктанта и каждый эталон ответа — ОДНО слово из русских букв
  (включая «ё»), без пробелов, цифр и знаков препинания: ученик
  набирает ответ только буквами Брайля (ТЗ §5.1 — ответы с цифрами,
  пробелами и знаками препинания отклоняются);
- несколько эталонов — через «;» в одной ячейке; для диктанта колонку
  «Ответы» можно оставить пустой — эталоном станет само слово;
- предметы в одном файле можно смешивать (строки разных предметов
  относятся каждый к своему предмету);
- пустые строки листа пропускаются молча.

Ошибки уровня файла (нет файла, не .xlsx, нет листа/заголовков) —
ContentFileError с понятным русским текстом (админ-панель показывает
его учителю целиком).
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from pathlib import Path

from tasks.generator import Task

# Заголовки первой строки листа (ТЗ §1); порядок фиксирует колонки
HEADERS = ("Класс", "Предмет", "Тема", "Тип", "Текст", "Ответы")

# Допустимые типы строки (ТЗ §1: «ровно диктант или вопрос»)
KINDS = ("диктант", "вопрос")

# Заданий в одной тренировке темы (ТЗ §4.4: 10; меньше — все)
TASKS_PER_TOPIC = 10

# Границы школьного класса (едины с CHECK content_items)
MIN_CLASS = 1
MAX_CLASS = 11

# Одно слово из русских букв, включая «ё» (регистр любой)
_WORD_RE = re.compile(r"^[а-яёА-ЯЁ]+$")

# Причины отклонения строк — простым русским языком для учителя
_BAD_CLASS = "класс должен быть целым числом от 1 до 11"
_BAD_WORD = ("слово диктанта должно быть одним словом из русских букв, "
             "без пробелов, цифр и знаков препинания")
_BAD_ANSWER = ("ответ должен быть одним словом из русских букв, без "
               "пробелов, цифр и знаков препинания")
_NO_ANSWER = "вопросу нужен ответ: заполните колонку «Ответы»"


@dataclass(frozen=True)
class ContentRow:
    """Одна валидная строка шаблона — материал для хранения в БД.

    answers — эталоны ответа; у диктанта с пустой колонкой «Ответы»
    эталон — само слово (дополняет парсер, а не учитель).
    """
    klass: int
    subject: str
    topic: str
    kind: str                 # 'диктант' | 'вопрос'
    text: str                 # слово (диктант) или вопрос
    answers: tuple[str, ...]  # эталоны; первый — эталон для task_items


@dataclass(frozen=True)
class RowError:
    """Отклонённая строка: номер строки Excel и причина для учителя."""
    row_no: int
    reason: str


class ContentFileError(Exception):
    """Ошибка уровня файла: понятный русский текст для учителя."""


# ── Ячейки ─────────────────────────────────────────────────────────

def _cell_text(value) -> str:
    """Текст ячейки без краевых пробелов (пустая ячейка → '')."""
    if value is None:
        return ""
    return str(value).strip()


def _parse_class(value) -> tuple[int | None, str | None]:
    """«Класс» — целое 1..11. Возврат (класс, None) или (None, причина)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, "не указан класс: " + _BAD_CLASS
    if isinstance(value, bool):
        return None, _BAD_CLASS
    klass = None
    if isinstance(value, int):
        klass = value
    elif isinstance(value, float):
        # числовые ячейки Excel приходят числом; 5.0 — то же, что 5
        if value.is_integer():
            klass = int(value)
    else:
        text = _cell_text(value)
        if text.isdigit():
            klass = int(text)
    if klass is None or not (MIN_CLASS <= klass <= MAX_CLASS):
        return None, _BAD_CLASS
    return klass, None


def _parse_answers(value, kind: str) -> tuple[list[str], str | None]:
    """Эталоны из ячейки «Ответы» через «;». Для диктанта пустая ячейка
    допустима (эталон = слово — дополнит вызывающий); для вопроса
    обязательна (ТЗ §1). Возврат (эталоны, None) или ([], причина)."""
    parts = [p.strip() for p in _cell_text(value).split(";")]
    parts = [p for p in parts if p]      # пустые куски («;;») не считаем
    if not parts:
        return ([], None) if kind == "диктант" else ([], _NO_ANSWER)
    for part in parts:
        if not _WORD_RE.match(part):
            return [], _BAD_ANSWER
    return parts, None


def _parse_row(values) -> tuple[ContentRow | None, str | None]:
    """Валидация одной строки шаблона: (материал, None) или (None, причина)."""
    cells = list(values) + [None] * len(HEADERS)
    raw_class, raw_subject, raw_topic, raw_kind, raw_text, raw_answers = \
        cells[:len(HEADERS)]

    klass, err = _parse_class(raw_class)
    if err is not None:
        return None, err
    subject = _cell_text(raw_subject)
    if not subject:
        return None, "не указан предмет"
    topic = _cell_text(raw_topic)
    if not topic:
        return None, "не указана тема"
    kind = _cell_text(raw_kind)
    if kind not in KINDS:
        return None, "тип должен быть «диктант» или «вопрос»"
    text = _cell_text(raw_text)
    if not text:
        return None, "не указан текст: слово для диктанта или вопрос"
    if kind == "диктант" and not _WORD_RE.match(text):
        return None, _BAD_WORD
    answers, err = _parse_answers(raw_answers, kind)
    if err is not None:
        return None, err
    if not answers:
        answers = [text]   # диктант без ответов: эталон — само слово
    row = ContentRow(klass, subject, topic, kind, text, tuple(answers))
    return row, None


# ── Файл ───────────────────────────────────────────────────────────

def _require_file(path) -> Path:
    """Проверки уровня файла до разбора (ТЗ §3): понятные сообщения."""
    file = Path(path)
    if not file.is_file():
        raise ContentFileError(f"Файл не найден: {file.name}")
    if file.suffix.lower() != ".xlsx":
        raise ContentFileError(
            "Выбранный файл — не Excel. Нужен файл с расширением .xlsx, "
            "заполненный по шаблону «шаблон_материалов.xlsx»")
    return file


def parse_workbook(path) -> tuple[list[ContentRow], list[RowError]]:
    """Читает первый лист книги Excel: (валидные строки, отклонённые).

    Бросает ContentFileError с русским текстом, если файл не открыть
    (нет файла, не .xlsx, повреждён, нет листа или заголовков).
    """
    file = _require_file(path)
    from openpyxl import load_workbook   # импорт после проверок: файл

    try:
        wb = load_workbook(file, read_only=True, data_only=True)
    except Exception:
        raise ContentFileError(
            "Не удалось открыть файл. Убедитесь, что это не повреждённый "
            "файл Excel (.xlsx), созданный по шаблону")
    try:
        if not wb.sheetnames:
            raise ContentFileError("В файле нет ни одного листа")
        ws = wb.worksheets[0]            # шаблон — один лист
        rows = ws.iter_rows(min_row=1, max_col=len(HEADERS),
                            values_only=True)
        try:
            header = next(rows)
        except StopIteration:
            raise ContentFileError(
                "Первая строка листа должна содержать заголовки: "
                + ", ".join(HEADERS))
        got = tuple(
            _cell_text(v)
            for v in (list(header) + [None] * len(HEADERS))[:len(HEADERS)]
        )
        if got != HEADERS:
            raise ContentFileError(
                "Первая строка листа должна содержать заголовки: "
                + ", ".join(HEADERS))

        valid: list[ContentRow] = []
        rejected: list[RowError] = []
        for row_no, values in enumerate(rows, start=2):
            cells = list(values or []) + [None] * len(HEADERS)
            if all(not _cell_text(v) for v in cells[:len(HEADERS)]):
                continue                 # пустая строка — молча
            row, err = _parse_row(cells)
            if err is None:
                valid.append(row)
            else:
                rejected.append(RowError(row_no, err))
        return valid, rejected
    finally:
        wb.close()


# ── Тренировка из материалов ───────────────────────────────────────

def _task_from_row(row) -> Task:
    """Одно задание тренировки из материала темы. Формат строки —
    ContentRow (парсер Excel) или dict (StudentDB.get_content_tasks):
    {'kind': str, 'text': str, 'answers': [str, ...]}."""
    if isinstance(row, dict):
        kind, text, answers = row["kind"], row["text"], row["answers"]
    else:
        kind, text, answers = row.kind, row.text, row.answers
    return Task(prompt=text, correct=answers[0], speech=text,
                accepted=tuple(answers), kind=kind)


def build_training_tasks(rows, total: int = TASKS_PER_TOPIC,
                         rng: random.Random | None = None) -> list[Task]:
    """Сбор тренировки из материалов темы (ТЗ §4.4): случайные строки,
    меньше total — все; типы «диктант» и «вопрос» перемешиваются.

    Проверка ответа — по любому эталону (Task.accepted, ТЗ §4.5); в
    task_items.correct пишется первый эталон (Task.correct, ТЗ §4.7).
    Слово диктанта не показывается на экране (Task.kind).
    """
    chosen = list(rows)
    sampler = rng if rng is not None else random.Random()
    if len(chosen) > total:
        chosen = sampler.sample(chosen, total)
    sampler.shuffle(chosen)
    return [_task_from_row(row) for row in chosen]
