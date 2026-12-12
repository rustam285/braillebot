"""
Этап 4, ТЗ §5.2: идемпотентность импорта материалов (upsert по UNIQUE
content_items_unique, db/migrate_content.sql) и запросы экрана
«Предметы» (классы/предметы/темы/материалы темы).

Тест идёт против реального PostgreSQL: изолированная база
braille_t4_pytest на сервере из DATABASE_URL (локальный портативный
сервер — release_candidate_test/start_local_db.bat, порт 5433).
Структура — копия db/schema.sql (раздел материалов этапа 4). Если
сервер не запущен — тесты пропускаются (паттерн
tests/test_task_results_db.py).
"""

import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

pytest.importorskip("psycopg2")
import psycopg2

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

_TEST_DB_URL_SUFFIX = "/braille_t4_pytest"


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
    """Изолированная база со схемой материалов (копия db/schema.sql),
    направляет туда пулы connection.py."""
    try:
        admin = psycopg2.connect(_base_url() + "/postgres")
    except psycopg2.OperationalError:
        pytest.skip("Тестовая БД не запущена (start_local_db.bat, порт 5433)")

    test_url = _base_url() + _TEST_DB_URL_SUFFIX
    admin.autocommit = True
    with admin.cursor() as cur:
        # DDL уровня кластера параметризовать нельзя: имя тестовой базы —
        # литерал (braille_t4_pytest), не пользовательский ввод
        cur.execute('DROP DATABASE IF EXISTS "braille_t4_pytest"')
        cur.execute('CREATE DATABASE "braille_t4_pytest"')
    admin.close()

    setup = psycopg2.connect(test_url)
    try:
        with setup.cursor() as cur:
            # Копия db/schema.sql: раздел материалов этапа 4. content_items
            # не связана с учениками — FK нет
            cur.execute(
                """
                CREATE TABLE content_items (
                    id      SERIAL PRIMARY KEY,
                    class   INTEGER NOT NULL CHECK (class BETWEEN 1 AND 11),
                    subject TEXT    NOT NULL,
                    topic   TEXT    NOT NULL,
                    kind    TEXT    NOT NULL
                            CHECK (kind IN ('диктант', 'вопрос')),
                    text    TEXT    NOT NULL,
                    answers TEXT    NOT NULL,
                    CONSTRAINT content_items_unique
                        UNIQUE (class, subject, topic, kind, text)
                );
                CREATE INDEX idx_content_subject_class_topic
                    ON content_items (subject, class, topic)
                """
            )
        setup.commit()
    finally:
        setup.close()

    import config as config_mod
    import database.connection as connection_mod

    old_url = config_mod.config.DATABASE_URL
    config_mod.config.DATABASE_URL = test_url
    connection_mod.close_all_connections()   # пулы пересоздадутся к test_url

    yield

    connection_mod.close_all_connections()   # отпустить базу перед DROP
    config_mod.config.DATABASE_URL = old_url

    admin = psycopg2.connect(_base_url() + "/postgres")
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute('DROP DATABASE IF EXISTS "braille_t4_pytest"')
    admin.close()


def _row(klass, subject, topic, kind, text, answers):
    """Строка шаблона в виде dict для StudentDB.import_content_items."""
    return {"class": klass, "subject": subject, "topic": topic,
            "kind": kind, "text": text, "answers": list(answers)}


@pytest.fixture(autouse=True)
def _clean_content():
    """Каждый тест начинает с пустой таблицы: content_items общая для
    всех тестов модуля (в отличие от task_results, где каждый тест
    писал своего ученика)."""
    yield
    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM content_items")
        conn.commit()
    finally:
        conn.close()


_TEMPLATE_ROWS = [
    _row(5, "литература", "Буратино", "диктант", "Буратино", ["Буратино"]),
    _row(5, "литература", "Буратино", "вопрос",
         "Как звали папу Буратино?", ["Карло"]),
    _row(5, "литература", "Буратино", "вопрос",
         "Как звали черепаху?", ["Тортила", "Тортилла"]),
    _row(6, "литература", "Дубровский", "диктант", "Дубровский",
         ["Дубровский"]),
    _row(5, "русский язык", "Лексика", "диктант", "ёлка", ["ёлка"]),
    _row(5, "русский язык", "Лексика", "вопрос",
         "Слова с одинаковым значением?", ["синонимы"]),
]


def _connect():
    return psycopg2.connect(_base_url() + _TEST_DB_URL_SUFFIX)


