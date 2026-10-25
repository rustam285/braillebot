class Session:
    def __init__(self):
        # Кто сейчас занимается
        self.student_id: str | None = None

        # Режим работы BrailleApp: "free" | "dictation"
        self.mode: str = "free"

        # Режим ввода: "normal" | "inverted" | "horizontal"
        self.input_mode: str = "normal"

    def reset(self):
        """Сбрасывает сессию — вызывается при выходе из диктанта."""
        self.student_id = None
        self.mode       = "free"
        self.input_mode = "normal"

    def is_active(self) -> bool:
        """True если ученик уже ввёл свой ID."""
        return self.student_id is not None

    def __repr__(self) -> str:
        return (
            f"Session(student={self.student_id!r}, "
            f"mode={self.mode!r}, input={self.input_mode!r})"
        )


# Синглтон — единственный экземпляр на всё приложение
session = Session()