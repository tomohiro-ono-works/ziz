"""Generate data integration calls from the Notebook form."""
import ast
from decimal import Decimal, InvalidOperation
import json
import unicodedata

from ...connector_codegen import (
    _identifier, _integer, _text, absolute_file_path, form_input_file_path, module_name_for, render_call,
)
from .pandas_operations_codegen import generate_pandas_operations
from .pandas_table_codegen import COMBINE_FRAMES, JOIN_TYPES, TABLE_ACTIONS, generate_table_action


PRE_FLAGS = ('remove_spaces', 'remove_newlines', 'to_halfwidth_alnum', 'symbols_to_snake')
COLUMN_OPERATIONS = 'dataintegration.apply_column_operations'
VALUE_OPERATIONS = 'dataintegration.apply_value_operations'
ROW_OPERATIONS = 'dataintegration.filter_rows'
DATA_OPERATIONS = 'dataintegration.apply_data_operations'
INTEGRITY = 'dataintegration.validate_integrity'
RENAME_RULES = ('dataintegration.rename_columns_regex', 'dataintegration.rename_columns_offset')
RENAME_CONFLICTS = {'error': 'エラー', 'suffix': '連番を付ける'}
REPLACE_VALUES = 'dataintegration.replace_values_from_csv'
DATE_TRANSFORM = 'dataintegration.transform_dates'
GROUP_CALCULATION = 'dataintegration.calculate_in_group'
SPLIT_ROWS = 'dataintegration.split_to_rows'
TRANSFORM_CHOICES = {
    'unmatched': {'keep': '元の値のまま', 'error': 'エラー'},
    'date_mode': {'date': '日付（時刻を除く）', 'year': '年', 'year_month': '年月', 'fiscal_year': '年度',
                  'days_between': '日付の差（日数）'},
    'operation': {'cumulative_sum': '累計', 'row_number': 'グループ内連番', 'rank': '順位', 'lag': '前回値',
                  'difference': '前回との差', 'rolling_sum': '移動合計', 'rolling_mean': '移動平均'},
    'direction': {'asc': '昇順', 'desc': '降順'},
    'rank_method': {'min': '同順位・次の順位を飛ばす', 'dense': '同順位・次の順位を詰める',
                    'first': '同じ値は元の行順で順位を分ける'},
}
TRANSFORM_FIELDS = {
    REPLACE_VALUES: {'column', 'mapping_file', 'unmatched', 'new_column'},
    DATE_TRANSFORM: {'column', 'date_mode', 'end_column', 'fiscal_start', 'new_column'},
    GROUP_CALCULATION: {'column', 'operation', 'group_columns', 'order_columns', 'direction', 'rank_method',
                        'window_size', 'new_column'},
    SPLIT_ROWS: {'column', 'delimiter'},
}
INTEGRITY_CHECKS = {
    'primary_key': '主キー', 'foreign_key': '外部キー',
    'quantity': '数量の条件', 'group_total': 'キー別合計の比較',
}
DATAFRAME_OPERATIONS = {
    COLUMN_OPERATIONS: 'apply_column_operations',
    VALUE_OPERATIONS: 'apply_value_operations',
    ROW_OPERATIONS: 'filter_rows',
    DATA_OPERATIONS: 'apply_data_operations',
}
GENERATION_FIELDS = {
    **{kind: {'input_variable', 'output_variable', 'operations'} for kind in {*DATAFRAME_OPERATIONS, *TABLE_ACTIONS}},
    'dataintegration.replace_fields_forrenamelist': {
        'folder', 'filename', 'input_variable', 'output_variable', 'exclude_japanese_columns', *PRE_FLAGS,
    },
    **{kind: {'file_path', 'input_variable', 'output_variable', 'on_conflict'} for kind in RENAME_RULES},
    **{kind: fields | {'input_variable', 'output_variable'} for kind, fields in TRANSFORM_FIELDS.items()},
    INTEGRITY: {
        'input_variable', 'check', 'columns', 'reference_variable', 'reference_columns', 'allow_null',
        'minimum', 'minimum_inclusive', 'maximum', 'maximum_inclusive', 'quantity_column',
        'reference_quantity_column', 'output_variable',
    },
}


def _columns(values, key, *, required=True):
    columns = [line.strip() for line in _text(values, key, required=required).splitlines() if line.strip()]
    if len(columns) != len(set(columns)):
        raise ValueError('対象列を重複なく指定してください。')
    return tuple(columns)


