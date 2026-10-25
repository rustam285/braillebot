"""
arduino.py

Pygame-окно для отображения символов считанных с матрицы герконов.
Hardware-логика делегирована input_modes.arduino_input.ArduinoReader,
распознавание — recognition.recognizer.
"""

import pygame
import sys
from input_modes.arduino_input import ArduinoReader
from recognition               import recognize
from dictionaries              import letter_map, play_sound
from resources                 import letters
from config                    import config

WIDTH, HEIGHT = 1000, 800
WHITE  = (255, 255, 255)
RED    = (200,  50,  50)


class BrailleDisplay:
    """Отрисовывает 6 точек Брайля. Создаётся один раз."""

    def __init__(self, screen: pygame.Surface):
        self.screen = screen
        self._update(*screen.get_size())

    def _update(self, w: int, h: int):
        self.radius    = int(w * 0.05)
        self.positions = [
            (int(w * 0.09), int(h * 0.15)),
            (int(w * 0.09), int(h * 0.50)),
            (int(w * 0.09), int(h * 0.85)),
            (int(w * 0.27), int(h * 0.15)),
            (int(w * 0.27), int(h * 0.50)),
            (int(w * 0.27), int(h * 0.85)),
        ]

    def on_resize(self, w: int, h: int):
        self._update(w, h)

    def draw(self, pattern: str):
        for i, bit in enumerate(pattern.ljust(6, "0")):
            color = config.COLOR_BLUE if bit == "1" else config.COLOR_GRAY
            pygame.draw.circle(
                self.screen, color, self.positions[i], self.radius
            )


def main():
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.RESIZABLE)
    pygame.display.set_caption("Матрица герконов — считывание Брайля")
    clock   = pygame.time.Clock()
    font    = pygame.font.SysFont("Arial", 100)
    font_s  = pygame.font.SysFont("Arial", 28)

    braille = BrailleDisplay(screen)
    arduino = ArduinoReader()          # автоматически ищет порт

    last_letter  = ""
    last_pattern = "000000"
    serial_error = "" if arduino.connected else "Arduino не найдена"

    running = True
    while running:
        screen.fill(WHITE)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.VIDEORESIZE:
                screen = pygame.display.set_mode(
                    (event.w, event.h), pygame.RESIZABLE
                )
                braille.on_resize(event.w, event.h)

        # Чтение с Arduino
        result = arduino.read()
        if result is not None:
            pin, letter = result
            last_pattern = format(pin, "b").zfill(6)   # pin → паттерн для отрисовки
            if letter != "?":
                play_sound(letters[pin].sound)
                last_letter = f"Буква {letter}"
            else:
                last_letter = ""
        elif not arduino.connected:
            serial_error = "Arduino не подключена"

        # Отрисовка
        braille.draw(last_pattern)

        if last_letter:
            surf = font.render(last_letter, True, config.COLOR_BLACK)
            w, h = screen.get_size()
            screen.blit(surf, surf.get_rect(center=(w // 2 + 150, h // 2)))

        if serial_error:
            err = font_s.render(serial_error, True, RED)
            screen.blit(err, (20, screen.get_height() - 40))

        pygame.display.flip()
        clock.tick(30)

    arduino.close()
    pygame.quit()


if __name__ == "__main__":
    main()