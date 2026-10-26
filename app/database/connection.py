"""
database/connection.py

Единственное место в проекте, где знают про DATABASE_URL.
Все остальные модули получают соединение через get_connection().

Использует пул соединений для улучшения производительности.
"""

import atexit
from typing import Optional
import psycopg2
import psycopg2.extras
from psycopg2 import pool
from dotenv import load_dotenv
from core.logger import setup_logger
from config import config

load_dotenv()

logger = setup_logger(__name__)

# Глобальный пул соединений.
# ThreadedConnectionPool (T-17): соединения берёт и фоновый поток БД
# (database.db_worker), и GUI-поток; SimpleConnectionPool не потокобезопасен
_connection_pool: Optional[pool.ThreadedConnectionPool] = None
_dict_connection_pool: Optional[pool.ThreadedConnectionPool] = None


def _init_pool() -> pool.ThreadedConnectionPool:
    """
    Инициализирует пул обычных соединений.

    Returns:
        ThreadedConnectionPool: Пул соединений

    Raises:
        RuntimeError: Если DATABASE_URL не задан или не удалось создать пул
    """
    if not config.DATABASE_URL:
        error_msg = "DATABASE_URL не задан. Проверьте файл .env в корне проекта."
        logger.error(error_msg)
        raise RuntimeError(error_msg)

    try:
        logger.info(f"Инициализация пула соединений (min={config.DB_POOL_MIN_CONN}, max={config.DB_POOL_MAX_CONN})...")
        connection_pool = pool.ThreadedConnectionPool(
            minconn=config.DB_POOL_MIN_CONN,
            maxconn=config.DB_POOL_MAX_CONN,
            dsn=config.DATABASE_URL,
            connect_timeout=config.DB_CONNECT_TIMEOUT,
            options="-c statement_timeout=10000",   # зависший запрос отваливается сам
            keepalives=1,
            keepalives_idle=30,        # клиент заметит «тихий» обрыв сети ~за минуту
            keepalives_interval=10,
            keepalives_count=3,
        )
        # [OK] вместо эмодзи: в консолях cp866/cp1251 и в exe без консоли
        # эмодзи роняет StreamHandler (дефект Д-9)
        logger.info("[OK] Пул соединений успешно создан")
        return connection_pool
    except psycopg2.OperationalError as e:
        error_msg = f"Не удалось создать пул соединений: {e}"
        logger.error(error_msg, exc_info=True)
        raise RuntimeError(error_msg) from e
    except Exception as e:
        error_msg = f"Неожиданная ошибка при создании пула соединений: {e}"
        logger.error(error_msg, exc_info=True)
        raise RuntimeError(error_msg) from e


def _init_dict_pool() -> pool.ThreadedConnectionPool:
    """
    Инициализирует пул соединений с DictCursor.

    Returns:
        ThreadedConnectionPool: Пул соединений с DictCursor

    Raises:
        RuntimeError: Если DATABASE_URL не задан или не удалось создать пул
    """
    if not config.DATABASE_URL:
        error_msg = "DATABASE_URL не задан. Проверьте файл .env в корне проекта."
        logger.error(error_msg)
        raise RuntimeError(error_msg)

    try:
        logger.info(f"Инициализация пула DictCursor соединений (min={config.DB_POOL_MIN_CONN}, max={config.DB_POOL_MAX_CONN})...")
        connection_pool = pool.ThreadedConnectionPool(
            minconn=config.DB_POOL_MIN_CONN,
            maxconn=config.DB_POOL_MAX_CONN,
            dsn=config.DATABASE_URL,
            connect_timeout=config.DB_CONNECT_TIMEOUT,
            options="-c statement_timeout=10000",   # зависший запрос отваливается сам
            keepalives=1,
            keepalives_idle=30,        # клиент заметит «тихий» обрыв сети ~за минуту
            keepalives_interval=10,
            keepalives_count=3,
            cursor_factory=psycopg2.extras.DictCursor,
        )
        logger.info("[OK] Пул DictCursor соединений успешно создан")
        return connection_pool
    except psycopg2.OperationalError as e:
        error_msg = f"Не удалось создать пул DictCursor соединений: {e}"
        logger.error(error_msg, exc_info=True)
        raise RuntimeError(error_msg) from e
    except Exception as e:
        error_msg = f"Неожиданная ошибка при создании пула DictCursor соединений: {e}"
        logger.error(error_msg, exc_info=True)
        raise RuntimeError(error_msg) from e


def get_connection() -> psycopg2.extensions.connection:
    """
    Возвращает соединение из пула.
    ВАЖНО: После использования верните соединение через return_connection()
    или используйте DatabaseConnection контекстный менеджер.

    Использование с контекстным менеджером (рекомендуется):
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(...)

    Ручное управление (не рекомендуется):
        conn = get_connection()
        try:
            # работа с conn
        finally:
            return_connection(conn)

    Returns:
        psycopg2.extensions.connection: Соединение из пула

    Raises:
        RuntimeError: Если не удалось получить соединение
    """
    global _connection_pool

    if _connection_pool is None:
        _connection_pool = _init_pool()

    try:
        conn = _connection_pool.getconn()
        logger.debug("Соединение получено из пула")
        return conn
    except pool.PoolError as e:
        error_msg = f"Не удалось получить соединение из пула: {e}"
        logger.error(error_msg, exc_info=True)
        raise RuntimeError(error_msg) from e


