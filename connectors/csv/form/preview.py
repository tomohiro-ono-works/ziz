"""Read a bounded CSV sample for the row selection form."""
import csv
from itertools import islice

from ...core.csv_delimiters import INTERNAL_SEPARATOR, normalize_delimiter, replace_separators


def delimiter_picker(widgets, label, value):
    return widgets.Combobox(description=label, value=value, options=(',', r'\t', '|', '||'),
                            ensure_option=False, placeholder='選択または入力')


def read_preview_rows(path, settings, *, max_rows, max_cols):
    delimiter = normalize_delimiter(settings['delimiter'])
    encoding = settings['encoding']
    if encoding is None:
        raise ValueError('文字コードを選択してください。')
    with path.open(encoding='utf-8-sig' if encoding == 'utf-8' else encoding, newline='') as handle:
        if len(delimiter) == 1:
            rows = csv.reader(handle, delimiter=delimiter)
        else:
            rows = csv.reader(replace_separators(handle, delimiter, INTERNAL_SEPARATOR),
                              delimiter=INTERNAL_SEPARATOR)
        return [row[:max_cols] for row in islice(rows, max_rows)]


def make_settings(widgets, path, fields):
    encoding = fields['encoding']
    return {
        'encoding': widgets.Dropdown(description='文字コード', options=encoding.options, value=encoding.value),
        'delimiter': delimiter_picker(widgets, '区切り文字', fields['delimiter'].value),
    }


def row_selection_error(rows, start):
    if any(not row or (len(row) == 1 and not row[0].strip()) for row in rows[:start]):
        return 'CSVの空行で読み込み時と行番号がずれる場合があります。フォームで行番号を直接指定してください。'
    return ''
