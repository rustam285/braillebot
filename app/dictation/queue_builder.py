"""
dictation/queue_builder.py

Строит список слов для конкретного диктанта.
Изолировано от модуля чтобы легко менять алгоритм подбора слов.
"""

import random
from collections import OrderedDict
from dictionaries import dictations, letters_for_dictations

# SystemRandom вместо ГПСЧ по умолчанию: замечание сканера снимается
# бесплатно, воспроизводимость (фиксация сида) нигде не используется
_rng = random.SystemRandom()


def build_word_list(dictation_name: str, words_history: list) -> list:
    """
    Возвращает список из 10 слов для диктанта.

    Для начального диктанта — первые 10 слов из списка.
    Для остальных — слова на букву + добор из предыдущих диктантов.
    """
    main_words = dictations[dictation_name].copy()

    if dictation_name == "Начальный диктант":
        words_history.extend(main_words)
        _dedup(words_history)
        return main_words[:10]

    needed = 10 - len(main_words)
    if needed > 0:
        idx            = letters_for_dictations.index(dictation_name)
        previous_words = []
        for letter in letters_for_dictations[:idx]:
            previous_words.extend(dictations[letter])
        previous_words  = list(OrderedDict.fromkeys(previous_words))
        available       = [w for w in previous_words if w not in main_words]
        main_words.extend(
            _rng.sample(available, min(needed, len(available)))
        )

    words_history.extend(main_words)
    _dedup(words_history)
    return main_words[:10]


def get_available_dictations(completed: set) -> list:
    """
    Возвращает список диктантов которые ещё не пройдены сегодня.
    """
    available = []
    if "Начальный диктант" not in completed:
        available.append("Начальный диктант")
    available.extend(
        d for d in letters_for_dictations
        if d != "Начальный диктант" and d not in completed
    )
    return available


def _dedup(lst: list):
    seen = set()
    i = 0
    while i < len(lst):
        if lst[i] in seen:
            lst.pop(i)
        else:
            seen.add(lst[i])
            i += 1