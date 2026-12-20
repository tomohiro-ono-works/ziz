"""Ontology operations on the local DuckDB Knowledge store."""

from collections import defaultdict

import pandas as pd

from knowledge_store import COLUMNS, DEFAULT_GRAPH, INSERT, ONTOLOGY_GRAPH, graph_rows, open_store
from knowledge_terms import OWL, RDF, RDFS, XSD, literal_term, parse_term, uri_term


def define_class(db_file, class_uri, label=None, parent_uri=None):
    subject = uri_term(class_uri)
    graph = uri_term(ONTOLOGY_GRAPH)
    rows = [(graph, subject, uri_term(RDF + "type"), uri_term(OWL + "Class"))]
    if label is not None:
        rows.append((graph, subject, uri_term(RDFS + "label"), literal_term(label)))
    if parent_uri is not None:
        rows.append((graph, subject, uri_term(RDFS + "subClassOf"), uri_term(parent_uri)))
    with open_store(db_file, write=True, create=True) as connection:
        connection.executemany(INSERT, rows)
    return pd.DataFrame([{"class_uri": class_uri}])


def define_property(db_file, property_uri, domain_uri=None, range_uri=None, property_type="object", label=None):
    types = {"object": OWL + "ObjectProperty", "datatype": OWL + "DatatypeProperty"}
    if property_type not in types:
        raise ValueError("property_type must be object or datatype")
    subject = uri_term(property_uri)
    graph = uri_term(ONTOLOGY_GRAPH)
    rows = [(graph, subject, uri_term(RDF + "type"), uri_term(types[property_type]))]
    for name, value in (("domain", domain_uri), ("range", range_uri)):
        if value is not None:
            rows.append((graph, subject, uri_term(RDFS + name), uri_term(value)))
    if label is not None:
        rows.append((graph, subject, uri_term(RDFS + "label"), literal_term(label)))
    with open_store(db_file, write=True, create=True) as connection:
        connection.executemany(INSERT, rows)
    return pd.DataFrame([{"property_uri": property_uri}])


def search_ontology(db_file, *, subject=None, predicate=None, object=None):
    from knowledge_connector import search_ontology as action
    return action(db_file, subject=subject, predicate=predicate, object=object)


def list_ancestors(db_file, class_uri):
    graph = uri_term(ONTOLOGY_GRAPH)
    predicate = uri_term(RDFS + "subClassOf")
    with open_store(db_file) as connection:
        rows = connection.execute("""
            WITH RECURSIVE ancestors(term) AS (
                SELECT object FROM triples WHERE graph = ? AND predicate = ? AND subject = ?
                UNION
                SELECT triples.object FROM triples JOIN ancestors ON triples.subject = ancestors.term
                WHERE graph = ? AND predicate = ?
            ) SELECT term FROM ancestors ORDER BY term
            """, [graph, predicate, uri_term(class_uri), graph, predicate]).fetchall()
    return pd.DataFrame.from_records(((parse_term(row[0])[1],) for row in rows), columns=["ancestor"])


def validate_ontology(db_file):
    """Check explicit object/datatype property usage and declared datatype ranges."""
    types, ranges = defaultdict(set), defaultdict(set)
    rows = []
    graph = uri_term(ONTOLOGY_GRAPH)
    type_relation = uri_term(RDF + "type")
    range_relation = uri_term(RDFS + "range")
    with open_store(db_file) as connection:
        for subject, predicate, obj in graph_rows(connection, graph, predicate=[type_relation, range_relation]):
            mapping = types if predicate == type_relation else ranges
            mapping[subject].add(obj)
        for subject, predicate, obj in graph_rows(connection, uri_term(DEFAULT_GRAPH)):
            if predicate not in types:
                continue
            kind, _, language, datatype = parse_term(obj)
            issues = []
            if uri_term(OWL + "ObjectProperty") in types[predicate] and kind == "literal":
                issues.append("object_property_requires_resource")
            if uri_term(OWL + "DatatypeProperty") in types[predicate]:
                if kind != "literal":
                    issues.append("datatype_property_requires_literal")
                else:
                    actual = datatype or (RDF + "langString" if language else XSD + "string")
                    issues.extend("datatype_range_mismatch" for expected in ranges[predicate]
                                  if uri_term(actual) != expected)
            rows.extend((subject, predicate, obj, issue) for issue in issues)
    return pd.DataFrame(rows, columns=[*COLUMNS, "issue"])
