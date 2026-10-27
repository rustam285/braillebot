"""
Регрессия T-18 (QA-аудит 25.10.2026): единственный TTSWorker на всё
приложение — тренажёр и DictationModule раньше создавали по воркеру
и говорили поверх друг друга; say() при прерывании предыдущей фразы
не должен держать GUI-поток дольше 0.2 с.
"""

import pytest

import speech.tts as tts_mod
from speech.tts import TTSWorker, get_tts


@pytest.fixture(autouse=True)
def fresh_singleton():
    """Каждый тест стартует с чистым синглтоном (порядок тестов не важен)."""
    saved = tts_mod._tts_singleton
    tts_mod._tts_singleton = None
    yield
    tts_mod._tts_singleton = saved


def test_get_tts_returns_same_instance():
    assert get_tts() is get_tts()


def test_say_interrupts_previous_phrase_fast(monkeypatch):
    started = []

    class FakeProc:
        def __init__(self, *args, **kwargs):
            self.alive = False
            self.calls = []

        def is_alive(self):
            return self.alive

        def terminate(self):
            self.calls.append("terminate")
            self.alive = False

        def join(self, timeout=None):
            self.calls.append(("join", timeout))

        def start(self):
            self.alive = True
            started.append(self)

    worker = TTSWorker()
    old = FakeProc()
    old.alive = True
    worker._proc = old
    monkeypatch.setattr(tts_mod.multiprocessing, "Process", FakeProc)

    worker.say("привет")

    assert old.calls == ["terminate", ("join", 0.2)]   # было 0.5
    assert started and started[-1].alive               # новая фраза запущена


def test_dictation_module_uses_injected_and_default_tts():
    class FakeDB:
        def get_student_progress(self, sid):
            return {}

    class FakeTTS:
        def __init__(self):
            self.said = []

        def say(self, text):
            self.said.append(text)

    from dictation.module import DictationModule

    fake = FakeTTS()
    mod = DictationModule("Тест", FakeDB(), tts=fake)
    mod.say_phrase("раз")
    assert fake.said == ["раз"]

    # без параметра — общий синглтон приложения
    mod2 = DictationModule("Тест", FakeDB())
    assert mod2.tts is get_tts()
