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
        Этап 2: класс ученика, нерешённые за 3 попытки слова и число
        незавершённых (досрочный выход) диктантов.
        """
        with DatabaseDictConnection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT
                        s.student_id,
                        s.class,
                        COUNT(r.id)                AS total_dictations,
                        COALESCE(SUM(r.errors), 0) AS total_errors,
                        ROUND(AVG(r.grade), 1)     AS avg_grade,
                        MAX(r.date)                AS last_date,
                        COALESCE(SUM(r.unsolved), 0)
                                                    AS total_unsolved,
                        COUNT(*) FILTER (WHERE NOT r.completed)
                                                    AS unfinished
                    FROM students s
                    LEFT JOIN dictation_results r
                           ON r.student_id = s.student_id
                    GROUP BY s.student_id, s.class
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

    def update_student_class(self, student_id: str, klass: int | None) -> None:
        """Класс ученика 1..11 (None — «не задан»), этап 2 ТЗ §3.
        Диапазон держит CHECK students_class_check (миграция
        migrate_student_class.sql); нарушение проходит сюда из БД."""
        try:
            with DatabaseConnection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE students SET class = %s WHERE student_id = %s",
                        (klass, student_id),
                    )
            logger.info("Класс ученика обновлен (класс=%s)", klass)
        except Exception as e:
            logger.error(f"Ошибка при обновлении класса: {e}", exc_info=True)
            raise

    def get_student_class(self, student_id: str) -> int | None:
        """Класс ученика (None — «не задан»). Старт арифметической
        тренировки (этап 3): по классу генератор выбирает диапазоны
        чисел; пустой класс приведёт к диалогу выбора."""
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT class FROM students WHERE student_id = %s",
                    (student_id,),
                )
                row = cur.fetchone()
                return row[0] if row is not None else None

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
        unsolved: int = 0,
        completed: bool = True,
    ) -> None:
        """
        Сохраняет итог одного диктанта.
        Вызывается из dictation/module.py когда диктант завершён.

        Этап 2 (ТЗ §1-2): unsolved — слов, не решённых за 3 попытки;
        completed = false при досрочном выходе; оценка 2..5 по доле
        решённых. grade_legacy приложением не пишется — старые оценки
        1..10 переносит туда миграция db/migrate_scale5.sql.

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
                            (student_id, date, dictation_name, errors, grade,
                             unsolved, completed)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (student_id, date, dictation_name)
                        DO UPDATE SET
                            errors    = EXCLUDED.errors,
                            grade     = EXCLUDED.grade,
                            unsolved  = EXCLUDED.unsolved,
                            completed = EXCLUDED.completed
                        RETURNING id
                        """,
                        (student_id, today, dictation_name, errors, grade,
                         unsolved, completed),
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
            logger.info(f"Результат диктанта сохранен: ученик={student_id}, диктант={dictation_name}, ошибок={errors}, нерешено={unsolved}, завершен={completed}, оценка={grade}")

        get_db_worker().submit(_write)

    def get_student_progress(self, student_id: str) -> dict:
        """
        Возвращает прогресс в формате совместимом с dictation/module.py:
        {
            "YYYY-MM-DD": {
                "Диктант": {"errors": N, "grade": N, "mistakes": [...],
                            "unsolved": N, "completed": bool}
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
                        r.unsolved,
                        r.completed,
                        COALESCE(
                            array_agg(m.word)
                            FILTER (WHERE m.word IS NOT NULL), '{}'
                        ) AS mistakes
                    FROM dictation_results r
                    LEFT JOIN dictation_mistakes m ON m.result_id = r.id
                    WHERE r.student_id = %s
                    GROUP BY r.id
                    ORDER BY r.date
                    """,
                    (student_id,),
                )
                progress: dict = {}
                for row in cur.fetchall():
                    d = row["date"]
                    progress.setdefault(d, {})
                    progress[d][row["dictation_name"]] = {
                        "errors":    row["errors"],
                        "grade":     row["grade"],
                        "mistakes":  list(row["mistakes"]),
                        "unsolved":  row["unsolved"],
                        "completed": row["completed"],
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
                        r.unsolved,
                        r.completed,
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

    # ── Результаты заданий (арифметика этапа 3, предметы этапа 4) ──

    def save_task_result(
        self,
        student_id: str,
        subject: str,
        topic: str,
        grade: int,
        solved: int,
        total: int,
        completed: bool = True,
        items: list[dict] | None = None,
    ) -> None:
        """
        Сохраняет итог одной тренировки заданий (таблицы task_results /
        task_items / task_attempts, db/migrate_tasks.sql).

        items — задания набора по порядку; каждое:
            {"position": int, "prompt": str, "correct": str,
             "solved_first": bool, "solved": bool,
             "attempts": [str, ...]}   — тексты ответов по попыткам 1..3.
        Задания, не показанные при досрочном выходе, тоже попадают в
        набор (solved=false, попыток нет) — total остаётся числом заданий
        в наборе, оценка по ТЗ считается по отвечённым.

        UNIQUE нет (несколько тренировок в день — норма): каждая
        тренировка — новая строка. Fire-and-forget (T-17): результат,
        задания и попытки пишутся одной задачей — одним соединением
        в одной транзакции.
        """
        today = dt_date.today().strftime("%Y-%m-%d")
        items = items or []

        def _write():
            with DatabaseConnection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO task_results
                            (student_id, date, subject, topic, grade,
                             solved, total, completed)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (student_id, today, subject, topic, grade,
                         solved, total, completed),
                    )
                    result_id = cur.fetchone()[0]
                    for item in items:
                        cur.execute(
                            """
                            INSERT INTO task_items
                                (result_id, position, prompt, correct,
                                 solved_first, solved)
                            VALUES (%s, %s, %s, %s, %s, %s)
                            RETURNING id
                            """,
                            (result_id, item["position"], item["prompt"],
                             item["correct"], item["solved_first"],
                             item["solved"]),
                        )
                        item_id = cur.fetchone()[0]
                        for no, answer in enumerate(item.get("attempts", []),
                                                    start=1):
                            cur.execute(
                                "INSERT INTO task_attempts"
                                " (item_id, attempt_no, answer)"
                                " VALUES (%s, %s, %s)",
                                (item_id, no, answer),
                            )
            logger.info(
                f"Результат заданий сохранен: ученик={student_id}, "
                f"тема={topic}, решено={solved} из {total}, "
                f"завершен={completed}, оценка={grade}"
            )

        get_db_worker().submit(_write)

    # ── Материалы предметов (этап 4, db/migrate_content.sql) ────────

    def import_content_items(self, items: list[dict]) -> tuple[int, int]:
        """Загружает материалы (upsert по UNIQUE content_items_unique,
        ТЗ Этапа 4 §2): повторная загрузка того же файла НЕ создаёт
        дублей — обновляются ответы. Возвращает (новых, обновлено) —
        счётчики отчёта импорта в админ-панели.

        items — валидные строки шаблона (content.parser.ContentRow в
        виде dict): {"class": int, "subject": str, "topic": str,
        "kind": str, "text": str, "answers": list[str]}.

        Весь импорт — одна транзакция: файл загружается целиком или
        никак. Максимум (xmax = 0) отличает новую строку от обновлённой
        — стандартный приём PostgreSQL для INSERT ... ON CONFLICT.
        Вызывается из БД-воркера (T-17): возвращённое значение
        приходит в GUI сигналом done.
        """
        inserted = updated = 0
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                for item in items:
                    cur.execute(
                        """
                        INSERT INTO content_items
                            (class, subject, topic, kind, text, answers)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (class, subject, topic, kind, text)
                        DO UPDATE SET answers = EXCLUDED.answers
                        RETURNING (xmax = 0) AS inserted
                        """,
                        (item["class"], item["subject"], item["topic"],
                         item["kind"], item["text"],
                         ";".join(item["answers"])),
                    )
                    if cur.fetchone()[0]:
                        inserted += 1
                    else:
                        updated += 1
        logger.info(
            f"Материалы загружены: новых={inserted}, обновлено={updated}"
        )
        return inserted, updated

    def get_content_classes(self) -> list[int]:
        """Классы, для которых есть материалы: список диалога выбора
        класса экрана «Предметы» (ТЗ Этапа 4 §4.1)."""
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT class FROM content_items"
                    " ORDER BY class"
                )
                return [row[0] for row in cur.fetchall()]

    def get_content_subjects(self, klass: int) -> list[str]:
        """Предметы класса — динамический список экрана «Предметы»
        (ТЗ §4.2): из того, что загрузил учитель."""
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT subject FROM content_items"
                    " WHERE class = %s ORDER BY subject",
                    (klass,),
                )
                return [row[0] for row in cur.fetchall()]

    def get_content_topics(self, klass: int, subject: str) -> list[str]:
        """Темы предмета и класса — озвученный список экрана «Предметы»
        (ТЗ §4.3)."""
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT topic FROM content_items"
                    " WHERE class = %s AND subject = %s ORDER BY topic",
                    (klass, subject),
                )
                return [row[0] for row in cur.fetchall()]

    def get_content_tasks(self, klass: int, subject: str,
                          topic: str) -> list[dict]:
        """Все материалы темы (ТЗ §4.4): [{'kind': 'диктант'|'вопрос',
        'text': str, 'answers': [str, ...]}] — набор тренировки собирает
        content.parser.build_training_tasks (случайные строки, меньше
        10 — все, типы перемешаны)."""
        with DatabaseDictConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT kind, text, answers FROM content_items"
                    " WHERE class = %s AND subject = %s AND topic = %s",
                    (klass, subject, topic),
                )
                return [
                    {"kind": row["kind"], "text": row["text"],
                     "answers": row["answers"].split(";")}
                    for row in cur.fetchall()
                ]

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