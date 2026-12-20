"""Operate the running Windows Slack desktop application."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess


class SlackDeliveryError(RuntimeError):
    """A Slack operation failed or could not be confirmed."""

    def __init__(self, message, result):
        super().__init__(message)
        self.result = result


def _windows_powershell():
    if os.name != 'nt':
        raise RuntimeError('SlackコネクタはWindowsのデスクトップ版に対応しています。')
    executable = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    if not executable.is_file():
        raise RuntimeError('Windows PowerShell 5.1が見つかりません。')
    return str(executable)


def _run_slack(request, recovery_message):
    script = Path(__file__).with_name('slack_uia.ps1')
    command = [_windows_powershell(), '-NoProfile', '-NonInteractive', '-Sta', '-File', str(script)]
    started_at = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
    try:
        process = subprocess.run(command, input=json.dumps(request).encode('ascii'), capture_output=True,
                                 timeout=75, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired as error:
        result = {'status': 'unknown', 'log': {'stage': 'timeout', 'started_at': started_at,
                                               'ended_at': datetime.now(timezone.utc).isoformat(timespec='milliseconds')}}
        raise SlackDeliveryError('Slackの処理が時間内に確定しませんでした。' + recovery_message, result) from error
    try:
        result = json.loads(process.stdout.decode('utf-8-sig'))
    except (UnicodeError, ValueError) as error:
        raise RuntimeError('Slackの画面操作結果を読み取れませんでした。' + recovery_message) from error
    if process.returncode or result.get('error'):
        raise SlackDeliveryError(result.get('error') or 'Slackの画面操作に失敗しました。', result)
    return result


def set_markup_formatting(enabled):
    """Set the Slack desktop markup preference and return the verified value."""
    if not isinstance(enabled, bool):
        raise ValueError('マークアップ設定は True または False で指定してください。')
    result = _run_slack({'operation': 'set_markup_formatting', 'enabled': enabled},
                        'Slackの詳細設定でマークアップの値を確認してください。')
    if result.get('status') != 'configured' or result.get('enabled') is not enabled:
        raise SlackDeliveryError('Slackのマークアップ設定が指定値と一致しません。', result)
    return result


def send_message(workspace, channel, message, *, scheduled_at=None, reuse_matching_draft=False):
    """Submit one message, optionally resuming an identical draft after a pre-confirmation failure."""
    if not isinstance(workspace, str) or not workspace.strip() or any(c in workspace for c in '\r\n\0'):
        raise ValueError('ワークスペース名を入力してください。')
    if not isinstance(channel, str) or not re.fullmatch(r'#?[\w-]+', channel.strip()):
        raise ValueError('送信先はチャンネル名で指定してください。')
    if not isinstance(message, str) or not message.strip() or '\0' in message:
        raise ValueError('メッセージ本文を入力してください。')
    if not isinstance(reuse_matching_draft, bool) or (reuse_matching_draft and scheduled_at is None):
        raise ValueError('下書きの再使用は予約送信でのみ指定できます。')
    if scheduled_at is not None:
        try:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}', scheduled_at):
                raise ValueError
            datetime.strptime(scheduled_at, '%Y-%m-%d %H:%M')
        except (TypeError, ValueError) as error:
            raise ValueError('送信日時は YYYY-MM-DD HH:MM で入力してください。') from error
    request = {
        'workspace': workspace.strip(), 'channel': channel.strip().removeprefix('#'),
        'message': message, 'scheduled_at': scheduled_at,
    }
    if reuse_matching_draft:
        request['reuse_matching_draft'] = True
    result = _run_slack(request, 'Slackの送信済み・予約済み一覧を確認してください。')
    expected_status = 'scheduled' if scheduled_at is not None else 'submitted'
    if result.get('status') != expected_status or (scheduled_at is not None and not (result.get('log') or {}).get('verified_at')):
        raise SlackDeliveryError('Slackから操作結果を確認できませんでした。送信済み・予約済みを確認してください。', result)
    return dict(workspace=request['workspace'], channel='#' + request['channel'], scheduled_at=scheduled_at, **result)
