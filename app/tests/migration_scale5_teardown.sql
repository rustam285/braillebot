-- Удаление временной схемы теста миграций (tests/test_migration_scale5.py).
-- Схема пересоздаётся каждым запуском теста (migration_scale5_setup.sql),
-- поэтому остатки прерванного прогона не мешают следующему.
DROP SCHEMA IF EXISTS migr_pytest CASCADE;
