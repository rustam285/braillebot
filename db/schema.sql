-- ============================================================================
-- schema.sql — схема БД Braille Bot (PostgreSQL)
-- ============================================================================
-- Схема восстановлена из кода приложения (app/database/student_db.py,
-- vk_bot/vk_dictation_bot.py), т.к. SQL-миграций в проекте не существовало:
-- таблицы создавались вручную в Supabase.
--
-- Назначение:
--   * первичная инициализация ЛОКАЛЬНОГО PostgreSQL в школе (deploy.bat);
--   * эталон для свки с облачной схемой при миграции (см. MIGRATION.md).
--
-- Выполнять под пользователем-владельцем БД, например:
--   psql -U postgres -d braille -f schema.sql
-- или из pgAdmin / DBeaver как один скрипт.
-- Скрипт идемпотентен: повторный запуск ничего не сломает.
-- ============================================================================

-- ── Ученики ────────────────────────────────────────────────────────────────
-- student_id — произвольный текстовый код («Ученик 5»), вводится самим
-- ребёнком при входе; полноценная авторизация в учебной системе не нужна.
-- class — класс школьника 1..11 (NULL = не задан); голосовой выбор при
-- первом входе появляется на этапе 3, до того поле правит учитель
-- в админ-панели (db/migrate_student_class.sql — этап 2).
CREATE TABLE IF NOT EXISTS students (
    student_id  TEXT PRIMARY KEY,
    class       INTEGER NULL
                CONSTRAINT students_class_check
                CHECK (class IS NULL OR class BETWEEN 1 AND 11)
);

-- ── Результаты диктантов ───────────────────────────────────────────────────
-- date хранится ТЕКСТОМ в ISO-формате 'YYYY-MM-DD': лексикографическая
-- сортировка совпадает с хронологической (ORDER BY date, MAX(date)).
-- Тип DATE не используется намеренно — psycopg2 вернул бы объект date
-- вместо строки, что потребовало бы правок кода приложения.
-- Шкала 5-балльная (этап 2, db/migrate_scale5.sql): оценка по доле
-- решённых слов, 2..5; приложение всегда пишет grade явно — DEFAULT
-- нет. grade_legacy — исходная оценка 1..10 старых строк (у новых NULL),
-- unsolved — слов, не решённых за 3 попытки; completed = false при
-- досрочном выходе («стоп» на открытых словах).
CREATE TABLE IF NOT EXISTS dictation_results (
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
        CHECK (date ~ '^\d{4}-\d{2}-\d{2}$'),
    -- Один результат на (ученик, день, диктант) — последняя попытка
    -- дня: приложение пишет через INSERT ... ON CONFLICT DO UPDATE
    -- (T-19); без констрейнта запись падает (Д-22)
    CONSTRAINT dictation_results_unique_attempt
        UNIQUE (student_id, date, dictation_name)
);

-- Базы, созданные старой версией schema.sql (без UNIQUE), CREATE TABLE
-- IF NOT EXISTS не трогает — констрейнт добавляется идемпотентным шагом,
-- как в db/migrate_unique_results.sql (дубли строк до этого убирает
-- сама миграция; schema.sql рассчитан на пустую базу)
DO $$
BEGIN
    ALTER TABLE dictation_results
      ADD CONSTRAINT dictation_results_unique_attempt
      UNIQUE (student_id, date, dictation_name);
EXCEPTION
    -- повторный запуск: констрейнт уже есть. UNIQUE реализован индексом,
    -- имя может конфликтовать и как констрейнт (duplicate_object),
    -- и как индекс (duplicate_table) — ловим оба
    WHEN duplicate_object THEN NULL;
    WHEN duplicate_table THEN NULL;
END $$;

-- ── Ошибки (слова, набранные неправильно) ──────────────────────────────────
CREATE TABLE IF NOT EXISTS dictation_mistakes (
    id        BIGSERIAL PRIMARY KEY,
    result_id INTEGER NOT NULL REFERENCES dictation_results (id)
                      ON DELETE CASCADE,
    word      TEXT    NOT NULL
);

-- ── Результаты заданий (арифметика этапа 3, предметы этапа 4) ──────────────
-- Единая предмето-агностичная модель (db/migrate_tasks.sql): одна строка
-- на тренировку, задания набора и каждая попытка. grade — ОЦЕНКА 2..5
-- (доля решённых, пороги 90/70/50), не школьный класс; класс ученика
-- зашит в topic ('Примеры, 2 класс'). UNIQUE НЕ добавляется: несколько
-- тренировок в день — норма. completed = false — досрочный выход.
CREATE TABLE IF NOT EXISTS task_results (
    id         SERIAL PRIMARY KEY,
    student_id TEXT    NOT NULL REFERENCES students (student_id)
                        ON DELETE CASCADE,
    date       TEXT    NOT NULL
               CONSTRAINT task_results_date_format
               CHECK (date ~ '^\d{4}-\d{2}-\d{2}$'),
    subject    TEXT    NOT NULL,
    topic      TEXT    NOT NULL,
    grade      INTEGER NOT NULL
               CONSTRAINT task_results_grade_check
               CHECK (grade BETWEEN 2 AND 5),
    solved     INTEGER NOT NULL,
    total      INTEGER NOT NULL,
    completed  BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS task_items (
    id           SERIAL PRIMARY KEY,
    result_id    INTEGER NOT NULL REFERENCES task_results (id)
                 ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    prompt       TEXT    NOT NULL,
    correct      TEXT    NOT NULL,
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

-- ── Материалы предметов (этап 4, db/migrate_content.sql) ────────────────────
-- Материалы, загружаемые учителем из Excel-шаблона через админ-панель
-- (templates/шаблон_материалов.xlsx): диктанты-слова и вопросы с ответом
-- одним словом по любым предметам. Таблица не связана с учениками;
-- UNIQUE (class, subject, topic, kind, text) делает повторную загрузку
-- файла не создающей дублей: приложение пишет через ON CONFLICT
-- DO UPDATE SET answers — исправление материала = новая загрузка.
CREATE TABLE IF NOT EXISTS content_items (
    id      SERIAL PRIMARY KEY,
    class   INTEGER NOT NULL CHECK (class BETWEEN 1 AND 11),
    subject TEXT    NOT NULL,          -- любой предмет из шаблона
    topic   TEXT    NOT NULL,
    kind    TEXT    NOT NULL CHECK (kind IN ('диктант', 'вопрос')),
    text    TEXT    NOT NULL,          -- слово (диктант) или вопрос
    answers TEXT    NOT NULL,          -- эталоны через ';' (диктант: само слово)
    CONSTRAINT content_items_unique
        UNIQUE (class, subject, topic, kind, text)
);

-- ── Индексы под реальные запросы приложения и бота ─────────────────────────
-- все запросы фильтруют по student_id и/или date
CREATE INDEX IF NOT EXISTS idx_results_student
    ON dictation_results (student_id);
CREATE INDEX IF NOT EXISTS idx_results_student_date
    ON dictation_results (student_id, date);
CREATE INDEX IF NOT EXISTS idx_mistakes_result
    ON dictation_mistakes (result_id);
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
CREATE INDEX IF NOT EXISTS idx_content_subject_class_topic
    ON content_items (subject, class, topic);
