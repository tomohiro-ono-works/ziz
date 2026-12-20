"""Read a bounded Excel sample and sheet list for the row selection form."""


def read_preview_rows(path, settings, *, max_rows, max_cols, start_row=1, start_col=1):
    from openpyxl import load_workbook
    workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        sheet = workbook[settings['sheet_name']]
        row_limit = start_row + max_rows - 1
        col_limit = start_col + max_cols - 1
        end_row = min(sheet.max_row or row_limit, row_limit)
        end_col = min(sheet.max_column or col_limit, col_limit)
        if end_row < start_row or end_col < start_col:
            return []
        return list(sheet.iter_rows(min_row=start_row, min_col=start_col, max_row=end_row, max_col=end_col,
                                    values_only=True))
    finally:
        workbook.close()


def sheet_names(path):
    from openpyxl import load_workbook
    workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        return workbook.sheetnames
    finally:
        workbook.close()


def make_settings(widgets, path, fields):
    sheets = sheet_names(path)
    current = fields['sheet_name'].value
    return {'sheet_name': widgets.Dropdown(description='シート', options=sheets,
                                          value=current if current in sheets else sheets[0])}