def return_connection(conn: psycopg2.extensions.connection) -> None:
    """
    Возвращает соединение обратно в пул.

    Args:
        conn: Соединение для возврата в пул
    """
    global _connection_pool

    if _connection_pool is not None and conn is not None:
        try:
            _connection_pool.putconn(conn)
            logger.debug("Соединение возвращено в пул")
        except Exception as e:
            logger.error(f"Ошибка при возврате соединения в пул: {e}", exc_info=True)


def get_dict_connection() -> psycopg2.extensions.connection:
    """
    Возвращает соединение из пула с DictCursor.
    ВАЖНО: После использования верните соединение через return_dict_connection()
    или используйте DatabaseDictConnection контекстный менеджер.

    Использование с контекстным менеджером (рекомендуется):
        with DatabaseDictConnection() as conn:
            with conn.cursor() as cur:
                cur.execute(...)
                rows = cur.fetchall()
                for row in rows:
                    print(row['column_name'])

    Returns:
        psycopg2.extensions.connection: Соединение с DictCursor из пула

    Raises:
        RuntimeError: Если не удалось получить соединение
    """
    global _dict_connection_pool

    if _dict_connection_pool is None:
        _dict_connection_pool = _init_dict_pool()

    try:
        conn = _dict_connection_pool.getconn()
        logger.debug("DictCursor соединение получено из пула")
        return conn
    except pool.PoolError as e:
        error_msg = f"Не удалось получить DictCursor соединение из пула: {e}"
        logger.error(error_msg, exc_info=True)
        raise RuntimeError(error_msg) from e


def return_dict_connection(conn: psycopg2.extensions.connection) -> None:
    """
    Возвращает DictCursor соединение обратно в пул.

    Args:
        conn: Соединение для возврата в пул
    """
    global _dict_connection_pool

    if _dict_connection_pool is not None and conn is not None:
        try:
            _dict_connection_pool.putconn(conn)
            logger.debug("DictCursor соединение возвращено в пул")
        except Exception as e:
            logger.error(f"Ошибка при возврате DictCursor соединения в пул: {e}", exc_info=True)


class DatabaseConnection:
    """
    Контекстный менеджер для работы с обычными соединениями из пула.

    Использование:
        with DatabaseConnection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM students")
    """

    def __init__(self):
        self.conn: Optional[psycopg2.extensions.connection] = None

    def __enter__(self) -> psycopg2.extensions.connection:
        self.conn = get_connection()
        return self.conn

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.conn:
            try:
                if exc_type is not None:
                    # Откатываем транзакцию при ошибке
                    try:
                        self.conn.rollback()
                        logger.debug("Транзакция откачена из-за ошибки")
                    except Exception as e:
                        logger.error(f"Ошибка при откате транзакции: {e}", exc_info=True)
                else:
                    # Коммитим транзакцию при успехе
                    try:
                        self.conn.commit()
                        logger.debug("Транзакция закоммичена")
                    except Exception as e:
                        logger.error(f"Ошибка при коммите транзакции: {e}", exc_info=True)
            finally:
                # Соединение возвращается при ЛЮБОМ исходе (T-17): один
                # невозвращённый коннект исчерпал бы DB_POOL_MAX_CONN=5
                return_connection(self.conn)


class DatabaseDictConnection:
    """
    Контекстный менеджер для работы с DictCursor соединениями из пула.

    Использование:
        with DatabaseDictConnection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM students")
                for row in cur.fetchall():
                    print(row['student_id'])
    """

    def __init__(self):
        self.conn: Optional[psycopg2.extensions.connection] = None

    def __enter__(self) -> psycopg2.extensions.connection:
        self.conn = get_dict_connection()
        return self.conn

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.conn:
            try:
                if exc_type is not None:
                    try:
                        self.conn.rollback()
                        logger.debug("DictCursor транзакция откачена из-за ошибки")
                    except Exception as e:
                        logger.error(f"Ошибка при откате DictCursor транзакции: {e}", exc_info=True)
                else:
                    try:
                        self.conn.commit()
                        logger.debug("DictCursor транзакция закоммичена")
                    except Exception as e:
                        logger.error(f"Ошибка при коммите DictCursor транзакции: {e}", exc_info=True)
            finally:
                # Соединение возвращается при ЛЮБОМ исходе (T-17)
                return_dict_connection(self.conn)


def close_all_connections() -> None:
    """
    Закрывает все соединения в пулах.
    Вызывается автоматически при завершении программы.
    """
    global _connection_pool, _dict_connection_pool

    if _connection_pool is not None:
        try:
            _connection_pool.closeall()
            logger.info("Все соединения в пуле закрыты")
        except Exception as e:
            logger.error(f"Ошибка при закрытии пула соединений: {e}", exc_info=True)
        finally:
            _connection_pool = None

    if _dict_connection_pool is not None:
        try:
            _dict_connection_pool.closeall()
            logger.info("Все DictCursor соединения в пуле закрыты")
        except Exception as e:
            logger.error(f"Ошибка при закрытии пула DictCursor соединений: {e}", exc_info=True)
        finally:
            _dict_connection_pool = None


# Автоматическое закрытие пулов при завершении программы
atexit.register(close_all_connections)