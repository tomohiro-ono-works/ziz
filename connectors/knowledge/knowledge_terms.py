"""Encode URI, blank-node and literal values for Knowledge DataFrames."""

import json
import re


RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
OWL = "http://www.w3.org/2002/07/owl#"
XSD = "http://www.w3.org/2001/XMLSchema#"
URI_CHARACTER = r'''[^\s<>"{}|\\^\x60]'''
URI = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:" + URI_CHARACTER + "+")
URI_REFERENCE = re.compile(URI_CHARACTER + "*")
LITERAL = re.compile(
    r'(?P<quote>"""|")(?P<value>(?:\\.|[^\\])*?)(?P=quote)'
    r'(?P<suffix>@[A-Za-z]+(?:-[A-Za-z0-9]+)*|\^\^<[^<>]+>)?',
    re.DOTALL,
)
ESCAPE = re.compile(r"""\\(U[\da-fA-F]{8}|u[\da-fA-F]{4}|[tbnrf"'\\/])""")
ESCAPES = dict(zip("tbnrf\"'\\/", "\t\b\n\r\f\"'\\/"))


def uri_term(value):
    if not isinstance(value, str) or URI_REFERENCE.fullmatch(value) is None:
        raise ValueError("URIに使用できない文字が含まれています。")
    return f"<{value}>"


def literal_term(value, *, language=None, datatype=None):
    if type(value) is bool:
        value, datatype = str(value).lower(), XSD + "boolean"
    elif type(value) is int:
        value, datatype = str(value), XSD + "integer"
    elif not isinstance(value, str):
        raise TypeError("リテラルに文字列、整数、または真偽値を指定してください。")
    encoded = json.dumps(value, ensure_ascii=False)
    if language is not None:
        if datatype is not None or not re.fullmatch(r"[A-Za-z]+(?:-[A-Za-z0-9]+)*", language):
            raise ValueError("リテラルの言語タグが不正です。")
        return f"{encoded}@{language}"
    return f"{encoded}^^{uri_term(datatype)}" if datatype else encoded


def parse_term(term):
    """Return (kind, value, language, datatype) from a serialized term."""
    if isinstance(term, str):
        if term.startswith("<") and uri_term(term[1:-1]) == term:
            return "uri", term[1:-1], None, None
        if term.startswith("_:") and re.fullmatch(r"[^\s<>]+", term[2:]):
            return "blank", term[2:], None, None
        match = LITERAL.fullmatch(term) if term.startswith('"') else None
        if match:
            lexeme = match["value"]
            unescaped = ESCAPE.sub("", lexeme)
            if ("\\" in unescaped or match["quote"] in unescaped
                    or (match["quote"] == '"' and re.search(r"[\r\n]", unescaped))):
                raise ValueError("リテラルのエスケープが不正です。")
            value = ESCAPE.sub(
                lambda part: chr(int(part[1][1:], 16)) if len(part[1]) > 1 else ESCAPES[part[1]],
                lexeme,
            )
            suffix = match["suffix"] or ""
            if suffix.startswith("@"):
                return "literal", value, suffix[1:], None
            datatype = suffix[3:-1] if suffix else None
            if datatype:
                uri_term(datatype)
            return "literal", value, None, datatype
    raise ValueError('RDF用語には <URI>、_:ノード、または "リテラル" を指定してください。')


def canonical_term(term):
    kind, value, language, datatype = parse_term(term)
    if kind == "literal":
        return literal_term(value, language=language, datatype=datatype)
    return term
