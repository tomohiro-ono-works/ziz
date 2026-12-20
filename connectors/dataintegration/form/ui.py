"""DataFrame editing and reference-file defaults for data integration."""
from html import escape
from importlib import import_module
from importlib.util import find_spec
import json
from pathlib import Path

from ...connector_codegen import module_name_for
from ...connector_forms.controls import FormControls
from .dataintegration_codegen import (
    COLUMN_OPERATIONS, DATAFRAME_OPERATIONS, DATE_TRANSFORM, GROUP_CALCULATION, INTEGRITY, INTEGRITY_CHECKS,
    RENAME_CONFLICTS, RENAME_RULES, ROW_OPERATIONS, TRANSFORM_CHOICES, VALUE_OPERATIONS,
)
from .pandas_table_codegen import COMBINE_FRAMES, TABLE_ACTIONS


def _reference_directory(form):
    folder = form.model.connector_folder
    if folder is not None:
        references = folder / 'references'
        if references.is_dir():
            return str(references)
    return None


class IntegrityControls(FormControls):
    def widget(self, name, label, value):
        if name in {'input_variable', 'reference_variable'}:
            return self.form._dataframe_picker(name, label)
        if name == 'check':
            choices = [(label, key) for key, label in INTEGRITY_CHECKS.items()]
            return self.form._widgets.Dropdown(description=label, options=choices, value=value)
        return None

    def after_render(self):
        check = self.form.model.values['check']
        display = {
            'reference_variable': check in {'foreign_key', 'group_total'},
            'reference_columns': check in {'foreign_key', 'group_total'},
            'allow_null': check in {'foreign_key', 'quantity'},
            'minimum': check == 'quantity',
            'minimum_inclusive': check == 'quantity',
            'maximum': check == 'quantity',
            'maximum_inclusive': check == 'quantity',
            'quantity_column': check == 'group_total',
            'reference_quantity_column': check == 'group_total',
        }
        for name, visible in display.items():
            self.form.field_widgets[name].layout.display = '' if visible else 'none'

    def value_changed(self, name, value):
        if name == 'check':
            self.after_render()


class TransformControls(FormControls):
    def _column_options(self):
        form = self.form
        selected = form.model.values['input_variable']
        names = ()
        if selected in form._dataframe_names():
            names = tuple(dict.fromkeys(map(str, form._namespace[selected].columns)))
        return [('選択してください', ''), *((name, name) for name in names)]

    def widget(self, name, label, value):
        form = self.form
        widgets = form._widgets
        if name == 'input_variable':
            return form._dataframe_picker(name, label)
        if name in ('column', 'end_column'):
            options = self._column_options()
            if value not in dict(options).values():
                value = ''
                form.model.set_value(name, value)
            return widgets.Dropdown(description=label, options=options, value=value)
        if name == 'delimiter':
            return widgets.Combobox(description=label, value=value, options=(',', r'\t', '|', '||'),
                                    ensure_option=False, placeholder='選択または入力')
        if name in TRANSFORM_CHOICES:
            options = [(text, key) for key, text in TRANSFORM_CHOICES[name].items()]
            return widgets.Dropdown(description=label, options=options, value=value)
        return None

    def after_render(self):
        form = self.form
        values = form.model.values
        visible = {}
        if form.model.generation == DATE_TRANSFORM:
            visible = {'end_column': values['date_mode'] == 'days_between',
                       'fiscal_start': values['date_mode'] == 'fiscal_year'}
        elif form.model.generation == GROUP_CALCULATION:
            operation = values['operation']
            visible = {'column': operation != 'row_number', 'order_columns': operation != 'rank',
                       'rank_method': operation == 'rank', 'window_size': operation in ('rolling_sum', 'rolling_mean')}
        for name, show in visible.items():
            form.field_widgets[name].layout.display = '' if show else 'none'

    def value_changed(self, name, value):
        if name == 'input_variable':
            options = self._column_options()
            for field in ('column', 'end_column'):
                widget = self.form.field_widgets.get(field)
                if widget is not None:
                    previous = widget.value
                    widget.options = options
                    widget.value = previous if previous in dict(options).values() else ''
        elif name in ('date_mode', 'operation'):
            self.after_render()

    def initial_directory(self, name):
        if name == 'mapping_file':
            return _reference_directory(self.form)
        return None


