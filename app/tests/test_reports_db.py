"""
Этап 5, ТЗ §3.1-3.3: SQL отчётов для учителей — UNION dictation_results
и task_results с фильтрами (ученик/класс/предмет/период), сводка
(средний балл, доля «с первой попытки»), частые ошибки (слова диктантов
+ неверные попытки заданий).

Тест идёт против реального PostgreSQL: изолированная база
braille_t5_pytest на сервере из DATABASE_URL (локальный портативный
сервер — release_candidate_test/start_local_db.bat, порт 5433).
Схема — копия db/schema.sql; grade в dictation_results здесь NULL-able:
стендовая база — восстановленный дамп без NOT NULL, и отчёт обязан
переваривать NULL-оценки старых строк (П-35, NULL-защита Д-6).
Если сервер не запущен — тесты пропускаются (паттерн
tests/test_save_result_upsert.py).
"""

import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

pytest.importorskip("psycopg2")
import psycopg2

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

_TEST_DB_URL_SUFFIX = "/braille_t5_pytest"


def _base_url() -> str:
    """DATABASE_URL без имени базы (host/port/user)."""
    parts = urlsplit(
        os.environ.get("DATABASE_URL", "postgresql://postgres@localhost:5433/braille")
    )
    if not parts.hostname:      # битый/пустой DATABASE_URL
        pytest.skip("DATABASE_URL не задан — тесту нужен PostgreSQL")
    return urlunsplit((parts.scheme, parts.netloc, "", "", ""))


