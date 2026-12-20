"""Local DuckDB tables for Knowledge graphs and declared ontology data."""

from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import sqlite3

import duckdb

from knowledge_terms import literal_term, uri_term


DEFAULT_GRAPH = "urn:zizai:knowledge"
ONTOLOGY_GRAPH = "urn:zizai:ontology"
COLUMNS = ["subject", "predicate", "object"]
LOCAL_CONFIG = {
    "enable_external_access": "false",
    "autoinstall_known_extensions": "false",
    "autoload_known_extensions": "false",
    "allow_community_extensions": "false",
    "lock_configuration": "true",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS triples (
    graph VARCHAR NOT NULL,
    subject VARCHAR NOT NULL,
    predicate VARCHAR NOT NULL,
    object VARCHAR NOT NULL,
    PRIMARY KEY (graph, subject, predicate, object)
);
CREATE TABLE IF NOT EXISTS namespaces (
    prefix VARCHAR PRIMARY KEY,
    uri VARCHAR NOT NULL UNIQUE
);
"""
INSERT = "INSERT OR IGNORE INTO triples VALUES (?, ?, ?, ?)"


@contextmanager
def open_store(db_file, *, write=False, create=False):
    path = Path(db_file).resolve()
    if path.is_file():
        with path.open("rb") as stream:
            if stream.read(16) == b"SQLite format 3\x00":
                raise ValueError("SQLite形式のKnowledge DBです。migrate_sqliteを使って別ファイルに変換してください。")
    elif create and write:
        path.parent.mkdir(parents=True, exist_ok=True)
    else:
        raise FileNotFoundError(path)
    with duckdb.connect(str(path), read_only=not write, config=LOCAL_CONFIG) as connection:
        connection.begin()
        try:
            if create:
                connection.execute(SCHEMA)
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise


def graph_rows(connection, graph, *, subject=None, predicate=None, object=None, limit=None):
    clauses = ["graph = ?"]
    arguments = [graph]
    for column, value in zip(COLUMNS, (subject, predicate, object)):
        if isinstance(value, (list, tuple)):
            clauses.append(f"{column} = ANY(?)")
            arguments.append(list(value))
        elif value is not None:
            clauses.append(f"{column} = ?")
            arguments.append(value)
    query = "SELECT subject, predicate, object FROM triples WHERE " + " AND ".join(clauses)
    query += " ORDER BY subject, predicate, object"
    if limit is not None:
        query += " LIMIT ?"
        arguments.append(limit)
    return connection.execute(query, arguments).fetchall()


def _legacy_term(encoded):
    kind, *parts = json.loads(encoded)
    if kind == "u" and len(parts) == 1:
        return uri_term(parts[0])
    if kind == "b" and len(parts) == 1:
        return "_:" + parts[0]
    if kind == "l" and len(parts) == 3:
        value, language, datatype = parts
        return literal_term(value, language=language, datatype=datatype)
    raise ValueError("SQLiteのRDF用語を読み取れません。")


def migrate_sqlite(source_file, db_file):
    """Copy one legacy SQLite catalog to a new DuckDB file."""
    source = Path(source_file).resolve()
    destination = Path(db_file).resolve()
    if destination.exists() or source == destination:
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as old:
        old.execute("BEGIN")
        triples = old.execute("SELECT c, s, p, o FROM triples")
        with TemporaryDirectory(dir=destination.parent) as staging:
            pending = Path(staging) / "knowledge.duckdb"
            count = 0
            with open_store(pending, write=True, create=True) as new:
                while batch := triples.fetchmany(1000):
                    rows = [tuple(map(_legacy_term, row)) for row in batch]
                    new.executemany(INSERT, rows)
                    count += len(rows)
                prefixes = old.execute("SELECT prefix, uri FROM namespaces").fetchall()
                if prefixes:
                    new.executemany("INSERT INTO namespaces VALUES (?, ?)", prefixes)
                if new.execute("SELECT count(*) FROM triples").fetchone()[0] != count:
                    raise ValueError("移行前後のトリプル件数が一致しません。")
            if os.name == "nt":
                pending.rename(destination)
            else:
                os.link(pending, destination)
    return {"db_file": str(destination), "triples": count, "namespaces": len(prefixes)}
