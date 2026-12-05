"""
Этап 3, ТЗ §6.5: запись результатов арифметической тренировки в
task_results / task_items / task_attempts (db/migrate_tasks.sql).

Тест идёт против реального PostgreSQL: поднимается изолированная база
braille_t3_pytest на сервере из DATABASE_URL (локальный портативный
сервер — release_candidate_test/start_local_db.bat, порт 5433).
Структура таблиц — копия db/schema.sql (раздел заданий). Если сервер
не запущен — тесты пропускаются (паттерн tests/test_save_result_upsert.py).
"""

import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

pytest.importorskip("psycopg2")
import psycopg2

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

_TEST_DB_URL_SUFFIX = "/braille_t3_pytest"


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
    """Создаёт изолированную базу со схемой заданий (копия db/schema.sql),
    направляет туда пулы connection.py, подменяет воркер синхронным."""
    try:
        admin = psycopg2.connect(_base_url() + "/postgres")
    except psycopg2.OperationalError:
        pytest.skip("Тестовая БД не запущена (start_local_db.bat, порт 5433)")

    test_url = _base_url() + _TEST_DB_URL_SUFFIX
    admin.autocommit = True
    with admin.cursor() as cur:
        # DDL уровня кластера параметризовать нельзя: имя тестовой базы —
        # литерал (braille_t3_pytest), не пользовательский ввод
        cur.execute('DROP DATABASE IF EXISTS "braille_t3_pytest"')
        cur.execute('CREATE DATABASE "braille_t3_pytest"')
    admin.close()

    setup = psycopg2.connect(test_url)
    try:
        with setup.cursor() as cur:
            # Копия db/schema.sql: students + таблицы заданий этапа 3.
            # Шаг migrate_tasks.sql не нужен: база пустая, переносить нечего.
            cur.execute(
                """
                CREATE TABLE students (
                    student_id  TEXT PRIMARY KEY,
                    class       INTEGER NULL
                                CONSTRAINT students_class_check
                                CHECK (class IS NULL OR class BETWEEN 1 AND 11)
                );
                CREATE TABLE task_results (
                    id         SERIAL PRIMARY KEY,
                    student_id TEXT    NOT NULL REFERENCES students (student_id)
                                        ON DELETE CASCADE,
                    date       TEXT    NOT NULL
                               CONSTRAINT task_results_date_format
                               CHECK (date ~ '^\\d{4}-\\d{2}-\\d{2}$'),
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
                    attempt_no INTEGER NOT NULL
                               CONSTRAINT task_attempts_no_check
                               CHECK (attempt_no BETWEEN 1 AND 3),
                    answer     TEXT    NOT NULL
                )
                """
            )
        setup.commit()
    finally:
        setup.close()

    import config as config_mod
    import database.connection as connection_mod
    import database.student_db as student_db_mod

    class _SyncWorker:
        """Двойник DatabaseWorker: задача выполняется сразу в текущем
        потоке — тест проверяет SQL, асинхронность покрыта test_db_worker."""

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
        cur.execute('DROP DATABASE IF EXISTS "braille_t3_pytest"')
    admin.close()


