"""
admin/panel.py

Административная панель управления учениками.
Объединяет admin.py и admin1.py — разница была только в ширине
колонок, теперь это параметр column_preset при создании.

Запуск напрямую:
    python -m admin.panel
    python -m admin.panel --wide   # широкие колонки (бывший admin1.py)
"""

import pygame
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from database import StudentDB

# ── Константы цветов ─────────────────────────────────────────────
BG          = (245, 245, 248)
PANEL_BG    = (255, 255, 255)
ACCENT      = (70,  120, 220)
ACCENT_DARK = (50,   90, 180)
RED         = (210,  60,  60)
RED_DARK    = (170,  30,  30)
GREEN_C     = (60,  170,  80)
YELLOW_C    = (200, 140,   0)
TEXT        = (30,   30,  40)
TEXT_MUTED  = (130, 130, 150)
SELECTED_BG = (220, 232, 255)
DIVIDER     = (220, 220, 228)
WHITE       = (255, 255, 255)

# ── Шрифты инициализируются в AdminPanel.__init__ ─────────────────
# (pygame.init() должен быть вызван до создания шрифтов)


def _make_fonts():
    return {
        "title":  pygame.font.SysFont("arial", 28, bold=True),
        "body":   pygame.font.SysFont("arial", 20),
        "small":  pygame.font.SysFont("arial", 16),
        "button": pygame.font.SysFont("arial", 18, bold=True),
    }


# ── Вспомогательные функции рисования ────────────────────────────
def _draw_rounded(surface, color, rect, r=10):
    pygame.draw.rect(surface, color, rect, border_radius=r)


def _draw_button(surface, rect, text, color, hover_color, font) -> bool:
    hovered = rect.collidepoint(pygame.mouse.get_pos())
    _draw_rounded(surface, hover_color if hovered else color, rect, r=8)
    s = font.render(text, True, WHITE)
    surface.blit(s, s.get_rect(center=rect.center))
    return hovered


def _grade_color(avg):
    if avg is None:
        return TEXT_MUTED
    v = float(avg)
    return GREEN_C if v >= 9 else (YELLOW_C if v >= 7 else RED)


# ── Пресеты колонок ──────────────────────────────────────────────
# admin.py использовал compact, admin1.py — wide
COLUMN_PRESETS = {
    "compact": {"id": 0, "dict": 200, "err": 295, "grade": 385, "date": 475},
    "wide":    {"id": 0, "dict": 150, "err": 290, "grade": 430, "date": 550},
}


