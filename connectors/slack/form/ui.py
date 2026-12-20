"""Save and apply Slack destination defaults in the Notebook form."""

import json
import re

from ...connector_forms.controls import FormControls
from ...core.connector_config import _atomic_write, _settings_path
from ...core.workspace_paths import _read_settings


_DESTINATION = ('workspace', 'channel')


def _kernel_defaults_path():
    settings = _settings_path()
    return settings.with_name(f'{settings.stem}-slack-defaults.json')


def _send_defaults(settings):
    actions = settings.setdefault('actions', {})
    if not isinstance(actions, dict):
        raise ValueError('Slackのアクション設定を確認してください。')
    defaults = actions.setdefault('send_message', {})
    if not isinstance(defaults, dict):
        raise ValueError('Slackの送信設定を確認してください。')
    return defaults


class SlackControls(FormControls):
    def __init__(self, form):
        super().__init__(form)
        model = form.model
        self.setting_defaults = model.action == 'set_defaults' and 'default_workspace' in model.fields
        if not self.setting_defaults and (model.generation != 'slack.send_message' or model.workspace is not None):
            return
        workspace = model.workspace
        try:
            defaults = (workspace.form_defaults('slack', 'send_message') if workspace is not None
                        else _send_defaults(_read_settings(_kernel_defaults_path())))
        except (OSError, ValueError):
            return
        for key in _DESTINATION:
            field = f'default_{key}' if self.setting_defaults else key
            value = defaults.get(key, '')
            if isinstance(value, str) and not model.values[field]:
                model.set_value(field, value)

    def rows(self):
        if self.setting_defaults:
            widgets = self.form._widgets
            self.save_button = widgets.Button(description='既定値を保存', layout=widgets.Layout(width='auto'))
            self.save_button.on_click(self._save)
            self.form._dynamic.append(self.save_button)
        return super().rows()

    def action_buttons(self):
        if self.setting_defaults:
            return (self.save_button,)
        return None

    def _save(self, _):
        form = self.form
        workspace, channel = (form.model.values[f'default_{key}'].strip() for key in _DESTINATION)
        if any(char in workspace for char in '\r\n\0'):
            form.message.value = 'ワークスペース名は1行で入力してください。'
            return
        if channel and not re.fullmatch(r'#?[\w-]+', channel):
            form.message.value = 'チャンネル名を入力してください。例 #daily'
            return
        try:
            scope = form.model.workspace
            if scope is None:
                path = _kernel_defaults_path()
                settings = _read_settings(path)
            else:
                path = scope.connector_settings_path('slack')
                settings = scope.connector_settings('slack', scope.root)
            _send_defaults(settings).update(workspace=workspace, channel=channel)
            _atomic_write(path, json.dumps(settings, ensure_ascii=False, indent=2) + '\n')
        except (OSError, ValueError):
            form.message.value = 'Slackの既定値を保存できません。設定ファイルと書き込み権限を確認してください。'
            return
        form.message.value = 'Slackの既定値を保存しました。'
