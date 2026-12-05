-- ============================================================================
-- migrate_tasks.sql — таблицы заданий (этап 3, ТЗ §1)
-- ============================================================================
-- Единая предмето-агностичная модель результатов заданий: арифметические
-- тренировки этапа 3 («Примеры» / «Сравнение») и материалы предметов
-- этапа 4 пишут в одни и те же таблицы.
--
--   task_results — одна тренировка: предмет ('математика'), тема
--       ('Примеры, 2 класс' / 'Сравнение, 3 класс'), класс 2..5 — это
--       ОЦЕНКА 2..5 (доля решённых, пороги 90/70/50), solved/total,
--       completed = false при досрочном выходе;
--   task_items   — задания набора (position 1..N, текст, эталон, решено
--       ли с первой / с любой попытки);
--   task_attempts— каждая попытка (1..3) с текстом ответа ученика.
--
-- UNIQUE на task_results НЕ добавляется (ТЗ §1): несколько тренировок
-- в день — норма, в отличие от буквенных диктантов (T-19).
-- Удаление ученика каскадом уносит все задания (ON DELETE CASCADE).
--
-- Идемпотентность: CREATE TABLE / CREATE INDEX IF NOT EXISTS.
--
-- Запуск (psql, пользователь-владелец БД):
--   psql "<DATABASE_URL>" -f migrate_tasks.sql
-- ============================================================================

CREATE TABLE IF NOT EXISTS task_results (
    id         SERIAL PRIMARY KEY,
    student_id TEXT    NOT NULL REFERENCES students (student_id)
                        ON DELETE CASCADE,
    date       TEXT    NOT NULL
               CONSTRAINT task_results_date_format
               CHECK (date ~ '^\d{4}-\d{2}-\d{2}$'),
    subject    TEXT    NOT NULL,          -- 'математика'
    topic      TEXT    NOT NULL,           -- 'Примеры, 2 класс' / 'Сравнение, 3 класс'
    grade      INTEGER NOT NULL
               CONSTRAINT task_results_grade_check
               CHECK (grade BETWEEN 2 AND 5),
    solved     INTEGER NOT NULL,           -- решено с любой попытки
    total      INTEGER NOT NULL,           -- заданий в наборе
    completed  BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS task_items (
    id           SERIAL PRIMARY KEY,
    result_id    INTEGER NOT NULL REFERENCES task_results (id)
                 ON DELETE CASCADE,
    position     INTEGER NOT NULL,         -- номер в наборе (1..N)
    prompt       TEXT    NOT NULL,          -- текст задания: '5 + 3', '7 ? 4'
    correct      TEXT    NOT NULL,          -- эталон: '8', '>'
    solved_first BOOLEAN NOT NULL DEFAULT FALSE,
    solved       BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS task_attempts (
    id         BIGSERIAL PRIMARY KEY,
    item_id    INTEGER NOT NULL REFERENCES task_items (id)
               ON DELETE CASCADE,
    attempt_no INTEGER NOT NULL
               CONSTRAINT task_attempts_no_check
               CHECK (attempt_no BETWEEN 1 AND 3),
    answer     TEXT    NOT NULL
);

-- Индексы под запросы отчётов (этап 5): по ученику, по дате
CREATE INDEX IF NOT EXISTS idx_task_results_student
    ON task_results (student_id);
CREATE INDEX IF NOT EXISTS idx_task_results_student_date
    ON task_results (student_id, date);
CREATE INDEX IF NOT EXISTS idx_task_results_subject_date
    ON task_results (subject, date);
CREATE INDEX IF NOT EXISTS idx_task_items_result
    ON task_items (result_id);
CREATE INDEX IF NOT EXISTS idx_task_attempts_item
    ON task_attempts (item_id);

-- Контроль: оценка всегда 2..5 (ожидается 0 строк)
SELECT id, grade FROM task_results
 WHERE grade < 2 OR grade > 5;
