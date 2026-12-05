"""
Тесты логики диктанта (dictation/module.py) на фейковых зависимостях:
планировщик собирает отложенные шаги вместо QTimer, БД и звуки — записи
вызовов. Проверяется порядок объявлений, оценивание, «стоп», сохранение.
"""

import pytest

import dictation.module as dm
from dictation.module import DictationModule

INITIAL_WORDS = ["а", "ка", "ак", "баба", "алла", "мама", "амам", "мак",
                 "мала", "папа"]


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

    def run_all(self, limit: int = 100):
        for _ in range(limit):
            if not self.steps:
                return
            self.run_next()


class FakeDB:
    def __init__(self):
        self.saved = []
        self.progress = {}

    def get_student_progress(self, sid):
        return self.progress

    def save_result(self, **kwargs):
        self.saved.append(kwargs)


class FakeTTS:
    """Заглушка синтеза речи: фразы диктанта («Правильно: …», «Ваша
    оценка N») пишутся в список вместо реального SAPI-процесса."""

    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text)


class FakeView:
    def __init__(self):
        self.clears = 0

    def clear_view(self):
        self.clears += 1


@pytest.fixture
def audio_log(monkeypatch):
    """Перехват воспроизведения звуков: пишем путь файла."""
    log = []
    monkeypatch.setattr(dm, "play_sound", lambda ref: log.append(ref))
    return log


@pytest.fixture
def dictation(audio_log):
    sched = FakeScheduler()
    db = FakeDB()
    view = FakeView()
    tts = FakeTTS()
    mod = DictationModule("Тест", db, view=view, scheduler=sched, tts=tts)
    return mod, sched, db, view, tts, audio_log


def _play_word(mod, sched):
    """Прогоняет цепочку до прозвучавшего слова, возвращает его."""
    sched.run_all()
    return mod.current_word


def _answer_dictation(mod, sched):
    """Отвечает правильно на все слова текущего диктанта."""
    letter = mod.current_letter
    for _ in range(100):
        sched.run_all()
        if mod.current_letter != letter:
            return
        if mod.current_word is None:
            return
        mod.check_word(mod.current_word)
    raise AssertionError("диктант не закончился за 100 слов")


class TestAnnouncements:
    def test_initial_dictation_announced(self, dictation):
        mod, sched, _, _, _, alog = dictation
        mod.next_letter()
        assert mod.current_letter == "Начальный диктант"
        # прозвучало объявление начального диктанта (сразу, без задержки)
        assert "начальный диктант" in alog[0].path
        # шаг с паузой DELAY_INITIAL_DICTATION запланирован, не выполнен
        assert [d for d, _ in sched.steps] == [5500]

    def test_letter_dictation_announces_letter(self, dictation):
        mod, sched, _, _, _, alog = dictation
        mod.next_letter()
        _answer_dictation(mod, sched)   # полностью проходим «Начальный»
        assert mod.current_letter == "У"
        sched.run_all()
        # объявление диктанта на букву + звук буквы «У» прозвучали
        assert any("сейчас будет диктант на букву" in r.path for r in alog)
        assert any(r.path.endswith("у.ogg") for r in alog)


class TestWordFlow:
    def test_word_pipeline_delays(self, dictation):
        mod, sched, _, _, _, alog = dictation
        mod.next_letter()
        # 5500 → (наберите слово) 2500 → звук слова
        sched.run_next()
        sched.run_next()
        assert "наберите слово" in alog[-1].path
        sched.run_next()
        assert mod.current_word in alog[-1].path

    def test_initial_words_order_deterministic(self, dictation):
        mod, sched, _, _, _, _ = dictation
        mod.next_letter()
        sched.run_all()
        assert mod.current_word in INITIAL_WORDS

    def test_correct_word_plays_right(self, dictation):
        mod, sched, _, view, _, alog = dictation
        mod.next_letter()
        sched.run_all()
        mod.check_word(mod.current_word)
        assert "правильно" in alog[-1].path
        assert view.clears == 1

    def test_wrong_word_records_mistake(self, dictation):
        mod, sched, db, _, tts, alog = dictation
        mod.next_letter()
        sched.run_all()
        # в mistakes сохраняется ЭТАЛОННОЕ слово, которое не смог набрать
        # ученик (так же работал исходный pygame-модуль)
        expected = mod.current_word
        mod.check_word(expected + "чпок")
        assert "неправильно" in alog[-1].path
        mod.check_word("стоп")
        # одна неудачная попытка, затем «стоп»: слово решено не с первой
        # (errors +1), но решено за 3 попытки (unsolved = 0); выход
        # досрочный — completed = false; n = 1 решено → оценка «5»
        assert db.saved[-1]["errors"] == 1
        assert db.saved[-1]["mistakes"] == [expected]
        assert db.saved[-1]["unsolved"] == 0
        assert db.saved[-1]["completed"] is False
        assert db.saved[-1]["grade"] == 5
        sched.run_all()   # отложенная фраза оценки (после «завершён»)
        assert tts.said == ["Ваша оценка 5"]


