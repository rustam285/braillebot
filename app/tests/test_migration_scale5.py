"""
Этап 2, ТЗ §4.1: миграции db/migrate_scale5.sql и
db/migrate_student_class.sql на временной изолированной СХЕМЕ
migr_pytest стендовой базы (таблицы public не затрагиваются).

Скрипты запускаются ЧЕРЕЗ psql — ровно тем путём, каким миграция
применяется к стендовой и переносной базе (см. шапки скриптов):
  psql "<DATABASE_URL>" -f db/migrate_scale5.sql

Изоляция: migration_scale5_setup.sql создаёт схему migr_pytest со
СТАРОЙ схемой (до этапа 2: grade 1..10, DEFAULT 10) и репрезентативными
старыми данными; миграции выполняются в той же сессии psql после
SET search_path TO migr_pytest. Перед прогоном тест проверяет
содержимое схемы (schema-qualified SELECT), после — что бэкап-таблица
появилась ВНУТРИ migr_pytest (двойная защита данных стенда). Схема
удаляется в конце (migration_scale5_teardown.sql).

Проверяется: счётчики строк до/после, grade_legacy, пересчёт grade
в 2..5, идемпотентность (повторный прогон ничего не меняет),
нетронутость строк, записанных приложением ПОСЛЕ миграции, CHECK
оценки 2..5 и класса 1..11. Без сервера или psql — skip.
"""

import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest

pytest.importorskip("psycopg2")
import psycopg2

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

_REPO_ROOT = Path(__file__).resolve().parents[2]

# клиент psql в составе репозитория (портативный PostgreSQL);
# CreateProcess разрешает путь от cwd РОДИТЕЛЯ, поэтому — абсолютный
_PSQL_ABS = str(_REPO_ROOT / "pgsql" / "bin" / "psql.exe")

# (диктант, errors, старая оценка, новая оценка)
OLD_ROWS = [
    ("Начальный диктант",  0, 10, 5),
    ("У",                  1,  9, 5),
    ("Р",                  2,  8, 4),
    ("О",                  3,  7, 4),
    ("С",                  4,  6, 3),
    ("Т",                  5,  5, 3),
    ("И",                  6,  4, 2),
    ("Д",                  9,  1, 2),
    ("Н",                 10,  1, 2),
]


def _stand_matches_env() -> bool:
    """Тест жёстко рассчитан на стенд (start_local_db.bat): при иных
    настройках .env он скипается, а не бьёт по чужой базе."""
    url = (os.environ.get("DATABASE_URL") or "").strip()
    if not url:
        return False
    parts = urlsplit(url)
    return (parts.hostname == "localhost" and str(parts.port) == "5433"
            and (parts.path or "").strip("/") == "braille")


def _psql(relative_script: str) -> None:
    """Прогоняет SQL-скрипт через psql в изолированной схеме — путь
    реальной миграции. Команда — список литеральных аргументов (без
    shell, без внешнего ввода); SET и -f выполняются в одной сессии
    psql, поэтому search_path действует на весь скрипт."""
    subprocess.run(
        [_PSQL_ABS,
         "-h", "localhost", "-p", "5433", "-U", "postgres", "-d", "braille",
         "-v", "ON_ERROR_STOP=1", "-q",
         "-c", "SET search_path TO migr_pytest",
         "-f", relative_script],
        cwd=str(_REPO_ROOT),
        check=True, capture_output=True,
        # psql выводит сообщения сервера в UTF-8: декодирование по
        # локали (cp1251) валит reader-тред и намертво вешает wait()
        encoding="utf-8", errors="replace",
        timeout=120,
    )


@pytest.fixture(scope="module")
def migrated():
    """Старая схема + старые данные → миграции применены ОДИН раз."""
    if not _stand_matches_env():
        pytest.skip("DATABASE_URL указывает не на стенд localhost:5433/braille")
    if not Path(_PSQL_ABS).exists():
        pytest.skip("pgsql/bin/psql.exe не найден (портативный PostgreSQL)")
    try:
        conn = psycopg2.connect(os.environ["DATABASE_URL"])
    except psycopg2.OperationalError:
        pytest.skip("Тестовая БД не запущена (start_local_db.bat, порт 5433)")
    # autocommit: без него каждый SELECT оставляет открытую транзакцию,
    # и повторный прогон миграций (ALTER TABLE) виснет на exclusive-
    # локе, ожидая снимок этого же соединения
    conn.autocommit = True

    _psql("app/tests/migration_scale5_setup.sql")   # схема + старые данные
    try:
        # Защита данных стенда (1/2): миграции выполняются, только если
        # изолированная схема создана и наполнена корректно
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM migr_pytest.dictation_results")
            assert cur.fetchone()[0] == len(OLD_ROWS), \
                "изолированная схема не готова — прогон миграций отменён"
        conn.commit()

        _psql("db/migrate_scale5.sql")              # первый прогон
        _psql("db/migrate_student_class.sql")

        # Защита данных стенда (2/2): бэкап-таблица обязана лежать
        # ВНУТРИ migr_pytest — иначе миграция ушла не туда
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*)"
                "  FROM migr_pytest.dictation_results_backup_20261204")
            assert cur.fetchone()[0] == len(OLD_ROWS)
        conn.commit()

        yield conn
    finally:
        _psql("app/tests/migration_scale5_teardown.sql")
        conn.close()