def _transform_choice(values, field):
    value = values.get(field)
    if value not in TRANSFORM_CHOICES[field]:
        raise ValueError('加工方法の選択を確認してください。')
    return value


def _transform_parameters(kind, values):
    if kind == REPLACE_VALUES:
        parameters = {
            'column': _text(values, 'column', required=True),
            'file_path': absolute_file_path(values, 'mapping_file'),
            'unmatched': _transform_choice(values, 'unmatched'),
        }
        if _text(values, 'new_column').strip():
            parameters['new_column'] = _text(values, 'new_column').strip()
        return parameters
    if kind == SPLIT_ROWS:
        delimiter = _text(values, 'delimiter')
        if not delimiter:
            raise ValueError('区切り文字を入力してください。')
        return {'column': _text(values, 'column', required=True), 'delimiter': delimiter}
    new_column = _text(values, 'new_column', required=True).strip()
    if kind == DATE_TRANSFORM:
        mode = _transform_choice(values, 'date_mode')
        parameters = {'column': _text(values, 'column', required=True), 'mode': mode, 'new_column': new_column}
        if mode == 'days_between':
            parameters['end_column'] = _text(values, 'end_column', required=True)
        elif mode == 'fiscal_year':
            month = _integer(values, 'fiscal_start', 1)
            if month > 12:
                raise ValueError('年度の開始月は1～12で指定してください。')
            parameters['fiscal_start'] = month
        return parameters

    operation = _transform_choice(values, 'operation')
    parameters = {'operation': operation, 'group_columns': _columns(values, 'group_columns', required=False),
                  'new_column': new_column, 'ascending': _transform_choice(values, 'direction') == 'asc'}
    if operation != 'row_number':
        parameters['column'] = _text(values, 'column', required=True)
    if operation == 'rank':
        parameters['rank_method'] = _transform_choice(values, 'rank_method')
    else:
        parameters['order_columns'] = _columns(values, 'order_columns', required=False)
    if operation in ('rolling_sum', 'rolling_mean'):
        parameters['window_size'] = _integer(values, 'window_size', 1)
    return parameters


def _bound(values, field):
    bound = _text(values, field).strip()
    if not bound:
        return None
    try:
        if Decimal(bound).is_finite():
            return bound
    except InvalidOperation:
        pass
    raise ValueError('数量の下限と上限には数値を入力してください。')


def _generate_integrity(values, module_path, incoming, output):
    check = values.get('check')
    if check not in INTEGRITY_CHECKS:
        raise ValueError('検証方法を選択してください。')
    columns = _columns(values, 'columns')
    parameters = {'check': check, 'columns': columns}
    references = {}
    if check in {'foreign_key', 'group_total'}:
        references['reference'] = _identifier(values, 'reference_variable')
        parameters['reference_columns'] = _columns(values, 'reference_columns')
        if len(parameters['reference_columns']) != len(columns):
            raise ValueError('入力と参照先でキーの列数をそろえてください。')
    if check in {'foreign_key', 'quantity'}:
        parameters['allow_null'] = values['allow_null']
    if check == 'group_total':
        for field in ('quantity_column', 'reference_quantity_column'):
            parameters[field] = _text(values, field, required=True).strip()
    if check == 'quantity':
        if len(columns) != 1:
            raise ValueError('数量条件では数量列を1つ指定してください。')
        minimum, maximum = _bound(values, 'minimum'), _bound(values, 'maximum')
        if minimum is not None and maximum is not None and Decimal(minimum) > Decimal(maximum):
            raise ValueError('下限は上限以下にしてください。')
        for field, value in (('minimum', minimum), ('maximum', maximum)):
            if value is not None:
                parameters[field] = value
                parameters[field + '_inclusive'] = values[field + '_inclusive']
    if unicodedata.normalize('NFKC', output) in {
        unicodedata.normalize('NFKC', name) for name in (incoming, *references.values())
    }:
        raise ValueError('入力・参照先と出力には別の変数名を指定してください。')
    arguments = [
        ast.keyword(arg=name, value=ast.Name(id=value, ctx=ast.Load()))
        for name, value in {'data': incoming, **references}.items()
    ]
    arguments.extend(ast.keyword(arg=name, value=ast.Constant(value)) for name, value in parameters.items())
    return render_call(module_name_for(module_path), 'validate_integrity', arguments, output, reading=True,
                       direct_variables=True)


