"""Notebook forms for classification, regression, and applying trained models."""
from html import escape

from ...connector_forms.analytics_codegen import build_support, _json
from ...connector_forms.analytics_controls import decode_columns, encode_columns


ALGORITHMS = {
    'fit_logistic_regression': 'ロジスティック回帰',
    'fit_linear_regression': '重回帰',
    'fit_decision_tree': '決定木',
    'fit_random_forest': 'ランダムフォレスト',
}
TASK_ALGORITHMS = {
    'classification': ('fit_logistic_regression', 'fit_decision_tree', 'fit_random_forest'),
    'regression': ('fit_linear_regression', 'fit_decision_tree', 'fit_random_forest'),
}


def _field(mode, role=None, required=False):
    return {'mode': mode, 'role': role, 'required': required}


TRAINING = {
    'features': _field('columns', 'numeric', required=True),
    'target': _field('column', 'numeric', required=True),
    'categories': _field('columns', 'categorical'),
    'interactions': _field('value'),
    'scale': _field('value'),
}
EVALUATION = {
    'group_column': _field('column', 'categorical'),
    'folds': _field('value', required=True),
    'random_state': _field('value', required=True),
    'custom_metrics': _field('json'),
    'metric_functions': _field('refs'),
}
EVALUATION_OUTPUTS = ('metrics_df', 'validation_df', 'predictions_df')
SPECS = {
    'predict': {'function': 'apply_model', 'has_data': True, 'outputs': None, 'params': {
        'model': _field('ref'), 'file_path': _field('text'), 'trusted': _field('value'),
        'group_column': _field('column', 'categorical'),
        'score_column': _field('text', required=True),
        'rank_column': _field('text', required=True),
        'threshold': _field('float', required=True),
    }},
}
for task in TASK_ALGORITHMS:
    SPECS[f'compare_{task}'] = {
        'function': 'evaluate_model_candidates', 'fixed': {'task': task},
        'has_data': True, 'outputs': None,
        'params': {
            **TRAINING, 'algorithms': _field('json', required=True),
            'model_settings': _field('json'), 'search': _field('value', required=True),
            'n_trials': _field('value', required=True), 'explore_features': _field('value'),
            **EVALUATION, 'metric': _field('text', required=True),
            'direction': _field('value', required=True),
        },
    }
    SPECS[f'train_{task}'] = {
        'function': 'train_model', 'fixed': {'task': task},
        'has_data': True, 'outputs': ('model', *EVALUATION_OUTPUTS),
        'params': {
            **TRAINING, 'algorithm': _field('value', required=True),
            'params': _field('json'), 'file_path': _field('text'), 'evaluate': _field('value'), **EVALUATION,
        },
        'optional_evaluation': {'params': EVALUATION, 'outputs': EVALUATION_OUTPUTS},
    }

GENERATION_FIELDS, BaseControls, _generate = build_support('machine_learning', SPECS)
RESET_DEFAULTS_ON_ACTION_CHANGE = ('output_variable', 'metric', 'direction')
RESET_ON_ACTION_CHANGE = ('algorithms', 'model_settings', 'params', 'file_path')


def generate(kind, values, module_path):
    action = kind.split('.', 1)[-1]
    task = SPECS.get(action, {}).get('fixed', {}).get('task')
    if action.startswith('compare_') and task:
        algorithms = decode_columns(values['algorithms'])
        if not algorithms or set(algorithms) - set(TASK_ALGORITHMS[task]):
            raise ValueError('この用途で使える学習アルゴリズムを1つ以上選んでください。')
        settings = _json(values['model_settings'])
        if not isinstance(settings, dict) or settings.keys() - set(algorithms):
            raise ValueError('候補設定には選択済みのモデルのIDを使ってください。')
        for config in settings.values():
            if not isinstance(config, dict) or config.keys() - {'params', 'parameter_space', 'sum_constraints'}:
                raise ValueError('各候補の設定には params、parameter_space、sum_constraints が使えます。')
            if any(not isinstance(config.get(key, {}), dict) for key in ('params', 'parameter_space')):
                raise ValueError('params と parameter_space はJSONオブジェクトで指定してください。')
    elif action.startswith('train_') and task and values['algorithm'] not in TASK_ALGORITHMS[task]:
        raise ValueError('この用途で使える学習アルゴリズムを選んでください。')
    elif action == 'predict':
        if bool(values['model'].strip()) == bool(values['file_path'].strip()):
            raise ValueError('学習済みモデルの変数かファイルのいずれかを指定してください。')
        if values['file_path'].strip() and not values['trusted']:
            raise ValueError('信頼できるモデルファイルのみ読み込めます。')
    return _generate(kind, values, module_path)


