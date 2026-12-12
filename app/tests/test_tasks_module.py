"""
Логика тренировки заданий (tasks/module.py) на фейковых зависимостях
(паттерн tests/test_dictation_module.py): планировщик собирает
отложенные шаги, БД и звуки — записи вызовов, TTS — список фраз.
Проверяются: 3 попытки и автоповтор, эхо ответа, «Правильно: …» после
3-й неудачи, оценка 2..5 по отвечённым, досрочный выход (completed=false,
n=0 не сохраняется), запись всего набора в save_task_result.
"""

import pytest

import tasks.module as tm
from tasks.generator import Task
from tasks.module import TaskModule, answer_is_correct


def _tasks(n: int = 10, kind: str = "Примеры") -> list[Task]:
    """Задания с предсказуемыми эталонами: «N + 1», правильный ответ N+1."""
    return [Task(prompt=f"{i} + 1", correct=str(i + 1),
                 speech=f"Сколько будет: {i} плюс 1?") for i in range(1, n + 1)]


def _comparison_tasks(n: int = 10) -> list[Task]:
    """Сравнения: «N ? N-1» (ответ '>'), у первого — '=' (0 ? 0)."""
    tasks = [Task(prompt="0 ? 0", correct="=", speech="Сравните: 0 и 0")]
    tasks += [Task(prompt=f"{i} ? {i - 1}", correct=">",
                   speech=f"Сравните: {i} и {i - 1}") for i in range(1, n)]
    return tasks


class FakeScheduler:
    """Собирает (delay, fn) шаги; выполняются вручную run_next()."""

    def __init__(self):
        self.steps = []

    def __call__(self, delay_ms, fn):
        self.steps.append((delay_ms, fn))

    def run_next(self):
        assert self.steps, "нет запланированных шагов"
        _, fn = self.steps.pop(0)
        fn()

    def run_all(self, limit: int = 200):
        for _ in range(limit):
            if not self.steps:
                return
            self.run_next()


class FakeDB:
    def __init__(self):
        self.saved = []

    def save_task_result(self, **kwargs):
        self.saved.append(kwargs)


class FakeTTS:
    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text)


@pytest.fixture
def audio_log(monkeypatch):
    """Перехват звуков: пишем путь файла .ogg."""
    log = []
    monkeypatch.setattr(tm, "play_sound", lambda ref: log.append(ref))
    return log


@pytest.fixture
def training(audio_log):
    sched = FakeScheduler()
    db = FakeDB()
    tts = FakeTTS()
    mod = TaskModule("Тест", 3, "Примеры", _tasks(), db,
                     tts=tts, scheduler=sched)
    return mod, sched, db, tts, audio_log


def _first_task(mod, sched):
    """Прогоняет анонс до прозвучавшего задания."""
    mod.start()
    sched.run_all()
    return mod.current


def _drive_one(mod, sched, answer: str):
    """Отправляет ответ и прокручивает шаги до следующего анонса."""
    mod.check_answer(answer)
    sched.run_all()


def _finish_flow(mod, sched):
    """Доводит тренировку до конца цепочки завершения."""
    sched.run_all()
    assert not sched.steps


# ── Запуск и эхо ──────────────────────────────────────────────────

class TestStart:
    def test_intro_then_first_task(self, training):
        mod, sched, _, tts, _ = training
        mod.start()
        assert tts.said[0] == "Тренировка: Примеры, 3 класс. 10 заданий"
        assert mod.current is None       # задание ещё не прозвучало
        sched.run_next()                 # +DELAY_AFTER_SOUND → анонс
        assert mod.current is not None
        assert tts.said[-1] == mod.current.speech
        assert mod.position == 1

    def test_repeat_before_start_hint(self, training):
        mod, _, _, tts, _ = training
        mod.repeat()
        assert tts.said == ["Задание ещё не прозвучало"]

    def test_submit_before_start_hint(self, training):
        mod, _, _, tts, _ = training
        mod.check_answer("5")
        assert tts.said == ["Задание ещё не прозвучало"]


