"""Generate code from the BigQuery form."""
import ast
import json

from ...connector_codegen import _identifier, _text, module_name_for, render_call, sql_file_call
from ...sql_magic import render_sql_magic


COMMON_FIELDS = {'project_id', 'output_variable'}
GENERATION_FIELDS = {
    'bigquery.execute_sql': {'project_id', 'sql', 'output_target'},
    'bigquery.execute_sql_file': {'project_id', 'sql_file', 'encoding'},
    'bigquery.load_data': COMMON_FIELDS | {'dataset_id', 'table_id', 'input_variable', 'mode'},
}
WRITE_MODES = {
    '新規／空テーブル': 'WRITE_EMPTY',
    '追記': 'WRITE_APPEND',
    '置換': 'WRITE_TRUNCATE',
}


def generate_bigquery(kind, values, module_path):
    if kind not in GENERATION_FIELDS:
        raise ValueError('未対応のBigQuery生成種別です。')
    if kind == 'bigquery.execute_sql':
        return render_sql_magic('bigquery', _text(values, 'project_id', required=True).strip(),
                                _text(values, 'sql', required=True), _text(values, 'output_target'))
    module_name = module_name_for(module_path)
    output = _identifier(values, 'output_variable') if 'output_variable' in values else ()
    function = kind.split('.', 1)[1]
    parameters = {'project_id': _text(values, 'project_id', required=True).strip()}
    if function == 'execute_sql_file':
        function, file_parameters = sql_file_call(values)
        parameters.update(file_parameters)
        schema = values.get('output_schema')
    else:
        for name in ('dataset_id', 'table_id'):
            parameters[name] = _text(values, name, required=True).strip()
        disposition = WRITE_MODES.get(values.get('mode'))
        if disposition is None:
            raise ValueError('書き込みモードを選択してください。')
        parameters['write_disposition'] = disposition
        schema = values.get('schema_columns') if 'schema_columns' in values else values.get('schema')
        if schema and 'schema_columns' in values:
            if any(not field.get('type') for field in json.loads(schema)):
                raise ValueError('説明を入力したカラムはデータ型を選択してください。')
    if schema and schema.strip():
        parameters['schema'] = schema
    arguments = [ast.keyword(arg=name, value=ast.Constant(value)) for name, value in parameters.items()]
    if function == 'load_data':
        variable = _identifier(values, 'input_variable')
        arguments.append(ast.keyword(arg='data', value=ast.Name(id=variable, ctx=ast.Load())))
    code = render_call(module_name, function, arguments, output, reading=bool(output))
    if output:
        return code
    tree = ast.parse(code)
    statement = tree.body[-1]
    statement.value = ast.Call(
        func=ast.Attribute(value=statement.value.func.value, attr='display_sql_file_results', ctx=ast.Load()),
        args=[statement.value], keywords=[],
    )
    return ast.unparse(tree) + '\n'
