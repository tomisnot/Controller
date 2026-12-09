"""Timing documents: a column table and an edge list, both first class."""

from .document import (FORM_EDGES, FORM_TABLE, FORMS, DocumentError, edges_from_table,
                       form_of, resolve, table_from_edges)

__all__ = ["DocumentError", "FORM_EDGES", "FORM_TABLE", "FORMS", "edges_from_table",
           "form_of", "resolve", "table_from_edges"]
