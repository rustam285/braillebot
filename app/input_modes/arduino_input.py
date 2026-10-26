"""
input_modes/arduino_input.py

Чтение сигнала с Arduino и преобразование в pin-код.
Отображение — gui/pages/arduino.py, здесь только hardware-интерфейс.
"""

from __future__ import annotations
import serial
import serial.tools.list_ports
from recognition.recognizer import pattern_to_pin, recognize
from core.logger import setup_logger

BAUD_RATE = 9600
logger = setup_logger(__name__)


def find_port() -> str | None:
    """
    Автоматически ищет Arduino среди доступных COM-портов.

    Returns:
        Имя порта (например, 'COM3') или None если не найдено
    """
    logger.debug("Поиск Arduino среди доступных портов...")
    available_ports = []

    for p in serial.tools.list_ports.comports():
        desc = p.description or ""
        available_ports.append(f"{p.device} ({desc})")

        if "Arduino" in desc or "CH340" in desc:
            logger.info(f"Arduino найдена на порту: {p.device} ({desc})")
            return p.device

    logger.warning(f"Arduino не найдена. Доступные порты: {', '.join(available_ports) if available_ports else 'нет'}")
    return None


def open_serial(port: str, baud: int = BAUD_RATE) -> serial.Serial | None:
    """
    Открывает Serial-соединение с Arduino.

    Args:
        port: Имя порта (например, 'COM3')
        baud: Скорость передачи данных (по умолчанию 9600)

    Returns:
        Объект Serial или None в случае ошибки
    """
    try:
        logger.info(f"Попытка подключения к Arduino на порту {port} (baud={baud})...")
        s = serial.Serial(port, baud, timeout=0.1)
        logger.info(f"[OK] Arduino успешно подключена: {port}")
        return s
    except serial.SerialException as e:
        logger.error(f"[FAIL] Не удалось открыть порт {port}: {e}", exc_info=True)
        return None
    except Exception as e:
        logger.error(f"[FAIL] Неожиданная ошибка при подключении к {port}: {e}", exc_info=True)
        return None


class ArduinoReader:
    """
    Неблокирующее чтение из Serial-порта.
    Возвращает (pin, letter) когда данные есть, иначе None.
    """

    def __init__(self, port: str | None = None, baud: int = BAUD_RATE):
        port      = port or find_port() or "COM3"
        self._ser = open_serial(port, baud)
        self.last_pin: int = -1

        if not self._ser:
            logger.warning(f"ArduinoReader инициализирован без подключения к порту {port}")

    @property
    def connected(self) -> bool:
        return self._ser is not None and self._ser.is_open

    def read(self) -> tuple[int, str] | None:
        """
        Читает одну строку если данные есть.
        Возвращает (pin, letter) или None.
        Отправляет данные только при изменении (дребезг отфильтрован в .ino).
        """
        if not self.connected:
            return None
        try:
            if self._ser.in_waiting > 0:
                line = self._ser.readline().decode("utf-8").strip()
                if line and line != "0":
                    # Arduino шлёт число — переворачиваем для порядка точек
                    pattern = line[::-1]
                    pin     = pattern_to_pin(pattern)
                    letter  = recognize(pin)
                    logger.debug(f"Arduino: получен паттерн {pattern} -> pin={pin}, letter={letter}")
                    return pin, letter
        except ValueError as e:
            logger.warning(f"Ошибка преобразования данных от Arduino: {e}")
        except UnicodeDecodeError as e:
            logger.warning(f"Ошибка декодирования данных от Arduino: {e}")
        except serial.SerialException as e:
            # Порт выдернули: закрываем и помечаем отключённым — иначе
            # _poll дёргает in_waiting каждые 100 мс и спамит лог
            logger.error(f"Соединение с Arduino потеряно: {e}")
            try:
                self._ser.close()
            except Exception:
                pass
            self._ser = None
            return None
        except Exception as e:
            logger.error(f"Неожиданная ошибка при чтении от Arduino: {e}", exc_info=True)
        return None

    def close(self):
        if self._ser and self._ser.is_open:
            logger.info("Закрытие соединения с Arduino")
            try:
                self._ser.close()
                logger.info("Соединение с Arduino закрыто")
            except Exception as e:
                logger.error(f"Ошибка при закрытии соединения с Arduino: {e}", exc_info=True)