def test_import_counts_rows(test_db):
    """Первая загрузка: все строки новые, счётчики совпадают, эталоны
    лежат через «;» (ТЗ §5.2)."""
    from database.student_db import StudentDB

    inserted, updated = StudentDB().import_content_items(_TEMPLATE_ROWS)
    assert (inserted, updated) == (6, 0)

    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT subject, text, answers FROM content_items"
                        " WHERE topic = 'Буратино' ORDER BY text")
            rows = cur.fetchall()
            assert [r[1] for r in rows] == \
                ["Буратино", "Как звали папу Буратино?", "Как звали черепаху?"]
            assert rows[2][2] == "Тортила;Тортилла"
    finally:
        conn.close()


def test_double_import_is_idempotent(test_db):
    """Двойная загрузка одного файла (ТЗ §5.2): счётчик строк не
    растёт, все строки — «обновлено», ответы обновляются на новые."""
    from database.student_db import StudentDB

    db = StudentDB()
    first = db.import_content_items(_TEMPLATE_ROWS)
    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM content_items")
            count_after_first = cur.fetchone()[0]
    finally:
        conn.close()
    assert first[0] == 6 and count_after_first == 6

    # тот же ключ, другой ответ — upsert обязан обновить, не задублировать:
    # учитель убрал второй эталон у «черепахи» и грузит файл заново
    fixed = _row(5, "литература", "Буратино", "вопрос",
                 "Как звали черепаху?", ["Тортила"])
    changed = [fixed] + [r for r in _TEMPLATE_ROWS
                         if r["text"] != "Как звали черепаху?"]
    inserted, updated = db.import_content_items(changed)
    assert (inserted, updated) == (0, 6)

    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM content_items")
            assert cur.fetchone()[0] == 6      # счётчик НЕ вырос
            cur.execute(
                "SELECT answers FROM content_items WHERE text = %s",
                ("Как звали черепаху?",))
            assert cur.fetchone()[0] == "Тортила"   # обновился
    finally:
        conn.close()


def test_counts_by_subject(test_db):
    """Счётчики по каждому предмету корректны (ТЗ §5.2): материалы
    разных предметов живут раздельно — предмет входит в UNIQUE-ключ."""
    from database.student_db import StudentDB

    StudentDB().import_content_items(_TEMPLATE_ROWS)
    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT subject, COUNT(*) FROM content_items"
                        " GROUP BY subject ORDER BY subject")
            assert cur.fetchall() == [("литература", 4), ("русский язык", 2)]
    finally:
        conn.close()


def test_second_file_mixed_counts(test_db):
    """Повторная загрузка файла с новыми и старыми строками:
    (новых, обновлено) считается честно."""
    from database.student_db import StudentDB

    db = StudentDB()
    db.import_content_items(_TEMPLATE_ROWS)
    mixed = [
        _row(5, "литература", "Буратино", "диктант", "Буратино",
             ["Буратино"]),                       # уже есть — обновление
        _row(5, "литература", "Буратино", "вопрос", "Новый вопрос?",
             ["ответ"]),                           # новая строка
    ]
    assert db.import_content_items(mixed) == (1, 1)


def test_subject_screen_queries(test_db):
    """Запросы экрана «Предметы» (ТЗ §4.1–4.4): классы с материалами,
    предметы класса, темы предмета, материалы темы."""
    from database.student_db import StudentDB

    db = StudentDB()
    db.import_content_items(_TEMPLATE_ROWS)
    assert db.get_content_classes() == [5, 6]
    assert db.get_content_subjects(5) == ["литература", "русский язык"]
    assert db.get_content_subjects(6) == ["литература"]
    assert db.get_content_topics(5, "литература") == ["Буратино"]
    assert db.get_content_topics(5, "русский язык") == ["Лексика"]
    tasks = db.get_content_tasks(5, "литература", "Буратино")
    assert {t["kind"] for t in tasks} == {"диктант", "вопрос"}
    by_text = {t["text"]: t for t in tasks}
    assert by_text["Буратино"]["answers"] == ["Буратино"]
    assert by_text["Как звали черепаху?"]["answers"] == ["Тортила", "Тортилла"]


def test_db_constraints_hold(test_db):
    """Ограничения из миграции: класс 1..11 и тип ровно
    «диктант»/«вопрос» — неверные значения отвергаются базой."""
    conn = _connect()
    try:
        with conn.cursor() as cur:
            with pytest.raises(psycopg2.Error):
                cur.execute(
                    "INSERT INTO content_items (class, subject, topic,"
                    " kind, text, answers) VALUES (%s, %s, %s, %s, %s, %s)",
                    (12, "литература", "Тема", "вопрос", "Вопрос?", "да"))
            conn.rollback()
            with pytest.raises(psycopg2.Error):
                cur.execute(
                    "INSERT INTO content_items (class, subject, topic,"
                    " kind, text, answers) VALUES (%s, %s, %s, %s, %s, %s)",
                    (5, "литература", "Тема", "тест", "Вопрос?", "да"))
            conn.rollback()
    finally:
        conn.close()
