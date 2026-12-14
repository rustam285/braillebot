"""
Этап 2, ТЗ §4.5: оценки 2..5 в выводе VK-бота, feedback и админ-панели;
регресс NULL-защит (Д-6: оценка NULL в БД не роняет отчёт бота).

Этап 5 (ТЗ §2, §3.5): существующие команды бота показывают результаты
тренировок task_results рядом с диктантами (предмет, тема, оценка 2..5,
решено/всего); сводка — одна общая средняя по всем работам (решение
владельца, П-53).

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


def _summary(avg: float, trainings: int = 0, solved: int = 0,
             total: int = 0, dictations: int = 2) -> dict:
    """Сводка в форме db_get_summary: тренинги нулевые — старый вид
    карточки ученика без тренировок; ненулевые — этап 5."""
    return {
        "total_sessions":  1,
        "total_dictations": dictations,
        "total_errors":     0,
        "avg_grade":        avg,
        "last_date":        "2026-12-05",
        "total_trainings":  trainings,
        "tasks_solved":     solved,
        "tasks_total":      total,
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


class TestBotSummaryTrainings:
    """Этап 5: тренировки в краткой карточке — счётчик и задания;
    средняя — одна общая по диктантам и тренировкам (П-53)."""

    def test_dictations_only_unchanged(self, bot, monkeypatch):
        """Без тренировок карточка прежняя: строка тренировок
        и заданий не появляются."""
        monkeypatch.setattr(bot, "db_get_summary",
                            lambda sid: _summary(4.0))
        text = bot.format_summary("Ученик 5")
        assert "Диктантов: 2" in text
        assert "Тренировок" not in text
        assert "Заданий решено" not in text

    def test_trainings_counted_and_tasks_line(self, bot, monkeypatch):
        monkeypatch.setattr(bot, "db_get_summary",
                            lambda sid: _summary(4.2, trainings=3,
                                                solved=24, total=30))
        text = bot.format_summary("Ученик 5")
        assert "Диктантов: 2  |  Тренировок: 3" in text
        assert "Заданий решено: 24 из 30" in text
        assert "Средняя оценка: 4.2" in text

    def test_zero_solved_tasks_line_shown(self, bot, monkeypatch):
        monkeypatch.setattr(bot, "db_get_summary",
                            lambda sid: _summary(2.0, trainings=1,
                                                solved=0, total=10))
        text = bot.format_summary("Ученик 5")
        assert "Заданий решено: 0 из 10" in text


class TestBotDateDetailScale:
    """Оценки 2..5 в детализации дня; NULL-защита Д-6 не сломана."""

    @staticmethod
    def _dictation(grade):
        return {"dictation_name": "Диктант У", "errors": 1, "grade": grade,
                "mistakes": ["лук"]}

    @pytest.mark.parametrize("grade,mark", [
        (5, "🟢"), (4, "🟡"), (3, "🔴"), (2, "🔴"),
    ])
    def test_mark_by_grade(self, bot, monkeypatch, grade, mark):
        monkeypatch.setattr(bot, "db_get_results_for_date",
                            lambda sid, d: ([self._dictation(grade)], []))
        text = bot.format_date_detail("Ученик 5", "2026-12-05")
        assert mark in text
        assert f"Оценка: {grade}" in text

    def test_null_grade_shown_as_dash_and_not_crashing(self, bot,
                                                       monkeypatch):
        # Д-6: оценка NULL — отчёт жив, оценка показана прочерком
        monkeypatch.setattr(bot, "db_get_results_for_date",
                            lambda sid, d: ([self._dictation(None)], []))
        text = bot.format_date_detail("Ученик 5", "2026-12-05")
        assert "Оценка: —" in text

    def test_no_data_message(self, bot, monkeypatch):
        monkeypatch.setattr(bot, "db_get_results_for_date",
                            lambda sid, d: ([], []))
        text = bot.format_date_detail("Ученик 5", "2026-12-05")
        assert "Нет данных" in text


class TestBotDateDetailTrainings:
    """Этап 5: тренировки в детализации дня — предмет/тема/оценка/
    решено-всего, пометка прерванной; NULL-оценка не роняет отчёт."""

    @staticmethod
    def _training(subject, topic, grade, solved, total, completed=True):
        return {"subject": subject, "topic": topic, "grade": grade,
                "solved": solved, "total": total, "completed": completed}

    def test_training_block_content(self, bot, monkeypatch):
        monkeypatch.setattr(bot, "db_get_results_for_date", lambda sid, d: (
            [TestBotDateDetailScale._dictation(5)],
            [self._training("литература", "Буратино", 4, 7, 8),
             self._training("математика", "Примеры, 2 класс", 5, 10, 10)],
        ))
        text = bot.format_date_detail("Ученик 5", "2026-12-05")
        # диктант остался прежним видом
        assert "Диктант У" in text and "Ошибки: лук" in text
        # тренировки: предмет — тема, оценка, решено/всего (ТЗ §2)
        assert "🟡 литература — Буратино" in text
        assert "Оценка: 4  |  Решено: 7 из 8" in text
        assert "🟢 математика — Примеры, 2 класс" in text
        assert "Решено: 10 из 10" in text

    def test_interrupted_training_marked(self, bot, monkeypatch):
        monkeypatch.setattr(bot, "db_get_results_for_date", lambda sid, d: (
            [],
            [self._training("математика", "Сравнение, 3 класс", 5, 1,
                            10, completed=False)],
        ))
        text = bot.format_date_detail("Ученик 5", "2026-12-05")
        assert "Сравнение, 3 класс (прервана)" in text

    def test_null_grade_training_kept_alive(self, bot, monkeypatch):
        monkeypatch.setattr(bot, "db_get_results_for_date", lambda sid, d: (
            [], [self._training("математика", "Тема", None, 5, 10)],
        ))
        text = bot.format_date_detail("Ученик 5", "2026-12-05")
        assert "Оценка: —  |  Решено: 5 из 10" in text
        assert "⚪" in text


class TestBotDatesUnion:
    """db_get_student_dates: даты и диктантов, и тренировок (этап 5);
    дата тренировки без диктантов попадает в список дат."""

    def test_dates_union(self, bot, monkeypatch):
        rows = [("2026-12-05",), ("2026-12-09",)]
        monkeypatch.setattr(
            bot, "db_query",
            lambda sql, params=(), **kw: rows)
        assert bot.db_get_student_dates("Ученик 5") == \
            ["2026-12-05", "2026-12-09"]

    def test_dates_union_sql_both_sources(self, bot):
        """SQL запроса дат касается обеих таблиц (двойной параметр
        student_id) и сортирует по ISO-дате."""
        import inspect
        src = inspect.getsource(bot.db_get_student_dates)
        assert "dictation_results" in src and "task_results" in src
        assert "UNION" in src and "ORDER BY date" in src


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