class TestStopAndFinish:
    def test_stop_saves_and_finishes(self, dictation):
        mod, sched, db, view, tts, alog = dictation
        mod.next_letter()
        sched.run_all()
        mod.check_word(mod.current_word)   # решаем первое слово
        mod.check_word("стоп")
        assert "диктант завершён" in alog[-1].path
        assert db.saved and db.saved[0]["dictation_name"] == "Начальный диктант"
        # досрочный выход: completed = false, решено 1 из 1 → «5»
        assert db.saved[0]["completed"] is False
        assert db.saved[0]["grade"] == 5
        sched.run_all()   # отложенная фраза оценки (после «завершён»)
        assert tts.said == ["Ваша оценка 5"]
        assert mod.current_letter is None
        assert mod.current_word is None
        assert view.clears >= 1

    def test_stop_before_first_answer_saves_nothing(self, dictation):
        # Этап 2, ТЗ §1: при n = 0 результат не сохраняется — диктант
        # останется доступным сегодня (план этапа 0, вопрос 11)
        mod, sched, db, view, tts, alog = dictation
        mod.next_letter()
        sched.run_all()
        mod.check_word("стоп")
        assert "диктант завершён" in alog[-1].path
        assert db.saved == []
        assert tts.said == []   # оценивать нечего
        assert "Начальный диктант" not in (
            mod.student_data[mod.student_id][mod.today]
        )
        assert view.clears >= 1

    def test_all_dictations_exhausted(self, dictation):
        from dictionaries import letters_for_dictations
        mod, sched, db, _, tts, alog = dictation
        mod.next_letter()
        for _ in range(len(letters_for_dictations) + 1):
            if mod.current_letter is None:
                break
            _answer_dictation(mod, sched)
        sched.run_all()
        assert mod.current_letter is None
        assert "завершён" in alog[-1].path
        # каждый диктант из словаря сохранён в БД, порядок педагогический
        assert [s["dictation_name"] for s in db.saved] == letters_for_dictations
        # каждый диктант пройден полностью: completed = true
        assert all(s["completed"] is True for s in db.saved)
        # оценка каждого диктанта озвучена (все слова решены с первой
        # попытки → «5» для каждого)
        assert tts.said == ["Ваша оценка 5"] * len(letters_for_dictations)


