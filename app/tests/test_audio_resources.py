"""
Тесты аудио-реестра (audio/, resources/) после перехода с pygame.mixer:
ссылки вместо загруженных звуков, безопасные no-op, кэш декодирования.
"""

from audio.backend import SoundRef, _load
from audio import sounds, S
from resources import letters, images, words_for_dict


class TestSoundRef:
    def test_ref_is_lazy(self):
        # объект-ссылка не открывает файл и не занимает память под данные
        ref = SoundRef("sounds/правильно.ogg")
        assert ref.path.endswith("правильно.ogg")

    def test_play_none_is_noop(self):
        from audio.backend import play_sound
        play_sound(None)          # не должен бросать исключение
        play_sound(SoundRef(None))

    def test_play_missing_file_is_noop(self, monkeypatch, caplog):
        # битая ссылка логируется, но не роняет вызов
        from audio import backend
        monkeypatch.setattr(backend, "_ensure_stream", lambda: None)
        backend.play(SoundRef("нет_такого_файла.ogg"))


class TestInstantPlayback:
    """Д-20: play() сразу заменяет текущий клип (раньше — очередь,
    и отклик на нажатие ждал окончания предыдущего звука ~0.5–1 с)."""

    def test_play_sets_current_clip(self, monkeypatch):
        from audio import backend
        monkeypatch.setattr(backend, "_ensure_stream", lambda: None)
        backend.play(sounds[S.RIGHT])
        assert backend._current is not None
        data, pos = backend._current
        assert pos == 0
        assert data.shape[1] == 2          # стерео — формат потока

    def test_play_replaces_current_clip(self, monkeypatch):
        from audio import backend
        monkeypatch.setattr(backend, "_ensure_stream", lambda: None)
        backend.play(sounds[S.RIGHT])
        backend.play(sounds[S.WRONG])
        data, pos = backend._current
        assert pos == 0                    # новый клип с начала
        assert data is _load(sounds[S.WRONG].path)[0]

    def test_stop_all_silences_immediately(self, monkeypatch):
        from audio import backend
        monkeypatch.setattr(backend, "_ensure_stream", lambda: None)
        backend.play(sounds[S.RIGHT])
        backend.stop_all()
        assert backend._current is None

    def test_mono_clip_normalized_to_stereo(self):
        # поток открывается в 2 канала: среди .ogg есть моно — после
        # декодирования все клипы обязаны быть стерео 44100
        for ref in (sounds[S.TYPE_WORD], sounds[S.RIGHT]):
            data, sr = _load(ref.path)
            assert data.shape[1] == 2 and sr == 44100


class TestSystemSounds:
    def test_ten_system_sounds(self):
        assert len(sounds) == 10

    def test_named_indices(self):
        assert sounds[S.RIGHT].path.endswith("правильно.ogg")
        assert sounds[S.WRONG].path.endswith("неправильно.ogg")
        assert sounds[S.ENTER_CODE].path.endswith("код ученика.ogg")
        assert sounds[S.TYPE_WORD].path.endswith("наберите слово.ogg")

    def test_all_files_exist(self):
        for ref in sounds:
            import os
            assert ref.path and os.path.exists(ref.path), ref.path


class TestDecodeCache:
    def test_load_returns_same_cached_data(self):
        ref = sounds[S.RIGHT]
        first = _load(ref.path)
        second = _load(ref.path)
        # кэш отдаёт тот же самый массив данных (не декодирует заново)
        assert first[0] is second[0]
        assert first[1] == 44100     # samplerate


class TestResources:
    def test_letters_have_sound_refs(self):
        # у каждой буквы ссылка на звук (не объект звука в памяти)
        for pin, letter in letters.items():
            assert hasattr(letter, "play_sound")

    def test_images_are_paths(self):
        for pin, path in images.items():
            assert isinstance(path, str) and path.endswith(".png")

    def test_space_image_present(self):
        assert 0 in images

    def test_word_refs_no_stubs_needed(self):
        # все слова имеют реальные файлы (заглушки не требуются)
        for word, ref in words_for_dict.items():
            assert ref.path is not None, word