class Controls(FormControls):
    def __init__(self, form):
        super().__init__(form)
        kind = form.model.generation
        self.wide = kind in DATAFRAME_OPERATIONS or kind in TABLE_ACTIONS
        self._dataframe_editor = None
        self._dataframe_slot = None
        self._join_inputs = None

    def skip_field(self, name):
        if self.wide and name == 'operations':
            self.form.model.set_value(name, '')
            return True
        return False

    def widget(self, name, label, value):
        if (self.wide or self.form.model.generation in RENAME_RULES) and name == 'input_variable':
            return self.form._dataframe_picker(name, label)
        if name == 'on_conflict' and self.form.model.generation in RENAME_RULES:
            options = [(text, key) for key, text in RENAME_CONFLICTS.items()]
            return self.form._widgets.Dropdown(description=label, options=options, value=value)
        return None

    def rows(self):
        if not self.wide:
            return super().rows()
        form = self.form
        self._dataframe_slot = form._widgets.VBox()
        form._dynamic.append(self._dataframe_slot)
        if form.model.generation == COMBINE_FRAMES:
            rows = form._field_rows((), pair_dataframes=False)
            left = form.field_widgets['input_variable']
            self._join_inputs = form._paired_row(left)
            rows[rows.index(left)] = self._join_inputs
        else:
            rows = form._field_rows((('input_variable', 'output_variable'),))
        self._show_dataframe_editor(form.model.values['input_variable'])
        return [*rows, self._dataframe_slot]

    def value_changed(self, name, value):
        if name == 'input_variable' and self.wide:
            self.form.model.set_value('operations', '')
            self._show_dataframe_editor(value)

    def initial_directory(self, name):
        kind = self.form.model.generation
        if name == 'file_path' and kind in ('dataintegration.replace_fields_forrenamelist', *RENAME_RULES):
            return _reference_directory(self.form)
        return None

    def close(self):
        self._close_dataframe_editor()

    def _show_dataframe_editor(self, name):
        self._close_dataframe_editor()
        widgets = self.form._widgets
        if not name:
            help_text = ('入力Dataframeを選択してください。' if len(self.form.field_widgets['input_variable'].options) > 1
                         else 'NotebookでDataFrameを作成してから、フォームを再表示してください。')
            self._dataframe_slot.children = (widgets.HTML(f'<p>{help_text}</p>'),)
            return
        try:
            generation = self.form.model.actions[self.form.model.action]['generation']
            if generation in TABLE_ACTIONS:
                from .table_action_editor import create_table_editor
                candidates = {candidate: self.form._namespace[candidate] for candidate in self.form._dataframe_names()}
                self._dataframe_editor = create_table_editor(
                    generation, self.form._namespace[name], self._set_dataframe_operations, candidates=candidates)
            else:
                self._dataframe_editor = self._create_connector_editor(name, generation)
        except (ImportError, TypeError, ValueError, KeyError, OSError) as error:
            self._dataframe_slot.children = (widgets.HTML(f'<p role="alert">{escape(str(error))}</p>'),)
            return
        if self._join_inputs is not None:
            editor = self._dataframe_editor
            editor.options_row.children = (editor.kind,)
            right = editor.right
            right.layout.flex = '1 1 240px'
            right.layout.min_width = '0'
            self._join_inputs.children = (self.form.field_widgets['input_variable'], right)
        self._dataframe_slot.children = (self._dataframe_editor.root,)

    def _create_connector_editor(self, name, generation):
        path = self.form.model.definition['connectors'][self.form.model.connector].get('module_path')
        module = module_name_for(path)
        spec = find_spec(module)
        if spec is None or spec.origin is None or Path(spec.origin).resolve() != Path(path).resolve():
            raise ValueError('設定したデータ統合コネクタをカーネルに登録してください。')
        apply_operations = getattr(import_module(module), DATAFRAME_OPERATIONS[generation], None)
        if not callable(apply_operations):
            raise ValueError('データ統合コネクタを更新し、カーネルを再起動してください。')
        args = self.form._namespace[name], apply_operations, self._set_dataframe_operations
        if generation == COLUMN_OPERATIONS:
            from .column_editor import ColumnEditor
            return ColumnEditor(*args)
        from .data_operations_editor import DataOperationsEditor
        mode = {VALUE_OPERATIONS: 'value', ROW_OPERATIONS: 'condition'}.get(generation)
        return DataOperationsEditor(*args, mode=mode)

    def _set_dataframe_operations(self, operations):
        self.form._value_changed('operations', json.dumps(operations, ensure_ascii=False) if operations else '')

    def _close_dataframe_editor(self):
        if self._join_inputs is not None:
            self._join_inputs.children = self._join_inputs.children[:1]
        if self._dataframe_slot is not None:
            previous = self._dataframe_slot.children
            self._dataframe_slot.children = ()
            if self._dataframe_editor is not None:
                self._dataframe_editor.close()
                self._dataframe_editor = None
            else:
                for widget in previous:
                    widget.close()