class TestThreeAttempts:
    """Этап 2, ТЗ §1: 3 попытки на слово, счётчики, озвучка правильного
    ответа после третьей неудачи, повтор слова без списания попытки."""

    def test_solved_on_second_attempt(self, dictation):
        # решено со 2-й: errors +1 (не с первой), unsolved +0
        mod, sched, db, _, tts, alog = dictation
        mod.next_letter()
        sched.run_all()
        word = mod.current_word
        mod.check_word(word + "чпок")     # неудача 1
        sched.run_next()                  # автоповтор слова после неудачи
        assert word in alog[-1].path      # то же слово прозвучало снова
        mod.check_word(word)              # решено со 2-й попытки
        assert "правильно" in alog[-1].path
        assert mod._current_result["words"] == 1   # n: одно отвеченное слово
        mod.check_word("стоп")
        assert db.saved[-1]["errors"] == 1
        assert db.saved[-1]["unsolved"] == 0
        assert db.saved[-1]["mistakes"] == [word]
        assert db.saved[-1]["grade"] == 5

    def test_three_failures_solve_next_word(self, dictation):
        # не решено за 3 попытки: errors +1, unsolved +1, правильный
        # ответ озвучен, переход к следующему слову
        mod, sched, db, _, tts, alog = dictation
        mod.next_letter()
        sched.run_all()
        word = mod.current_word
        for _ in range(3):
            mod.check_word(word + "чпок")
        assert mod.current_word is None   # слово закрыто
        assert "неправильно" in alog[-1].path
        sched.run_all()   # автоповторы → «Правильно: …» → следующее слово
        assert tts.said == [f"Правильно: {word}"]
        assert mod.current_word is not None
        assert mod.current_word != word
        assert mod._attempts == 0         # у нового слова попытки целы
        mod.check_word("стоп")
        assert db.saved[-1]["errors"] == 1
        assert db.saved[-1]["unsolved"] == 1
        assert db.saved[-1]["mistakes"] == [word]
        assert db.saved[-1]["grade"] == 2   # n = 1, решено 0 → «2»
        assert db.saved[-1]["completed"] is False
        sched.run_all()   # отложенная фраза оценки (после «завершён»)
        assert tts.said == [f"Правильно: {word}", "Ваша оценка 2"]

    def test_mistakes_have_no_duplicates(self, dictation):
        # слово записывается в mistakes ОДИН раз — и когда решено позже,
        # и когда не решено вовсе (ТЗ §1)
        mod, sched, db, _, tts, alog = dictation
        mod.next_letter()
        sched.run_all()
        word = mod.current_word
        mod.check_word(word + "чпок")    # неудача 1 — слово в mistakes
        mod.check_word(word + "ыыы")     # неудача 2
        mod.check_word(word + "ъъъ")     # неудача 3 — не решено
        sched.run_all()                  # «Правильно: …», следующее слово
        mod.check_word("стоп")
        assert db.saved[-1]["mistakes"] == [word]
        assert db.saved[-1]["errors"] == 1
        assert db.saved[-1]["unsolved"] == 1

    def test_repeat_by_period_does_not_spend_attempt(self, dictation):
        # «.» повторяет слово и не списывает попытку: после повтора у
        # ученика те же 3 попытки, слово всё ещё решаемо
        mod, sched, db, _, tts, alog = dictation
        mod.next_letter()
        sched.run_all()
        word = mod.current_word
        mod.check_word(word + "чпок")    # неудача 1
        mod.repeat_word()                # повтор по «.»
        assert word in alog[-1].path
        assert mod._attempts == 1        # попытка не списана
        sched.run_next()                 # автоповтор гасится (epoch)
        mod.check_word(word + "ыыы")    # неудача 2 (не 3-я!)
        assert mod._attempts == 2
        mod.check_word(word)             # решено с третьей попытки
        assert "правильно" in alog[-1].path
        mod.check_word("стоп")
        assert db.saved[-1]["unsolved"] == 0
        assert db.saved[-1]["errors"] == 1
        assert db.saved[-1]["grade"] == 5   # n=1 решено → «5»

    def test_full_dictation_grade_by_solved_share(self, dictation):
        # полный диктант из 10 слов: 8 решено с первой, 2 не решено
        # за 3 попытки → c = 8/10 → «4»; completed = true
        mod, sched, db, _, tts, alog = dictation
        mod.next_letter()
        sched.run_all()
        # первое слово уже прозвучало из исходной очереди — замещаем
        # остаток (9 слов) детерминированным набором
        words = list(INITIAL_WORDS)
        mod.word_queue = iter(words[1:])
        for i, w in enumerate(words):
            mod.current_word = w
            mod._attempts = 0
            if i < 8:
                mod.check_word(w)        # решено с первой попытки
            else:
                for _ in range(3):
                    mod.check_word(w + "чпок")   # три неудачи
                sched.run_all()          # повторы, «Правильно: …», переход
        sched.run_all()                  # конец диктанта: оценка, переход
        assert db.saved[-1]["errors"] == 2
        assert db.saved[-1]["unsolved"] == 2
        assert db.saved[-1]["grade"] == 4
        assert db.saved[-1]["completed"] is True
        assert "Ваша оценка 4" in tts.said

    def test_yo_words_use_shared_comparator(self, dictation):
        # слова на букву Ё: «елка» ≠ «ёлка» (компаратор без ё→е), но
        # регистр не важен
        mod, sched, db, _, tts, alog = dictation
        mod.next_letter()
        sched.run_all()
        mod.word_queue = iter(["ёлка", "мёд"])
        mod.current_word = "ёлка"
        mod._attempts = 0
        mod.check_word("елка")           # е вместо ё — неудача
        assert mod._attempts == 1
        mod.check_word("ЁЛКА")           # регистр не важен — решено
        assert "правильно" in alog[-1].path
        mod.current_word = "мёд"
        mod._attempts = 0
        mod.check_word("Мёд")            # заглавная М — та же буква
        assert "правильно" in alog[-1].path
        mod.check_word("стоп")
        assert db.saved[-1]["errors"] == 1
        assert db.saved[-1]["unsolved"] == 0
        assert db.saved[-1]["grade"] == 5   # 2 из 2 решено
        assert db.saved[-1]["mistakes"] == ["ёлка"]


class TestShutdown:
    """QA T-07: уход со страницы отменяет будущие шаги диктанта."""

    def test_shutdown_cancels_pending_sounds(self, dictation):
        mod, sched, _, _, _, alog = dictation
        mod.next_letter()           # объявление прозвучало, шаги слов запланированы
        assert alog and sched.steps
        mod.shutdown()              # уход со страницы тренажёра
        sched.run_all()             # уже повисшие таймеры всё же сработали
        assert len(alog) == 1       # ни один звук диктанта больше не прозвучал

    def test_no_new_steps_after_shutdown(self, dictation):
        mod, sched, _, _, _, _ = dictation
        mod.shutdown()
        mod.next_letter()
        assert sched.steps == []


