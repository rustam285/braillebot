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
    mod = DictationModule("Тест", db, view=view, scheduler=sched)
    return mod, sched, db, view, audio_log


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
        mod, sched, _, _, alog = dictation
        mod.next_letter()
        assert mod.current_letter == "Начальный диктант"
        # прозвучало объявление начального диктанта (сразу, без задержки)
        assert "начальный диктант" in alog[0].path
        # шаг с паузой DELAY_INITIAL_DICTATION запланирован, не выполнен
        assert [d for d, _ in sched.steps] == [5500]

    def test_letter_dictation_announces_letter(self, dictation):
        mod, sched, _, _, alog = dictation
        mod.next_letter()
        _answer_dictation(mod, sched)   # полностью проходим «Начальный»
        assert mod.current_letter == "У"
        sched.run_all()
        # объявление диктанта на букву + звук буквы «У» прозвучали
        assert any("сейчас будет диктант на букву" in r.path for r in alog)
        assert any(r.path.endswith("у.ogg") for r in alog)


class TestWordFlow:
    def test_word_pipeline_delays(self, dictation):
        mod, sched, _, _, alog = dictation
        mod.next_letter()
        # 5500 → (наберите слово) 2500 → звук слова
        sched.run_next()
        sched.run_next()
        assert "наберите слово" in alog[-1].path
        sched.run_next()
        assert mod.current_word in alog[-1].path

    def test_initial_words_order_deterministic(self, dictation):
        mod, sched, _, _, _ = dictation
        mod.next_letter()
        sched.run_all()
        assert mod.current_word in INITIAL_WORDS

    def test_correct_word_plays_right(self, dictation):
        mod, sched, _, view, alog = dictation
        mod.next_letter()
        sched.run_all()
        mod.check_word(mod.current_word)
        assert "правильно" in alog[-1].path
        assert view.clears == 1

    def test_wrong_word_records_mistake(self, dictation):
        mod, sched, db, _, alog = dictation
        mod.next_letter()
        sched.run_all()
        # в mistakes сохраняется ЭТАЛОННОЕ слово, которое не смог набрать
        # ученик (так же работал исходный pygame-модуль)
        expected = mod.current_word
        mod.check_word(expected + "чпок")
        assert "неправильно" in alog[-1].path
        mod.check_word("стоп")
        assert db.saved[-1]["errors"] == 1
        assert db.saved[-1]["mistakes"] == [expected]
        assert db.saved[-1]["grade"] == 9


class TestStopAndFinish:
    def test_stop_saves_and_finishes(self, dictation):
        mod, sched, db, view, alog = dictation
        mod.next_letter()
        sched.run_all()
        mod.check_word("стоп")
        assert "диктант завершён" in alog[-1].path
        assert db.saved and db.saved[0]["dictation_name"] == "Начальный диктант"
        assert mod.current_letter is None
        assert mod.current_word is None
        assert view.clears >= 1

    def test_all_dictations_exhausted(self, dictation):
        from dictionaries import letters_for_dictations
        mod, sched, db, _, alog = dictation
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


class TestShutdown:
    """QA T-07: уход со страницы отменяет будущие шаги диктанта."""

    def test_shutdown_cancels_pending_sounds(self, dictation):
        mod, sched, _, _, alog = dictation
        mod.next_letter()           # объявление прозвучало, шаги слов запланированы
        assert alog and sched.steps
        mod.shutdown()              # уход со страницы тренажёра
        sched.run_all()             # уже повисшие таймеры всё же сработали
        assert len(alog) == 1       # ни один звук диктанта больше не прозвучал

    def test_no_new_steps_after_shutdown(self, dictation):
        mod, sched, _, _, _ = dictation
        mod.shutdown()
        mod.next_letter()
        assert sched.steps == []
