"""Shared PostgreSQL connection and transaction helpers."""

import logging
import os
from contextlib import contextmanager

_connection = None
_logger = logging.getLogger(__name__)


class DatabaseUnavailableError(RuntimeError):
    """Raised when PostgreSQL cannot be reached or a database operation fails."""


def _driver_error_type():
    from pg8000 import dbapi

    return dbapi.Error


def _close_connection(connection):
    global _connection
    if connection is not None:
        try:
            connection.close()
        except Exception:
            _logger.exception("Failed to close PostgreSQL connection")
    if _connection is connection:
        _connection = None


def get_conn():
    """Reuse a healthy connection or open one with a short connection timeout."""
    global _connection
    try:
        from pg8000 import dbapi
    except ImportError as exc:
        raise DatabaseUnavailableError("pg8000 is not installed") from exc

    if _connection is not None:
        try:
            cursor = _connection.cursor()
            try:
                cursor.execute("SELECT 1")
            finally:
                cursor.close()
            _connection.rollback()
            return _connection
        except dbapi.Error:
            _close_connection(_connection)

    try:
        _connection = dbapi.connect(
            host=os.environ["DB_HOST"],
            port=int(os.environ.get("DB_PORT", "5432")),
            database=os.environ["DB_NAME"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            timeout=2,
        )
    except (dbapi.Error, OSError, ValueError, KeyError) as exc:
        _connection = None
        raise DatabaseUnavailableError("Could not connect to PostgreSQL") from exc
    return _connection


@contextmanager
def transaction():
    """Commit a transaction or roll it back and surface database failures."""
    connection = get_conn()
    try:
        yield connection
        connection.commit()
    except Exception as exc:
        try:
            connection.rollback()
        except Exception:
            _logger.exception("Failed to roll back PostgreSQL transaction")
            _close_connection(connection)
        try:
            is_driver_error = isinstance(exc, _driver_error_type())
        except ImportError:
            is_driver_error = False
        if is_driver_error:
            _close_connection(connection)
            raise DatabaseUnavailableError("PostgreSQL transaction failed") from exc
        raise