def _snapshot(conn) -> list:
    """Полный снимок результатов (для сверки «ничего не изменилось»)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, dictation_name, errors, grade, grade_legacy,"
            "       unsolved, completed"
            "  FROM migr_pytest.dictation_results ORDER BY id"
        )
        return cur.fetchall()


class TestScale5Migration:
    def test_counts_preserved_and_backup_exists(self, migrated):
        with migrated.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM migr_pytest.dictation_results")
            assert cur.fetchone()[0] == len(OLD_ROWS)
            cur.execute("SELECT COUNT(*) FROM migr_pytest.dictation_mistakes")
            assert cur.fetchone()[0] == sum(1 for r in OLD_ROWS if r[1] > 0)
            # бэкап-таблица — снимок ДО изменений (шаг 0 миграции)
            cur.execute(
                "SELECT COUNT(*)"
                "  FROM migr_pytest.dictation_results_backup_20261204")
            assert cur.fetchone()[0] == len(OLD_ROWS)

    def test_grade_legacy_kept_and_recalculated(self, migrated):
        # grade_legacy = исходная оценка; grade = пересчёт по доле
        # решённых; unsolved = errors (была одна попытка)
        with migrated.cursor() as cur:
            cur.execute(
                "SELECT dictation_name, grade_legacy, grade, unsolved,"
                "       completed"
                "  FROM migr_pytest.dictation_results ORDER BY id")
            rows = cur.fetchall()
        by_name = {r[0]: r for r in rows}
        for name, errors, legacy, new in OLD_ROWS:
            row = by_name[name]
            assert row[1] == legacy, f"{name}: grade_legacy"
            assert row[2] == new,    f"{name}: grade 2..5"
            assert row[3] == errors, f"{name}: unsolved = errors"
            assert row[4] is True

    def test_second_run_changes_nothing(self, migrated):
        before = _snapshot(migrated)
        _psql("db/migrate_scale5.sql")              # повторный прогон
        _psql("db/migrate_student_class.sql")
        assert _snapshot(migrated) == before

    def test_new_rows_not_touched_by_rerun(self, migrated):
        # строка, записанная НОВОЙ версией приложения (grade уже 2..5,
        # grade_legacy NULL): повторная миграция не пересчитывает её
        with migrated.cursor() as cur:
            cur.execute(
                "INSERT INTO migr_pytest.dictation_results"
                " (student_id, date, dictation_name, errors, grade,"
                "  grade_legacy, unsolved, completed)"
                " VALUES ('Ученик М1', '2026-12-05', 'Диктант Новый',"
                "         1, 4, NULL, 0, FALSE)"
            )
        migrated.commit()
        _psql("db/migrate_scale5.sql")
        _psql("db/migrate_student_class.sql")
        with migrated.cursor() as cur:
            cur.execute(
                "SELECT grade, grade_legacy, unsolved, completed"
                "  FROM migr_pytest.dictation_results"
                " WHERE dictation_name = 'Диктант Новый'")
            assert cur.fetchone() == (4, None, 0, False)

    def test_grade_check_2_5(self, migrated):
        # CHECK (grade BETWEEN 2 AND 5): старая шкала больше невозможна
        with pytest.raises(psycopg2.IntegrityError):
            with migrated.cursor() as cur:
                cur.execute(
                    "INSERT INTO migr_pytest.dictation_results"
                    " (student_id, date, dictation_name, grade)"
                    " VALUES ('Ученик М1', '2026-12-05', 'Вне шкалы', 10)"
                )
        migrated.rollback()   # снять ошибочную транзакцию

    def test_class_column_constraints(self, migrated):
        # class INTEGER NULL CHECK (1..11): «не задан» и 1..11 проходят
        with migrated.cursor() as cur:
            for good in (None, 1, 5, 11):
                cur.execute(
                    "UPDATE migr_pytest.students SET class = %s"
                    " WHERE student_id = 'Ученик М1'",
                    (good,))
            migrated.commit()
            for bad in (0, 12):
                with pytest.raises(psycopg2.IntegrityError):
                    cur.execute(
                        "UPDATE migr_pytest.students SET class = %s"
                        " WHERE student_id = 'Ученик М1'", (bad,))
                migrated.rollback()
