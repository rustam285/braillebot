-- Временная изолированная схема для tests/test_migration_scale5.py.
-- Воспроизводит СТАРУЮ схему (db/schema.sql ДО этапа 2: grade 1..10,
-- DEFAULT 10, без unsolved/completed/class) с репрезентативными старыми
-- данными (оценки по формуле max(1, 10 - errors)). Тест прогоняет сюда
-- db/migrate_scale5.sql и db/migrate_student_class.sql (дважды —
-- идемпотентность) и удаляет схему файлом migration_scale5_teardown.sql.
--
-- Схема migr_pytest полностью изолирует тест от данных стенда: после
-- SET search_path все неквалифицированные имена (в т.ч. внутри самих
-- скриптов миграций) разрешаются в migr_pytest, таблицы public не
-- затрагиваются. Повторный запуск теста безопасен: схема пересоздаётся.
DROP SCHEMA IF EXISTS migr_pytest CASCADE;
CREATE SCHEMA migr_pytest;
SET search_path = migr_pytest;

CREATE TABLE students (
    student_id TEXT PRIMARY KEY
);
CREATE TABLE dictation_results (
    id             SERIAL PRIMARY KEY,
    student_id     TEXT NOT NULL REFERENCES students (student_id)
                   ON DELETE CASCADE,
    date           TEXT NOT NULL,
    dictation_name TEXT NOT NULL,
    errors         INTEGER NOT NULL DEFAULT 0,
    grade          INTEGER NOT NULL DEFAULT 10
                   CHECK (grade BETWEEN 1 AND 10),
    CONSTRAINT dictation_results_date_format
        CHECK (date ~ '^\d{4}-\d{2}-\d{2}$')
);
CREATE TABLE dictation_mistakes (
    id        BIGSERIAL PRIMARY KEY,
    result_id INTEGER NOT NULL REFERENCES dictation_results (id)
              ON DELETE CASCADE,
    word      TEXT    NOT NULL
);
ALTER TABLE dictation_results
  ADD CONSTRAINT dictation_results_unique_attempt
  UNIQUE (student_id, date, dictation_name);

INSERT INTO students (student_id) VALUES ('Ученик М1');

-- Старые данные: оценка = max(1, 10 - errors), одна попытка на слово.
-- Ожидаемый пересчёт (c = 10 - errors, пороги 90/70/50):
--   errors 0,1 -> «5»; 2,3 -> «4»; 4,5 -> «3»; 6+ -> «2»
INSERT INTO dictation_results (student_id, date, dictation_name, errors, grade) VALUES
    ('Ученик М1', '2026-12-05', 'Начальный диктант',  0, 10),
    ('Ученик М1', '2026-12-05', 'У',  1,  9),
    ('Ученик М1', '2026-12-05', 'Р',  2,  8),
    ('Ученик М1', '2026-12-05', 'О',  3,  7),
    ('Ученик М1', '2026-12-05', 'С',  4,  6),
    ('Ученик М1', '2026-12-05', 'Т',  5,  5),
    ('Ученик М1', '2026-12-05', 'И',  6,  4),
    ('Ученик М1', '2026-12-05', 'Д',  9,  1),
    ('Ученик М1', '2026-12-05', 'Н', 10,  1);

-- ошибки есть у всех строк с errors > 0 — как реальные данные
INSERT INTO dictation_mistakes (result_id, word)
    SELECT id, 'слово' FROM dictation_results WHERE errors > 0;
