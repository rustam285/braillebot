-- ============================================================================
-- migrate_scale5.sql — 5-балльная шкала оценок и семантика попыток (этап 2)
-- ============================================================================
-- Было: grade 1..10 (старт 10, −1 за ошибку), одна попытка на слово.
-- Стало (ТЗ Этапа 2 §2.1): оценка 2..5 по доле решённых (90/70/50), три
-- попытки на слово:
--   grade_legacy — исходная оценка 1..10 старых строк (NULL у новых);
--   unsolved     — слов, не решённых за 3 попытки;
--   completed    — false при досрочном выходе («стоп» среди незачитанных).
--
-- Порядок на существующей базе: migrate_dates.sql →
-- migrate_unique_results.sql → этот скрипт → migrate_student_class.sql.
--
-- Идемпотентность: повторный запуск ничего не меняет. Перенос выполняется
-- ОДНИМ UPDATE (все выражения видят старые значения строки), признак
-- «строка ещё не перенесена» — grade_legacy IS NULL; чтобы не задеть
-- строки, записанные НОВОЙ версией приложения после миграции (их
-- grade_legacy тоже NULL), перенос ограничен строками бэкап-таблицы —
-- снимка базы на момент первого прогона.
--
-- Запуск (psql, пользователь-владелец БД):
--   psql "<DATABASE_URL>" -f migrate_scale5.sql
-- ============================================================================

-- 0. Бэкап на случай отката (образец — migrate_unique_results.sql).
--    CREATE TABLE AS SELECT делает снимок ДО всех изменений ниже.
CREATE TABLE IF NOT EXISTS dictation_results_backup_20261204 AS
  SELECT * FROM dictation_results;

-- 1. Страховка UNIQUE (student_id, date, dictation_name) для баз, миновавших
--    migrate_unique_results.sql: без констрейнта ON CONFLICT в save_result
--    падает (Д-22). Дубли убираем как в самой миграции — остаётся
--    последняя попытка дня (id SERIAL растёт со временем).
DELETE FROM dictation_results a USING dictation_results b
 WHERE a.id < b.id
   AND a.student_id = b.student_id AND a.date = b.date
   AND a.dictation_name = b.dictation_name;
DO $$
BEGIN
    ALTER TABLE dictation_results
      ADD CONSTRAINT dictation_results_unique_attempt
      UNIQUE (student_id, date, dictation_name);
EXCEPTION
    WHEN duplicate_object THEN NULL;   -- constraint уже добавлен ранее
    WHEN duplicate_table  THEN NULL;   -- его индекс уже существует (42P07)
END $$;

-- 2. Новые столбцы
ALTER TABLE dictation_results
    ADD COLUMN IF NOT EXISTS grade_legacy INTEGER NULL,
    ADD COLUMN IF NOT EXISTS unsolved     INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS completed    BOOLEAN NOT NULL DEFAULT TRUE;

-- 3. Перенос старых строк: grade_legacy = исходная оценка (все SET
--    видят СТАРЫЕ значения строки), unsolved = errors (была одна
--    попытка: ошибка = не решено), grade = пересчёт по доле решённых:
--    n = 10 слов диктанта, c = 10 − errors, пороги 90/70/50.
--    Досрочных выходов старая версия не фиксировала — completed TRUE.
UPDATE dictation_results
   SET grade_legacy = grade,
       unsolved     = errors,
       grade        = CASE
             WHEN (10 - errors) * 10 >= 90 THEN 5
             WHEN (10 - errors) * 10 >= 70 THEN 4
             WHEN (10 - errors) * 10 >= 50 THEN 3
             ELSE 2
       END
 WHERE grade_legacy IS NULL
   AND id IN (SELECT id FROM dictation_results_backup_20261204);

-- 4. Дефолт 10 (и наследованный 0 стендовой базы) несовместим со шкалой
--    2..5: приложение всегда пишет оценку явно, молчаливое значение
--    вне диапазона роняло бы вставку CHECK-ограничением (шаг 5)
ALTER TABLE dictation_results ALTER COLUMN grade DROP DEFAULT;

-- 5. CHECK: оценка строго 2..5. Имя — как у старого автогенерированного
--    CHECK (dictation_results_grade_check), чтобы DROP IF EXISTS снимал
--    ограничение 1..10 свежих установок прежнего schema.sql; на стенде
--    (наследие дампа Supabase) CHECK нет вовсе — DROP безвреден
ALTER TABLE dictation_results
    DROP CONSTRAINT IF EXISTS dictation_results_grade_check;
DO $$
BEGIN
    ALTER TABLE dictation_results
      ADD CONSTRAINT dictation_results_grade_check
      CHECK (grade BETWEEN 2 AND 5);
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- Контроль: оценок вне 2..5 нет (ожидается 0 строк)
SELECT student_id, date, dictation_name, grade
  FROM dictation_results
 WHERE grade < 2 OR grade > 5;