@pytest.fixture(scope="module")
def test_db():
    """Изолированная база со схемой отчёта (копия db/schema.sql),
    пули connection.py направлены туда, воркер подменён синхронным."""
    try:
        admin = psycopg2.connect(_base_url() + "/postgres")
    except psycopg2.OperationalError:
        pytest.skip("Тестовая БД не запущена (start_local_db.bat, порт 5433)")

    test_url = _base_url() + _TEST_DB_URL_SUFFIX
    admin.autocommit = True
    with admin.cursor() as cur:
        # DDL уровня кластера параметризовать нельзя: имя тестовой базы —
        # литерал (braille_t5_pytest), не пользовательский ввод
        cur.execute('DROP DATABASE IF EXISTS "braille_t5_pytest"')
        cur.execute('CREATE DATABASE "braille_t5_pytest"')
    admin.close()

    setup = psycopg2.connect(test_url)
    try:
        with setup.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE students (
                    student_id  TEXT PRIMARY KEY,
                    class       INTEGER NULL
                                CONSTRAINT students_class_check
                                CHECK (class IS NULL OR class BETWEEN 1 AND 11)
                );
                -- grade NULL-able: стенд (дамп Supabase) хранит старые
                -- строки без NOT NULL, отчёт не должен на них падать
                CREATE TABLE dictation_results (
                    id             SERIAL PRIMARY KEY,
                    student_id     TEXT        NOT NULL REFERENCES students (student_id)
                                               ON DELETE CASCADE,
                    date           TEXT        NOT NULL,
                    dictation_name TEXT        NOT NULL,
                    errors         INTEGER     NOT NULL DEFAULT 0,
                    grade          INTEGER     NULL,
                    unsolved       INTEGER     NOT NULL DEFAULT 0,
                    completed      BOOLEAN     NOT NULL DEFAULT TRUE
                );
                CREATE TABLE dictation_mistakes (
                    id        BIGSERIAL PRIMARY KEY,
                    result_id INTEGER NOT NULL REFERENCES dictation_results (id)
                                      ON DELETE CASCADE,
                    word      TEXT    NOT NULL
                );
                CREATE TABLE task_results (
                    id         SERIAL PRIMARY KEY,
                    student_id TEXT    NOT NULL REFERENCES students (student_id)
                                ON DELETE CASCADE,
                    date       TEXT    NOT NULL,
                    subject    TEXT    NOT NULL,
                    topic      TEXT    NOT NULL,
                    grade      INTEGER NOT NULL
                               CONSTRAINT task_results_grade_check
                               CHECK (grade BETWEEN 2 AND 5),
                    solved     INTEGER NOT NULL,
                    total      INTEGER NOT NULL,
                    completed  BOOLEAN NOT NULL DEFAULT TRUE
                );
                CREATE TABLE task_items (
                    id           SERIAL PRIMARY KEY,
                    result_id    INTEGER NOT NULL REFERENCES task_results (id)
                                 ON DELETE CASCADE,
                    position     INTEGER NOT NULL,
                    prompt       TEXT    NOT NULL,
                    correct      TEXT    NOT NULL,
                    solved_first BOOLEAN NOT NULL DEFAULT FALSE,
                    solved       BOOLEAN NOT NULL DEFAULT FALSE
                );
                CREATE TABLE task_attempts (
                    id         BIGSERIAL PRIMARY KEY,
                    item_id    INTEGER NOT NULL REFERENCES task_items (id)
                               ON DELETE CASCADE,
                    attempt_no INTEGER NOT NULL,
                    answer     TEXT    NOT NULL
                );
                CREATE TABLE content_items (
                    id      SERIAL PRIMARY KEY,
                    class   INTEGER NOT NULL CHECK (class BETWEEN 1 AND 11),
                    subject TEXT    NOT NULL,
                    topic   TEXT    NOT NULL,
                    kind    TEXT    NOT NULL CHECK (kind IN ('диктант', 'вопрос')),
                    text    TEXT    NOT NULL,
                    answers TEXT    NOT NULL
                )
                """
            )
        setup.commit()

        _seed(setup)
    finally:
        setup.close()

    import config as config_mod
    import database.connection as connection_mod
    import database.student_db as student_db_mod

    class _SyncWorker:
        """Двойник DatabaseWorker: задача выполняется сразу в текущем
        потоке — тест проверяет SQL, асинхронность покрыта
        test_db_worker."""

        def submit(self, fn):
            fn()

    old_url = config_mod.config.DATABASE_URL
    old_worker = student_db_mod.get_db_worker
    config_mod.config.DATABASE_URL = test_url
    connection_mod.close_all_connections()   # пулы пересоздадутся к test_url
    student_db_mod.get_db_worker = lambda: _SyncWorker()

    yield

    student_db_mod.get_db_worker = old_worker
    connection_mod.close_all_connections()   # отпустить базу перед DROP
    config_mod.config.DATABASE_URL = old_url

    admin = psycopg2.connect(_base_url() + "/postgres")
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute('DROP DATABASE IF EXISTS "braille_t5_pytest"')
    admin.close()


def _seed(conn):
    """Данные всех типов работ под фильтры отчёта.

    Ученики: «Ученик 2» (класс 3), «Ученик 10» (класс 5),
    «Ученик 1» (без класса), «Тест» (класс 3).
    Диктанты: 5 строк — разные классы/даты (границы периода), одна
    NULL-оценка, один досрочный выход. Тренировки: математика у двух
    учеников (общий промпт '2 + 6' — повтор ошибки у двух), литература
    «Буратино» с эталонами content_items («Тортила;Тортилла»)."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO students (student_id, class) VALUES"
            " (%s, %s), (%s, %s), (%s, %s), (%s, %s)",
            ("Ученик 2", 3, "Ученик 10", 5, "Ученик 1", None, "Тест", 3))
        cur.execute(
            "INSERT INTO dictation_results"
            " (student_id, date, dictation_name, errors, grade,"
            "  unsolved, completed) VALUES"
            " (%s, %s, %s, %s, %s, %s, %s), (%s, %s, %s, %s, %s, %s, %s),"
            " (%s, %s, %s, %s, %s, %s, %s), (%s, %s, %s, %s, %s, %s, %s),"
            " (%s, %s, %s, %s, %s, %s, %s)",
            # Ученик 2: старый месяц и текущий; досрочный выход
            ("Ученик 2", "2026-11-01", "У", 1, 5, 0, True,
             "Ученик 2", "2026-12-05", "Р", 2, 4, 1, False,
             "Ученик 10", "2026-12-06", "У", 0, 5, 0, True,
             "Ученик 1", "2026-12-07", "У", 3, 2, 3, True,
             # Тест: NULL-оценка (старые строки стендовой базы)
             "Тест", "2026-12-08", "О", 0, None, 0, True))
        # слова ошибок: «лук» у двоих — топ повторов
        cur.execute(
            "INSERT INTO dictation_mistakes (result_id, word)"
            " SELECT id, %s FROM dictation_results"
            " WHERE student_id = %s AND dictation_name = %s",
            ("лук", "Ученик 2", "У"))
        cur.execute(
            "INSERT INTO dictation_mistakes (result_id, word)"
            " SELECT id, %s FROM dictation_results"
            " WHERE student_id = %s AND dictation_name = %s",
            ("рама", "Ученик 2", "Р"))
        cur.execute(
            "INSERT INTO dictation_mistakes (result_id, word)"
            " SELECT id, %s FROM dictation_results"
            " WHERE student_id = %s AND dictation_name = %s",
            ("рука", "Ученик 2", "Р"))
        cur.execute(
            "INSERT INTO dictation_mistakes (result_id, word)"
            " SELECT id, %s FROM dictation_results"
            " WHERE student_id = %s AND dictation_name = %s",
            ("лук", "Ученик 1", "У"))
        cur.execute(
            "INSERT INTO dictation_mistakes (result_id, word)"
            " SELECT id, %s FROM dictation_results"
            " WHERE student_id = %s AND dictation_name = %s",
            ("мак", "Ученик 1", "У"))
        cur.execute(
            "INSERT INTO dictation_mistakes (result_id, word)"
            " SELECT id, %s FROM dictation_results"
            " WHERE student_id = %s AND dictation_name = %s",
            ("стол", "Ученик 1", "У"))
        # эталоны материалов для литературы «Буратино» (второй эталон)
        cur.execute(
            "INSERT INTO content_items"
            " (class, subject, topic, kind, text, answers)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (5, "литература", "Буратино", "вопрос",
             "Как звали черепаху, которая подарила Буратино золотой ключик?",
             "Тортила;Тортилла"))
    conn.commit()

    # Тренировки: математика у «Ученик 2» и «Тест» (общий промпт '2 + 6'),
    # литература у «Ученик 10» (эталон из content_items)
    _save_training(conn, "Ученик 2", "2026-12-05", "математика",
                   "Примеры, 3 класс", grade=5, solved=10, total=10,
                   completed=True, items=[
        {"position": 1, "prompt": "2 + 6", "correct": "8",
         "solved_first": False, "solved": True,
         "attempts": ["9", "8"]},                      # 9 — неверная
        *({"position": p, "prompt": f"{p} + {p}", "correct": str(2 * p),
           "solved_first": True, "solved": True,
           "attempts": [str(2 * p)]} for p in range(2, 11)),
    ])
    _save_training(conn, "Ученик 10", "2026-12-06", "литература",
                   "Буратино", grade=4, solved=7, total=8, completed=True,
                   items=[
        # «Тортилла» — верный ВТОРОЙ эталон content_items: не ошибка
        {"position": 1,
         "prompt": "Как звали черепаху, которая подарила Буратино золотой ключик?",
         "correct": "Тортила", "solved_first": True, "solved": True,
         "attempts": ["Тортилла"]},
        {"position": 2, "prompt": "Как звали куклу с голубыми волосами?",
         "correct": "Мальвина", "solved_first": False, "solved": True,
         "attempts": ["Алиса", "Мальвина"]},           # Алиса — неверная
        {"position": 3, "prompt": "полено", "correct": "полено",
         "solved_first": False, "solved": False,
         "attempts": ["полена", "полон", "палено"]},   # три неудачи
        # ответ строчными при эталоне с заглавной — верно (компаратор)
        {"position": 4, "prompt": "Из чего папа Карло вырезал Буратино?",
         "correct": "Полено", "solved_first": True, "solved": True,
         "attempts": ["полено"]},
        {"position": 5, "prompt": "Как звали папу Буратино?",
         "correct": "Карло", "solved_first": True, "solved": True,
         "attempts": ["Карло"]},
        {"position": 6, "prompt": "Как звали продавца пиявок?",
         "correct": "Дуремар", "solved_first": True, "solved": True,
         "attempts": ["Дуремар"]},
        {"position": 7, "prompt": "Буратино", "correct": "Буратино",
         "solved_first": True, "solved": True, "attempts": ["Буратино"]},
        {"position": 8, "prompt": "Мальвина", "correct": "Мальвина",
         "solved_first": True, "solved": True, "attempts": ["Мальвина"]},
    ])
    _save_training(conn, "Тест", "2026-12-07", "математика",
                   "Примеры, 3 класс", grade=3, solved=6, total=10,
                   completed=False, items=[
        {"position": 1, "prompt": "2 + 6", "correct": "8",
         "solved_first": False, "solved": True,
         "attempts": ["7", "8"]},                      # 7 — неверная (второй ученик)
        *({"position": p, "prompt": f"{p + 3} + 1", "correct": str(p + 4),
           "solved_first": True, "solved": True,
           "attempts": [str(p + 4)]} for p in range(2, 7)),
        {"position": 7, "prompt": "4 + 4", "correct": "8",
         "solved_first": False, "solved": False,
         "attempts": ["1", "2", "3"]},                 # три неудачи
        # позиции 8-10 не показаны (досрочный выход): без попыток
        *({"position": p, "prompt": f"20 + {p}", "correct": str(20 + p),
           "solved_first": False, "solved": False, "attempts": []}
          for p in range(8, 11)),
    ])


