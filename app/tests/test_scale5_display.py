"""
Этап 2, ТЗ §4.5: оценки 2..5 в выводе VK-бота, feedback и админ-панели;
регресс NULL-защит (Д-6: оценка NULL в БД не роняет отчёт бота).

Функции форматирования бота проверяются с подменёнными запросами к БД —
сценарных моков vk_api в проекте нет, реальные вызовы VK не нужны.
Модуль бота при импорте настраивает FileHandler("vk_bot.log") в текущей
папке — тест уводит рабочую папку во временную, чтобы не мусорить в app/.
"""

import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("vk_api")   # из venv приложения (vk_bot требует)

_VK_BOT_DIR = Path(__file__).resolve().parents[2] / "vk_bot"


@pytest.fixture(scope="module")
def bot(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("vkbot")
    old_cwd = Path.cwd()
    old_path = list(sys.path)
    os.chdir(tmp)
    sys.path.insert(0, str(_VK_BOT_DIR))
    try:
        import vk_dictation_bot as bot_mod
        yield bot_mod
    finally:
        sys.path[:] = old_path
        os.chdir(old_cwd)
        sys.modules.pop("vk_dictation_bot", None)


def _summary(avg: float) -> dict:
    return {
        "total_sessions":  1,
        "total_dictations": 2,
        "total_errors":     0,
        "avg_grade":        avg,
        "last_date":        "2026-12-05",
    }


class TestBotSummaryScale:
    """Шкала 2..5 в сводке бота: пороги 4,5/3,5 (пересчёт 9/7)."""

    @pytest.mark.parametrize("avg,mark", [
        (5.0, "🟢"), (4.5, "🟢"),
        (4.4, "🟡"), (4.0, "🟡"), (3.5, "🟡"),
        (3.4, "🔴"), (2.0, "🔴"),
    ])
    def test_mark_by_average(self, bot, monkeypatch, avg, mark):
        monkeypatch.setattr(bot, "db_get_summary", lambda sid: _summary(avg))
        text = bot.format_summary("Ученик 5")
        assert mark in text
        assert f"Средняя оценка: {avg}" in text


class TestBotDateDetailScale:
    """Оценки 2..5 в детализации дня; NULL-защита Д-6 не сломана."""

    @pytest.mark.parametrize("grade,mark", [
        (5, "🟢"), (4, "🟡"), (3, "🔴"), (2, "🔴"),
    ])
    def test_mark_by_grade(self, bot, monkeypatch, grade, mark):
        monkeypatch.setattr(bot, "db_get_results_for_date", lambda sid, d: [
            {"dictation_name": "Диктант У", "errors": 1, "grade": grade,
             "mistakes": ["лук"]},
        ])
        text = bot.format_date_detail("Ученик 5", "2026-12-05")
        assert mark in text
        assert f"Оценка: {grade}" in text

    def test_null_grade_shown_as_dash_and_not_crashing(self, bot, monkeypatch):
        # Д-6: оценка NULL — отчёт жив, оценка показана прочерком
        monkeypatch.setattr(bot, "db_get_results_for_date", lambda sid, d: [
            {"dictation_name": "Диктант У", "errors": 0, "grade": None,
             "mistakes": []},
        ])
        text = bot.format_date_detail("Ученик 5", "2026-12-05")
        assert "Оценка: —" in text

    def test_no_data_message(self, bot, monkeypatch):
        monkeypatch.setattr(bot, "db_get_results_for_date",
                            lambda sid, d: [])
        text = bot.format_date_detail("Ученик 5", "2026-12-05")
        assert "Нет данных" in text


class TestFeedbackGradeLabel:
    """feedback/stats.py: словесная оценка по средней 2..5."""

    @pytest.mark.parametrize("avg,label", [
        (4.5, "отлично"), (5.0, "отлично"),
        (4.4, "хорошо"), (3.5, "хорошо"),
        (3.4, "удовлетворительно"), (2.5, "удовлетворительно"),
        (2.4, "требует внимания"), (0.0, "требует внимания"),
    ])
    def test_label_boundaries(self, avg, label):
        from feedback.stats import StudentStats
        assert StudentStats._grade_label(avg) == label


class TestAdminGradeColor:
    """gui/admin_panel.py: цвет средней оценки по шкале 2..5."""

    @pytest.mark.parametrize("avg,color_name", [
        (5.0, "GREEN"), (4.5, "GREEN"),
        (4.4, "YELLOW"), (3.5, "YELLOW"),
        (3.4, "RED"), (2.0, "RED"),
    ])
    def test_color_boundaries(self, avg, color_name):
        pytest.importorskip("PySide6")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from gui.admin_panel import _grade_color, GREEN, YELLOW, RED
        colors = {"GREEN": GREEN, "YELLOW": YELLOW, "RED": RED}
        assert _grade_color(avg) == colors[color_name]

    def test_none_grade_is_muted(self):
        pytest.importorskip("PySide6")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from gui.admin_panel import _grade_color, MUTED
        assert _grade_color(None) == MUTED
