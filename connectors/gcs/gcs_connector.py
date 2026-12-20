"""Transfer files to and from Google Cloud Storage using the notebook's credentials."""
from contextlib import closing
import ntpath
import os
from pathlib import Path, PureWindowsPath
import re
from tempfile import NamedTemporaryFile

import pandas as pd
from google.api_core.exceptions import PreconditionFailed
from google.cloud import storage


def _bucket_name(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-z0-9][a-z0-9._-]+[a-z0-9]', value.strip()):
        raise ValueError('バケット名を入力してください。gs:// やフォルダー名は不要です。')
    return value.strip()


def _object_name(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('オブジェクト名を入力してください。')
    return value


def _local_filename(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('保存ファイル名を入力してください。')
    path = PureWindowsPath(value)
    is_reserved = getattr(ntpath, 'isreserved', None)
    reserved = is_reserved(value) if is_reserved else path.is_reserved()
    if (path.name != value or reserved or value.endswith((' ', '.'))
            or any(character in '<>:"/\\|?*' or ord(character) < 32 for character in value)):
        raise ValueError('保存ファイル名にはフォルダーやWindowsで使えない文字を含めないでください。')
    return value


def upload_file(file_path, bucket_name, *, object_name=None):
    """Create one object without replacing an existing live object."""
    path = Path(file_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f'アップロードするファイルが見つかりません: {path}')
    bucket_name = _bucket_name(bucket_name)
    object_name = path.name if object_name is None else _object_name(object_name)
    uri = f'gs://{bucket_name}/{object_name}'
    with closing(storage.Client(project=None)) as client:
        blob = client.bucket(bucket_name).blob(object_name)
        try:
            blob.upload_from_filename(str(path), if_generation_match=0)
        except PreconditionFailed as error:
            raise FileExistsError(f'GCSに同名のオブジェクトがあります: {uri}') from error
        return pd.DataFrame([{
            'gs_uri': uri,
            'bucket_name': bucket_name,
            'object_name': object_name,
            'size_bytes': blob.size,
            'generation': blob.generation,
        }])


def download_file(bucket_name, object_name, *, destination_folder, filename=None):
    """Download one object and publish the complete file without overwriting."""
    bucket_name = _bucket_name(bucket_name)
    object_name = _object_name(object_name)
    filename = _local_filename(object_name.rsplit('/', 1)[-1] if filename is None else filename)
    folder = Path(destination_folder).expanduser().resolve()
    if not folder.is_dir():
        raise FileNotFoundError(f'保存先フォルダーが見つかりません: {folder}')
    path = folder / filename
    if os.path.lexists(path):
        raise FileExistsError(f'保存先に同名のファイルがあります: {path}')

    stream = NamedTemporaryFile(dir=folder, prefix='.zizai-gcs-', suffix='.part', delete=False)
    temporary = Path(stream.name)
    try:
        with stream, closing(storage.Client(project=None)) as client:
            client.bucket(bucket_name).blob(object_name).download_to_file(stream)
            size = stream.tell()
        try:
            if os.name == 'nt':
                temporary.rename(path)
            else:
                os.link(temporary, path)
        except FileExistsError as error:
            raise FileExistsError(f'保存先に同名のファイルがあります: {path}') from error
    finally:
        temporary.unlink(missing_ok=True)

    return pd.DataFrame([{
        'gs_uri': f'gs://{bucket_name}/{object_name}',
        'bucket_name': bucket_name,
        'object_name': object_name,
        'file_path': path.as_posix(),
        'size_bytes': size,
    }])
