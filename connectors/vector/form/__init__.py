"""Form support for the vector connector."""
from pathlib import Path
import re
import shlex

from .vector_codegen import GENERATION_FIELDS, generate_vector as generate
from zizai.core.workspace_paths import WorkspacePaths

MAGIC_NAME = 'vec'
DEFAULT_PATHS = {'db_folder': 'config/vector-db'}
WORKSPACE_VECTOR_DB_FIELDS = ('db_folder',)
RESET_DEFAULTS_ON_ACTION_CHANGE = ('output_variable',)
RESET_EMPTY_ON_ACTION_CHANGE = ('collection_name',)


def form_controls(form):
    from .ui import Controls
    return Controls(form)


def parse_search(line, query):
    usage = '%%vec の後にコレクション名、または .vector.duckdb ファイルと任意のコレクション名を指定してください。'
    try:
        arguments = shlex.split(line, posix=False)
    except ValueError as error:
        raise ValueError(usage) from error
    if len(arguments) not in (1, 2):
        raise ValueError(usage)
    reference, *names = [arg[1:-1] if arg.startswith(('"', "'")) else arg for arg in arguments]
    path = Path(reference)
    suffix = '.vector.duckdb'
    is_db_file = path.name.endswith(suffix)
    if not is_db_file and (names or not re.fullmatch(r'[\w-]+', reference)):
        raise ValueError(usage)
    collection = path.name.removesuffix(suffix) if is_db_file else reference
    if names and names[0] != collection:
        raise ValueError('指定したコレクション名が .vector.duckdb ファイルの名前と一致しません。')
    if not query.strip():
        raise ValueError('%%vec の次の行に検索文を入力してください。')
    return collection, reference if is_db_file else None


def search_collection(collection, query, *, db_file=None):
    """Resolve the collection folder at execution time and search the full query."""
    import vector_connector

    if db_file is not None:
        folder = Path(db_file).expanduser().parent
    elif workspace := WorkspacePaths.current():
        folder = workspace.vector_db
    else:
        folder = Path(vector_connector.__file__).resolve().parent / DEFAULT_PATHS['db_folder']
    return vector_connector.search_vector_db(folder, collection, query)


def run_cell_magic(line, query):
    collection, db_file = parse_search(line, query)
    return search_collection(collection, query, db_file=db_file)