class TestEcho:
    def test_answer_echoed_before_verdict(self, training):
        mod, sched, _, tts, alog = training
        _first_task(mod, sched)
        mod.check_answer("2")
        # эхо — сразу, вердикт (звук «правильно») — отложенным шагом
        assert tts.said[-1] == "2"
        assert alog == []
        sched.run_next()
        assert any("правильно" in r.path for r in alog)

    def test_sign_answer_echoed_by_word(self, training):
        sched = FakeScheduler()
        db, tts = FakeDB(), FakeTTS()
        mod = TaskModule("Тест", 2, "Сравнение", _comparison_tasks(), db,
                         tts=tts, scheduler=sched)
        mod.start()
        sched.run_all()
        mod.check_answer("=")
        assert tts.said[-1] == "равно"


# ── Три попытки (модель этапа 2) ────────────────────────────────────

class TestAttempts:
    def test_wrong_twice_then_right_solved(self, training):
        mod, sched, db, tts, alog = training
        _first_task(mod, sched)
        mod.check_answer("9")            # 1-я неудача
        sched.run_next()                 # вердикт
        assert any("неправильно" in r.path for r in alog)
        sched.run_next()                 # автоповтор задания
        assert tts.said[-1] == mod.current.speech
        assert len(mod._state[0]["attempts"]) == 1

        mod.check_answer("7")            # 2-я неудача
        sched.run_next()
        sched.run_next()                 # повтор
        mod.check_answer("2")            # верно
        sched.run_all()
        # задание решено, со 2-й попытки... попыток записано 3
        item = db.saved[0]["items"][0] if db.saved else \
            mod._state[0]
        assert item["solved"] is True
        assert item["solved_first"] is False
        assert item["attempts"] == ["9", "7", "2"]

    def test_three_failures_reveal_answer(self, training):
        mod, sched, db, tts, alog = training
        _first_task(mod, sched)
        for _ in range(3):
            mod.check_answer("99")
            sched.run_all()             # вердикт + «Правильно: …» + переход
        assert tts.said.count("Правильно: 2") == 1
        # задание закрыто нерешённым, прозвучало следующее
        assert mod.position == 2
        assert db.saved == []            # сохранение только в конце
        assert mod._state[0]["solved"] is False
        assert mod._state[0]["attempts"] == ["99", "99", "99"]

    def test_period_repeats_without_spending(self, training):
        mod, sched, db, tts, _ = training
        _first_task(mod, sched)
        mod.check_answer("9")
        sched.run_next()
        mod.repeat()                     # «.» — повтор задания
        assert tts.said[-1] == mod.current.speech
        # повтор не списал попытку: у задания всё ещё 1 отправленный ответ
        assert len(mod._state[0]["attempts"]) == 1

    def test_second_submit_while_echo_plays_is_ignored(self, training):
        mod, sched, db, tts, _ = training
        _first_task(mod, sched)
        mod.check_answer("2")
        mod.check_answer("2")            # второй − до вердикта
        sched.run_all()
        # фантомной попытки нет: ровно один ответ у задания
        assert mod._state[0]["attempts"] == ["2"]
        assert mod._answered == 1


# ── Оценка и сохранение ────────────────────────────────────────────

class TestFinish:
    def test_all_solved_grade5_saved(self, training):
        mod, sched, db, tts, _ = training
        _first_task(mod, sched)
        for i in range(10):
            assert mod.position == i + 1
            _drive_one(mod, sched, str(i + 2))   # ответы 2..11 — верные
        _finish_flow(mod, sched)
        assert db.saved, "результат не сохранён"
        row = db.saved[0]
        assert row["grade"] == 5 and row["solved"] == 10 and row["total"] == 10
        assert row["completed"] is True
        assert row["topic"] == "Примеры, 3 класс"
        assert row["subject"] == "математика"
        assert all(it["solved_first"] and it["solved"] for it in row["items"])
        assert [it["position"] for it in row["items"]] == list(range(1, 11))
        assert tts.said[-2:] == ["Ваша оценка 5", "Тренировка завершена"]

    def test_nine_of_ten_grade5(self, training):
        mod, sched, db, tts, _ = training
        _first_task(mod, sched)
        for i in range(10):
            assert mod.position == i + 1
            if i == 3:                    # одно задание — три неудачи
                for _ in range(3):
                    mod.check_answer("0")
                    sched.run_all()
                continue
            _drive_one(mod, sched, str(i + 2))   # ответы 2..11 — верные
        _finish_flow(mod, sched)
        assert db.saved[0]["grade"] == 5   # 9/10 = 90% — ровно порог «5»
        assert db.saved[0]["solved"] == 9

    def test_finish_flow_cancelled_by_exit(self, training):
        mod, sched, db, tts, alog = training
        _first_task(mod, sched)
        said_before = list(tts.said)
        mod.check_answer("3")             # эхо сказано, вердикт запланирован
        assert sched.steps
        mod.stop()
        # висящий вердикт до-исполнен: неверный ответ озвучен звуком
        # «неправильно», задание не решено → n=1, решено 0, оценка 2
        assert any("неправильно" in r.path for r in alog)
        assert tts.said == \
            said_before + ["3", "Тренировка прервана. Ваша оценка 2"]
        assert mod._state[0]["attempts"] == ["3"]
        assert mod.current is None

    def test_exit_in_verdict_pause_counts_sent_answer(self, training):
        """Д-26: выход в паузу между эхом и вердиктом не занижает
        оценку — отправленный ответ оценивается немедленно."""
        mod, sched, db, tts, alog = training
        _first_task(mod, sched)
        mod.check_answer("2")             # верный ответ, вердикт запланирован
        assert sched.steps and mod._awaiting_verdict
        mod.stop()
        assert any("правильно" in r.path for r in alog)
        assert db.saved[0]["solved"] == 1 and db.saved[0]["grade"] == 5
        assert db.saved[0]["completed"] is False


