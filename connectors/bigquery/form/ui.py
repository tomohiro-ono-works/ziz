"""Notebook controls for BigQuery defaults and DataFrame field definitions."""
from html import escape
from importlib import import_module
import json
from pathlib import Path

from ...connector_codegen import module_name_for
from ...connector_forms.controls import FormControls
from ...core.connector_config import _atomic_write, _settings_path
from ...core.workspace_paths import PERSONAL_BIGQUERY_DEFAULTS, WORKSPACE_BIGQUERY_DEFAULTS


FIELD_PAIRS = {'execute_sql': (('project_id', 'output_target'),)}
SCHEMA_TYPES = (
    ('自動判定', ''),
    *((kind, kind) for kind in (
        'STRING', 'INT64', 'FLOAT64', 'NUMERIC', 'BIGNUMERIC', 'BOOL', 'DATE',
        'DATETIME', 'TIME', 'TIMESTAMP', 'BYTES', 'GEOGRAPHY', 'JSON',
    )),
)


def _defaults_path():
    path = _settings_path()
    return path.with_name(f'{path.stem}-bigquery-defaults.json')


def _read_defaults(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _identifiers(values):
    if isinstance(values, str):
        values = values.splitlines()
    return tuple(dict.fromkeys(value.strip() for value in values if isinstance(value, str) and value.strip()))


def _merge_defaults(defaults, data):
    projects = data.get('project_ids')
    if isinstance(projects, list):
        defaults['project_ids'] = _identifiers(projects)
    elif isinstance(data.get('project_id'), str):
        defaults['project_ids'] = _identifiers(data['project_id'])

    datasets = data.get('datasets_by_project')
    if isinstance(datasets, dict):
        defaults['datasets_by_project'].update({
            project: _identifiers(ids) for project, ids in datasets.items() if isinstance(ids, list)
        })
    elif isinstance(data.get('project_id'), str) and data['project_id'] and isinstance(data.get('dataset_id'), str):
        defaults['datasets_by_project'][data['project_id']] = _identifiers(data['dataset_id'])
    if isinstance(data.get('default_folder'), str):
        defaults['default_folder'] = data['default_folder']


def _load_defaults(workspace):
    defaults = {'project_ids': (), 'datasets_by_project': {}, 'default_folder': ''}
    _merge_defaults(defaults, _read_defaults(_defaults_path()))
    if workspace is not None:
        for layer in reversed(workspace.layers):
            legacy = layer / (WORKSPACE_BIGQUERY_DEFAULTS if layer == workspace.root else PERSONAL_BIGQUERY_DEFAULTS)
            if legacy.resolve().is_relative_to(layer):
                _merge_defaults(defaults, _read_defaults(legacy))
            _merge_defaults(defaults, workspace.connector_settings('bigquery', layer))
    return defaults


def _metadata(module_path, name, project):
    connector = import_module(module_name_for(module_path))
    return getattr(connector, name)(project or None)


class BigQueryControls(FormControls):
    def __init__(self, form):
        super().__init__(form)
        model = form.model
        self.setting_defaults = model.action == 'set_defaults' and 'project_ids' in model.fields
        self.edit_schema = model.generation == 'bigquery.load_data' and 'schema_columns' in model.fields
        self.save_button = None
        self.schema_rows = None
        self.workspace = model.workspace if model.fields else None
        self.defaults = _load_defaults(self.workspace) if model.fields else {}
        self.projects = self.defaults.get('project_ids', ())
        self.datasets = self.defaults.get('datasets_by_project', {})
        project = next(iter(self.projects), '')
        if 'project_id' in model.fields and (self.setting_defaults or not model.values['project_id']):
            model.set_value('project_id', project)
        if 'dataset_id' in model.fields and not model.values['dataset_id']:
            model.set_value('dataset_id', next(iter(self.datasets.get(model.values.get('project_id'), ())), ''))
        if self.setting_defaults:
            model.set_value('project_ids', '\n'.join(self.projects))
            model.set_value('dataset_ids', '\n'.join(self.datasets.get(project, ())))
            model.set_value('default_folder', self.initial_directory('sql_file') or '')

    def skip_field(self, name):
        return self.edit_schema and name == 'schema_columns'

    def widget(self, name, label, value):
        widgets = self.form._widgets
        if self.edit_schema and name == 'input_variable':
            return self.form._dataframe_picker(name, label)
        if self.setting_defaults and name in ('project_ids', 'dataset_ids'):
            widget = widgets.Textarea(description=label, value=value, rows=5, continuous_update=False,
                                      disabled=name == 'dataset_ids' and not self.projects)
            widget.add_class('zizai-textarea')
            return widget
        if self.setting_defaults and name == 'project_id':
            return widgets.Dropdown(description=label, value=value, options=('', *self.projects))
        if name == 'project_id' and self.projects:
            return widgets.Combobox(description=label, value=value, options=self.projects)
        if name == 'dataset_id' and self.datasets:
            project = self.form.model.values.get('project_id')
            return widgets.Combobox(description=label, value=value, options=self.datasets.get(project, ()))

    def rows(self):
        form = self.form
        widgets = form._widgets
        if self.setting_defaults:
            self.project_list = self._button('プロジェクト一覧を取得', self._list_projects)
            self.dataset_list = self._button('データセット一覧を取得', self._list_datasets)
            self.save_button = self._button('既定値を保存', self._save)
            projects, project, datasets, folder = form._field_rows(())
            return [projects, self.project_list, project, datasets, self.dataset_list, folder]
        rows = super().rows()
        if self.edit_schema:
            self.schema_rows = widgets.VBox()
            self.schema_rows.add_class('zizai-bigquery-schema')
            form._dynamic.append(self.schema_rows)
            rows.append(self.schema_rows)
            self._show_columns()
        return rows

    def action_buttons(self):
        if self.setting_defaults:
            return (self.save_button,)

    def initial_directory(self, name):
        folder = self.defaults.get('default_folder')
        if name == 'sql_file' and folder:
            path = Path(folder)
            if path.is_absolute() and path.is_dir():
                return str(path)

    def value_changed(self, name, value):
        fields = self.form.field_widgets
        if self.setting_defaults:
            if name == 'project_ids':
                projects = _identifiers(value)
                project = fields['project_id'].value
                fields['project_id'].options = ('', *projects)
                fields['project_id'].value = project if project in projects else next(iter(projects), '')
            elif name == 'project_id':
                fields['dataset_ids'].disabled = not value
                fields['dataset_ids'].value = '\n'.join(self.datasets.get(value, ()))
            elif name == 'dataset_ids' and fields['project_id'].value:
                self.datasets[fields['project_id'].value] = _identifiers(value)
            return
        if name == 'project_id' and 'dataset_id' in fields:
            options = self.datasets.get(value.strip(), ())
            if isinstance(fields['dataset_id'], self.form._widgets.Combobox):
                fields['dataset_id'].options = options
            fields['dataset_id'].value = next(iter(options), '')
        if self.edit_schema and name == 'input_variable':
            self._show_columns()

    def _button(self, label, handler):
        widgets = self.form._widgets
        button = widgets.Button(description=label, layout=widgets.Layout(width='auto'))
        button.on_click(handler)
        self.form._dynamic.append(button)
        return button

    def _list_projects(self, button):
        self._list(button, 'project_ids', 'list_project_ids')

    def _list_datasets(self, button):
        if not self.form.field_widgets['project_id'].value.strip():
            self.form.message.value = 'プロジェクトIDを先に指定してください。'
            return
        self._list(button, 'dataset_ids', 'list_dataset_ids')

    def _list(self, button, field, function):
        form = self.form
        project = form.field_widgets['project_id'].value.strip()
        module_path = form.model.definition['connectors']['bigquery'].get('module_path')
        button.disabled = True
        try:
            options = _metadata(module_path, function, project)
            widget = form.field_widgets[field]
            widget.value = '\n'.join(_identifiers((*_identifiers(widget.value), *options)))
            form.message.value = '一覧を取得しました。先頭行が既定値です。' if options else '候補がありません。IDを直接入力できます。'
        except Exception as error:
            form.message.value = ('一覧を取得できません。認証と権限を確認するか、IDを直接入力してください。'
                                  f'（{escape(type(error).__name__)}）')
        finally:
            button.disabled = False

    def _save(self, _):
        form = self.form
        projects = _identifiers(form.field_widgets['project_ids'].value)
        folder = form.field_widgets['default_folder'].value.strip()
        values = {
            'project_ids': projects,
            'datasets_by_project': {project: self.datasets.get(project, ()) for project in projects},
            'default_folder': folder,
        }
        try:
            if folder and not (Path(folder).is_absolute() and Path(folder).is_dir()):
                form.message.value = '既存のフォルダーを絶対パスで指定してください。'
                return
            if self.workspace is None:
                path = _defaults_path()
                settings = _read_defaults(path)
            else:
                path = self.workspace.connector_settings_path('bigquery')
                settings = self.workspace.connector_settings('bigquery', self.workspace.root)
            settings.pop('project_id', None)
            settings.pop('dataset_id', None)
            settings.update(values)
            _atomic_write(path, json.dumps(settings, ensure_ascii=False, indent=2))
        except (OSError, ValueError):
            form.message.value = '既定値を保存できません。フォルダーとPython環境の書き込み権限を確認してください。'
            return
        self.defaults = values
        form.message.value = 'BigQueryの既定値を保存しました。'

    def _show_columns(self):
        self._close_columns()
        form = self.form
        widgets = form._widgets
        frame = form._namespace.get(form.model.values['input_variable'])
        heading = widgets.HTML('BigQueryスキーマ')
        rows = [heading]
        if frame is not None and len(frame.columns):
            for name in frame.columns:
                column = widgets.Text(value=str(name), description='カラム名', disabled=True)
                kind = widgets.Dropdown(options=SCHEMA_TYPES, description='データ型')
                description = widgets.Text(description='説明（任意）')
                for widget in (column, kind, description):
                    widget.style.description_width = 'initial'
                    widget.layout = widgets.Layout(flex='1 1 160px', min_width='0')
                kind.observe(self._schema_changed, names='value')
                description.observe(self._schema_changed, names='value')
                row = widgets.HBox((column, kind, description), layout=widgets.Layout(flex_flow='row wrap'))
                row.add_class('zizai-pair')
                rows.append(row)
        else:
            heading.value = 'BigQueryスキーマ<br>入力Dataframeを選ぶとカラムが表示されます。'
        self.schema_rows.children = tuple(rows)
        form.model.set_value('schema_columns', '')

    def _schema_changed(self, _):
        schema = []
        for row in self.schema_rows.children[1:]:
            column, kind, description = row.children
            if kind.value or description.value.strip():
                field = {'name': column.value, 'type': kind.value}
                if description.value.strip():
                    field['description'] = description.value.strip()
                schema.append(field)
        self.form.model.set_value('schema_columns', json.dumps(schema, ensure_ascii=False) if schema else '')
        self.form.message.value = ''
        self.form._refresh_actions()

    def _close_columns(self):
        if self.schema_rows is None:
            return
        for row in self.schema_rows.children:
            if hasattr(row, 'children'):
                column, kind, description = row.children
                kind.unobserve(self._schema_changed, names='value')
                description.unobserve(self._schema_changed, names='value')
                for widget in (column, kind, description):
                    widget.close()
            row.close()
        self.schema_rows.children = ()

    def close(self):
        self._close_columns()
