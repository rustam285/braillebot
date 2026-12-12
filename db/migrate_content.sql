-- ============================================================================
-- migrate_content.sql — материалы предметов (этап 4, ТЗ §2)
-- ============================================================================
-- content_items — материалы, загружаемые учителем из Excel-шаблона через
-- админ-панель (templates/шаблон_материалов.xlsx): диктанты-слова и вопросы
-- с ответом одним словом по любым предметам (первая заявка — литература
-- 5–6 классов и русский язык; механика предмето-агностична: экран ученика
-- «Предметы» собирает список предметов динамически — из того, что загрузил
-- учитель).
--
--   class   — школьный класс 1..11;
--   subject — предмет свободным текстом;
--   topic   — тема урока (ученик выбирает озвученным списком);
--   kind    — 'диктант' | 'вопрос';
--   text    — слово (диктант) или вопрос;
--   answers — эталоны через ';' (для диктанта — само слово, если колонка
--             «Ответы» в файле пуста).
--
-- UNIQUE (class, subject, topic, kind, text) — повторная загрузка того же
-- файла НЕ создаёт дублей: приложение пишет через INSERT ... ON CONFLICT
-- DO UPDATE SET answers (идемпотентность импорта обязательна и тестируется,
-- ТЗ §2). Предмет входит в ключ — материалы разных предметов не
-- конфликтуют. Правки материалов из GUI не предусматриваются: исправление =
-- новая загрузка файла (UNIQUE-ключ обновляет ответы).
--
-- Уровень ученика: таблица не связана с учениками; результаты прохождения
-- пишутся в task_results/task_items/task_attempts (migrate_tasks.sql, этап 3)
-- со subject = выбранный предмет.
--
-- Идемпотентность: CREATE TABLE / CREATE INDEX IF NOT EXISTS.
--
-- Запуск (psql, пользователь-владелец БД):
--   psql "<DATABASE_URL>" -f migrate_content.sql
-- ============================================================================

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
CREATE INDEX IF NOT EXISTS idx_content_subject_class_topic
    ON content_items (subject, class, topic);

-- Контроль: класс вне 1..11 и посторонний тип (ожидается 0 строк)
SELECT id, class FROM content_items
 WHERE class < 1 OR class > 11;
SELECT id, kind FROM content_items
 WHERE kind NOT IN ('диктант', 'вопрос');
