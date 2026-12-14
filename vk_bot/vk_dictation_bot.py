"""
VK-бот для отслеживания результатов диктантов — v3
Установка: pip install vk_api psycopg2-binary python-dotenv
"""

import os
import re
import sys
import time
import logging
import psycopg2
import psycopg2.extras
import psycopg2.pool
from dotenv import load_dotenv
import vk_api
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
from vk_api.exceptions import ApiError
from vk_api.keyboard import VkKeyboard, VkKeyboardColor
from vk_api.utils import get_random_id

load_dotenv()

VK_TOKEN      = (os.getenv("VK_TOKEN") or "").strip()
GROUP_ID_RAW  = (os.getenv("GROUP_ID") or "").strip()
DB_URL        = (os.getenv("DATABASE_URL") or "").strip()

# Белый список преподавателей: ID пользователей VK через запятую.
# Бот показывает персональные данные учеников (ФЗ-152), поэтому при
# пустом списке он отказывается запускаться — доступ по умолчанию закрыт.
# Как узнать свой ID: впишите заведомо чужое число (например 1), напишите
# боту — в логе появится строка «Отказ в доступе: user_id=ВАШ_ID».
ALLOWED_USER_IDS: set[int] = {
    int(x)
    for x in re.split(r"[,\s]+", os.getenv("ALLOWED_USER_IDS", ""))
    if x.strip().isdigit()
}

PAGE_SIZE = 9   # учеников на одной странице (9 + кнопка листания)