class TestStop:
    def test_stop_saves_completed_false_with_rest_of_set(self, training):
        mod, sched, db, tts, _ = training
        _first_task(mod, sched)
        _drive_one(mod, sched, "2")        # 1-е решено
        _drive_one(mod, sched, "3")        # 2-е решено
        mod.stop()
        row = db.saved[0]
        assert row["completed"] is False
        assert row["solved"] == 2 and row["total"] == 10
        assert row["grade"] == 5           # 2 из 2 отвечённых
        # весь набор в сохранении: 2 решённых + 8 непоказанных
        assert len(row["items"]) == 10
        assert [it["position"] for it in row["items"]] == list(range(1, 11))
        assert sum(1 for it in row["items"] if not it["solved"]) == 8
        assert all(it["attempts"] == [] for it in row["items"][2:])
        assert tts.said[-1] == "Тренировка прервана. Ваша оценка 5"

    def test_stop_after_failures_counts_unsolved(self, training):
        mod, sched, db, tts, _ = training
        _first_task(mod, sched)
        for _ in range(3):
            mod.check_answer("0")
            sched.run_all()              # «неправильно» ×3 + «Правильно: 2»
        mod.stop()
        row = db.saved[0]
        # n=1 (попытки исчерпаны), решено 0 → «2»
        assert row["solved"] == 0 and row["grade"] == 2
        assert tts.said[-1] == "Тренировка прервана. Ваша оценка 2"

    def test_stop_with_no_answers_saves_nothing(self, training):
        mod, sched, db, tts, _ = training
        _first_task(mod, sched)
        mod.stop()
        assert db.saved == []
        assert tts.said[-1] == "Тренировка прервана"

    def test_stop_twice_is_safe(self, training):
        mod, sched, db, tts, _ = training
        _first_task(mod, sched)
        mod.stop()
        mod.stop()
        assert len(db.saved) == 0

    def test_shutdown_cancels_chain(self, training):
        mod, sched, db, tts, _ = training
        _first_task(mod, sched)
        mod.shutdown()
        sched.run_all()
        assert db.saved == []              # сохранения не было
        assert mod.current is not None     # состояние не тронуто, шаги погашены


# ── Сверка ответов (ТЗ §3) ─────────────────────────────────────────

class TestAnswerCorrect:
    def test_leading_zeros_not_punished(self):
        assert answer_is_correct("08", "8") is True
        assert answer_is_correct("0008", "8") is True
        assert answer_is_correct("9", "8") is False

    def test_signs_direct(self):
        assert answer_is_correct(">", ">") is True
        assert answer_is_correct("<", ">") is False
        assert answer_is_correct("=", "=") is True

    def test_non_number_answer_is_wrong(self):
        assert answer_is_correct("abc", "8") is False


# ── Материалы предметов (этап 4, ТЗ Этапа 4 §4.5–4.7) ─────────────