class form_controls(BaseControls):
    @property
    def task(self):
        return SPECS.get(self.form.model.action, {}).get('fixed', {}).get('task')

    def widget(self, name, label, value):
        if name in ('algorithm', 'algorithms'):
            options = [(ALGORITHMS[key], key) for key in TASK_ALGORITHMS[self.task]]
            if name == 'algorithm':
                return self.form._widgets.Dropdown(description=label, options=options, value=value)
            from ...connector_forms.checkbox_dropdown import CheckboxDropdown

            return CheckboxDropdown(label, ((key, text) for text, key in options), value=tuple(decode_columns(value)))
        choices = {
            'search': [('グリッド探索', 'grid'), ('ランダム探索', 'random')],
            'direction': [('値が大きいほど良い', 'maximize'), ('値が小さいほど良い', 'minimize')],
        }
        if name in choices:
            return self.form._widgets.Dropdown(description=label, options=choices[name], value=value)
        return super().widget(name, label, value)

    def rows(self):
        form = self.form
        help_text = {
            'model_settings': '既定設定のまま比較する場合は {}。決定木の深さを比較する例 '
                              '{"fit_decision_tree":{"parameter_space":{"max_depth":[2,4]}}}。'
                              ' 利用できるモデルIDは ' + '、'.join(
                                  f'{ALGORITHMS[key]}（{key}）' for key in TASK_ALGORITHMS.get(self.task, ())),
            'params': '既定値は {}。決定木の最大深さを4にする場合は {"max_depth":4}。',
            'custom_metrics': (
                '式の例 {"combined":"0.5 * f1 + 0.5 * accuracy"}。'
                ' 分類の指標名は accuracy、precision、recall、f1、auc、log_loss。'
                if self.task == 'classification' else
                '式の例 {"combined":"0.5 * mae + 0.5 * rmse"}。'
                ' 数値予測の指標名は mae、rmse、r2、mape。'
            ),
        }
        rows = []
        self.help_widgets = {}
        for row in form._field_rows(()):
            for name in help_text:
                if form.field_widgets.get(name) is not row:
                    continue
                hint = form._widgets.HTML(value=escape(help_text[name]))
                self.help_widgets[name] = hint
                form._dynamic.append(hint)
                rows.append(hint)
            rows.append(row)
        return rows

    def after_render(self):
        self._show_evaluation_fields()

    def _show_evaluation_fields(self):
        form = self.form
        if 'evaluate' not in form.field_widgets:
            return
        display = None if form.model.values['evaluate'] else 'none'
        for name in (*EVALUATION, *(f'output_{key}' for key in EVALUATION_OUTPUTS)):
            form.field_widgets[name].layout.display = display
            if name in self.help_widgets:
                self.help_widgets[name].layout.display = display

    def invalid_fields(self, fields):
        if self.form.model.values.get('evaluate') is False:
            hidden = set(EVALUATION) | {f'output_{key}' for key in EVALUATION_OUTPUTS}
            return fields - hidden
        return fields

    def value_changed(self, name, value):
        if name == 'algorithms':
            self.form.model.set_value(name, encode_columns(value))
            self.form._invalid_fields.discard(name)
        elif name == 'evaluate':
            self._show_evaluation_fields()
        else:
            super().value_changed(name, value)
