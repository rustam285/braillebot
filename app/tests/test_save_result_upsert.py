"""
T-19: дубли результатов за день. После UNIQUE (student_id, date,
dictation_name) и UPSERT в save_result повторный диктант того же дня
ПЕРЕЗАПИСЫВАЕТ строку (последняя попытка дня), а не добавляет дубль;
сводка (COUNT/AVG) и прогресс видят одну и ту же попытку.

Тест идёт против реального PostgreSQL: поднимается изолированная база
braille_t19_pytest на сервере из DATABASE_URL (локальный портативный
сервер — release_candidate_test/start_local_db.bat, порт 5433).
Структура таблиц — копия db/schema.sql, UNIQUE-констрейнт — шаг 2
миграции db/migrate_unique_results.sql. Имена таблиц/колонок в запросах
теста — литералы, значения учеников/диктантов идут через параметры %s.
Если сервер не запущен — тесты пропускаются.
"""

import os
from datetime import date as dt_date
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

pytest.importorskip("psycopg2")
import psycopg2

# .env лежит в app/ и указывает на локальную тестовую БД; грузим явно,
# чтобы тест работал и без экспортированной переменной окружения
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

_TODAY = dt_date(2026, 10, 27)
_TEST_DB_URL_SUFFIX = "/braille_t19_pytest"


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
    """Создаёт изолированную базу со схемой + UNIQUE, направляет туда
    пулы connection.py, подменяет воркер синхронным исполнителем."""
    try:
        admin = psycopg2.connect(_base_url() + "/postgres")
    except psycopg2.OperationalError:
        pytest.skip("Тестовая БД не запущена (start_local_db.bat, порт 5433)")

    test_url = _base_url() + _TEST_DB_URL_SUFFIX
    admin.autocommit = True
    with admin.cursor() as cur:
        # DDL уровня кластера параметризовать нельзя: имя тестовой базы —
        # литерал (braille_t19_pytest), не пользовательский ввод
        cur.execute('DROP DATABASE IF EXISTS "braille_t19_pytest"')
        cur.execute('CREATE DATABASE "braille_t19_pytest"')
    admin.close()

    setup = psycopg2.connect(test_url)
    try:
        with setup.cursor() as cur:
            # Копия структуры db/schema.sql ПОСЛЕ миграций этапа 2
            # (migrate_scale5.sql / migrate_student_class.sql): шкала
            # оценок 2..5, unsolved/completed, класс ученика. Шаги миграций
            # не нужны: база пустая, переносить нечего.
            cur.execute(
                """
                CREATE TABLE students (
                    student_id  TEXT PRIMARY KEY,
                    class       INTEGER NULL
                                CONSTRAINT students_class_check
                                CHECK (class IS NULL OR class BETWEEN 1 AND 11)
                );
                CREATE TABLE dictation_results (
                    id             SERIAL PRIMARY KEY,
                    student_id     TEXT        NOT NULL REFERENCES students (student_id)
                                               ON DELETE CASCADE,
                    date           TEXT        NOT NULL,
                    dictation_name TEXT        NOT NULL,
                    errors         INTEGER     NOT NULL DEFAULT 0,
                    grade          INTEGER     NOT NULL
                                               CHECK (grade BETWEEN 2 AND 5),
                    grade_legacy   INTEGER     NULL,
                    unsolved       INTEGER     NOT NULL DEFAULT 0,
                    completed      BOOLEAN     NOT NULL DEFAULT TRUE,
                    CONSTRAINT dictation_results_date_format
                        CHECK (date ~ '^\\d{4}-\\d{2}-\\d{2}$')
                );
                CREATE TABLE dictation_mistakes (
                    id        BIGSERIAL PRIMARY KEY,
                    result_id INTEGER NOT NULL REFERENCES dictation_results (id)
                                      ON DELETE CASCADE,
                    word      TEXT    NOT NULL
                );
                ALTER TABLE dictation_results
                  ADD CONSTRAINT dictation_results_unique_attempt
                  UNIQUE (student_id, date, dictation_name)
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
        cur.execute('DROP DATABASE IF EXISTS "braille_t19_pytest"')
    admin.close()


class _FakeDate(dt_date):
    """dt_date с переключаемым «сегодня»: save_result пишет только today()."""

    _today = _TODAY

    @classmethod
    def today(cls):
        return cls._today


@pytest.fixture()
def frozen_today(monkeypatch):
    """save_result видит управляемую дату вместо системной."""
    import database.student_db as student_db_mod

    _FakeDate._today = _TODAY
    monkeypatch.setattr(student_db_mod, "dt_date", _FakeDate)
    return _FakeDate


def test_second_attempt_same_day_overwrites(test_db, frozen_today):
    """Вторая попытка того же дня: строка одна, значения и ошибки —
    от последней попытки (раньше рос дубль и сводка считала обе).
    Этап 2: перезапись касается и новых полей unsolved/completed."""
    from database.student_db import StudentDB

    db = StudentDB()
    db.ensure_student("Ученик T19")
    db.save_result("Ученик T19", "Слова", 3, ["мир", "дом"], 4,
                   unsolved=2, completed=True)
    db.save_result("Ученик T19", "Слова", 1, ["сон"], 5,
                   unsolved=0, completed=False)

    progress = db.get_student_progress("Ученик T19")
    day = progress[_TODAY.strftime("%Y-%m-%d")]
    assert list(day) == ["Слова"]              # дубля нет
    assert day["Слова"] == {
        "errors": 1, "grade": 5, "mistakes": ["сон"],   # перезаписано
        "unsolved": 0, "completed": False,
    }

    # Сводка согласована с прогрессом: одна попытка, а не сумма двух
    summary = db.get_summary("Ученик T19")
    assert summary["total_dictations"] == 1
    assert summary["total_errors"] == 1


def test_other_day_and_other_dictation_kept(test_db, frozen_today):
    """UNIQUE не схлопывает разные дни и разные диктанты одного дня."""
    from database.student_db import StudentDB

    db = StudentDB()
    db.ensure_student("Ученик T19б")
    db.save_result("Ученик T19б", "Слова", 3, ["мир"], 3, unsolved=2)

    frozen_today._today = dt_date(2026, 10, 26)
    db.save_result("Ученик T19б", "Слова", 0, [], 5)     # другой день
    frozen_today._today = _TODAY
    db.save_result("Ученик T19б", "Буквы", 2, ["к"], 4, completed=False)   # другой диктант

    summary = db.get_summary("Ученик T19б")
    assert summary["total_dictations"] == 3
    progress = db.get_student_progress("Ученик T19б")
    assert set(progress[_TODAY.strftime("%Y-%m-%d")]) == {"Слова", "Буквы"}
    assert progress["2026-10-26"]["Слова"]["grade"] == 5
    # значения по умолчанию: unsolved=0, completed=true/как передано
    assert progress["2026-10-26"]["Слова"]["unsolved"] == 0
    assert progress[_TODAY.strftime("%Y-%m-%d")]["Буквы"]["completed"] is False


def test_student_class_set_and_clear(test_db):
    """Этап 2, ТЗ §3: класс ученика сохраняется (1..11) и снимается
    (None — «не задан»); агрегат get_all_students его отдаёт."""
    from database.student_db import StudentDB

    db = StudentDB()
    db.ensure_student("Ученик T19в")
    db.update_student_class("Ученик T19в", 5)
    rows = {r["student_id"]: r for r in db.get_all_students()}
    assert rows["Ученик T19в"]["class"] == 5

    db.update_student_class("Ученик T19в", None)   # «не задан»
    rows = {r["student_id"]: r for r in db.get_all_students()}
    assert rows["Ученик T19в"]["class"] is None

    # диапазон 1..11 держит CHECK: класс 0 отвергается базой
    with pytest.raises(Exception):
        db.update_student_class("Ученик T19в", 0)
