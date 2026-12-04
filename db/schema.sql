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
CREATE TABLE IF NOT EXISTS students (
    student_id  TEXT PRIMARY KEY
);

-- ── Результаты диктантов ───────────────────────────────────────────────────
-- date хранится ТЕКСТОМ в ISO-формате 'YYYY-MM-DD': лексикографическая
-- сортировка совпадает с хронологической (ORDER BY date, MAX(date)).
-- Тип DATE не используется намеренно — psycopg2 вернул бы объект date
-- вместо строки, что потребовало бы правок кода приложения.
CREATE TABLE IF NOT EXISTS dictation_results (
    id             SERIAL PRIMARY KEY,
    student_id     TEXT        NOT NULL REFERENCES students (student_id)
                               ON DELETE CASCADE,
    date           TEXT        NOT NULL,
    dictation_name TEXT        NOT NULL,
    errors         INTEGER     NOT NULL DEFAULT 0,
    grade          INTEGER     NOT NULL DEFAULT 10
               CHECK (grade BETWEEN 1 AND 10),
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

-- ── Индексы под реальные запросы приложения и бота ─────────────────────────
-- все запросы фильтруют по student_id и/или date
CREATE INDEX IF NOT EXISTS idx_results_student
    ON dictation_results (student_id);
CREATE INDEX IF NOT EXISTS idx_results_student_date
    ON dictation_results (student_id, date);
CREATE INDEX IF NOT EXISTS idx_mistakes_result
    ON dictation_mistakes (result_id);
