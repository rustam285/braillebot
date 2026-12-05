-- ============================================================================
-- migrate_student_class.sql — класс ученика (этап 2, ТЗ §3)
-- ============================================================================
-- students.class — INTEGER NULL, 1..11 (CHECK): «не задан» = NULL.
-- Голосовой выбор класса при первом входе — НЕ на этом этапе (этап 3);
-- здесь — только данные и редактирование в админ-панели.
--
-- Идемпотентность: ADD COLUMN IF NOT EXISTS + DO-блок на CHECK.
--
-- Запуск (psql, пользователь-владелец БД):
--   psql "<DATABASE_URL>" -f migrate_student_class.sql
-- ============================================================================

ALTER TABLE students
    ADD COLUMN IF NOT EXISTS class INTEGER NULL;

-- CHECK 1..11; имя — как у автогенерированного (students_class_check),
-- чтобы DROP IF EXISTS снимал ограничение, добавленное прежним DDL
DO $$
BEGIN
    ALTER TABLE students
      ADD CONSTRAINT students_class_check
      CHECK (class IS NULL OR class BETWEEN 1 AND 11);
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- Контроль: классы вне 1..11 невозможны (ожидается 0 строк)
SELECT student_id, class FROM students
 WHERE class IS NOT NULL AND (class < 1 OR class > 11);
