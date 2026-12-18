import atexit
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pgvector.psycopg import register_vector

from .config import settings

EMBED_DIM = 384

SCHEMA = f"""
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id          TEXT PRIMARY KEY,           -- slug, e.g. carlsberg-india
    company     TEXT NOT NULL,
    source_url  TEXT,
    filing_url  TEXT,
    pages       INTEGER NOT NULL,
    sections    JSONB NOT NULL DEFAULT '[]', -- [{{name, start_page, end_page}}]
    summary     JSONB,                       -- issue summary extracted by the model
    report      JSONB,                       -- red-flag report
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chunks (
    id         BIGSERIAL PRIMARY KEY,
    doc_id     TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ord        INTEGER NOT NULL,
    section    TEXT NOT NULL,
    page_start INTEGER NOT NULL,
    page_end   INTEGER NOT NULL,
    text       TEXT NOT NULL,
    tsv        TSVECTOR GENERATED ALWAYS AS (
                   setweight(to_tsvector('english', section), 'B') || setweight(to_tsvector('english', text), 'A')
               ) STORED,
    embedding  VECTOR({EMBED_DIM}) NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks (doc_id, ord);
CREATE INDEX IF NOT EXISTS chunks_tsv ON chunks USING GIN (tsv);
CREATE INDEX IF NOT EXISTS chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS usage_log (
    id        BIGSERIAL PRIMARY KEY,
    at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    ip_hash   TEXT,
    doc_id    TEXT,
    question  TEXT,
    cost_usd  DOUBLE PRECISION
);
"""

_pool: ConnectionPool | None = None


def _configure(conn) -> None:
    register_vector(conn)


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            settings().database_url,
            min_size=1,
            max_size=10,
            kwargs={"row_factory": dict_row},
            configure=_configure,
            open=True,
        )
        atexit.register(_pool.close)
    return _pool


def migrate() -> None:
    import psycopg

    # the extension must exist before connections register the vector type
    with psycopg.connect(settings().database_url, autocommit=True) as conn:
        conn.execute(SCHEMA)


def rows(sql: str, params=()) -> list[dict]:
    with pool().connection() as conn:
        return conn.execute(sql, params).fetchall()
