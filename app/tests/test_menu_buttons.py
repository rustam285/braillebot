"""
Регрессия главного меню (QA-аудит 25.10.2026):
кнопка VK падала на импорте QUrl из QtGui (PySide6 6.8) — проверяем,
что клик по каждой кнопке доходит до действия без исключений.

Этап 1 ТЗ доработки (осознанная адаптация): меню перегруппировано —
учебные режимы подряд, добавлен пункт «3. Математика», матрица
герконов сдвинулась с 1 на 4, VK — с 4 на 5 (сдвиг зафиксирован в
TESTING.md).

Этап 4 ТЗ доработки (финальная нумерация 1–6): после «3. Математика»
вставлен «4. Предметы», матрица сдвинулась на 5, VK — на 6 (сдвиг
зафиксирован в TESTING.md).
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QPushButton

import gui.pages.menu as menu_mod
from gui.pages.menu import MenuPage


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def no_real_browser(monkeypatch):
    """Ни один тест не должен открывать реальный браузер."""
    opened = []

    class _FakeDesktop:
        @staticmethod
        def openUrl(url):
            opened.append(url.toString())
            return True

    monkeypatch.setattr(menu_mod, "QDesktopServices", _FakeDesktop)
    return opened


def _menu(qapp):
    calls = []
    page = MenuPage(navigate=lambda name, **kw: calls.append((name, kw)))
    page.show()
    return page, calls


def test_all_buttons_clicked_without_exceptions(qapp, no_real_browser):
    page, _ = _menu(qapp)
    for i in (1, 2, 3, 4, 5, 6):
        btn = page.findChild(QPushButton, f"menuButton{i}")
        assert btn is not None
        btn.click()          # раньше кнопка VK кидала ImportError
    assert no_real_browser == [menu_mod.VK_URL]   # открыт ровно один URL


def test_vk_button_opens_url(qapp, no_real_browser):
    page, _ = _menu(qapp)
    # после этапа 4 VK — шестая кнопка (финальный сдвиг нумерации меню)
    page.findChild(QPushButton, "menuButton6").click()
    assert no_real_browser == [menu_mod.VK_URL]


class TestStage1MenuShift:
    """Этап 1: «3. Математика» добавлен, учебные режимы подряд."""

    def test_math_button_navigates(self, qapp):
        page, calls = _menu(qapp)
        page.findChild(QPushButton, "menuButton3").click()
        assert calls == [("math", {})]

    def test_math_button_number_and_accessible_name(self, qapp):
        page, _ = _menu(qapp)
        btn = page.findChild(QPushButton, "menuButton3")
        assert btn is not None
        assert "3. Математика" in btn.text()
        assert "Математика" in btn.accessibleName()

    def test_keyboard_modes_first(self, qapp):
        # учебные режимы подряд: 1 — тренажёр (свободный), 2 — диктанты
        page, calls = _menu(qapp)
        page.findChild(QPushButton, "menuButton1").click()
        page.findChild(QPushButton, "menuButton2").click()
        assert calls == [("trainer", {"mode": "free"}),
                         ("trainer", {"mode": "dictation"})]


class TestStage4MenuShift:
    """Этап 4: «4. Предметы» вставлен после математики — финальная
    нумерация 1–6 (матрица → 5, VK → 6, сдвиг в TESTING.md)."""

    def test_subjects_button_navigates(self, qapp):
        page, calls = _menu(qapp)
        page.findChild(QPushButton, "menuButton4").click()
        assert calls == [("subjects", {})]

    def test_subjects_button_number_and_accessible_name(self, qapp):
        page, _ = _menu(qapp)
        btn = page.findChild(QPushButton, "menuButton4")
        assert btn is not None
        assert "4. Предметы" in btn.text()
        assert "Предметы" in btn.accessibleName()

    def test_matrix_shifted_to_five(self, qapp):
        page, calls = _menu(qapp)
        page.findChild(QPushButton, "menuButton5").click()
        assert calls == [("arduino", {})]

    def test_vk_shifted_to_six(self, qapp, no_real_browser):
        page, _ = _menu(qapp)
        page.findChild(QPushButton, "menuButton6").click()
        assert no_real_browser == [menu_mod.VK_URL]

    def test_hint_mentions_six_buttons(self, qapp):
        # подсказка меню обновлена: Alt+1…6
        from PySide6.QtWidgets import QLabel
        page, _ = _menu(qapp)
        hints = page.findChildren(QLabel)
        assert any("Alt+1…6" in h.text() for h in hints)