# ══════════════════════════════════════════════════════════════════
#  МОДАЛЬНЫЙ ДИАЛОГ ПОДТВЕРЖДЕНИЯ
# ══════════════════════════════════════════════════════════════════
class ConfirmDialog:
    def __init__(self, screen, fonts):
        self.screen = screen
        self.F = fonts

    def draw_and_handle(self, student_id: str) -> str | None:
        """
        Отрисовывает диалог поверх текущего экрана.
        Возвращает 'confirm', 'cancel' или None (ожидание).
        """
        W, H = self.screen.get_size()

        overlay = pygame.Surface((W, H), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 160))
        self.screen.blit(overlay, (0, 0))

        mw, mh = 440, 210
        mx, my = (W - mw) // 2, (H - mh) // 2
        _draw_rounded(self.screen, WHITE, pygame.Rect(mx, my, mw, mh), r=14)
        pygame.draw.rect(self.screen, DIVIDER,
                         pygame.Rect(mx, my, mw, mh), width=1, border_radius=14)

        s = self.F["body"].render("Удалить ученика?", True, TEXT)
        self.screen.blit(s, s.get_rect(centerx=mx + mw // 2, y=my + 28))

        sid_s = self.F["title"].render(student_id, True, RED)
        self.screen.blit(sid_s, sid_s.get_rect(centerx=mx + mw // 2, y=my + 62))

        warn = self.F["small"].render(
            "Все результаты диктантов будут удалены безвозвратно.",
            True, TEXT_MUTED,
        )
        self.screen.blit(warn, warn.get_rect(centerx=mx + mw // 2, y=my + 112))

        btn_cancel  = pygame.Rect(mx + 30,       my + 152, 170, 40)
        btn_confirm = pygame.Rect(mx + mw - 200, my + 152, 170, 40)
        _draw_button(self.screen, btn_cancel,  "Отмена",  ACCENT, ACCENT_DARK, self.F["button"])
        _draw_button(self.screen, btn_confirm, "Удалить", RED,    RED_DARK,    self.F["button"])

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                pygame.quit(); sys.exit()
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                return "cancel"
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                if btn_cancel.collidepoint(ev.pos):
                    return "cancel"
                if btn_confirm.collidepoint(ev.pos):
                    return "confirm"
        return None


# ══════════════════════════════════════════════════════════════════
#  ГЛАВНЫЙ КЛАСС ПАНЕЛИ
# ══════════════════════════════════════════════════════════════════
class AdminPanel:
    ROW_H    = 52
    HDR_H    = 48
    LIST_TOP = 158
    PAD      = 24

    def __init__(
        self,
        screen: pygame.Surface,
        column_preset: str = "compact",
    ):
        self.screen  = screen
        self.db      = StudentDB()
        self.clock   = pygame.time.Clock()
        self.F       = _make_fonts()
        self.dialog  = ConfirmDialog(screen, self.F)
        self._preset = column_preset

        self.students:       list       = []
        self.selected:       str | None = None
        self.confirm_target: str | None = None
        self.scroll    = 0
        self.status    = ""
        self.status_ok = True
        self.db_error  = ""
        self._load()

    # ── Данные ────────────────────────────────────────────────────
    def _load(self):
        try:
            self.students = self.db.get_all_students()
            self.db_error = ""
        except Exception as e:
            self.db_error = f"Ошибка БД: {e}"
            self.students = []

    def _delete(self, sid: str):
        try:
            self.db.delete_student(sid)
            self.status    = f"✓ {sid} удалён"
            self.status_ok = True
            if self.selected == sid:
                self.selected = None
            self._load()
        except Exception as e:
            self.status    = f"Ошибка: {e}"
            self.status_ok = False

    # ── Прокрутка ─────────────────────────────────────────────────
    def _max_scroll(self):
        W, H = self.screen.get_size()
        return max(0, len(self.students) * self.ROW_H - (H - self.LIST_TOP - 10))

    def _clamp_scroll(self):
        self.scroll = max(0, min(self.scroll, self._max_scroll()))

    def _cols(self) -> dict:
        W, _ = self.screen.get_size()
        base = COLUMN_PRESETS[self._preset]
        x    = self.PAD + 8
        return {k: x + v for k, v in base.items()} | {"btn": W - 130}

    # ── Отрисовка ─────────────────────────────────────────────────
    def draw(self):
        W, H = self.screen.get_size()
        self.screen.fill(BG)

        # Шапка
        _draw_rounded(self.screen, PANEL_BG, pygame.Rect(0, 0, W, 130), r=0)
        pygame.draw.line(self.screen, DIVIDER, (0, 130), (W, 130))

        self.screen.blit(
            self.F["title"].render("Панель администратора", True, TEXT),
            (self.PAD, 18),
        )
        self.screen.blit(
            self.F["small"].render(
                f"Учеников: {len(self.students)}  |  "
                "↑↓ — выбор   Delete — удалить   F5 — обновить",
                True, TEXT_MUTED,
            ),
            (self.PAD, 54),
        )

        btn_ref = pygame.Rect(W - 164, 20, 140, 38)
        _draw_button(self.screen, btn_ref, "↻  Обновить",
                     ACCENT, ACCENT_DARK, self.F["button"])

        if self.db_error:
            self.screen.blit(
                self.F["small"].render(self.db_error, True, RED),
                (self.PAD, 84),
            )
        elif self.status:
            col = GREEN_C if self.status_ok else RED
            self.screen.blit(
                self.F["small"].render(self.status, True, col),
                (self.PAD, 84),
            )

        # Заголовок таблицы
        cols     = self._cols()
        hdr_rect = pygame.Rect(
            self.PAD, self.LIST_TOP - self.HDR_H,
            W - self.PAD * 2, self.HDR_H - 4,
        )
        _draw_rounded(self.screen, ACCENT, hdr_rect, r=10)
        for lbl, cx in [
            ("Ученик",          cols["id"]),
            ("Диктантов",       cols["dict"]),
            ("Ошибок",          cols["err"]),
            ("Ср. оценка",      cols["grade"]),
            ("Последний сеанс", cols["date"]),
        ]:
            s = self.F["button"].render(lbl, True, WHITE)
            self.screen.blit(
                s, (cx, hdr_rect.y + (self.HDR_H - 4 - s.get_height()) // 2)
            )

        # Строки
        clip = pygame.Rect(0, self.LIST_TOP, W, H - self.LIST_TOP - 10)
        self.screen.set_clip(clip)

        for i, st in enumerate(self.students):
            ry = self.LIST_TOP + i * self.ROW_H - self.scroll
            if ry + self.ROW_H < self.LIST_TOP or ry > H:
                continue

            rr     = pygame.Rect(self.PAD, ry, W - self.PAD * 2, self.ROW_H - 4)
            is_sel = st["student_id"] == self.selected
            bg     = SELECTED_BG if is_sel else (
                PANEL_BG if i % 2 == 0 else (250, 250, 253)
            )
            _draw_rounded(self.screen, bg, rr, r=8)
            if is_sel:
                pygame.draw.rect(self.screen, ACCENT, rr, width=2, border_radius=8)

            cy = ry + (self.ROW_H - 4 - self.F["body"].get_height()) // 2

            def _t(text, color, cx, font=None):
                f = font or self.F["body"]
                self.screen.blit(f.render(str(text), True, color), (cx, cy))

            _t(st["student_id"],            TEXT,       cols["id"])
            _t(st["total_dictations"] or 0, TEXT_MUTED, cols["dict"])
            _t(
                st["total_errors"] or 0,
                RED if (st["total_errors"] or 0) > 0 else TEXT_MUTED,
                cols["err"],
            )
            grade_str = (
                f"{float(st['avg_grade']):.1f}" if st["avg_grade"] else "—"
            )
            _t(grade_str, _grade_color(st["avg_grade"]), cols["grade"])
            _t(st["last_date"] or "—", TEXT_MUTED, cols["date"])

            btn_del = pygame.Rect(
                cols["btn"], ry + 10,
                W - self.PAD - cols["btn"] - 8, self.ROW_H - 22,
            )
            _draw_button(self.screen, btn_del, "Удалить",
                         RED, RED_DARK, self.F["small"])

        self.screen.set_clip(None)
        self._draw_scrollbar()

    def _draw_scrollbar(self):
        W, H = self.screen.get_size()
        ms   = self._max_scroll()
        if ms <= 0:
            return
        th = H - self.LIST_TOP - 10
        sh = max(30, th * th // (th + ms))
        sy = self.LIST_TOP + (th - sh) * self.scroll // ms
        pygame.draw.rect(self.screen, DIVIDER,
                         pygame.Rect(W - 10, self.LIST_TOP, 6, th), border_radius=3)
        pygame.draw.rect(self.screen, ACCENT,
                         pygame.Rect(W - 10, sy, 6, sh), border_radius=3)

    # ── События ───────────────────────────────────────────────────
    def handle(self, ev: pygame.event.Event):
        W, H = self.screen.get_size()

        if ev.type == pygame.VIDEORESIZE:
            self.screen = pygame.display.set_mode(
                (ev.w, ev.h), pygame.RESIZABLE
            )
            self.dialog.screen = self.screen

        elif ev.type == pygame.MOUSEWHEEL:
            self.scroll -= ev.y * self.ROW_H
            self._clamp_scroll()

        elif ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_UP:
                self._move(-1)
            elif ev.key == pygame.K_DOWN:
                self._move(1)
            elif ev.key == pygame.K_DELETE and self.selected:
                self.confirm_target = self.selected
            elif ev.key == pygame.K_F5:
                self._load()
                self.status    = "Данные обновлены"
                self.status_ok = True

        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            mx, my = ev.pos
            if pygame.Rect(W - 164, 20, 140, 38).collidepoint(mx, my):
                self._load()
                self.status    = "Данные обновлены"
                self.status_ok = True
                return
            if my < self.LIST_TOP:
                return
            idx = (my - self.LIST_TOP + self.scroll) // self.ROW_H
            if not (0 <= idx < len(self.students)):
                return
            sid  = self.students[idx]["student_id"]
            cols = self._cols()
            ry_b = self.LIST_TOP + idx * self.ROW_H - self.scroll
            btn_del = pygame.Rect(
                cols["btn"], ry_b + 10,
                W - self.PAD - cols["btn"] - 8, self.ROW_H - 22,
            )
            if btn_del.collidepoint(mx, my):
                self.confirm_target = sid
            else:
                self.selected = sid

    def _move(self, d: int):
        if not self.students:
            return
        ids = [s["student_id"] for s in self.students]
        idx = ids.index(self.selected) if self.selected in ids else -1
        idx = max(0, min(len(ids) - 1, idx + d))
        self.selected = ids[idx]
        _, H   = self.screen.get_size()
        ry     = idx * self.ROW_H
        vis    = H - self.LIST_TOP
        if ry < self.scroll:
            self.scroll = ry
        elif ry + self.ROW_H > self.scroll + vis:
            self.scroll = ry + self.ROW_H - vis
        self._clamp_scroll()

    # ── Главный цикл ──────────────────────────────────────────────
    def run(self):
        while True:
            if self.confirm_target:
                self.draw()
                result = self.dialog.draw_and_handle(self.confirm_target)
                if result == "confirm":
                    self._delete(self.confirm_target)
                    self.confirm_target = None
                elif result == "cancel":
                    self.confirm_target = None
            else:
                for ev in pygame.event.get():
                    if ev.type == pygame.QUIT:
                        pygame.quit(); sys.exit()
                    self.handle(ev)
                self.draw()

            pygame.display.flip()
            self.clock.tick(60)


# ══════════════════════════════════════════════════════════════════
#  Точка входа при запуске напрямую
# ══════════════════════════════════════════════════════════════════
def launch(column_preset: str = "compact"):
    pygame.init()
    screen = pygame.display.set_mode((920, 640), pygame.RESIZABLE)
    pygame.display.set_caption("Панель администратора — Брайль")
    AdminPanel(screen, column_preset=column_preset).run()


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--wide", action="store_true",
                   help="Широкие колонки (бывший admin1.py)")
    args = p.parse_args()
    launch(column_preset="wide" if args.wide else "compact")