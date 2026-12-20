"""Read-only DataFrame key and quantity checks."""
from decimal import Decimal, InvalidOperation

import pandas as pd


_COLUMNS = ('check', 'side', 'row_number', 'row_index', 'key', 'value', 'reference_value', 'passed', 'reason')


def _keys(data, columns):
    if not isinstance(data, pd.DataFrame) or not data.columns.is_unique:
        raise ValueError('列名が一意のDataFrameを指定してください。')
    if (not isinstance(columns, (list, tuple)) or not columns or len(set(columns)) != len(columns)
            or any(column not in data.columns for column in columns)):
        raise ValueError('DataFrameにある列を重複なく指定してください。')
    return data[list(columns)]


def _report(check, side, frame, keys, reasons, *, values=None, only_failures=False):
    values = [None] * len(frame) if values is None else values
    return [
        (check, side, position, index, key, value, None, reason is None, reason)
        for position, (index, key, value, reason) in enumerate(zip(frame.index, keys, values, reasons, strict=True), 1)
        if reason is not None or not only_failures
    ]


def _rows(frame):
    return list(frame.itertuples(index=False, name=None))


def _key_state(keys):
    missing = keys.isna().any(axis=1).to_numpy()
    repeated = keys.duplicated(keep=False).to_numpy()
    return missing, repeated


def _number(value):
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def _quantity_issue(value, missing, *, allow_null, minimum=None, maximum=None,
                    minimum_inclusive=True, maximum_inclusive=True):
    if missing:
        return None if allow_null else 'null_quantity'
    if value is None:
        return 'not_numeric'
    if minimum is not None and (value < minimum or (value == minimum and not minimum_inclusive)):
        return 'below_minimum'
    if maximum is not None and (value > maximum or (value == maximum and not maximum_inclusive)):
        return 'above_maximum'
    return None


def _totals(frame, keys, quantity_column):
    rows = _rows(keys)
    quantities = _keys(frame, [quantity_column]).iloc[:, 0]
    totals, issues = {}, {}
    reasons = []
    key_missing = keys.isna().any(axis=1).to_numpy()
    for key, missing, amount, amount_missing in zip(rows, key_missing, quantities, quantities.isna(), strict=True):
        if missing:
            reasons.append('null_key')
            continue
        number = _number(amount)
        issue = _quantity_issue(number, amount_missing, allow_null=False)
        reasons.append(issue)
        totals.setdefault(key, Decimal(0))
        if issue:
            issues.setdefault(key, issue)
        else:
            totals[key] += number
    return totals, issues, reasons, quantities


def validate_integrity(data, *, check, columns, reference=None, reference_columns=None,
                       quantity_column=None, reference_quantity_column=None, allow_null=False,
                       minimum=None, maximum=None, minimum_inclusive=True, maximum_inclusive=True):
    """Return each input row's result, or compare corresponding group totals."""
    keys = _keys(data, columns)
    rows = _rows(keys)
    if check == 'primary_key':
        missing, repeated = _key_state(keys)
        reasons = ['null_key' if null else 'duplicate_key' if duplicate else None
                   for null, duplicate in zip(missing, repeated, strict=True)]
        records = _report(check, 'input', data, rows, reasons)
    elif check == 'foreign_key':
        right = _keys(reference, reference_columns)
        if right.shape[1] != keys.shape[1]:
            raise ValueError('入力と参照先でキーの列数をそろえてください。')
        missing, _ = _key_state(keys)
        right_missing, right_repeated = _key_state(right)
        right_rows = _rows(right)
        registered = {key for key, null in zip(right_rows, right_missing, strict=True) if not null}
        ambiguous = {key for key, null, repeat in zip(right_rows, right_missing, right_repeated, strict=True)
                     if repeat and not null}
        reasons = []
        for key, null in zip(rows, missing, strict=True):
            if null:
                reason = None if allow_null else 'null_key'
            elif key in ambiguous:
                reason = 'reference_duplicate'
            else:
                reason = None if key in registered else 'reference_missing'
            reasons.append(reason)
        reference_reasons = ['null_key' if null else 'duplicate_key' if repeat else None
                             for null, repeat in zip(right_missing, right_repeated, strict=True)]
        records = _report(check, 'input', data, rows, reasons)
        records.extend(_report(check, 'reference', reference, right_rows, reference_reasons, only_failures=True))
    elif check == 'quantity':
        if keys.shape[1] != 1:
            raise ValueError('数量条件では数量列を1つ指定してください。')
        low, high = _number(minimum), _number(maximum)
        if ((minimum is not None and low is None) or (maximum is not None and high is None)
                or (low is not None and high is not None and low > high)):
            raise ValueError('数量の下限と上限には有効な数値を指定してください。')
        amounts = keys.iloc[:, 0]
        reasons = [_quantity_issue(_number(value), missing, allow_null=allow_null, minimum=low, maximum=high,
                                   minimum_inclusive=minimum_inclusive, maximum_inclusive=maximum_inclusive)
                   for value, missing in zip(amounts, amounts.isna(), strict=True)]
        records = _report(check, 'input', data, rows, reasons, values=amounts)
    elif check == 'group_total':
        right = _keys(reference, reference_columns)
        if right.shape[1] != keys.shape[1]:
            raise ValueError('入力と参照先でキーの列数をそろえてください。')
        left_totals, left_issues, left_errors, left_values = _totals(data, keys, quantity_column)
        right_totals, right_issues, right_errors, right_values = _totals(reference, right, reference_quantity_column)
        records = _report(check, 'input', data, rows, left_errors, values=left_values, only_failures=True)
        records.extend(_report(check, 'reference', reference, _rows(right), right_errors,
                               values=right_values, only_failures=True))
        for key in dict.fromkeys([*left_totals, *right_totals]):
            left, right_amount = left_totals.get(key), right_totals.get(key)
            reason = left_issues.get(key) or right_issues.get(key)
            if reason is None:
                if left is None:
                    reason = 'input_missing'
                elif right_amount is None:
                    reason = 'reference_missing'
                elif left != right_amount:
                    reason = 'total_mismatch'
            records.append((check, 'group', None, None, key, left if key not in left_issues else None,
                            right_amount if key not in right_issues else None, reason is None, reason))
    else:
        raise ValueError('検証方法を選択してください。')

    result = pd.DataFrame.from_records(records, columns=_COLUMNS)
    result['reason'] = pd.Series([record[-1] for record in records], dtype='object')
    result['passed'] = result['passed'].astype(bool)
    result['row_number'] = pd.array(result['row_number'], dtype='Int64')
    return result