class TestStopCancelsPendingChain:
    """Д-24: «стоп» гасит запланированные шаги цепочки диктанта — до
    правки шаги могли прозвучать ПОСЛЕ «диктант завершён»."""

    def test_stop_between_dictations(self, dictation):
        # «стоп» в паузе МЕЖДУ диктантами (оценка ещё не озвучена,
        # переход к следующему не выполнен): цепочка гасится — «У» не
        # начинается, оценка звучит один раз после «завершён»
        mod, sched, db, _, tts, alog = dictation
        mod.next_letter()
        sched.run_all()
        # проходим «Начальный» полностью; после 10-го слова в очереди
        # остаются только шаги конца диктанта (оценка + переход)
        words = list(INITIAL_WORDS)
        mod.word_queue = iter(words[1:])   # первое слово уже прозвучало
        for w in words:
            mod.current_word = w
            mod._attempts = 0
            mod.check_word(w)              # всё решено с первой попытки
        assert mod.current_letter == "Начальный диктант" and sched.steps
        mod.check_word("стоп")             # до шагов конца диктанта
        assert "диктант завершён" in alog[-1].path
        sched.run_all()
        # диктант пройден полностью: completed = true, оценка «5» —
        # один раз (шаг из _finish_dictation гашен flow-эпохой)
        assert tts.said == ["Ваша оценка 5"]
        assert db.saved[-1]["dictation_name"] == "Начальный диктант"
        assert db.saved[-1]["grade"] == 5
        assert db.saved[-1]["completed"] is True
        # следующий диктант не начался: ни звука буквы «У», ни слова
        assert not any(r.path.endswith("у.ogg") for r in alog)
        assert mod.current_letter is None and mod.current_word is None

    def test_stop_during_word_announcement(self, dictation):
        # «стоп» после объявления диктанта, до первого слова: слово
        # не звучит после «диктант завершён»
        mod, sched, db, _, tts, alog = dictation
        mod.next_letter()
        # первый шаг — пауза начального диктанта; стоп внутри неё
        assert sched.steps
        mod.check_word("стоп")
        assert "диктант завершён" in alog[-1].path
        n_before = len(alog)
        sched.run_all()
        assert len(alog) == n_before   # «наберите слово» не прозвучало
        assert mod.current_word is None

    def test_stop_during_autorepeat_delay(self, dictation):
        # «стоп» в паузе автоповтора после неудачи: слово не звучит
        # после «диктант завершён»; результат: errors=1, unsolved=0
        mod, sched, db, _, tts, alog = dictation
        mod.next_letter()
        sched.run_all()
        word = mod.current_word
        mod.check_word(word + "чпок")    # неудача 1, автоповтор запланирован
        assert sched.steps
        mod.check_word("стоп")
        n_before = len(alog)
        sched.run_all()
        # ни «наберите слово», ни повтор не звучат после «диктант завершён»
        assert len(alog) == n_before
        assert alog[-1].path.endswith("диктант завершён.ogg")
        assert db.saved[-1]["errors"] == 1
        assert db.saved[-1]["unsolved"] == 0
        assert db.saved[-1]["completed"] is False
        assert tts.said == ["Ваша оценка 5"]

    def test_stop_after_three_failures_on_last_word(self, dictation):
        # три неудачи на последнем слове, «стоп» в паузе «Правильно: …»:
        # фраза не звучит после «завершён», оценка — один раз (9 из 10
        # решено → «5»), без дублей; completed = true — слово закрыто
        # исчерпанием попыток ещё до «стоп»
        mod, sched, db, _, tts, alog = dictation
        mod.next_letter()
        sched.run_all()
        words = list(INITIAL_WORDS)
        mod.word_queue = iter(words[1:])   # первый уже прозвучал
        for i, w in enumerate(words):
            if i < 9:
                mod.current_word = w
                mod._attempts = 0
                mod.check_word(w)
                sched.run_all()
            else:
                mod.current_word = w
                mod._attempts = 0
                for _ in range(3):
                    mod.check_word(w + "чпок")
        assert mod.current_word is None    # слово закрыто, шаги в очереди
        mod.check_word("стоп")
        assert "диктант завершён" in alog[-1].path
        sched.run_all()
        # «Правильно: …» и оценка из _finish_dictation гашены flow-эпохой,
        # звучит только оценка после «завершён» — без дублей
        assert tts.said == ["Ваша оценка 5"]
        assert db.saved[-1]["unsolved"] == 1
        assert db.saved[-1]["grade"] == 5
        assert db.saved[-1]["completed"] is True
