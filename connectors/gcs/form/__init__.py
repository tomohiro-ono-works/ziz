"""Generate GCS transfer calls and handle the %gcs line magic."""
import ast
import os
import re
from unicodedata import normalize

from ...connector_codegen import _identifier, _text, absolute_file_path, module_name_for, render_call


MAGIC_NAME = 'gcs'
GENERATION_FIELDS = {
    'gcs.upload_file': {'file_path', 'bucket_name', 'object_name', 'output_variable'},
    'gcs.download_file': {'bucket_name', 'object_name', 'destination_folder', 'filename', 'output_variable'},
}

_PATH_TOKEN = r"""(?:"[^"\r\n\0]*"|'[^'\r\n\0]*'|[^\s<>"'\0]+)"""
_TRANSFER = re.compile(rf'({_PATH_TOKEN})[ \t]*([<>])[ \t]*({_PATH_TOKEN})')


def _unquote(token):
    return token[1:-1] if token.startswith(('"', "'")) else token


def _local_path(token, namespace):
    if not token.startswith('$'):
        path = _unquote(token)
    else:
        name = normalize('NFKC', token[1:])
        if not name.isidentifier():
            raise ValueError('Python変数は $変数名 の形式で指定してください。')
        if name not in namespace:
            raise ValueError(f'Python変数 {name} が未定義です。')
        try:
            path = os.fspath(namespace[name])
        except TypeError as error:
            raise ValueError(f'Python変数 {name} にはファイルパスを設定してください。') from error
    if not isinstance(path, str) or not path.strip() or any(character in path for character in '\r\n\0'):
        raise ValueError('有効なローカルファイルのパスを指定してください。')
    return path


def run_line_magic(line, namespace):
    match = _TRANSFER.fullmatch(line.strip())
    if match is None:
        raise ValueError('アップロードは %gcs "gs://バケット/オブジェクト" < "ローカルファイル"、'
                         'ダウンロードは > で指定してください。')
    uri_token, direction, file_token = match.groups()
    uri = _unquote(uri_token)
    bucket, _, object_name = uri.removeprefix('gs://').partition('/')
    if not uri.startswith('gs://') or not bucket or not object_name.strip():
        raise ValueError('GCS URIは gs://バケット/オブジェクト の形式で指定してください。')
    path = _local_path(file_token, namespace)
    folder, filename = os.path.split(path)
    if not filename or filename in ('.', '..'):
        raise ValueError('ローカルパスはファイル名まで指定してください。')

    import gcs_connector

    if direction == '<':
        return gcs_connector.upload_file(path, bucket, object_name=object_name)
    return gcs_connector.download_file(bucket, object_name, destination_folder=folder or '.', filename=filename)


def generate(kind, values, module_path):
    if kind not in GENERATION_FIELDS:
        raise ValueError('未対応のGCSアクションです。')
    action = kind.split('.')[1]
    bucket = _text(values, 'bucket_name', required=True).strip()
    if action == 'upload_file':
        values_by_argument = {'file_path': absolute_file_path(values, 'file_path'), 'bucket_name': bucket}
        optional_name = 'object_name'
    else:
        values_by_argument = {
            'bucket_name': bucket,
            'object_name': _text(values, 'object_name', required=True),
            'destination_folder': absolute_file_path(values, 'destination_folder'),
        }
        optional_name = 'filename'
    optional_value = _text(values, optional_name)
    if optional_value.strip():
        values_by_argument[optional_name] = optional_value
    arguments = [ast.keyword(arg=name, value=ast.Constant(value)) for name, value in values_by_argument.items()]
    return render_call(module_name_for(module_path), action, arguments,
                       _identifier(values, 'output_variable'), reading=True)