def _material_tasks() -> list[Task]:
    """Материалы одной темы: слово-диктант с «ё», вопрос с двумя
    эталонами и вопрос с одним (как из build_training_tasks)."""
    return [
        Task(prompt="ёлка", correct="ёлка", speech="ёлка",
             accepted=("ёлка",), kind="диктант"),
        Task(prompt="Как звали черепаху?", correct="Тортила",
             speech="Как звали черепаху?",
             accepted=("Тортила", "Тортилла"), kind="вопрос"),
        Task(prompt="Как звали папу Буратино?", correct="Карло",
             speech="Как звали папу Буратино?", accepted=("Карло",),
             kind="вопрос"),
    ]


def _materials_training():
    """TaskModule материалов: предмет/тема/анонс/словесная озвучка."""
    sched = FakeScheduler()
    db, tts = FakeDB(), FakeTTS()
    mod = TaskModule("Тест", 5, "", _material_tasks(), db,
                     tts=tts, scheduler=sched,
                     subject="литература", topic="Буратино",
                     announce="Тема: Буратино. 3 задания",
                     word_speech=True)
    return mod, sched, db, tts


class TestSubjectMaterials:
    def test_announce_topic_and_save_fields(self):
        """Анонс — фраза материалов; в сохранение идут предмет и тема
        выбранного материала (не «математика» и не «<вид>, N класс»)."""
        mod, sched, db, tts = _materials_training()
        mod.start()
        assert tts.said[0] == "Тема: Буратино. 3 задания"
        assert mod.topic == "Буратино"
        for _ in range(3):
            sched.run_all()
            mod.check_answer(mod.current.correct)
            sched.run_all()
        assert db.saved, "тренировка не сохранилась"
        assert db.saved[0]["subject"] == "литература"
        assert db.saved[0]["topic"] == "Буратино"

    def test_solved_by_any_accepted(self):
        """Решено по любому эталону (ТЗ §4.5): «Тортилла» = «Тортила»."""
        mod, sched, db, _ = _materials_training()
        mod.start(); sched.run_all()          # ёлка
        mod.check_answer("Ёлка")               # регистр любой
        sched.run_all()
        assert mod.position == 2
        mod.check_answer("Тортилла")          # второй эталон
        sched.run_all()
        assert mod.position == 3
        mod.check_answer("карло")             # регистр
        sched.run_all()
        assert mod._solved == 3

    def test_yo_ne_not_accepted_spends_attempt(self):
        """«ёлка» с «е» вместо «ё» — ошибка, попытка списывается
        (ТЗ §4.5: подмена одной буквы другой считается ошибкой)."""
        mod, sched, db, tts = _materials_training()
        mod.start(); sched.run_all()
        mod.check_answer("елка")
        sched.run_next()                      # вердикт: неправильно
        assert mod._state[0]["solved"] is False
        assert mod._state[0]["attempts"] == ["елка"]
        assert mod._attempts == 1
        sched.run_next()                      # автоповтор задания
        assert tts.said[-1] == "ёлка"
        mod.check_answer("ёлка")
        sched.run_all()
        assert mod._state[0]["solved"] is True

    def test_three_failures_word_reveal(self):
        """После 3-й неудачи — «Правильно: <слово>» (не посимвольная
        мат-озвучка; word_speech), задание закрыто нерешённым."""
        mod, sched, db, tts = _materials_training()
        mod.start(); sched.run_all()
        for _ in range(3):
            mod.check_answer("неё")
            sched.run_all()
        assert "Правильно: ёлка" in tts.said
        assert mod._state[0]["solved"] is False
        assert mod.position == 2               # переход к следующему

    def test_word_echo_as_is(self):
        """Эхо ответа — слово как есть («Тортилла»), без мат-таблицы
        (знаков в словах материалов нет, цифры читал бы SAPI)."""
        mod, sched, _, tts = _materials_training()
        mod.start(); sched.run_all()
        mod.check_answer("Тортилла")
        assert tts.said[-1] == "Тортилла"

    def test_math_defaults_unchanged(self):
        """Арифметика этапа 3 не задаёт новых параметров: прежние
        subject/topic/анонс (регрессия расширения)."""
        sched = FakeScheduler()
        db, tts = FakeDB(), FakeTTS()
        mod = TaskModule("Тест", 3, "Примеры", _tasks(), db,
                         tts=tts, scheduler=sched)
        assert mod.subject == tm.SUBJECT == "математика"
        assert mod.topic == "Примеры, 3 класс"
        mod.start()
        assert tts.said[0] == "Тренировка: Примеры, 3 класс. 10 заданий"