def test_full_training_writes_all_rows(test_db):
    """Завершённая тренировка: результат, 10 заданий, попытки; флаги
    решённости и номера попыток соответствуют игре (ТЗ §6.5)."""
    from database.student_db import StudentDB

    db = StudentDB()
    db.ensure_student("Ученик Т3")
    items = []
    for pos in range(1, 11):
        solved_first = pos <= 6          # 1-6 — с первой попытки
        solved = pos <= 8                # 7-8 — решено со 2-й/3-й
        attempts = [] if pos > 8 or pos <= 6 else (["20", "30"] if pos == 7
                                                   else ["1", "2", "8"])
        items.append({
            "position": pos, "prompt": f"{pos} + 1", "correct": str(pos + 1),
            "solved_first": solved_first, "solved": solved,
            "attempts": attempts,
        })
    db.save_task_result("Ученик Т3", "математика", "Примеры, 3 класс",
                        grade=4, solved=8, total=10, completed=True,
                        items=items)

    conn = psycopg2.connect(_base_url() + _TEST_DB_URL_SUFFIX)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM task_results WHERE student_id = %s",
                ("Ученик Т3",))
            results = cur.fetchall()
            assert len(results) == 1
            (rid, sid, d, subject, topic, grade, solved, total,
             completed) = results[0]
            assert (sid, subject, topic, grade, solved, total) == \
                ("Ученик Т3", "математика", "Примеры, 3 класс", 4, 8, 10)
            assert completed is True
            assert len(d) == 10 and d[4] == "-"   # ISO YYYY-MM-DD

            cur.execute("""
                SELECT COUNT(*) FROM task_items i
                  JOIN task_results r ON r.id = i.result_id
                 WHERE r.student_id = %s""", ("Ученик Т3",))
            assert cur.fetchone()[0] == 10
            # решено с первой — задания 1-6; не решено — задания 9-10
            cur.execute("""
                SELECT COUNT(*) FROM task_items i
                  JOIN task_results r ON r.id = i.result_id
                 WHERE r.student_id = %s AND i.solved_first""",
                       ("Ученик Т3",))
            assert cur.fetchone()[0] == 6
            cur.execute("""
                SELECT COUNT(*) FROM task_items i
                  JOIN task_results r ON r.id = i.result_id
                 WHERE r.student_id = %s AND NOT i.solved""",
                       ("Ученик Т3",))
            assert cur.fetchone()[0] == 2
            # попытки только у заданий 7 (2 шт.) и 8 (3 шт.)
            cur.execute("""
                SELECT i.position, a.attempt_no, a.answer
                  FROM task_attempts a
                  JOIN task_items i ON i.id = a.item_id
                  JOIN task_results r ON r.id = i.result_id
                 WHERE r.student_id = %s
                 ORDER BY i.position, a.attempt_no""",
                       ("Ученик Т3",))
            assert cur.fetchall() == [(7, 1, "20"), (7, 2, "30"),
                                      (8, 1, "1"), (8, 2, "2"), (8, 3, "8")]
    finally:
        conn.close()


def test_early_exit_saves_untouched_items(test_db):
    """Досрочный выход: completed=false; непоказанные задания остаются
    в наборе (total — заданий в наборе), попыток у них нет."""
    from database.student_db import StudentDB

    db = StudentDB()
    db.ensure_student("Ученик Т3б")
    items = [
        {"position": 1, "prompt": "5 + 3", "correct": "8",
         "solved_first": True, "solved": True, "attempts": ["8"]},
        {"position": 2, "prompt": "9 − 4", "correct": "5",
         "solved_first": False, "solved": False, "attempts": ["1", "2", "3"]},
        # позиции 3-10 не показаны: solved=false, попыток нет
        *[{"position": p, "prompt": f"{p} ? {p}", "correct": "=",
           "solved_first": False, "solved": False, "attempts": []}
          for p in range(3, 11)],
    ]
    db.save_task_result("Ученик Т3б", "математика", "Сравнение, 2 класс",
                        grade=5, solved=1, total=10, completed=False,
                        items=items)

    conn = psycopg2.connect(_base_url() + _TEST_DB_URL_SUFFIX)
    try:
        with conn.cursor() as cur:
            # оценка считает приложение (по отвечённым n); в БД хранится как есть
            cur.execute(
                "SELECT completed, total, solved FROM task_results"
                " WHERE student_id = %s", ("Ученик Т3б",))
            assert cur.fetchall() == [(False, 10, 1)]
            cur.execute("""
                SELECT COUNT(*) FROM task_items i
                  JOIN task_results r ON r.id = i.result_id
                 WHERE r.student_id = %s""", ("Ученик Т3б",))
            assert cur.fetchone()[0] == 10
            cur.execute("""
                SELECT COUNT(*) FROM task_attempts a
                  JOIN task_items i ON i.id = a.item_id
                  JOIN task_results r ON r.id = i.result_id
                 WHERE r.student_id = %s""", ("Ученик Т3б",))
            assert cur.fetchone()[0] == 4
    finally:
        conn.close()


def test_two_trainings_same_day_both_kept(test_db):
    """UNIQUE нет (ТЗ §1): две тренировки в день — две строки."""
    from database.student_db import StudentDB

    db = StudentDB()
    db.ensure_student("Ученик Т3в")
    for topic, grade in [("Примеры, 2 класс", 5), ("Сравнение, 2 класс", 4)]:
        db.save_task_result("Ученик Т3в", "математика", topic,
                            grade=grade, solved=10, total=10, items=[])
    conn = psycopg2.connect(_base_url() + _TEST_DB_URL_SUFFIX)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT topic FROM task_results WHERE student_id = %s"
                " ORDER BY id", ("Ученик Т3в",))
            assert [r[0] for r in cur.fetchall()] == \
                ["Примеры, 2 класс", "Сравнение, 2 класс"]
    finally:
        conn.close()


