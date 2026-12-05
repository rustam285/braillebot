# AGENTS.md — рабочие правила репозитория Braille Bot

Загружаются каждой сессией ZCode в этом рабочем пространстве. Здесь —
только устойчивые рабочие правила, не относящиеся к коду; состояние
этапов — в TESTING.md / project.md.

## Синхронизация стенда release_candidate_test — ОДНОЙ git-командой

Стенд `..\release_candidate_test` — git-клон ЭТОГО же репозитория
(origin = https://github.com/rustam285/braillebot, ветка master,
upstream настроен; настроено владельцем 05.12.2026 после этапа 2).

- В конце каждого этапа (вместо пофайлового копирования .py):
  `git -C ../release_candidate_test pull origin master`
- НЕ копируй исходники в стенд через cp / Bash-перенаправление /
  пофайловые Write/Edit: хук безопасности Mimosa блокирует запись
  исходников из Bash (обход сканера Write/Edit), а ручной перенос тратит
  лимиты сессии. Git-команды гейт пропускает — используй git.
- Сначала закоммить и запушь изменения в ЭТОМ репозитории, затем pull
  в стенде.
- Локальные файлы стенда НЕ отслеживаются git и не трогаются синком:
  `.env`, `pgsql/`, `.venv/`, `start_local_db.bat`, `stop_local_db.bat`,
  `supabase_public.sql` — их НЕ изменять (правило ТЗ).
- Приёмка синка: `git -C ../release_candidate_test status --short` не
  показывает изменённых tracked-файлов; pytest на venv стенда
  (`cd ../release_candidate_test/app && ../.venv/Scripts/python.exe
  -m pytest tests -q`) — без поднятой БД ожидание 480 passed / 9
  skipped, при поднятой 5433 — 489 passed / 0 skipped.