def _save_training(conn, student, date, subject, topic, *, grade, solved,
                   total, completed, items):
    """Вставка тренировки с заданиями и попытками (как save_task_result,
    но напрямую в тестовую базу)."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO task_results"
            " (student_id, date, subject, topic, grade, solved, total,"
            "  completed) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
            " RETURNING id",
            (student, date, subject, topic, grade, solved, total, completed))
        result_id = cur.fetchone()[0]
        for item in items:
            cur.execute(
                "INSERT INTO task_items"
                " (result_id, position, prompt, correct, solved_first,"
                "  solved) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (result_id, item["position"], item["prompt"],
                 item["correct"], item["solved_first"], item["solved"]))
            item_id = cur.fetchone()[0]
            for no, answer in enumerate(item["attempts"], start=1):
                cur.execute(
                    "INSERT INTO task_attempts"
                    " (item_id, attempt_no, answer) VALUES (%s, %s, %s)",
                    (item_id, no, answer))
    conn.commit()


# ── Таблица результатов (UNION): фильтры (ТЗ §3.1) ──────────────────

def test_rows_union_all_works(test_db):
    """Без фильтра: 5 диктантов + 3 тренировки; форма строк UNION —
    дата, ученик, класс, предмет, тема, решено c/n, оценка, завершён."""
    from database.student_db import StudentDB

    rows = StudentDB().get_report_rows()
    assert len(rows) == 8
    by_subject = {}
    for row in rows:
        by_subject.setdefault(row["subject"], []).append(row)
    dict_rows = by_subject["диктанты (буквы)"]
    assert len(dict_rows) == 5
    # сортировка по дате: свежие сверху (ISO-текст)
    assert rows[0]["date"] == "2026-12-08"
    assert rows[-1]["date"] == "2026-11-01"
    # «Решено c/n» для диктанта = (10 − unsolved)/10 (П-53)
    early = next(r for r in dict_rows if not r["completed"])
    assert (early["solved"], early["total"]) == (9, 10)
    # классы пробрасываются из students
    assert {r["student"]: r["class"] for r in rows} == {
        "Ученик 2": 3, "Ученик 10": 5, "Ученик 1": None, "Тест": 3}
    # тренировки: solved/total из task_results
    math = next(r for r in by_subject["математика"]
                if r["student"] == "Тест")
    assert (math["solved"], math["total"], math["completed"]) == (6, 10, False)


def test_rows_filter_by_student(test_db):
    from database.student_db import StudentDB

    rows = StudentDB().get_report_rows(student="Ученик 2")
    assert {(r["date"], r["subject"]) for r in rows} == {
        ("2026-11-01", "диктанты (буквы)"),
        ("2026-12-05", "диктанты (буквы)"),
        ("2026-12-05", "математика"),
    }


def test_rows_filter_by_class(test_db):
    """Класс фильтруется по students.class; NULL-класс не попадает
    ни в один конкретный класс, но виден без фильтра класса."""
    from database.student_db import StudentDB

    db = StudentDB()
    rows5 = db.get_report_rows(klass=5)
    assert {(r["student"], r["subject"]) for r in rows5} == \
        {("Ученик 10", "диктанты (буквы)"), ("Ученик 10", "литература")}
    rows3 = db.get_report_rows(klass=3)
    assert len(rows3) == 5          # Ученик 2 (2+1) и Тест (1+1)
    assert all(r["student"] in ("Ученик 2", "Тест") for r in rows3)
    assert db.get_report_rows(klass=7) == []


def test_rows_filter_by_subject(test_db):
    from database.student_db import StudentDB

    db = StudentDB()
    only_dict = db.get_report_rows(subject="диктанты (буквы)")
    assert len(only_dict) == 5
    assert all(r["subject"] == "диктанты (буквы)" for r in only_dict)
    only_math = db.get_report_rows(subject="математика")
    assert {r["student"] for r in only_math} == {"Ученик 2", "Тест"}
    only_lit = db.get_report_rows(subject="литература")
    assert [r["topic"] for r in only_lit] == ["Буратино"]


def test_rows_filter_by_period_iso_boundary(test_db):
    """Период — ISO-текст: '2026-12-06' включает день границы,
    '2026-12-05' не включает вчерашний от него день."""
    from database.student_db import StudentDB

    db = StudentDB()
    from_6 = db.get_report_rows(date_from="2026-12-06")
    assert len(from_6) == 5         # 12-06, 12-07, 12-08
    assert all(r["date"] >= "2026-12-06" for r in from_6)
    from_5 = db.get_report_rows(date_from="2026-12-05")
    assert len(from_5) == 7         # + строки 12-05
    assert all(r["date"] >= "2026-12-05" for r in from_5)


def test_rows_empty_selection(test_db):
    from database.student_db import StudentDB

    assert StudentDB().get_report_rows(student="нет такого") == []


def test_rows_null_grade_from_legacy_row(test_db):
    """NULL-оценка старой строки проходит в таблицу как None (вкладка
    покажет «—», средний балл её пропустит)."""
    from database.student_db import StudentDB

    rows = StudentDB().get_report_rows(student="Тест",
                                      subject="диктанты (буквы)")
    assert len(rows) == 1
    assert rows[0]["grade"] is None


def test_report_students_and_subjects_lists(test_db):
    from database.student_db import StudentDB

    db = StudentDB()
    # числовая сортировка списка учеников (первое число имени, Д-11)
    assert db.get_report_students() == \
        ["Тест", "Ученик 1", "Ученик 2", "Ученик 10"]
    # предметы — динамический список из task_results
    assert db.get_report_subjects() == ["литература", "математика"]


# ── Сводка (ТЗ §3.2) ────────────────────────────────────────────────

def test_summary_mixed_sets(test_db):
    """Смешанный набор: средний балл по оценкам 2..5 обеих веток
    (NULL пропущен), доля «с первой попытки» — диктанты (10−errors)/10
    + тренировки solved_first/total."""
    from database.student_db import StudentDB

    s = StudentDB().get_report_summary()
    assert s["works"] == 8
    assert s["avg_grade"] == 4.0    # (5+4+5+2+5+4+3) / 7 (NULL не в счёте)
    assert s["first_solved"] == 64  # диктанты 44 + задания 20
    assert s["first_total"] == 78   # 5×10 слов + 28 заданий


def test_summary_by_subject_branches(test_db):
    from database.student_db import StudentDB

    db = StudentDB()
    s_dict = db.get_report_summary(subject="диктанты (буквы)")
    assert (s_dict["works"], s_dict["avg_grade"]) == (5, 4.0)
    assert (s_dict["first_solved"], s_dict["first_total"]) == (44, 50)
    s_math = db.get_report_summary(subject="математика")
    assert s_math["works"] == 2
    assert (s_math["first_solved"], s_math["first_total"]) == (14, 20)
    s_lit = db.get_report_summary(subject="литература")
    assert (s_lit["works"], s_lit["first_solved"], s_lit["first_total"]) \
        == (1, 6, 8)


def test_summary_empty_selection(test_db):
    """Пустая выборка — не пустое молчание: works=0, средний None,
    доли 0/0 (вкладка показывает «нет данных»)."""
    from database.student_db import StudentDB

    s = StudentDB().get_report_summary(student="нет такого")
    assert s == {"works": 0, "avg_grade": None,
                 "first_solved": 0, "first_total": 0}


# ── Частые ошибки (ТЗ §3.3) ────────────────────────────────────────

def test_mistakes_words_top(test_db):
    """Слова диктантов по убыванию повторов (топ-20): «лук» у двоих."""
    from database.student_db import StudentDB

    db = StudentDB()
    assert db.get_report_dictation_mistakes() == \
        [("лук", 2), ("мак", 1), ("рама", 1), ("рука", 1), ("стол", 1)]
    assert db.get_report_dictation_mistakes(student="Ученик 2") == \
        [("лук", 1), ("рама", 1), ("рука", 1)]
    assert db.get_report_dictation_mistakes(klass=3) == \
        [("лук", 1), ("рама", 1), ("рука", 1)]
    # конкретный предмет — ветка диктантов исключена: слов нет
    assert db.get_report_dictation_mistakes(subject="математика") == []
    assert db.get_report_dictation_mistakes(
        subject="диктанты (буквы)")[:1] == [("лук", 2)]


def test_task_attempts_raw_rows_with_etalons(test_db):
    """Сырые строки попыток: эталоны материалов подтянуты из
    content_items по классу/предмету/теме/тексту."""
    from database.student_db import StudentDB

    rows = StudentDB().get_report_task_attempts()
    tortilla = [r for r in rows if r["answer"] == "Тортилла"]
    assert len(tortilla) == 1
    assert tortilla[0]["extra_answers"] == "Тортила;Тортилла"
    # математика материалов не имеет — эталоны только correct
    math_rows = [r for r in rows if r["prompt"] == "2 + 6"]
    assert all(r["extra_answers"] is None for r in math_rows)
    # фильтр «диктанты (буквы)» — ветка заданий исключена
    assert StudentDB().get_report_task_attempts(
        subject="диктанты (буквы)") == []


def test_mistakes_task_errors_via_builder(test_db):
    """Задания с неверными попытками: компаратор решает правильность
    (второй эталон и регистр — НЕ ошибки), группировка по промпту —
    «2 + 6» у двух учеников; сортировка по «раз»."""
    from database.student_db import StudentDB
    from reports.builder import build_mistakes

    mistakes = build_mistakes(StudentDB())
    tasks = mistakes["tasks"]
    # топ: '4 + 4' и 'полено' по 3 раза, затем '2 + 6' (2), «кукла» (1)
    assert [(t["prompt"], t["times"]) for t in tasks] == \
        [("4 + 4", 3), ("полено", 3), ("2 + 6", 2),
         ("Как звали куклу с голубыми волосами?", 1)]
    by_prompt = {t["prompt"]: t for t in tasks}
    two_six = by_prompt["2 + 6"]
    assert (two_six["students"], two_six["correct"],
            two_six["last_wrong"]) == (2, "8", "7")
    assert (by_prompt["4 + 4"]["students"],
            by_prompt["4 + 4"]["last_wrong"]) == (1, "3")
    assert (by_prompt["полено"]["students"],
            by_prompt["полено"]["last_wrong"]) == (1, "палено")
    # «Тортилла» (второй эталон) и «полено» при «Полено» (регистр)
    # ошибками не считаются — их в топе нет
    assert "Тортилла" not in {t["last_wrong"] for t in tasks}

    lit = build_mistakes(StudentDB(), subject="литература")
    assert [t["prompt"] for t in lit["tasks"]] == \
        ["полено", "Как звали куклу с голубыми волосами?"]
    assert StudentDB().get_report_task_attempts(
        subject="литература", student="Ученик 2") == []


def test_build_report_returns_rows_and_summary(test_db):
    """Один вызов сборки (для фоновой задачи вкладки) даёт согласованную
    пару: строки и сводка одного фильтра."""
    from database.student_db import StudentDB
    from reports.builder import build_report

    report = build_report(StudentDB(), student="Ученик 2")
    assert len(report["rows"]) == 3
    assert report["summary"]["works"] == 3
    assert report["summary"]["first_solved"] == 26   # 9+8 слов + 9 заданий
    assert report["summary"]["first_total"] == 30    # 2×10 + 10
