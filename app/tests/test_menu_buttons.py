"""
Регрессия главного меню (QA-аудит 25.10.2026):
кнопка VK падала на импорте QUrl из QtGui (PySide6 6.8) — проверяем,
что клик по каждой кнопке доходит до действия без исключений.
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
    for i in (1, 2, 3, 4):
        btn = page.findChild(QPushButton, f"menuButton{i}")
        assert btn is not None
        btn.click()          # раньше кнопка 4 кидала ImportError
    assert no_real_browser == [menu_mod.VK_URL]   # открыт ровно один URL


def test_vk_button_opens_url(qapp, no_real_browser):
    page, _ = _menu(qapp)
    page.findChild(QPushButton, "menuButton4").click()
    assert no_real_browser == [menu_mod.VK_URL]
