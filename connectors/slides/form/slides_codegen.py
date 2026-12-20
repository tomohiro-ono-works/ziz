"""Generate explicit editable-PPTX conversion calls."""

import ast
from pathlib import Path

from unicodedata import normalize

from ...connector_codegen import _identifier, _text, absolute_file_path, module_name_for, render_call


CONVERSION = 'slides.markdown_to_pptx'
READ = 'slides.read_pptx'
PLACE = 'slides.place_pptx_images'
GENERATION_FIELDS = {
    CONVERSION: {'input_mode', 'markdown_text', 'markdown_file', 'style_path', 'output_folder', 'filename'},
    READ: {'pptx_file', 'image_folder', 'output_text_df', 'output_images_df'},
    PLACE: {'input_variable', 'output_folder', 'filename', 'output_variable'},
}


def _output_path(values):
    folder = Path(_text(values, 'output_folder', required=True))
    if not folder.is_absolute():
        raise ValueError('保存先フォルダーは絶対パスで指定してください。')
    filename = _text(values, 'filename', required=True).strip()
    if filename in {'.', '..'} or any(char in filename for char in '/\\:'):
        raise ValueError('PPTXファイル名にはファイル名だけを指定してください。')
    extension = Path(filename).suffix.lower()
    if extension and extension != '.pptx':
        raise ValueError('出力先の拡張子は .pptx にしてください。')
    if not extension:
        filename += '.pptx'
    return (folder / filename).as_posix()


def generate_slides(kind, values, module_path):
    if kind not in GENERATION_FIELDS:
        raise ValueError('未対応のスライド生成種別です。')
    output = 'result'
    if kind == READ:
        path = absolute_file_path(values, 'pptx_file')
        if Path(path).suffix.casefold() != '.pptx':
            raise ValueError('入力ファイルは .pptx を指定してください。')
        params = {'pptx_file': ast.Constant(path)}
        if _text(values, 'image_folder').strip():
            params['image_folder'] = ast.Constant(absolute_file_path(values, 'image_folder'))
        output = tuple(_identifier(values, name) for name in ('output_text_df', 'output_images_df'))
        if len({normalize('NFKC', name) for name in output}) != len(output):
            raise ValueError('文字と画像の出力変数名を重複なく指定してください。')
    elif kind == PLACE:
        params = {'data': ast.Name(id=_identifier(values, 'input_variable'), ctx=ast.Load()),
                  'output_path': ast.Constant(_output_path(values))}
        output = _identifier(values, 'output_variable')
    else:
        mode = values['input_mode']
        if mode == 'text':
            params = {'markdown_text': ast.Constant(_text(values, 'markdown_text', required=True))}
        elif mode == 'file':
            params = {'markdown_file': ast.Constant(absolute_file_path(values, 'markdown_file'))}
        else:
            raise ValueError('Markdownの入力方法を選択してください。')
        if _text(values, 'style_path').strip():
            params['style_path'] = ast.Constant(absolute_file_path(values, 'style_path'))
        params['output_path'] = ast.Constant(_output_path(values))
    arguments = [ast.keyword(arg=name, value=value) for name, value in params.items()]
    return render_call(module_name_for(module_path), kind.split('.', 1)[1], arguments, output, reading=True)
