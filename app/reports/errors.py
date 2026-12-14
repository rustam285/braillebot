"""
reports/errors.py — агрегация «Частых ошибок» заданий (ТЗ Этапа 5 §1.4).

Чистая функция над сырыми строками попыток из
StudentDB.get_report_task_attempts: правильность попытки решает единый
компаратор core.answers.is_correct (без учёта регистра, «ё» ≠ «е») по
ВСЕМ эталонам — correct задания плюс эталоны материалов content_items
(несколько через «;»). Ответ, верный по любому эталону, ошибкой
не считается (например, «Тортилла» при эталоне «Тортила;Тортилла»).
"""

from core.answers import is_correct


def _etalons(row: dict) -> list[str]:
    """Все эталоны строки попытки: correct + эталоны материалов."""
    etalons = [row["correct"]]
    extra = row.get("extra_answers")
    if extra:
        etalons.extend(part for part in extra.split(";") if part)
    return etalons


def collect_task_errors(rows: list[dict], limit: int = 20) -> list[dict]:
    """Топ заданий с неверными попытками по текущему фильтру.

    rows — строки get_report_task_attempts, УПОРЯДОЧЕННЫЕ по (item_id,
    attempt_no) (SQL сортирует): последняя встреченная неверная попытка
    группы — самая поздняя. Группировка по (prompt, correct).

    Возвращает [{prompt, correct, last_wrong, students, times}]:
    times — число неверных попыток, students — сколько учеников ошибались
    на задании; сортировка по times (убыв.), затем по заданию; limit —
    максимум записей (ТЗ: топ-20)."""
    groups: dict[tuple[str, str], dict] = {}
    for row in rows:
        answer = row["answer"]
        if any(is_correct(answer, etalon) for etalon in _etalons(row)):
            continue
        key = (row["prompt"], row["correct"])
        group = groups.get(key)
        if group is None:
            group = groups[key] = {
                "prompt": row["prompt"], "correct": row["correct"],
                "last_wrong": answer, "students": set(), "times": 0,
            }
        group["times"] += 1
        group["students"].add(row["student"])
        group["last_wrong"] = answer
    ordered = sorted(groups.values(),
                     key=lambda g: (-g["times"], g["prompt"]))
    return [
        {"prompt": g["prompt"], "correct": g["correct"],
         "last_wrong": g["last_wrong"], "students": len(g["students"]),
         "times": g["times"]}
        for g in ordered[:max(0, limit)]
    ]