def test_delete_student_cascades_task_rows(test_db):
    """Удаление ученика уносит и его тренировки (ON DELETE CASCADE)."""
    from database.student_db import StudentDB

    db = StudentDB()
    db.ensure_student("Ученик Т3г")
    db.save_task_result("Ученик Т3г", "математика", "Примеры, 1 класс",
                        grade=5, solved=10, total=10, items=[
        {"position": 1, "prompt": "1 + 1", "correct": "2",
         "solved_first": True, "solved": True, "attempts": ["2"]}])

    conn = psycopg2.connect(_base_url() + _TEST_DB_URL_SUFFIX)
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT COUNT(*) FROM task_attempts a
                  JOIN task_items i ON i.id = a.item_id
                  JOIN task_results r ON r.id = i.result_id
                 WHERE r.student_id = %s""", ("Ученик Т3г",))
            assert cur.fetchone()[0] >= 1
    finally:
        conn.close()

    db.delete_student("Ученик Т3г")
    conn = psycopg2.connect(_base_url() + _TEST_DB_URL_SUFFIX)
    try:
        with conn.cursor() as cur:
            # строки ДРУГИХ учеников остаются — счётчик именно этого ученика
            cur.execute("""
                SELECT COUNT(*) FROM task_attempts a
                  JOIN task_items i ON i.id = a.item_id
                  JOIN task_results r ON r.id = i.result_id
                 WHERE r.student_id = %s""", ("Ученик Т3г",))
            assert cur.fetchone()[0] == 0
            cur.execute("""
                SELECT COUNT(*) FROM task_items i
                  JOIN task_results r ON r.id = i.result_id
                 WHERE r.student_id = %s""", ("Ученик Т3г",))
            assert cur.fetchone()[0] == 0
            cur.execute(
                "SELECT COUNT(*) FROM task_results WHERE student_id = %s",
                ("Ученик Т3г",))
            assert cur.fetchone()[0] == 0
    finally:
        conn.close()


def test_get_student_class(test_db):
    """Класс из профиля: None для нового ученика, число после правки."""
    from database.student_db import StudentDB

    db = StudentDB()
    db.ensure_student("Ученик Т3д")
    assert db.get_student_class("Ученик Т3д") is None
    db.update_student_class("Ученик Т3д", 3)
    assert db.get_student_class("Ученик Т3д") == 3
    # ученика без записи в students нет — None, не исключение
    assert db.get_student_class("нет такого") is None


def test_db_constraints_hold(test_db):
    """Ограничения из миграции: оценка 2..5, попытка 1..3, дата ISO —
    неверные значения отвергаются базой (значения параметризованы)."""
    from database.student_db import StudentDB

    db = StudentDB()
    db.ensure_student("Ученик Т3е")
    conn = psycopg2.connect(_base_url() + _TEST_DB_URL_SUFFIX)
    try:
        with conn.cursor() as cur:
            # оценка 6 вне 2..5 — отвергается CHECK task_results_grade_check
            # (CHECK срабатывает на execute, не на commit)
            with pytest.raises(psycopg2.Error):
                cur.execute(
                    "INSERT INTO task_results (student_id, date, subject,"
                    " topic, grade, solved, total, completed)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    ("Ученик Т3е", "2026-12-05", "математика",
                     "Примеры, 1 класс", 6, 1, 1, True))
            conn.rollback()
            # дата не в ISO — отвергается task_results_date_format
            with pytest.raises(psycopg2.Error):
                cur.execute(
                    "INSERT INTO task_results (student_id, date, subject,"
                    " topic, grade, solved, total, completed)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    ("Ученик Т3е", "05-12-2026", "математика",
                     "Примеры, 1 класс", 5, 1, 1, True))
            conn.rollback()
        # попытка вне 1..3 невозможна — ловит CHECK task_attempts_no_check
        db.save_task_result("Ученик Т3е", "математика", "Примеры, 1 класс",
                            grade=5, solved=1, total=1, items=[
            {"position": 1, "prompt": "2 + 2", "correct": "4",
             "solved_first": True, "solved": True, "attempts": ["4"]}])
        with conn.cursor() as cur:
            cur.execute("""
                SELECT i.id FROM task_items i
                  JOIN task_results r ON r.id = i.result_id
                 WHERE r.student_id = %s""", ("Ученик Т3е",))
            item_id = cur.fetchone()[0]
            with pytest.raises(psycopg2.Error):
                cur.execute(
                    "INSERT INTO task_attempts (item_id, attempt_no, answer)"
                    " VALUES (%s, %s, %s)", (item_id, 4, "5"))
            conn.rollback()
    finally:
        conn.close()
