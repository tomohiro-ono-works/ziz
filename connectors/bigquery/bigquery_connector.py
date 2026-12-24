"""BigQuery operations for the Jupyter kernel using Google's client library."""
from functools import partial
from pathlib import Path
from threading import Lock

import pandas as pd
from google.cloud import bigquery
from zizai.core.sql_files import DEFAULT_MAX_THREADS, read_sql_file, run_sql_file_batch
from zizai.core.tabular import TabularOperations


_clients = {}
_clients_lock = Lock()


def _get_client(project_id):
    """Use one client per project in the process, including during concurrent queries."""
    with _clients_lock:
        if project_id not in _clients:
            _clients[project_id] = bigquery.Client(project=project_id)
        return _clients[project_id]


def _required(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label}を指定してください。')
    return value.strip()


def _job_summary(job, project_id, *, dataset_id=None, table_id=None, rows=None):
    return pd.DataFrame([{
        'project_id': project_id,
        'dataset_id': dataset_id,
        'table_id': table_id,
        'job_id': job.job_id,
        'rows': rows,
        'status': 'completed',
    }])


def list_project_ids(project_id=None):
    """List visible projects using the current Application Default Credentials."""
    client = _get_client(project_id or None)
    return sorted(item.project_id for item in client.list_projects(retry=None, timeout=10))


def list_dataset_ids(project_id):
    """List visible datasets belonging to the selected project."""
    project = _required(project_id, 'プロジェクトID')
    client = _get_client(project)
    return sorted(item.dataset_id for item in client.list_datasets(project=project, retry=None, timeout=10))


def execute_sql(project_id, sql, *, schema=None, maximum_bytes_billed=None):
    """Run a GoogleSQL query using the Python environment's configured credentials."""
    project = _required(project_id, 'プロジェクトID')
    _required(sql, 'SQL')
    config = bigquery.QueryJobConfig(use_legacy_sql=False)
    if maximum_bytes_billed is not None:
        if type(maximum_bytes_billed) is not int or maximum_bytes_billed < 1:
            raise ValueError('maximum_bytes_billedには1以上の整数を指定してください。')
        config.maximum_bytes_billed = maximum_bytes_billed
    client = _get_client(project)
    job = client.query(sql, job_config=config)
    rows = job.result()
    if rows.schema:
        result = rows.to_dataframe(create_bqstorage_client=False)
        if schema:
            return TabularOperations.attach_dataframe_schema(result, schema_override=schema, date_cleansing=False)
        return result
    destination = job.destination
    return _job_summary(job, project, dataset_id=getattr(destination, 'dataset_id', None),
                        table_id=getattr(destination, 'table_id', None), rows=job.num_dml_affected_rows)


def execute_sql_file(project_id, sql_file, *, encoding='utf8', schema=None, maximum_bytes_billed=None, params=None):
    """Read the selected SQL file locally, then run it as GoogleSQL."""
    return execute_sql(project_id, read_sql_file(sql_file, encoding=encoding, params=params),
                       schema=schema, maximum_bytes_billed=maximum_bytes_billed)


def execute_sql_files(project_id, sql_files, *, encoding='utf8', max_threads=DEFAULT_MAX_THREADS,
                      schema=None, maximum_bytes_billed=None, params=None):
    """Run independent GoogleSQL files concurrently and return results by path."""
    execute = partial(execute_sql, project_id, schema=schema, maximum_bytes_billed=maximum_bytes_billed)
    return run_sql_file_batch(sql_files, execute, encoding=encoding, max_threads=max_threads, params=params)


def display_sql_file_results(result):
    """Display each SQL file's result as a table in a Notebook output."""
    from IPython.display import display

    if isinstance(result, dict):
        for path, table in result.items():
            print(Path(path).name)
            display(table)
    else:
        display(result)


def load_data(project_id, dataset_id, table_id, data, *, write_disposition='WRITE_EMPTY', schema=None):
    """Load Notebook table data into one explicitly selected BigQuery table."""
    project = _required(project_id, 'プロジェクトID')
    dataset = _required(dataset_id, 'データセットID')
    table = _required(table_id, 'テーブル名')
    if write_disposition not in ('WRITE_EMPTY', 'WRITE_APPEND', 'WRITE_TRUNCATE'):
        raise ValueError('書き込みモードを選択してください。')
    frame = TabularOperations.to_dataframe(data)
    if frame.empty:
        raise ValueError('入力データが空です。')
    config = bigquery.LoadJobConfig(write_disposition=write_disposition)
    if schema:
        fields = TabularOperations.parse_schema_definition(schema)
        if any(not isinstance(field, dict) or not field.get('name') or not field.get('type') for field in fields):
            raise ValueError('ロードのスキーマにはBigQuery形式の name と type を指定してください。')
        config.schema = [bigquery.SchemaField.from_api_repr(field) for field in fields]
    destination = bigquery.DatasetReference(project, dataset).table(table)
    client = _get_client(project)
    job = client.load_table_from_dataframe(frame, destination, job_config=config)
    job.result()
    return _job_summary(job, project, dataset_id=dataset, table_id=table, rows=job.output_rows)