# Логирование с таймстампами: файл + консоль
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("vk_bot.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("vk_bot")


def validate_env() -> None:
    """Проверяет обязательные переменные окружения. Завершает процесс
    с понятным сообщением, если что-то не заполнено в .env."""
    problems = []
    if not VK_TOKEN:
        problems.append("VK_TOKEN не задан")
    if not GROUP_ID_RAW.lstrip("-").isdigit():
        problems.append("GROUP_ID не задан или не является числом")
    if not DB_URL:
        problems.append("DATABASE_URL не задан")
    if not ALLOWED_USER_IDS:
        problems.append(
            "ALLOWED_USER_IDS не задан — перечислите ID преподавателей "
            "через запятую (без этого списка бот не выдаёт данные учеников)"
        )
    if problems:
        raise SystemExit(
            "Ошибка конфигурации .env:\n  - " + "\n  - ".join(problems)
        )


GROUP_ID = int(GROUP_ID_RAW) if GROUP_ID_RAW.lstrip("-").isdigit() else 0

# ─────────────────────────────────────────────
#  ПУЛ СОЕДИНЕНИЙ — открывается один раз при старте
#  Это убирает задержку и ошибки на первом запросе
# ─────────────────────────────────────────────
_pool: psycopg2.pool.SimpleConnectionPool = None

def init_pool(attempts: int = 3, delay_s: int = 5):
    """Создаёт пул соединений. При недоступной БД делает несколько
    попыток с паузой — школа может иметь нестабильный интернет."""
    global _pool
    last_err = None
    for attempt in range(1, attempts + 1):
        try:
            _pool = psycopg2.pool.SimpleConnectionPool(
                minconn=1, maxconn=5,
                dsn=DB_URL,
                connect_timeout=10,
                options="-c statement_timeout=10000",   # зависший запрос отваливается сам
                keepalives=1,
                keepalives_idle=30,        # клиент заметит «тихий» обрыв сети ~за минуту
                keepalives_interval=10,
                keepalives_count=3,
            )
            log.info("Пул соединений с БД создан")
            return
        except psycopg2.OperationalError as e:
            last_err = e
            log.warning(f"БД недоступна (попытка {attempt}/{attempts}): {e}")
            time.sleep(delay_s)
    raise SystemExit(f"Не удалось подключиться к базе данных: {last_err}")

def get_conn():
    return _pool.getconn()

def put_conn(conn):
    """Возвращает соединение в пул. Перед возвратом сбрасывает
    незавершённую транзакцию (rollback — no-op, если транзакций нет):
    без этого упавший запрос оставляет соединение «сломанным», и
    следующий запрос на нём упадёт с InFailedSqlTransaction."""
    if not conn.closed:
        try:
            conn.rollback()
        except Exception:
            pass
    _pool.putconn(conn)

# ─────────────────────────────────────────────
#  ЗАПРОСЫ К БД
# ─────────────────────────────────────────────
def db_query(sql: str, params=(), fetchone=False, fetchall=False):
    """Универсальный запрос: берёт соединение из пула, возвращает и освобождает."""
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
            cur.execute(sql, params)
            if fetchone:
                return cur.fetchone()
            if fetchall:
                return cur.fetchall()
        conn.commit()
    finally:
        put_conn(conn)


def db_get_all_students() -> list:
    """Возвращает список учеников, отсортированный по числовому ID."""
    rows = db_query("SELECT student_id FROM students", fetchall=True)
    ids  = [r[0] for r in rows]
    # Сортируем по числу в конце: "Ученик 2" < "Ученик 10"
    ids.sort(key=lambda s: int(re.search(r'\d+', s).group()) if re.search(r'\d+', s) else 0)
    return ids


def db_get_student_dates(student_id: str) -> list:
    """Даты с любыми результатами: диктанты и тренировки заданий
    (этап 5 — рядом с буквенными диктантами видны математика,
    русский язык, литература и другие предметы)."""
    rows = db_query(
        "SELECT DISTINCT date FROM dictation_results WHERE student_id = %s"
        " UNION"
        " SELECT DISTINCT date FROM task_results WHERE student_id = %s"
        " ORDER BY date",
        (student_id, student_id), fetchall=True
    )
    return [r[0] for r in rows]


def db_get_results_for_date(student_id: str, date: str) -> list:
    """Все работы ученика за дату: буквенные диктанты и тренировки
    заданий (этап 5, ТЗ §2) — предмет, тема, оценка 2..5, решено/всего."""
    rows = db_query(
        """
        SELECT r.dictation_name, r.errors, r.grade,
               COALESCE(array_agg(m.word) FILTER (WHERE m.word IS NOT NULL), '{}') AS mistakes
        FROM dictation_results r
        LEFT JOIN dictation_mistakes m ON m.result_id = r.id
        WHERE r.student_id = %s AND r.date = %s
        GROUP BY r.id
        ORDER BY r.id
        """,
        (student_id, date), fetchall=True
    )
    dictations = [dict(r) for r in rows]
    rows = db_query(
        """
        SELECT subject, topic, grade, solved, total, completed
        FROM task_results
        WHERE student_id = %s AND date = %s
        ORDER BY id
        """,
        (student_id, date), fetchall=True
    )
    trainings = [dict(r) for r in rows]
    return dictations, trainings


def db_get_summary(student_id: str) -> dict:
    """Сводка по ученику: диктанты и тренировки заданий вместе
    (этап 5): одна общая средняя оценка 2..5 по всем работам,
    решено/всего — по тренировкам (доля «с первой попытки» у слов
    диктантов хранится как errors — в сводке не смешивается)."""
    row = db_query(
        """
        SELECT
            (SELECT COUNT(*) FROM dictation_results WHERE student_id = %s),
            (SELECT COALESCE(SUM(errors), 0) FROM dictation_results WHERE student_id = %s),
            (SELECT ROUND(AVG(grade), 1) FROM (
                 SELECT grade FROM dictation_results WHERE student_id = %s
                 UNION ALL
                 SELECT grade FROM task_results WHERE student_id = %s
             ) g),
            (SELECT MAX(date) FROM (
                 SELECT date FROM dictation_results WHERE student_id = %s
                 UNION ALL
                 SELECT date FROM task_results WHERE student_id = %s
             ) d),
            (SELECT COUNT(DISTINCT date) FROM (
                 SELECT date FROM dictation_results WHERE student_id = %s
                 UNION ALL
                 SELECT date FROM task_results WHERE student_id = %s
             ) s),
            (SELECT COUNT(*) FROM task_results WHERE student_id = %s),
            (SELECT COALESCE(SUM(solved), 0) FROM task_results WHERE student_id = %s),
            (SELECT COALESCE(SUM(total), 0) FROM task_results WHERE student_id = %s)
        """,
        ((student_id,) * 11), fetchone=True
    )
    return {
        "total_dictations": row[0] or 0,
        "total_errors":     row[1] or 0,
        "avg_grade":        float(row[2]) if row[2] else 0.0,
        "last_date":        row[3] or "—",
        "total_sessions":   row[4] or 0,
        "total_trainings":  row[5] or 0,
        "tasks_solved":     row[6] or 0,
        "tasks_total":      row[7] or 0,
    }


def db_student_exists(student_id: str) -> bool:
    row = db_query(
        "SELECT 1 FROM students WHERE student_id = %s",
        (student_id,), fetchone=True
    )
    return row is not None

# ─────────────────────────────────────────────
#  КЛАВИАТУРЫ
# ─────────────────────────────────────────────
def kb_main() -> str:
    kb = VkKeyboard(one_time=False)
    kb.add_button("📋 Список учеников", color=VkKeyboardColor.PRIMARY)
    kb.add_button("🔍 Найти ученика",   color=VkKeyboardColor.PRIMARY)
    kb.add_line()
    kb.add_button("📊 Сводка по всем",  color=VkKeyboardColor.POSITIVE)
    kb.add_button("❓ Помощь",          color=VkKeyboardColor.SECONDARY)
    return kb.get_keyboard()


def kb_student_list(student_ids: list, page: int = 0) -> str:
    """
    Страничный список: PAGE_SIZE учеников + стрелки навигации.
    Кнопки идут по 2 в ряд, последняя строка — навигация.
    """
    total_pages = max(1, (len(student_ids) + PAGE_SIZE - 1) // PAGE_SIZE)
    start = page * PAGE_SIZE
    chunk = student_ids[start: start + PAGE_SIZE]

    kb = VkKeyboard(one_time=True)
    for i, sid in enumerate(chunk):
        kb.add_button(sid, color=VkKeyboardColor.SECONDARY)
        # Новая строка после каждой второй кнопки (но не после последней)
        if (i + 1) % 2 == 0 and i + 1 < len(chunk):
            kb.add_line()

    # Навигационная строка (не добавляем пустую строку, если учеников нет:
    # пустая строка в клавиатуре → ошибка VK 911)
    if chunk:
        kb.add_line()
    has_prev = page > 0
    has_next = page < total_pages - 1

    if has_prev and has_next:
        kb.add_button(f"◀ стр.{page}",   color=VkKeyboardColor.PRIMARY)
        kb.add_button(f"стр.{page+2} ▶", color=VkKeyboardColor.PRIMARY)
    elif has_prev:
        kb.add_button(f"◀ стр.{page}",   color=VkKeyboardColor.PRIMARY)
        kb.add_button("🏠 Главное меню", color=VkKeyboardColor.NEGATIVE)
    elif has_next:
        kb.add_button(f"стр.{page+2} ▶", color=VkKeyboardColor.PRIMARY)
        kb.add_button("🏠 Главное меню", color=VkKeyboardColor.NEGATIVE)
    else:
        kb.add_button("🏠 Главное меню", color=VkKeyboardColor.NEGATIVE)

    return kb.get_keyboard()


def kb_back() -> str:
    kb = VkKeyboard(one_time=True)
    kb.add_button("◀ Назад к списку", color=VkKeyboardColor.PRIMARY)
    kb.add_button("🏠 Главное меню",  color=VkKeyboardColor.NEGATIVE)
    return kb.get_keyboard()


def kb_student_dates(dates: list) -> str:
    kb = VkKeyboard(one_time=True)
    for i, date in enumerate(sorted(dates)):
        kb.add_button(f"📅 {date}", color=VkKeyboardColor.SECONDARY)
        if (i + 1) % 2 == 0 and i + 1 < len(dates):
            kb.add_line()
    # add_line() на пустой клавиатуре создаёт пустую строку 0 — VK API
    # отклоняет такую клавиатуру ошибкой 911 (Keyboard format is invalid).
    # Строка нужна только если кнопки-даты вообще были.
    if dates:
        kb.add_line()
    kb.add_button("📈 Все результаты", color=VkKeyboardColor.POSITIVE)
    kb.add_line()
    kb.add_button("◀ Назад к списку", color=VkKeyboardColor.PRIMARY)
    kb.add_button("🏠 Главное меню", color=VkKeyboardColor.NEGATIVE)
    return kb.get_keyboard()

# ─────────────────────────────────────────────
#  ФОРМАТИРОВАНИЕ
# ─────────────────────────────────────────────
def format_summary(student_id: str) -> str:
    s = db_get_summary(student_id)
    # Средняя оценка — одна общая по диктантам и тренировкам (решение
    # владельца, П-53). Пороги шкалы 2..5 (этап 2): 4,5+ — «5»-уровень,
    # 3,5+ — «4»-уровень (бывшие 9/7 десятибалльной шкалы)
    mark = "🟢" if s["avg_grade"] >= 4.5 else ("🟡" if s["avg_grade"] >= 3.5 else "🔴")
    works = (f"Диктантов: {s['total_dictations']}"
             if not s["total_trainings"]
             else f"Диктантов: {s['total_dictations']}  |  Тренировок: {s['total_trainings']}")
    tasks = (f"\n✅ Заданий решено: {s['tasks_solved']} из {s['tasks_total']}"
             if s["total_trainings"] else "")
    return (
        f"👤 {student_id}\n"
        f"📅 Сессий: {s['total_sessions']}  |  {works}\n"
        f"⚠️  Всего ошибок: {s['total_errors']}{tasks}\n"
        f"{mark} Средняя оценка: {s['avg_grade']}\n"
        f"🗓 Последний сеанс: {s['last_date']}"
    )


def format_date_detail(student_id: str, date: str) -> str:
    dictations, trainings = db_get_results_for_date(student_id, date)
    if not dictations and not trainings:
        return f"❌ Нет данных для {student_id} на {date}."

    lines = [f"📋 {student_id} — {date}\n"]
    for r in dictations:
        # оценка теоретически может быть NULL в БД — не роняем отчёт
        grade_val = r["grade"] if r["grade"] is not None else 0
        grade_str = str(r["grade"]) if r["grade"] is not None else "—"
        # Шкала 2..5 (этап 2): «5» — зелёный, «4» — жёлтый, «3»/«2» — красный
        mark  = "🟢" if grade_val >= 4.5 else ("🟡" if grade_val >= 3.5 else "🔴")
        lines.append(f"{mark} {r['dictation_name']}")
        lines.append(f"   Оценка: {grade_str}  |  Ошибок: {r['errors']}")
        if r["mistakes"]:
            lines.append(f"   Ошибки: {', '.join(r['mistakes'])}")
        lines.append("")
    for t in trainings:
        # Тренировки заданий (этап 5): предмет, тема, оценка 2..5,
        # решено/всего; completed=false — пометка досрочного выхода
        grade = t["grade"]
        grade_str = str(grade) if grade is not None else "—"
        mark = ("🟢" if grade >= 4.5 else
                ("🟡" if grade >= 3.5 else "🔴")) if grade is not None else "⚪"
        note = "" if t["completed"] else " (прервана)"
        lines.append(f"{mark} {t['subject']} — {t['topic']}{note}")
        lines.append(f"   Оценка: {grade_str}  |  Решено: {t['solved']} из {t['total']}")
        lines.append("")
    return "\n".join(lines).strip()


def format_all_results(student_id: str) -> list:
    dates = db_get_student_dates(student_id)
    if not dates:
        return [f"📭 У ученика {student_id} нет данных."]

    messages, current = [], f"📊 Полный отчёт: {student_id}\n\n"
    for date in dates:
        block = format_date_detail(student_id, date) + "\n\n"
        if len(current) + len(block) > 3800:
            messages.append(current)
            current = block
        else:
            current += block
    if current:
        messages.append(current)
    return messages


def format_global_summary() -> list:
    students = db_get_all_students()
    if not students:
        return ["📭 База данных пуста."]

    messages, current = [], "📊 Сводка по всем ученикам\n\n"
    sep = "─" * 28 + "\n"
    for sid in students:
        block = format_summary(sid) + "\n" + sep
        if len(current) + len(block) > 3800:
            messages.append(current)
            current = block
        else:
            current += block
    if current:
        messages.append(current)
    return messages

# ─────────────────────────────────────────────
#  СЕССИИ
# ─────────────────────────────────────────────
user_state: dict = {}

def get_state(peer_id: int) -> dict:
    if peer_id not in user_state:
        user_state[peer_id] = {"step": "main", "student": None, "page": 0}
    return user_state[peer_id]

# ─────────────────────────────────────────────
#  ОТПРАВКА
# ─────────────────────────────────────────────
# Транзиентные коды VK API, которые имеют смысл ретраить:
# 6 — слишком много запросов в секунду, 9 — flood control,
# 10 — внутренний сбой сервера VK. Остальные (901 «пользователю
# нельзя писать», 911 «невалидная клавиатура», 913 «сообщение
# слишком длинное»...) перманентны — повтор ничего не изменит.
TRANSIENT_API_CODES = {6, 9, 10}


def send(vk, peer_id: int, text: str, keyboard: str = None):
    params = dict(peer_id=peer_id, message=text, random_id=get_random_id())
    if keyboard:
        params["keyboard"] = keyboard
    # Повтор ТОЛЬКО транзиентных сбоев (rate-limit VK, сеть): потеря части
    # длинного отчёта хуже, чем задержка в пару секунд
    for attempt in range(1, 4):
        try:
            vk.messages.send(**params)
            return
        except ApiError as e:
            if e.code not in TRANSIENT_API_CODES:
                # Перманентная ошибка: три ретрая с паузами лишь греют лог
                log.error(f"VK API отклонил сообщение (код {e.code}): {e}")
                return
            if attempt == 3:
                raise
            log.warning(f"VK временно недоступен (код {e.code}, "
                        f"попытка {attempt}/3): {e}")
            time.sleep(2)
        except Exception as e:
            # Сетевые сбои (timeout, обрыв соединения) транзиентны по природе
            if attempt == 3:
                raise
            log.warning(f"Отправка не удалась (попытка {attempt}/3): {e}")
            time.sleep(2)

# ─────────────────────────────────────────────
#  ВСПОМОГАТЕЛЬНЫЕ
# ─────────────────────────────────────────────
def show_student_list(vk, peer_id, state, page=0):
    ids = db_get_all_students()
    state["step"] = "choosing_student"
    state["page"] = page
    total_pages   = max(1, (len(ids) + PAGE_SIZE - 1) // PAGE_SIZE)
    send(vk, peer_id,
         f"👥 Учеников: {len(ids)} | Страница {page+1}/{total_pages}\nВыберите:",
         kb_student_list(ids, page))


def open_student(vk, peer_id, state, student_id):
    state.update(step="student_menu", student=student_id)
    dates = db_get_student_dates(student_id)
    send(vk, peer_id,
         format_summary(student_id) + "\n\nВыберите дату:",
         kb_student_dates(dates))

# ─────────────────────────────────────────────
#  ОБРАБОТЧИК СООБЩЕНИЙ
# ─────────────────────────────────────────────
def handle(vk, peer_id: int, text: str):
    state = get_state(peer_id)
    txt   = text.strip()

    # ── Старт / главное меню ──────────────────
    if txt.lower() in ("начало", "старт", "start", "begin", "привет", "hello"):
        state.update(step="main", student=None, page=0)
        send(vk, peer_id,
             "👋 Привет! Я бот для отслеживания результатов диктантов.\n\n"
             "📚 Здесь преподаватель может:\n"
             "• Посмотреть прогресс любого ученика\n"
             "• Узнать оценки и ошибки по каждому диктанту\n"
             "• Получить сводку по всем ученикам сразу\n\n"
             "Выберите действие в меню ниже 👇",
             kb_main())
        return

    if txt == "🏠 Главное меню":
        state.update(step="main", student=None, page=0)
        send(vk, peer_id, "🏠 Главное меню:", kb_main())
        return

    if txt == "❓ Помощь":
        send(vk, peer_id,
             "ℹ️ Как пользоваться ботом:\n\n"
             "📋 Список учеников — все ученики постранично\n"
             "   (стрелки ◀ ▶ переключают страницы)\n"
             "🔍 Найти ученика — введи «Ученик N» вручную\n"
             "📊 Сводка по всем — статистика по всем сразу\n\n"
             "После выбора ученика нажми на дату\n"
             "или «Все результаты» для полной истории.",
             kb_main())
        return

    # ── Список учеников ───────────────────────
    if txt == "📋 Список учеников":
        show_student_list(vk, peer_id, state, page=0)
        return

    # Листание страниц (кнопки "◀ стр.N" и "стр.N ▶")
    prev_match = re.match(r'^◀ стр\.(\d+)$', txt)
    next_match = re.match(r'^стр\.(\d+) ▶$', txt)
    if prev_match:
        show_student_list(vk, peer_id, state, page=int(prev_match.group(1)) - 1)
        return
    if next_match:
        show_student_list(vk, peer_id, state, page=int(next_match.group(1)) - 1)
        return

    # ── Поиск вручную ────────────────────────
    if txt == "🔍 Найти ученика":
        send(vk, peer_id, "🔍 Введите ID, например: Ученик 5")
        state["step"] = "search"
        return

    if state["step"] == "search":
        if db_student_exists(txt):
            open_student(vk, peer_id, state, txt)
        else:
            send(vk, peer_id,
                 f"❌ Ученик «{txt}» не найден.\nПопробуйте ещё раз:",
                 kb_main())
        return

    # ── Сводка по всем ───────────────────────
    if txt == "📊 Сводка по всем":
        msgs = format_global_summary()
        for i, msg in enumerate(msgs):
            # Пауза между сообщениями: подряд без пауз ловим код 6
            # (лимит VK ~20 сообщений/с) и ретраим зря
            if i:
                time.sleep(0.05)
            send(vk, peer_id, msg, kb_main() if i == len(msgs) - 1 else None)
        return

    # ── Назад к списку ────────────────────────
    if txt == "◀ Назад к списку":
        show_student_list(vk, peer_id, state, page=state.get("page", 0))
        return

    # ── Выбор ученика из списка ───────────────
    if state["step"] == "choosing_student" and db_student_exists(txt):
        open_student(vk, peer_id, state, txt)
        return

    # ── Меню ученика ─────────────────────────
    if state["step"] == "student_menu":
        student = state.get("student")

        if txt == "📈 Все результаты" and student:
            msgs = format_all_results(student)
            for i, msg in enumerate(msgs):
                # Та же пауза против rate-limit, что и в сводке по всем
                if i:
                    time.sleep(0.05)
                send(vk, peer_id, msg, kb_back() if i == len(msgs) - 1 else None)
            return

        if txt.startswith("📅 ") and student:
            date = txt.replace("📅 ", "").strip()
            send(vk, peer_id,
                 format_date_detail(student, date),
                 kb_student_dates(db_get_student_dates(student)))
            return

    # ── Прямой ввод ID (любой шаг) ───────────
    if db_student_exists(txt):
        open_student(vk, peer_id, state, txt)
        return

    # ── Неизвестная команда ───────────────────
    send(vk, peer_id, "🤷 Не понял. Воспользуйтесь меню:", kb_main())
    state["step"] = "main"

# ─────────────────────────────────────────────
#  ЗАПУСК
# ─────────────────────────────────────────────
def main():
    validate_env()   # понятные сообщения вместо невнятных TypeError
    init_pool()      # пул соединений создаётся один раз при старте

    vk_session = vk_api.VkApi(token=VK_TOKEN)
    vk         = vk_session.get_api()
    log.info("Бот запущен (PostgreSQL + пул соединений)...")

    # Сетевые сбои longpoll не должны убивать процесс: цикл с паузой.
    # KeyboardInterrupt — BaseException, его except Exception не ловит,
    # Ctrl+C по-прежнему завершает бота
    while True:
        try:
            longpoll = VkBotLongPoll(vk_session, GROUP_ID)
            for event in longpoll.listen():
                if event.type == VkBotEventType.MESSAGE_NEW and event.object.message.get("from_id"):
                    peer_id = event.object.message["peer_id"]
                    from_id = event.object.message.get("from_id")
                    text    = event.object.message.get("text", "")

                    # Авторизация: данные учеников видят только преподаватели
                    # из белого списка ALLOWED_USER_IDS (см. .env.example)
                    if from_id not in ALLOWED_USER_IDS:
                        log.warning(f"Отказ в доступе: user_id={from_id}")
                        try:
                            send(vk, peer_id, "⛔ Доступ к боту ограничен. "
                                              "Обратитесь к администратору.")
                        except Exception:
                            pass
                        continue

                    try:
                        handle(vk, peer_id, text)
                    except Exception as e:
                        log.error(f"Ошибка обработки: peer_id={peer_id}: {e}",
                                  exc_info=True)
                        try:
                            send(vk, peer_id, "⚠️ Ошибка. Попробуйте ещё раз.", kb_main())
                        except Exception:
                            log.exception("Не удалось отправить сообщение об ошибке")
        except Exception:
            log.exception("Сбой longpoll — перезапуск через 5 секунд")
            time.sleep(5)

if __name__ == "__main__":
    main()