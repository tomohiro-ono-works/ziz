"""Form support for the bigquery connector."""
from .bigquery_codegen import GENERATION_FIELDS, generate_bigquery as generate
from .ui import FIELD_PAIRS, BigQueryControls as form_controls

MAGIC_NAME = 'bq'
SQL_CONNECTION = ('--project-id', 'zizai_bq_project', str)
