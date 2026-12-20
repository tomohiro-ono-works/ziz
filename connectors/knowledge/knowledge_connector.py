"""DataFrame interface for local DuckDB Knowledge graphs."""

import pandas as pd

from knowledge_dependencies import dependency_roots, dependency_uri as _dependency_uri, traverse_dependencies
from knowledge_store import (
    COLUMNS, DEFAULT_GRAPH, INSERT, ONTOLOGY_GRAPH, graph_rows,
    migrate_sqlite as _migrate_sqlite, open_store,
)
from knowledge_terms import canonical_term, literal_term, parse_term, uri_term


def create_graph(db_file, graph_uri=DEFAULT_GRAPH):
    uri_term(graph_uri)
    with open_store(db_file, write=True, create=True):
        pass
    return pd.DataFrame([{"db_file": str(db_file), "graph_uri": graph_uri}])


def migrate_sqlite(source_file, db_file):
    """Convert a legacy Knowledge database to a new DuckDB file."""
    return pd.DataFrame([_migrate_sqlite(source_file, db_file)])


def resolve_dependencies(db_file, *, graph_uri, root_uris, dependency_uri, registration_uri=None,
                         max_depth=100, max_nodes=10000, max_edges=50000):
    """Return the reachable nodes, edges, dependency order, and detected problems."""
    roots = dependency_roots(root_uris)
    relation = _dependency_uri(dependency_uri, "依存関係")
    graph = uri_term(_dependency_uri(graph_uri, "グラフ"))
    registration = None if registration_uri is None else _dependency_uri(registration_uri, "登録確認")
    for name, value, minimum in (("max_depth", max_depth, 0), ("max_nodes", max_nodes, 1),
                                 ("max_edges", max_edges, 1)):
        if type(value) is not int or value < minimum:
            raise ValueError(f"{name} は {minimum} 以上の整数にしてください。")
    with open_store(db_file) as connection:
        return traverse_dependencies(connection, graph, roots, relation, registration, max_depth=max_depth,
                                     max_nodes=max_nodes, max_edges=max_edges)


def _data_rows(df, graph_uri):
    graph = uri_term(graph_uri)
    rows = []
    for row in df[COLUMNS].itertuples(index=False, name=None):
        subject, predicate, obj = map(canonical_term, row)
        if subject.startswith('"') or not predicate.startswith("<"):
            raise ValueError("主語にはURIか空白ノード、述語にはURIを指定してください。")
        rows.append((graph, subject, predicate, obj))
    return rows


def add_triples(db_file, df, graph_uri=DEFAULT_GRAPH):
    rows = _data_rows(df, graph_uri)
    with open_store(db_file, write=True, create=True) as connection:
        if rows:
            connection.executemany(INSERT, rows)
    return pd.DataFrame([{"input_rows": len(df)}])


def remove_triples(db_file, df, graph_uri=DEFAULT_GRAPH):
    rows = _data_rows(df, graph_uri)
    with open_store(db_file, write=True) as connection:
        if rows:
            connection.executemany(
                "DELETE FROM triples WHERE graph = ? AND subject = ? AND predicate = ? AND object = ?",
                rows,
            )
    return pd.DataFrame([{"input_rows": len(df)}])


def _search_value(value):
    if isinstance(value, (list, tuple)):
        return [canonical_term(term) for term in value]
    return canonical_term(value) if value is not None else None


def search_graph(db_file, *, subject=None, predicate=None, object=None, graph_uri=DEFAULT_GRAPH):
    """Return matching triples. Conditions are exact N3 terms or lists of terms."""
    with open_store(db_file) as connection:
        rows = graph_rows(
            connection, uri_term(graph_uri), subject=_search_value(subject),
            predicate=_search_value(predicate), object=_search_value(object),
        )
    return pd.DataFrame.from_records(rows, columns=COLUMNS)


def define_class(db_file, class_uri, label=None, parent_uri=None):
    from ontology import define_class as action
    return action(db_file, class_uri, label, parent_uri)


def define_property(db_file, property_uri, domain_uri=None, range_uri=None, property_type="object", label=None):
    from ontology import define_property as action
    return action(db_file, property_uri, domain_uri, range_uri, property_type, label)


def search_ontology(db_file, *, subject=None, predicate=None, object=None):
    return search_graph(db_file, subject=subject, predicate=predicate, object=object, graph_uri=ONTOLOGY_GRAPH)


def list_ancestors(db_file, class_uri):
    from ontology import list_ancestors as action
    return action(db_file, class_uri)


def validate_ontology(db_file):
    from ontology import validate_ontology as action
    return action(db_file)
