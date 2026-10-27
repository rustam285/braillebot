"""
database/student_db.py

Все запросы к PostgreSQL (Supabase) в одном классе.
Никакой логики приложения здесь нет — только SQL.

Используется из:
    dictation/module.py   — сохранение результатов диктанта
    admin/panel.py        — список учеников, удаление
    core/session.py       — проверка существования ученика
"""

import re
from datetime import date as dt_date
from .connection import DatabaseConnection, DatabaseDictConnection
from .db_worker import get_db_worker
from core.logger import setup_logger

logger = setup_logger(__name__)


class StudentDB:
    # ── Ученики ───────────────────────────────────────────────────

    def ensure_student(self, student_id: str) -> None:
        """Создаёт запись ученика если её ещё нет."""
        try:
            with DatabaseConnection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO students (student_id) VALUES (%s)"
                        " ON CONFLICT DO NOTHING",
                        (student_id,),
                    )
            # Без кода ученика: INFO пишется и при дефолтном LOG_LEVEL
            logger.info("Ученик добавлен или уже существует")
        except Exception as e:
            logger.error(f"Ошибка при создании ученика {student_id}: {e}", exc_info=True)
            raise

    def student_exists(self, student_id: str) -> bool:
        try:
            with DatabaseConnection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT 1 FROM students WHERE student_id = %s",
                        (student_id,),
                    )
                    exists = cur.fetchone() is not None
                    logger.debug(f"Проверка существования ученика {student_id}: {exists}")
                    return exists
        except Exception as e:
            logger.error(f"Ошибка при проверке существования ученика {student_id}: {e}", exc_info=True)
            raise

    def get_all_students(self) -> list[dict]:
        """
        Все ученики с краткой статистикой.
        Сортировка числовая: «Ученик 2» < «Ученик 10».
        """
        with DatabaseDictConnection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT
                        s.student_id,
                        COUNT(r.id)                AS total_dictations,
                        COALESCE(SUM(r.errors), 0) AS total_errors,
                        ROUND(AVG(r.grade), 1)     AS avg_grade,
                        MAX(r.date)                AS last_date
                    FROM students s
                    LEFT JOIN dictation_results r
                           ON r.student_id = s.student_id
                    GROUP BY s.student_id
                    ORDER BY
                        CAST(
                            COALESCE(
                                -- первое число в имени, не длиннее 9 цифр:
                                -- ученик вводит код свободным текстом, и
                                -- конкатенация всех цифр переполняла INTEGER
                                LEFT((regexp_match(s.student_id, '\\d+'))[1], 9),
                                '0'
                            ) AS INTEGER
                        ) NULLS LAST
                """)
                return [dict(r) for r in cur.fetchall()]

    def delete_student(self, student_id: str) -> None:
        """Удаляет ученика и все его данные (CASCADE в схеме БД)."""
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM students WHERE student_id = %s",
                    (student_id,),
                )

    # ── Результаты диктантов ──────────────────────────────────────

    def save_result(
        self,
        student_id: str,
        dictation_name: str,
        errors: int,
        mistakes: list[str],
        grade: int,
    ) -> None:
        """
        Сохраняет итог одного диктанта.
        Вызывается из dictation/module.py когда диктант завершён.

        Повторный диктант того же ученика/дня/названия ПЕРЕЗАПИСЫВАЕТ
        строку — храним последнюю попытку дня, а не копию (T-19:
        UNIQUE-констрейнт из db/migrate_unique_results.sql).

        Fire-and-forget (T-17): запись уходит в фоновый поток БД и не
        блокирует GUI; ошибки логирует воркер. Вставка результата и
        ошибок — одна задача, т.е. одно соединение и одна транзакция.
        """
        # Дата в формате ISO YYYY-MM-DD: лексикографическая сортировка
        # (ORDER BY date / MAX(date)) совпадает с хронологической.
        # Старые записи DD-MM-YYYY конвертируются db/migrate_dates.sql.
        today = dt_date.today().strftime("%Y-%m-%d")

        def _write():
            with DatabaseConnection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO dictation_results
                            (student_id, date, dictation_name, errors, grade)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (student_id, date, dictation_name)
                        DO UPDATE SET
                            errors = EXCLUDED.errors,
                            grade  = EXCLUDED.grade
                        RETURNING id
                        """,
                        (student_id, today, dictation_name, errors, grade),
                    )
                    # При конфликте RETURNING даёт id СУЩЕСТВУЮЩЕЙ строки:
                    # сначала убираем ошибки прошлой попытки, затем пишем
                    # новые (обе операции — в этой же транзакции)
                    result_id = cur.fetchone()[0]
                    cur.execute(
                        "DELETE FROM dictation_mistakes WHERE result_id = %s",
                        (result_id,),
                    )
                    for word in mistakes:
                        cur.execute(
                            "INSERT INTO dictation_mistakes (result_id, word)"
                            " VALUES (%s, %s)",
                            (result_id, word),
                        )
            logger.info(f"Результат диктанта сохранен: ученик={student_id}, диктант={dictation_name}, ошибок={errors}, оценка={grade}")

        get_db_worker().submit(_write)

    def get_student_progress(self, student_id: str) -> dict:
        """
        Возвращает прогресс в формате совместимом с dictation/module.py:
        {
            "YYYY-MM-DD": {
                "Диктант": {"errors": N, "grade": N, "mistakes": [...]}
            }
        }
        """
        import psycopg2.extras
        with DatabaseDictConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        r.date,
                        r.dictation_name,
                        r.errors,
                        r.grade,
                        COALESCE(
                            array_agg(m.word)
                            FILTER (WHERE m.word IS NOT NULL), '{}'
                        ) AS mistakes
                    FROM dictation_results r
                    LEFT JOIN dictation_mistakes m ON m.result_id = r.id
                    WHERE r.student_id = %s
                    GROUP BY r.date, r.dictation_name, r.errors, r.grade, r.id
                    ORDER BY r.date
                    """,
                    (student_id,),
                )
                progress: dict = {}
                for row in cur.fetchall():
                    d = row["date"]
                    progress.setdefault(d, {})
                    progress[d][row["dictation_name"]] = {
                        "errors":   row["errors"],
                        "grade":    row["grade"],
                        "mistakes": list(row["mistakes"]),
                    }
                return progress

    def get_results_for_date(
        self, student_id: str, date: str
    ) -> list[dict]:
        """Подробные результаты ученика за конкретную дату."""
        with DatabaseDictConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        r.dictation_name,
                        r.errors,
                        r.grade,
                        COALESCE(
                            array_agg(m.word)
                            FILTER (WHERE m.word IS NOT NULL), '{}'
                        ) AS mistakes
                    FROM dictation_results r
                    LEFT JOIN dictation_mistakes m ON m.result_id = r.id
                    WHERE r.student_id = %s AND r.date = %s
                    GROUP BY r.id
                    ORDER BY r.id
                    """,
                    (student_id, date),
                )
                return [dict(r) for r in cur.fetchall()]

    def get_summary(self, student_id: str) -> dict:
        """Агрегированная статистика по ученику для feedback/stats.py."""
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        COUNT(*)              AS total_dictations,
                        SUM(errors)           AS total_errors,
                        ROUND(AVG(grade), 1)  AS avg_grade,
                        MAX(date)             AS last_date,
                        COUNT(DISTINCT date)  AS total_sessions
                    FROM dictation_results
                    WHERE student_id = %s
                    """,
                    (student_id,),
                )
                row = cur.fetchone()
                return {
                    "total_dictations": row[0] or 0,
                    "total_errors":     row[1] or 0,
                    "avg_grade":        float(row[2]) if row[2] else 0.0,
                    "last_date":        row[3] or "—",
                    "total_sessions":   row[4] or 0,
                }