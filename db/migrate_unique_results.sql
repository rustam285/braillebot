-- ============================================================================
-- migrate_unique_results.sql — один результат диктанта на (ученик, день)
-- ============================================================================
-- До T-19 таблица dictation_results не имела UNIQUE (student_id, date,
-- dictation_name): повторный заход ученика в тот же день создавал вторую
-- строку. Сводка (COUNT/AVG в student_db.get_summary, VK-бот) считала ОБЕ
-- попытки, а прогресс (get_student_progress) схлопывал до последней —
-- отчёты противоречили друг другу.
--
-- Семантика (согласована с пользователем): храним ТОЛЬКО последнюю попытку
-- дня — приложение после этой миграции пишет через INSERT ... ON CONFLICT
-- DO UPDATE (student_db.save_result).
--
-- Запускать ОДИН РАЗ на существующей базе (Supabase SQL Editor или psql):
--   psql "<DATABASE_URL>" -f migrate_unique_results.sql
--
-- ПОРЯДОК МИГРАЦИЙ: сначала db/migrate_dates.sql (даты 'DD-MM-YYYY' и
-- 'YYYY-MM-DD' одного дня — разные строки, без конвертации дубли за один
-- день не схлопнутся), затем этот скрипт.
--
-- Идемпотентность: повторный запуск безопасен — бэкап не пересоздаётся
-- (IF NOT EXISTS), DELETE удаляет 0 строк (дублей больше нет), constraint
-- пропускается по duplicate_object.
-- ============================================================================

-- 0. Бэкап на случай отката миграции
CREATE TABLE IF NOT EXISTS dictation_results_backup_20261025 AS
  SELECT * FROM dictation_results;

-- 1. Оставляем ПОСЛЕДНЮЮ попытку дня: идентификатор SERIAL растёт со
-- временем, поэтому «новее» = id больше, а удаляем строки со МЕНЬШИМ id.
-- Ошибки (dictation_mistakes) удаляются каскадно (ON DELETE CASCADE).
DELETE FROM dictation_results a USING dictation_results b
 WHERE a.id < b.id
   AND a.student_id = b.student_id AND a.date = b.date
   AND a.dictation_name = b.dictation_name;

-- 2. Запрет новых дублей (ON CONFLICT в save_result опирается на этот
-- constraint). Идемпотентно: существующий constraint не ошибка.
-- UNIQUE-констрейнт реализован индексом с тем же именем, поэтому
-- повторный ADD падает либо duplicate_object (констрейнт), либо
-- duplicate_table (индекс, 42P07) — ловим оба.
DO $$
BEGIN
    ALTER TABLE dictation_results
      ADD CONSTRAINT dictation_results_unique_attempt
      UNIQUE (student_id, date, dictation_name);
EXCEPTION
    WHEN duplicate_object THEN NULL;   -- constraint уже добавлен ранее
    WHEN duplicate_table  THEN NULL;   -- его индекс уже существует
END $$;

-- Проверка после выполнения: дублей быть не должно.
-- Ожидаемый результат: 0 строк.
SELECT student_id, date, dictation_name, COUNT(*)
FROM   dictation_results
GROUP  BY student_id, date, dictation_name
HAVING COUNT(*) > 1;
