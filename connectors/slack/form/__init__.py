"""Form support for Slack actions."""

import ast

from ...connector_codegen import module_name_for, render_call


GENERATION_FIELDS = {
    'slack.send_message': {'workspace', 'channel', 'message', 'mode', 'scheduled_at'},
    'slack.set_markup_formatting': {'markup'},
}


def form_controls(form):
    from .ui import SlackControls

    return SlackControls(form)


def generate(kind, values, module_path):
    if kind == 'slack.set_markup_formatting':
        setting = values['markup']
        if setting not in ('有効', '無効'):
            raise ValueError('マークアップ設定を選んでください。')
        arguments = [ast.keyword(arg='enabled', value=ast.Constant(setting == '有効'))]
        return render_call(module_name_for(module_path), 'set_markup_formatting', arguments, 'result', reading=True)

    parameters = {key: values[key] for key in ('workspace', 'channel', 'message')}
    if values['mode'] == '日時を指定':
        if not values['scheduled_at'].strip():
            raise ValueError('送信日時を入力してください。')
        parameters['scheduled_at'] = values['scheduled_at']
    elif values['mode'] != '今すぐ送信':
        raise ValueError('送信方法を選んでください。')
    arguments = [ast.keyword(arg=key, value=ast.Constant(value)) for key, value in parameters.items()]
    return render_call(module_name_for(module_path), 'send_message', arguments, 'result', reading=True,
                       multiline_variables=('message',))
