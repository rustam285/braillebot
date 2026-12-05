"""
feedback/stats.py

Агрегация статистики по ученику для педагога.
Данные берутся из database.StudentDB — никакой бизнес-логики здесь нет,
только форматирование и подсчёт.
"""

from database import StudentDB


class StudentStats:
    def __init__(self, db: StudentDB):
        self.db = db

    def get_summary(self, student_id: str) -> dict:
        """
        Возвращает сводку:
        {
            total_dictations, total_errors, avg_grade,
            last_date, total_sessions, grade_label
        }
        """
        s = self.db.get_summary(student_id)
        s["grade_label"] = self._grade_label(s["avg_grade"])
        return s

    def get_full_report(self, student_id: str) -> list[dict]:
        """
        Полный отчёт по всем датам:
        [{"date": "...", "dictations": [{name, errors, grade, mistakes}]}]
        """
        progress = self.db.get_student_progress(student_id)
        report   = []
        for date in sorted(progress.keys()):
            day_data = []
            for name, info in progress[date].items():
                day_data.append({
                    "name":     name,
                    "errors":   info["errors"],
                    "grade":    info["grade"],
                    "mistakes": info["mistakes"],
                })
            report.append({"date": date, "dictations": day_data})
        return report

    def format_summary_text(self, student_id: str) -> str:
        """Готовая строка для отображения в VK-боте или админ-панели."""
        s    = self.get_summary(student_id)
        # Шкала 2..5 (этап 2): пороги 4,5/3,5 — пересчёт бывших 9/7
        mark = "🟢" if s["avg_grade"] >= 4.5 else ("🟡" if s["avg_grade"] >= 3.5 else "🔴")
        return (
            f"👤 {student_id}\n"
            f"📅 Сессий: {s['total_sessions']}  |  Диктантов: {s['total_dictations']}\n"
            f"⚠️  Всего ошибок: {s['total_errors']}\n"
            f"{mark} Средняя оценка: {s['avg_grade']}\n"
            f"🗓 Последний сеанс: {s['last_date']}"
        )

    @staticmethod
    def _grade_label(avg: float) -> str:
        # Шкала 2..5 (этап 2): 4,5+ отлично, 3,5+ хорошо, 2,5+ удовл.
        if avg >= 4.5:
            return "отлично"
        if avg >= 3.5:
            return "хорошо"
        if avg >= 2.5:
            return "удовлетворительно"
        return "требует внимания"