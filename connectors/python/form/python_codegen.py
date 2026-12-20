"""Generate a standard connector call for a Python script."""
import ast
from io import StringIO
from os.path import commonprefix
import tokenize

from ...connector_codegen import _identifier, _integer, _text, absolute_file_path, module_name_for, render_call


LOOP = 'python.generate_loop'
GENERATION_FIELDS = {
    'python.execute_python_file': {'file_path', 'output_variable'},
    LOOP: {'mode', 'count', 'input_variable', 'body'},
}


def _indented_body(body):
    body = body.replace('\r\n', '\n').replace('\r', '\n').strip('\n')
    lines = body.split('\n')
    protected = set()
    for token in tokenize.generate_tokens(StringIO(body).readline):
        if tokenize.tok_name[token.type] in {'STRING', 'FSTRING_MIDDLE', 'TSTRING_MIDDLE'}:
            # Adding indentation inside a multiline string would change its value.
            protected.update(range(token.start[0] + 1, token.end[0] + 1))
    prefix = commonprefix([
        line[:len(line) - len(line.lstrip(' \t'))] for number, line in enumerate(lines, 1)
        if number not in protected and line.strip()
    ])
    indented = [
        line if number in protected else '    ' + line.removeprefix(prefix) if line.strip() else ''
        for number, line in enumerate(lines, 1)
    ]
    if all(not line.strip() or line.lstrip().startswith('#') for line in lines):
        indented.append('    pass')
    return '\n'.join(indented).strip('\n')


def _generate_loop(values):
    mode = values.get('mode')
    if mode == 'count':
        iterable = f"range({_integer(values, 'count', 0)})"
    elif mode == 'dataframe':
        data = _identifier(values, 'input_variable')
        iterable = f'{data}.itertuples(index=False)'
    else:
        raise ValueError('繰り返し対象を選択してください。')
    try:
        body = _indented_body(_text(values, 'body'))
        code = f'for i in {iterable}:\n{body}\n'
        compile(code, '<loop>', 'exec', dont_inherit=True)
    except (SyntaxError, tokenize.TokenError) as error:
        raise ValueError(f'繰り返す処理のPython構文を確認してください。{error.args[0]}') from error
    return code


def generate_python(kind, values, module_path):
    if kind == LOOP:
        return _generate_loop(values)
    if kind not in GENERATION_FIELDS:
        raise ValueError('未対応のPython実行種別です。')
    module = module_name_for(module_path)
    variable = _identifier(values, 'output_variable')
    script_file = absolute_file_path(values, 'file_path')
    arguments = [ast.keyword(arg='script_file', value=ast.Constant(script_file))]
    return render_call(module, 'execute_python_file', arguments, variable, reading=True)
