# Быстрая установка Braille Bot

## Шаг 1: Установка зависимостей

```bash
pip install -r requirements.txt
```

## Шаг 2: Настройка базы данных

Создайте файл `.env` в корне проекта:

```env
DATABASE_URL=postgresql://username:password@host:5432/database_name
```

Пример для Supabase:
```env
DATABASE_URL=postgresql://postgres.xxxxx:password@aws-0-eu-central-1.pooler.supabase.com:5432/postgres
```

## Шаг 3: Запуск

```bash
python main.py
```

## Проверка установки

После запуска должно открыться главное меню с 4 кнопками.

### Если возникли проблемы:

**Ошибка подключения к БД:**
- Проверьте правильность DATABASE_URL в `.env`
- Убедитесь, что БД доступна

**Ошибка импорта модулей:**
```bash
pip install --upgrade -r requirements.txt
```

**Arduino не найдена:**
- Подключите Arduino к USB
- Установите драйверы CH340 (если используется китайская Arduino)
- Проверьте COM-порт в диспетчере устройств

## Логи

Все логи сохраняются в `logs/braille_bot.log`

При ошибках проверьте этот файл для диагностики.