def generate_dataintegration(kind, values, module_path):
    if kind not in GENERATION_FIELDS:
        raise ValueError('未対応のデータ統合操作です。')
    incoming = _identifier(values, 'input_variable')
    output = _identifier(values, 'output_variable')
    if kind == INTEGRITY:
        return _generate_integrity(values, module_path, incoming, output)
    if kind in TRANSFORM_FIELDS:
        if unicodedata.normalize('NFKC', incoming) == unicodedata.normalize('NFKC', output):
            raise ValueError('入力と出力には別の変数名を指定してください。')
        args = [ast.keyword(arg='data', value=ast.Name(id=incoming, ctx=ast.Load()))]
        args.extend(ast.keyword(arg=name, value=ast.Constant(value))
                    for name, value in _transform_parameters(kind, values).items())
        return render_call(module_name_for(module_path), kind.split('.', 1)[1], args, output, reading=True,
                           direct_variables=True)
    if kind in TABLE_ACTIONS:
        try:
            settings = json.loads(_text(values, 'operations', required=True))
        except json.JSONDecodeError as error:
            raise ValueError('処理の設定を確認してください。') from error
        if not isinstance(settings, dict):
            raise ValueError('処理の設定を確認してください。')
        kwargs = {}
        if kind == COMBINE_FRAMES and settings.get('kind') in JOIN_TYPES:
            keys = settings.get('keys', [])
            if settings.get('match_policy', 'all') != 'all' or (
                isinstance(keys, list) and any(isinstance(key, dict) and key.get('match', 'exact') != 'exact'
                                              for key in keys)
            ):
                kwargs['connector_module'] = module_name_for(module_path)
        return generate_table_action(kind, incoming, output, settings, **kwargs)
    if kind in DATAFRAME_OPERATIONS:
        label = {COLUMN_OPERATIONS: '列操作', VALUE_OPERATIONS: '値加工', ROW_OPERATIONS: '行の条件',
                 DATA_OPERATIONS: '処理'}[kind]
        if unicodedata.normalize('NFKC', incoming) == unicodedata.normalize('NFKC', output):
            raise ValueError('入力と出力には別の変数名を指定してください。')
        try:
            operations = json.loads(_text(values, 'operations', required=True))
        except json.JSONDecodeError as error:
            raise ValueError(f'{label}の設定を確認してください。') from error
        if not isinstance(operations, list) or not operations or any(not isinstance(op, dict) for op in operations):
            raise ValueError(f'{label}を1件以上設定してください。')
        if kind == DATA_OPERATIONS:
            return generate_pandas_operations(incoming, output, operations)
        module = module_name_for(module_path)
        arguments = [ast.keyword(arg='data', value=ast.Name(id=incoming, ctx=ast.Load())),
                     ast.keyword(arg='operations', value=ast.parse(repr(operations), mode='eval').body)]
        return render_call(module, DATAFRAME_OPERATIONS[kind], arguments, output, reading=True,
                           direct_variables=True, temporary_prefix='_zizai_')
    module = module_name_for(module_path)
    arguments = [
        ast.keyword(arg='data', value=ast.Name(id=incoming, ctx=ast.Load())),
        ast.keyword(arg='rename_list_path', value=ast.Constant(form_input_file_path(values))),
    ]
    if kind in RENAME_RULES:
        on_conflict = values.get('on_conflict')
        if on_conflict not in RENAME_CONFLICTS:
            raise ValueError('列名が重複したときの処理を選択してください。')
        arguments.append(ast.keyword(arg='on_conflict', value=ast.Constant(on_conflict)))
        return render_call(module, kind.split('.', 1)[1], arguments, output, reading=True,
                           direct_variables=True)
    pre_cleaning = tuple(flag for flag in PRE_FLAGS if values.get(flag) is True)
    if pre_cleaning:
        arguments.append(ast.keyword(arg='pre_rename_cleansing', value=ast.Constant(pre_cleaning)))
    if values.get('exclude_japanese_columns') is True:
        arguments.append(ast.keyword(arg='exclude_japanese_columns', value=ast.Constant(True)))
    return render_call(module, 'replace_fields_forrenamelist', arguments, output, reading=True)
