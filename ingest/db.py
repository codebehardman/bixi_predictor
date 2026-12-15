"""Database connection helper."""

import os

import psycopg

DEFAULT_URL = "postgresql://bixi:bixi_dev@localhost:5432/bixi"


def connect() -> psycopg.Connection:
    return psycopg.connect(os.environ.get("DATABASE_URL", DEFAULT_URL))
