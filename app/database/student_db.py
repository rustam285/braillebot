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

# Число слов в буквенном диктанте: модуль строит ровно 10 слов
# (dictation/queue_builder.build_word_list), само n в БД не хранится
# (решение этапа 2, TESTING.md П-36). Отчёты (этап 5) считают
# «Решено (c/n)» = (10 − unsolved)/10 и долю «с первой попытки» =
# (10 − errors)/10 по константе (решение владельца, П-53; для досрочных
# выходов допущение — отвечено меньше 10).
DICTATION_WORDS = 10

# Значение фильтра «Предмет» вкладки «Отчёты», выбирающее буквенные
# диктанты (ТЗ Этапа 5 §1.1)
DICTATIONS_SUBJECT = "диктанты (буквы)"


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

    # ── Отчёты для учителей (этап 5, ТЗ Этапа 5 §1) ────────────────
    # Константы отчёта — на уровне модуля: DICTATION_WORDS (n = 10
    # слов диктанта, П-53) и DICTATIONS_SUBJECT (значение фильтра).

    @staticmethod
    def _report_where(alias: str, student, klass, date_from):
        """Общие условия фильтра отчёта (ученик / класс / период) для
        ветки, где таблица результатов имеет псевдоним alias, а ученики —
        s. Дата — ISO-текст: сравнение >= лексикографическое, что для
        YYYY-MM-DD совпадает с хронологией (инвариант Д-2)."""
        conds, params = [], []
        if student is not None:
            conds.append(f"{alias}.student_id = %s")
            params.append(student)
        if klass is not None:
            conds.append("s.class = %s")
            params.append(klass)
        if date_from is not None:
            conds.append(f"{alias}.date >= %s")
            params.append(date_from)
        return conds, params

    def get_report_students(self) -> list[str]:
        """Ученики для фильтра «Ученик» вкладки «Отчёты»: та же числовая
        сортировка, что в списке админ-панели (первое число имени, Д-11)."""
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT student_id FROM students
                    ORDER BY
                        CAST(
                            COALESCE(
                                LEFT((regexp_match(student_id, '\\d+'))[1], 9),
                                '0'
                            ) AS INTEGER
                        ) NULLS LAST
                    """
                )
                return [row[0] for row in cur.fetchall()]

    def get_report_subjects(self) -> list[str]:
        """Динамический список предметов фильтра «Предмет» (ТЗ §1.1):
        DISTINCT subject из task_results — математика, литература,
        русский язык и любые другие пройденные предметы."""
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT subject FROM task_results"
                    " ORDER BY subject"
                )
                return [row[0] for row in cur.fetchall()]

    def get_report_rows(self, student=None, klass=None, subject=None,
                        date_from=None) -> list[dict]:
        """Таблица результатов вкладки «Отчёты» (ТЗ §1.2): UNION ALL
        буквенных диктантов и тренировок заданий. Колонки: дата, ученик,
        класс, предмет, тема, решено c/n, оценка 2..5, завершён.

        subject=None — все работы; DICTATIONS_SUBJECT — только диктанты;
        конкретный предмет — только его тренировки. Сортировка по дате
        (ISO-текст сортируется хронологически), свежие сверху."""
        d_conds, d_params = self._report_where("r", student, klass, date_from)
        t_conds, t_params = self._report_where("t", student, klass, date_from)
        parts, params = [], []
        if subject is None or subject == DICTATIONS_SUBJECT:
            where = (" WHERE " + " AND ".join(d_conds)) if d_conds else ""
            parts.append(f"""
                SELECT r.id, r.date, s.student_id AS student, s.class,
                       '{DICTATIONS_SUBJECT}' AS subject,
                       r.dictation_name AS topic,
                       {DICTATION_WORDS} - r.unsolved AS solved,
                       {DICTATION_WORDS} AS total,
                       r.grade, r.completed
                FROM dictation_results r
                JOIN students s ON s.student_id = r.student_id{where}
            """)
            params += d_params
        if subject is None or subject != DICTATIONS_SUBJECT:
            conds = list(t_conds)
            t_params = list(t_params)
            if subject is not None:
                conds.insert(0, "t.subject = %s")
                t_params.insert(0, subject)
            where = (" WHERE " + " AND ".join(conds)) if conds else ""
            parts.append(f"""
                SELECT t.id, t.date, s.student_id AS student, s.class,
                       t.subject, t.topic, t.solved, t.total,
                       t.grade, t.completed
                FROM task_results t
                JOIN students s ON s.student_id = t.student_id{where}
            """)
            params += t_params
        sql = " UNION ALL ".join(parts) + \
              " ORDER BY date DESC, student, subject, id"
        with DatabaseDictConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return [dict(row) for row in cur.fetchall()]

    def get_report_summary(self, student=None, klass=None, subject=None,
                           date_from=None) -> dict:
        """Сводка по фильтру (ТЗ §1.3): число работ, средний балл
        (оценки 2..5, NULL-оценки старых строк пропускаются) и доля
        заданий, решённых с первой попытки — числитель/знаменатель:
        - буквенные диктанты: (10 − errors)/10 (n = 10 слов, П-53);
        - тренировки: solved_first/total по task_items;
        - старые записи до этапа 2: та же формула по errors — попытки
          не хранятся, деградации нет.
        Пустая выборка: works=0, avg_grade=None, доли 0/0 (вкладка
        показывает «нет данных», не молчание)."""
        works = 0
        grade_count = 0
        grade_sum = 0
        first_solved = 0
        first_total = 0
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                if subject is None or subject == DICTATIONS_SUBJECT:
                    conds, params = self._report_where(
                        "r", student, klass, date_from)
                    where = (" WHERE " + " AND ".join(conds)) if conds else ""
                    cur.execute(f"""
                        SELECT COUNT(*), COUNT(grade),
                               COALESCE(SUM(grade), 0),
                               COALESCE(SUM(r.errors), 0)
                        FROM dictation_results r
                        JOIN students s ON s.student_id = r.student_id{where}
                    """, params)
                    rows_d, gcnt, gsum, errors_sum = cur.fetchone()
                    works += rows_d
                    grade_count += gcnt
                    grade_sum += gsum
                    # n = 10 на каждый диктант (П-53), ошибки — не с первой
                    first_solved += DICTATION_WORDS * rows_d - errors_sum
                    first_total += DICTATION_WORDS * rows_d
                if subject is None or subject != DICTATIONS_SUBJECT:
                    conds, params = self._report_where(
                        "t", student, klass, date_from)
                    if subject is not None:
                        conds.insert(0, "t.subject = %s")
                        params.insert(0, subject)
                    where = (" WHERE " + " AND ".join(conds)) if conds else ""
                    cur.execute(f"""
                        SELECT COUNT(*), COUNT(grade),
                               COALESCE(SUM(grade), 0)
                        FROM task_results t
                        JOIN students s ON s.student_id = t.student_id{where}
                    """, params)
                    rows_t, gcnt, gsum = cur.fetchone()
                    works += rows_t
                    grade_count += gcnt
                    grade_sum += gsum
                    conds, params = self._report_where(
                        "r", student, klass, date_from)
                    if subject is not None:
                        conds.insert(0, "r.subject = %s")
                        params.insert(0, subject)
                    where = (" WHERE " + " AND ".join(conds)) if conds else ""
                    cur.execute(f"""
                        SELECT COALESCE(SUM(i.solved_first::int), 0),
                               COUNT(i.id)
                        FROM task_items i
                        JOIN task_results r ON r.id = i.result_id
                        JOIN students s ON s.student_id = r.student_id{where}
                    """, params)
                    first, total = cur.fetchone()
                    first_solved += first
                    first_total += total
        return {
            "works":        works,
            "avg_grade":    round(grade_sum / grade_count, 1)
                            if grade_count else None,
            "first_solved": first_solved,
            "first_total":  first_total,
        }

    def get_report_dictation_mistakes(self, student=None, klass=None,
                                      subject=None, date_from=None,
                                      limit: int = 20) -> list[tuple]:
        """Топ слов буквенных диктантов с числом повторений (ТЗ §1.4) по
        текущему фильтру. Конкретный предмет фильтра исключает ветку
        диктантов — слов не будет."""
        if subject is not None and subject != DICTATIONS_SUBJECT:
            return []
        conds, params = self._report_where("r", student, klass, date_from)
        where = (" WHERE " + " AND ".join(conds)) if conds else ""
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(f"""
                    SELECT m.word, COUNT(*) AS times
                    FROM dictation_mistakes m
                    JOIN dictation_results r ON r.id = m.result_id
                    JOIN students s ON s.student_id = r.student_id{where}
                    GROUP BY m.word
                    ORDER BY times DESC, m.word
                    LIMIT %s
                """, params + [limit])
                return [(row[0], row[1]) for row in cur.fetchall()]

    def get_report_task_attempts(self, student=None, klass=None,
                                 subject=None, date_from=None) -> list[dict]:
        """Все попытки заданий тренировок по фильтру — сырьё для «Частых
        ошибок» (ТЗ §1.4). Правильность попытки решает не SQL, а единый
        компаратор core.answers в reports.errors.collect_task_errors:
        ответ, верный по ЛЮБОМУ эталону, ошибкой не считается. Эталоны
        материалов подтягиваются из content_items (несколько через «;»)
        по классу/предмету/теме/тексту задания."""
        if subject == DICTATIONS_SUBJECT:
            return []
        conds, params = self._report_where("r", student, klass, date_from)
        if subject is not None:
            conds.insert(0, "r.subject = %s")
            params.insert(0, subject)
        where = (" WHERE " + " AND ".join(conds)) if conds else ""
        with DatabaseDictConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(f"""
                    SELECT i.id AS item_id, i.prompt, i.correct,
                           r.student_id AS student,
                           a.attempt_no, a.answer,
                           agg.answers AS extra_answers
                    FROM task_attempts a
                    JOIN task_items i ON i.id = a.item_id
                    JOIN task_results r ON r.id = i.result_id
                    JOIN students s ON s.student_id = r.student_id
                    LEFT JOIN LATERAL (
                        SELECT string_agg(DISTINCT c.answers, ';') AS answers
                        FROM content_items c
                        WHERE c.class = s.class
                          AND c.subject = r.subject
                          AND c.topic = r.topic
                          AND c.text = i.prompt
                    ) agg ON TRUE{where}
                    ORDER BY i.id, a.attempt_no
                """, params)
                return [dict(row) for row in cur.fetchall()]