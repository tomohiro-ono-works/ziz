param([switch]$DefineOnly)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms, Microsoft.VisualBasic

function Get-Element($Root, [string[]]$Names, [string[]]$Roles) {
    $matches = @(
        foreach ($label in $Names) {
            $condition = New-Object System.Windows.Automation.PropertyCondition(
                [System.Windows.Automation.AutomationElement]::NameProperty, $label)
            foreach ($element in $Root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $condition)) {
                if ($element.Current.IsEnabled -and !$element.Current.IsOffscreen -and
                    $element.Current.ControlType.ProgrammaticName -in $Roles) { $element }
            }
        }
    )
    if ($matches.Count -eq 1) { return $matches[0] }
    if ($matches.Count -gt 1) { throw 'Slackの画面で操作先を一意に特定できません。' }
}

function Wait-For([scriptblock]$Check, [string]$Missing) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        try {
            $found = & $Check
            if ($found) { return $found }
        } catch {
            if ($_.Exception.GetBaseException() -isnot [System.Windows.Automation.ElementNotAvailableException]) { throw }
        }
        Start-Sleep -Milliseconds 150
    } while ($timer.Elapsed.TotalSeconds -lt 4)
    throw $Missing
}

function Get-Window($Process) {
    $Process.Refresh()
    if ($Process.HasExited -or $Process.MainWindowHandle -eq 0) { throw 'Slackウィンドウが閉じています。' }
    return [System.Windows.Automation.AutomationElement]::FromHandle($Process.MainWindowHandle)
}

function Assert-Foreground($Window) {
    $element = [System.Windows.Automation.AutomationElement]::FocusedElement
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    while ($element) {
        if ($element.Equals($Window)) { return }
        $element = $walker.GetParent($element)
    }
    throw 'Slackへのフォーカスを確認できません。Slackを前面に出して再実行してください。'
}

function Invoke-Uia($Element, [switch]$AllowSelection, [switch]$AllowExpand) {
    $pattern = $null
    if ($Element.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pattern)) {
        $pattern.Invoke()
    } elseif ($AllowSelection -and $Element.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$pattern)) {
        $pattern.Select()
    } elseif ($AllowExpand -and $Element.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern, [ref]$pattern)) {
        $pattern.Expand()
    } else {
        throw 'Slackの操作対象をUI Automationで選択・実行できません。'
    }
}

function Get-Text($Element) {
    $pattern = $null
    if ($Element.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) {
        return [string]$pattern.Current.Value
    }
    if ($Element.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$pattern)) {
        return [string]$pattern.DocumentRange.GetText(-1)
    }
    throw 'Slackの入力欄の内容を確認できません。'
}

function Set-Text($Window, $Element, [string]$Text) {
    Assert-Foreground $Window
    $pattern = $null
    if ($Element.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern) -and
        !$pattern.Current.IsReadOnly) {
        $pattern.SetValue($Text)
    } else {
        $Element.SetFocus()
        Assert-Foreground $Window
        if (!$Element.Equals([System.Windows.Automation.AutomationElement]::FocusedElement)) {
            throw 'Slackの入力欄にフォーカスできません。'
        }
        $clipboard = [System.Windows.Forms.Clipboard]
        $old = $clipboard::GetDataObject()
        $clipboard::SetText($Text)
        try {
            [System.Windows.Forms.SendKeys]::SendWait('^v')
            [void](Wait-For {
                (Get-Text $Element).Replace("`r`n", "`n").TrimEnd([char]10) -ceq $Text.Replace("`r`n", "`n").TrimEnd([char]10)
            } 'Slackの入力内容を確認できません。')
        } finally {
            if ($clipboard::GetText() -ceq $Text) {
                if ($null -ne $old) { $clipboard::SetDataObject($old, $true) } else { $clipboard::Clear() }
            }
        }
    }
}

function Has-Workspace($Process, [string]$Workspace) {
    $Process.Refresh()
    $suffix = [regex]::Escape($Workspace)
    return $Process.MainWindowTitle -match "(?:^|\s-\s)$suffix\s-\sSlack$"
}

function Has-Channel($Process, [string]$Workspace, [string]$Channel) {
    $Process.Refresh()
    $name = [regex]::Escape($Channel)
    $team = [regex]::Escape($Workspace)
    return $Process.MainWindowTitle -match "^#?$name(?:\s*\([^)]*\)|\s*（[^）]*）)?\s-\s$team\s-\sSlack$"
}

function Get-QuickSearch($Window) {
    $names = @('Jump to a conversation', 'Search', 'Query', '会話に移動', '検索', 'クエリ')
    $roles = @('ControlType.Edit', 'ControlType.ComboBox')
    $focused = [System.Windows.Automation.AutomationElement]::FocusedElement
    if ($focused -and $focused.Current.Name -in $names -and $focused.Current.ControlType.ProgrammaticName -in $roles) {
        Assert-Foreground $Window
        return $focused
    }
    return Get-Element $Window $names $roles
}

function Set-Workspace($Process, $Window, $Request) {
    if (!(Has-Workspace $Process $Request.workspace)) {
        $switch = Get-Element $Window @($Request.workspace) @('ControlType.Button', 'ControlType.ListItem', 'ControlType.TabItem')
        if (!$switch) { throw '指定されたSlackワークスペースを確認できません。' }
        Invoke-Uia $switch -AllowSelection
        [void](Wait-For { Has-Workspace $Process $Request.workspace } 'Slackのワークスペース切替を確認できません。')
    }
}

function Set-Destination($Process, $Window, $Request) {
    Set-Workspace $Process $Window $Request
    if (Has-Channel $Process $Request.workspace $Request.channel) {
        if (Get-QuickSearch $Window) {
            Assert-Foreground $Window
            [System.Windows.Forms.SendKeys]::SendWait('{ESC}')
        }
        return
    }
    Assert-Foreground $Window
    $search = Get-QuickSearch $Window
    if (!$search) {
        $button = Find-Visible $Window ([System.Windows.Automation.ControlType]::Button) '^(検索|Search)(?:[：:].*)?$'
        if ($button) { Invoke-Uia $button } else { [System.Windows.Forms.SendKeys]::SendWait('^k') }
        $search = Wait-For { Get-QuickSearch $Window } 'Slackの会話検索欄を確認できません。'
    }
    $label = '#' + $Request.channel
    Set-Text $Window $search $label
    $hit = Wait-For {
        Get-Element $Window @($label, $Request.channel, "$($Request.channel) (プライベート)", "$($Request.channel) (Private)", "$($Request.channel) (プライベート、下書きメッセージあり)") @('ControlType.ListItem', 'ControlType.MenuItem')
    } '指定されたSlackチャンネルを会話検索で確認できません。'
    Invoke-Uia $hit -AllowSelection
    [void](Wait-For { Has-Channel $Process $Request.workspace $Request.channel } '移動先のSlackチャンネルを確認できません。')
}

function Get-ScheduleDialog($Window) {
    $condition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Window)
    $dialogs = @($Window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $condition) | Where-Object {
        !$_.Current.IsOffscreen -and $_.Current.Name -match '^(送信日時を設定する|Schedule (?:a )?message)(?:\s|$)'
    })
    if ($dialogs.Count -eq 1) { return $dialogs[0] }
    if ($dialogs.Count -gt 1) { throw 'Slackの予約日時画面を一意に特定できません。' }
}

function Invoke-SlackNavigation($Window, [scriptblock]$Move, [string]$ExpectedScreen) {
    try {
        & $Move
    } catch {
        $script:deliveryLog.expected_screen = $ExpectedScreen
        $script:deliveryLog.observed_screen = 'unidentified'
        if (Get-ScheduleDialog $Window) {
            $script:deliveryLog.observed_screen = 'schedule_dialog'
            throw 'Slackの予約画面が開いているため移動できません。予約画面を閉じてください。'
        }
        throw
    }
}


function Get-Timestamp { [DateTimeOffset]::Now.ToString('o') }

function Find-Visible($Root, $Type, [string]$NamePattern) {
    $condition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty, $Type)
    $matches = @($Root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $condition) | Where-Object {
        $_.Current.IsEnabled -and !$_.Current.IsOffscreen -and $_.Current.Name -match $NamePattern
    })
    if ($matches.Count -eq 1) { return $matches[0] }
}

function Focus-Uia($Element) {
    $Element.SetFocus()
    [void](Wait-For { $Element.Equals([System.Windows.Automation.AutomationElement]::FocusedElement) } 'Slackの操作対象にフォーカスできません。')
}

function Select-SlackTab($Window, $Tab, [string]$Missing) {
    $selected = $Tab.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern)
    if (!$selected.Current.IsSelected) {
        Assert-Foreground $Window
        $selected.Select()
    }
    [void](Wait-For { $selected.Current.IsSelected } $Missing)
}

function Open-SlackTreeItem($Window, $Item) {
    Focus-Uia $Item
    Assert-Foreground $Window
    [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
}

function Get-ScheduledList($Window) {
    $tabNames = @('下書きのサブビュータイプ')
    $tabRole = @('ControlType.Tab')
    $tabs = Get-Element $Window $tabNames $tabRole
    if (!$tabs) {
        $slackHomeTab = Wait-For {
            Find-Visible $Window ([System.Windows.Automation.ControlType]::TabItem) '^ホーム$'
        } 'Slackのホームタブが見つかりません。'
        Select-SlackTab $Window $slackHomeTab 'Slackのホームに切り替えられません。'
        $nav = Wait-For {
            Find-Visible $Window ([System.Windows.Automation.ControlType]::TreeItem) '^(下書き[＆&]送信済み)(?:\s+\d+)*$'
        } 'Slackのホームで下書き＆送信済みを確認できません。'
        Open-SlackTreeItem $Window $nav
        $tabs = Wait-For { Get-Element $Window $tabNames $tabRole } 'Slackの予約一覧のタブを確認できません。'
    }
    $tab = Wait-For {
        Find-Visible $tabs ([System.Windows.Automation.ControlType]::TabItem) '^スケジュール済み(?:\s+\d+)*$'
    } 'Slackのスケジュール済みタブを確認できません。'
    Select-SlackTab $Window $tab 'Slackのスケジュール済みタブに切り替えられません。'
}

function Get-SlackNow {
    [TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([datetime]::UtcNow, 'Tokyo Standard Time')
}

function Get-ScheduledRowTime([string]$Name, $Request, [datetime]$Today, [ref]$BodyVerification) {
    $culture = [Globalization.CultureInfo]::InvariantCulture
    $body = ($Request.message -replace '\s+', ' ').Trim()
    $pattern = '^#?' + [regex]::Escape($Request.channel) +
        '\s*(?<date>今日|明日|(?:\d{4}年)?\d{1,2}月\d{1,2}日)\s*の\s*(?<time>\d{1,2}:\d{2})\s*に送信する\s*' +
        '(?<body>.*)$'
    $row = [regex]::Match(($Name -replace '\s+', ' ').Trim(), $pattern)
    if (!$row.Success) { return }
    $preview = $row.Groups['body'].Value
    $verification = 'exact'
    if ($preview -cne $body) {
        if (!$preview.EndsWith('…') -or $preview.Length -lt 2) { return }
        $prefix = $preview.Substring(0, $preview.Length - 1).TrimEnd()
        $lines = @($Request.message -split '\r?\n' | Where-Object { $_.Trim() })
        if (!$lines.Count -or !$prefix) { return }
        $heading = ($lines[0].Trim() -replace '\s+', ' ') -creplace '^(?<marker>\*{1,2}|_{1,2}|~|\x60)(.+?)\k<marker>$', '$1'
        if (!$heading.StartsWith($prefix, [StringComparison]::Ordinal) -or
            ($lines.Count -eq 1 -and $prefix.Length -eq $heading.Length)) { return }
        $verification = 'preview'
    }
    $dateLabel = $row.Groups['date'].Value
    $date = [datetime]::MinValue
    if ($dateLabel -eq '今日') {
        $date = $Today.Date
    } elseif ($dateLabel -eq '明日') {
        $date = $Today.Date.AddDays(1)
    } else {
        if (!$dateLabel.Contains('年')) { $dateLabel = "$($Today.Year)年$dateLabel" }
        if (![datetime]::TryParseExact($dateLabel, 'yyyy年M月d日', $culture, [Globalization.DateTimeStyles]::None, [ref]$date)) { return }
    }
    $time = [datetime]::MinValue
    if (![datetime]::TryParseExact($row.Groups['time'].Value, 'H:mm', $culture, [Globalization.DateTimeStyles]::None, [ref]$time)) { return }
    $scheduledAt = $date.Add($time.TimeOfDay).ToString('yyyy-MM-dd HH:mm', $culture)
    if ($verification -eq 'preview' -and $scheduledAt -cne $Request.scheduled_at) { return }
    if ($BodyVerification) { $BodyVerification.Value = $verification }
    return $scheduledAt
}

function Get-ScheduledSnapshot($Window, $Request) {
    $tab = Find-Visible $Window ([System.Windows.Automation.ControlType]::TabItem) '^スケジュール済み(?:\s+\d+)*$'
    if (!$tab -or !$tab.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Current.IsSelected) { return }
    $name = $tab.Current.Name
    $reportedCount = 0
    if ($name -match '\s+(\d+)$') { $reportedCount = [int]$Matches[1] }
    $list = Get-Element $Window @('送信日時を設定したメッセージ') @('ControlType.List')
    $rows = @()
    $condition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::ListItem)
    if ($list) { $rows = @($list.FindAll([System.Windows.Automation.TreeScope]::Children, $condition)) }
    if ($rows.Count -lt $reportedCount -or $tab.Current.Name -cne $name) { return }
    $channelName = [System.Windows.Automation.AutomationElement]::NameProperty
    $channel = [System.Windows.Automation.OrCondition]::new(
        [System.Windows.Automation.PropertyCondition]::new($channelName, $Request.channel),
        [System.Windows.Automation.PropertyCondition]::new($channelName, ('#' + $Request.channel)))
    $channelButton = [System.Windows.Automation.AndCondition]::new(
        [System.Windows.Automation.PropertyCondition]::new(
            [System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button),
        $channel)
    $today = (Get-SlackNow).Date
    $previewTimes = [System.Collections.Generic.List[string]]::new()
    $times = @(foreach ($row in $rows) {
        if ($row.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $channelButton)) {
            $evidence = $null
            $time = Get-ScheduledRowTime $row.Current.Name $Request $today ([ref]$evidence)
            if ($time) {
                if ($evidence -eq 'preview') { $previewTimes.Add($time) }
                $time
            }
        }
    })
    return @{times = $times; preview_times = $previewTimes}
}

function Get-NewScheduledTimes([string[]]$BeforeTimes, [string[]]$AfterTimes) {
    $remaining = @{}
    foreach ($time in $BeforeTimes) { $remaining[$time] = [int]$remaining[$time] + 1 }
    foreach ($time in $AfterTimes) {
        if ($remaining[$time] -gt 0) { $remaining[$time]-- } else { $time }
    }
}

function Confirm-Scheduled($Process, $Window, $Request, [string[]]$BeforeTimes) {
    $observed = @{new_times = @()}
    for ($i = 0; $i -lt 2; $i++) {
        $observed.new_times = @()
        try {
            [void](Wait-For { !(Get-ScheduleDialog $Window) } '予約確定後にSlackの予約画面が閉じません。')
            if (!(Has-Workspace $Process $Request.workspace)) { throw '照合するSlackワークスペースが指定と一致しません。' }
            Get-ScheduledList $Window
            [void](Wait-For {
                if (!(Has-Workspace $Process $Request.workspace)) { throw '照合中にSlackワークスペースが変わりました。' }
                $snapshot = Get-ScheduledSnapshot $Window $Request
                if (!$snapshot) { $observed.new_times = @(); return }
                $observed.new_times = @(Get-NewScheduledTimes $BeforeTimes $snapshot.times)
                if ($observed.new_times.Count -eq 1 -and $observed.new_times[0] -ceq $Request.scheduled_at) {
                    $script:deliveryLog.body_verification = if ($Request.scheduled_at -cin $snapshot.preview_times) { 'preview' } else { 'exact' }
                    return $true
                }
            } '予約一覧で指定の宛先・日時・本文を確認できません。')
            return
        } catch {
            if ($i -eq 1) {
                if ($observed.new_times.Count -eq 1 -and $observed.new_times[0] -cne $Request.scheduled_at) {
                    $script:deliveryLog.actual_scheduled_at = $observed.new_times[0]
                    throw "指定と異なる日時で登録された予約を確認しました（指定: $($Request.scheduled_at)、実際: $($observed.new_times[0])）。"
                }
                throw
            }
        }
    }
}


function Initialize-SlackKeyboard {
    if ('ZizSlackKeyboard' -as [type]) { return }
    Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;

public static class ZizSlackKeyboard {
    [StructLayout(LayoutKind.Sequential)]
    private struct KeyboardInput {
        public ushort Key, Scan;
        public uint Flags, Time;
        public UIntPtr Extra;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct MouseInput {
        public int X, Y;
        public uint Data, Flags, Time;
        public UIntPtr Extra;
    }

    [StructLayout(LayoutKind.Explicit)]
    private struct InputData {
        [FieldOffset(0)] public KeyboardInput Keyboard;
        [FieldOffset(0)] public MouseInput Mouse;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Input {
        public uint Type;
        public InputData Data;
    }

    [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr window, IntPtr process);
    [DllImport("user32.dll")] private static extern IntPtr GetKeyboardLayout(uint thread);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern short VkKeyScanEx(char character, IntPtr layout);
    [DllImport("user32.dll", SetLastError = true)]
    private static extern uint SendInput(uint count, Input[] inputs, int size);

    private static Input Key(ushort code, bool release) {
        return new Input { Type = 1, Data = new InputData {
            Keyboard = new KeyboardInput { Key = code, Flags = release ? 2u : 0u }
        }};
    }

    public static void Chord(IntPtr window, ushort key, int modifiers) {
        if (GetForegroundWindow() != window)
            throw new InvalidOperationException("Slack lost foreground before key input.");
        ushort[] keys = { 0x10, 0x11, 0x12 };
        var inputs = new System.Collections.Generic.List<Input>();
        for (int i = 0; i < keys.Length; i++)
            if ((modifiers & (1 << i)) != 0) inputs.Add(Key(keys[i], false));
        inputs.Add(Key(key, false));
        inputs.Add(Key(key, true));
        for (int i = keys.Length - 1; i >= 0; i--)
            if ((modifiers & (1 << i)) != 0) inputs.Add(Key(keys[i], true));
        if (SendInput((uint)inputs.Count, inputs.ToArray(), Marshal.SizeOf(typeof(Input))) != inputs.Count)
            throw new Win32Exception(Marshal.GetLastWin32Error(), "Slack key input failed.");
    }

    public static void Character(IntPtr window, char character) {
        var layout = GetKeyboardLayout(GetWindowThreadProcessId(window, IntPtr.Zero));
        short key = VkKeyScanEx(character, layout);
        if (key == -1 || (key >> 8) > 7) throw new InvalidOperationException("Unsupported keyboard layout for Slack time input.");
        Chord(window, (ushort)(key & 255), key >> 8);
    }
}
'@
}

function Find-ScheduleTimeOption($Dialog, $Element, [IntPtr]$Handle, [string]$Time) {
    $expansion = $null
    if ($Time -notmatch ':(00|15|30|45)$' -or
        !$Element.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern, [ref]$expansion)) { return }
    $expanded = [System.Windows.Automation.ExpandCollapseState]::Expanded
    if ($expansion.Current.ExpandCollapseState -ne $expanded) {
        [ZizSlackKeyboard]::Chord($Handle, 0x28, 0)
        [void](Wait-For { $expansion.Current.ExpandCollapseState -eq $expanded } 'Slackの時刻候補を開けません。')
    }
    $names = @($Time)
    if ($Time.StartsWith('0')) { $names += $Time.Substring(1) }
    $option = Get-Element $Dialog $names @('ControlType.ListItem')
    if ($option) {
        $patterns = $option.GetSupportedPatterns()
        if ([System.Windows.Automation.InvokePattern]::Pattern -in $patterns -or
            [System.Windows.Automation.SelectionItemPattern]::Pattern -in $patterns) { return $option }
    }
    [ZizSlackKeyboard]::Chord($Handle, 0x1b, 0)
    [void](Wait-For { $expansion.Current.ExpandCollapseState -ne $expanded } 'Slackの時刻候補を閉じられません。')
    Focus-Uia $Element
}

function Set-ScheduleTime($Window, $Dialog, $Element, [string]$Time) {
    Initialize-SlackKeyboard
    Focus-Uia $Element
    Assert-Foreground $Window
    $handle = [IntPtr]$Window.Current.NativeWindowHandle
    $trace = $script:deliveryLog.time_input
    $trace.method = 'option_lookup'
    $option = Find-ScheduleTimeOption $Dialog $Element $handle $Time
    if ($option) {
        $trace.method = 'option'
        Assert-Foreground $Window
        Invoke-Uia $option -AllowSelection
    } else {
        $trace.method = 'keyboard'
        [ZizSlackKeyboard]::Chord($handle, 0x41, 2)
        foreach ($character in $Time.ToCharArray()) {
            [ZizSlackKeyboard]::Character($handle, $character)
            Start-Sleep -Milliseconds 100
        }
    }
    [void](Wait-For {
        $trace.after_input = Get-Text $Element
        $trace.after_input.Trim().PadLeft(5, '0') -ceq $Time
    } 'Slackの予約時刻が入力欄に反映されません。')
    [ZizSlackKeyboard]::Chord($handle, 0x09, 0)
    [void](Wait-For { !(($Element).Equals([System.Windows.Automation.AutomationElement]::FocusedElement)) } 'Slackの予約時刻入力を確定できません。')
}

function Close-ScheduleDialog($Window, $OwnedDialog) {
    $dialog = Get-ScheduleDialog $Window
    if ($dialog) {
        if (!$dialog.Equals($OwnedDialog)) {
            throw '表示中の予約画面を今回開いた画面と照合できません。'
        }
        Assert-Foreground $Window
        $cancel = Get-Element $dialog @('キャンセル', 'Cancel') @('ControlType.Button')
        if (!$cancel) { throw 'Slackの予約画面のキャンセルボタンを確認できません。' }
        Invoke-Uia $cancel
        [void](Wait-For { !(Get-ScheduleDialog $Window) } 'Slackの予約画面を閉じられません。')
        return $true
    }
    return $false
}

function Restore-ScheduleDialog($Process, $Window, $Request) {
    if (!$script:openingScheduleDialog -and !$script:ownedScheduleDialog) { return }
    try {
        $dialog = $script:ownedScheduleDialog
        if (!$dialog) {
            $missing = 'Slackの予約画面が確認できません。'
            try { $dialog = Wait-For { Get-ScheduleDialog $Window } $missing } catch {
                if ($_.Exception.Message -ne $missing) { throw }
            }
            if ($dialog -and !(Has-Channel $Process $Request.workspace $Request.channel)) {
                throw '送信先が変わったため、表示中の予約画面の所有を確認できません。'
            }
        }
        $script:deliveryLog.cleanup_status = if ($dialog -and (Close-ScheduleDialog $Window $dialog)) { 'closed' } else { 'not_visible' }
    } catch {
        $script:deliveryLog.cleanup_status = 'blocked'
        $script:deliveryLog.cleanup_error = $_.Exception.Message
    }
}

function Submit-Scheduled($Process, $Window, $Request, $Editor) {
    $buttonRole = @('ControlType.Button', 'ControlType.MenuItem')
    $editRole = @('ControlType.Edit', 'ControlType.ComboBox')
    $toggle = Wait-For {
        Get-Element $Window @('Schedule for later', 'Schedule message', '後で送信', '送信日時を指定', 'メッセージを予約送信', '後日送信するように送信日時を設定する') $buttonRole
    } 'Slackの予約送信ボタンを確認できません。'
    Invoke-Uia $toggle -AllowExpand
    $custom = Wait-For { Get-Element $Window @('Custom time', 'Custom date and time', 'カスタム時間', 'カスタム日時', '日時を指定') $buttonRole } 'Slackの日時指定メニューを確認できません。'
    if (Get-ScheduleDialog $Window) { throw 'Slackで別の予約画面が開いています。' }
    Assert-Foreground $Window
    if (!(Has-Channel $Process $Request.workspace $Request.channel)) { throw 'Slackの予約送信先が一致しません。' }
    $script:openingScheduleDialog = $true
    Invoke-Uia $custom
    $dialog = Wait-For { Get-ScheduleDialog $Window } 'Slackの予約日時画面を確認できません。'
    $script:ownedScheduleDialog = $dialog
    $script:openingScheduleDialog = $false
    $date = Wait-For { Get-Element $dialog @('Date', '日付') $editRole } 'Slackの予約日付欄を確認できません。'
    $time = Wait-For { Get-Element $dialog @('Time', '時刻', '時間', '送信日時を設定する 時間') $editRole } 'Slackの予約時刻欄を確認できません。'
    $parsed = [datetime]::ParseExact($Request.scheduled_at, 'yyyy-MM-dd HH:mm', [Globalization.CultureInfo]::InvariantCulture)
    $culture = if ($date.Current.Name -eq '日付') { [Globalization.CultureInfo]::GetCultureInfo('ja-JP') } else { [Globalization.CultureInfo]::CurrentCulture }
    Assert-ScheduleTimeZone $dialog
    if (!(Test-ScheduleValue (Get-Text $date) $parsed $culture)) {
        Set-Text $Window $date $parsed.ToString('d', $culture)
        Focus-Uia $time
    }
    $trace = [ordered]@{
        method = 'unchanged'; requested = $parsed.ToString('HH:mm'); before = Get-Text $time
        after_input = $null; after_blur = $null
    }
    $script:deliveryLog.time_input = $trace
    if (Test-ScheduleValue $trace.before $parsed $culture -Time) {
        $trace.after_input = $trace.before
    } else {
        Set-ScheduleTime $Window $dialog $time $trace.requested
    }
    [void](Wait-For {
        $trace.after_blur = Get-Text $time
        (Test-ScheduleValue (Get-Text $date) $parsed $culture) -and (Test-ScheduleValue $trace.after_blur $parsed $culture -Time)
    } 'Slackの予約画面の日時が指定値と一致しません。')
    $confirm = Wait-For {
        Get-Element $dialog @('Schedule Message', '予約送信', 'メッセージを予約する', '送信日時を設定する') @('ControlType.Button')
    } 'Slackの予約確定ボタンを確認できません。'
    Assert-Foreground $Window
    if (!(Has-Channel $Process $Request.workspace $Request.channel)) { throw 'Slackの予約送信先が一致しません。' }
    if ((Get-Text $Editor).Replace("`r`n", "`n").TrimEnd([char]10) -cne $Request.message.Replace("`r`n", "`n").TrimEnd([char]10)) {
        throw 'Slackの本文が変わりました。'
    }
    if ($parsed -le (Get-SlackNow)) { throw '指定したSlackの予約日時を過ぎています。' }
    $trace.after_blur = Get-Text $time
    if (!(Test-ScheduleValue (Get-Text $date) $parsed $culture) -or !(Test-ScheduleValue $trace.after_blur $parsed $culture -Time)) {
        throw 'Slackの予約画面の日時が確定前に変わりました。'
    }
    $script:deliveryLog.confirmation_attempted_at = Get-Timestamp
    $script:submissionAttempted = $true
    Invoke-Uia $confirm
    $script:deliveryLog.confirmed_at = Get-Timestamp
}

function Assert-ScheduleTimeZone($Dialog) {
    if ($Dialog.Current.Name -notmatch '東京|Tokyo') {
        throw 'Slackの予約画面に日本時間（東京）が表示されていません。'
    }
}

function Test-ScheduleValue([string]$Value, [datetime]$Expected, $Culture, [switch]$Time) {
    $value = $Value.Trim()
    if (!$Time -and $value -eq '今日') { return $Expected.Date -eq (Get-SlackNow).Date }
    if (!$Time -and $value -eq '明日') { return $Expected.Date -eq (Get-SlackNow).Date.AddDays(1) }
    $actual = [datetime]::MinValue
    if (![datetime]::TryParse($value, $Culture, [Globalization.DateTimeStyles]::None, [ref]$actual)) { return $false }
    if ($Time) { return $actual.TimeOfDay -eq $Expected.TimeOfDay }
    return $actual.Date -eq $Expected.Date
}

function Get-ActiveSlackWindow {
    $processes = @(Get-Process -Name slack -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 })
    if ($processes.Count -ne 1) { throw 'ログイン済みのSlackデスクトップで、操作するウィンドウを1つ開いてください。' }
    $process = $processes[0]
    [Microsoft.VisualBasic.Interaction]::AppActivate($process.Id)
    $window = Get-Window $process
    [void](Wait-For { try { Assert-Foreground $window; $true } catch {} } 'Slackへのフォーカスを確認できません。')
    return @{process = $process; window = $window}
}

function Get-SlackPreferences($Window) {
    Get-Element $Window @('環境設定', 'Preferences') @('ControlType.Window')
}

function Get-MarkupToggle($Settings) {
    $box = Find-Visible $Settings ([System.Windows.Automation.ControlType]::CheckBox) '^(マークアップでメッセージを書式設定する|Format messages with markup)(?:\s|$)'
    if ($box) { return $box.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern) }
}

function Set-MarkupCheckbox($Window, $Settings, [bool]$Enabled) {
    $target = if ($Enabled) { [System.Windows.Automation.ToggleState]::On } else { [System.Windows.Automation.ToggleState]::Off }
    $toggle = Wait-For { Get-MarkupToggle $Settings } 'Slackのマークアップ設定を確認できません。'
    $current = $toggle.Current.ToggleState
    if ($current -eq [System.Windows.Automation.ToggleState]::Indeterminate) {
        throw 'Slackのマークアップ設定の現在値を確認できません。'
    }
    $changed = $current -ne $target
    if ($changed) {
        Assert-Foreground $Window
        $toggle.Toggle()
        [void](Wait-For {
            $observed = Get-MarkupToggle $Settings
            $observed -and $observed.Current.ToggleState -eq $target
        } 'Slackのマークアップ設定が指定値に変わりませんでした。')
    }
    return @{status = 'configured'; enabled = $Enabled; changed = $changed}
}

function Invoke-SlackMarkupSetting($Request) {
    if ($Request.enabled -isnot [bool]) { throw 'マークアップ設定には真偽値を指定してください。' }
    $window = (Get-ActiveSlackWindow).window
    $script:deliveryLog.stage = 'preferences'
    $settings = Get-SlackPreferences $window
    $openedHere = !$settings
    if ($openedHere) {
        if (Get-ScheduleDialog $window) { throw 'Slackの予約画面を閉じてから環境設定を変更してください。' }
        Initialize-SlackKeyboard
        [ZizSlackKeyboard]::Chord([IntPtr]$window.Current.NativeWindowHandle, 0xbc, 2)
        $settings = Wait-For { Get-SlackPreferences $window } 'Slackの環境設定を開けません。'
    }
    try {
        $advanced = Wait-For { Get-Element $settings @('詳細設定', 'Advanced') @('ControlType.TabItem') } 'Slackの詳細設定を確認できません。'
        Select-SlackTab $window $advanced 'Slackの詳細設定に移動できません。'
        $script:deliveryLog.stage = 'markup_setting'
        Set-MarkupCheckbox $window $settings $Request.enabled
    } finally {
        if ($openedHere) {
            try {
                $visible = Get-SlackPreferences $window
                if ($visible) {
                    if (!$visible.Equals($settings)) { throw '開いた環境設定画面を特定できません。' }
                    Assert-Foreground $window
                    $close = Get-Element $settings @('閉じる', 'Close') @('ControlType.Button')
                    if (!$close) { throw 'Slackの環境設定の閉じるボタンを確認できません。' }
                    Invoke-Uia $close
                    [void](Wait-For { !(Get-SlackPreferences $window) } 'Slackの環境設定を閉じられません。')
                }
            } catch {
                $script:deliveryLog.cleanup_error = $_.Exception.Message
            }
        }
    }
}

function Invoke-SlackDelivery($Request) {
    $active = Get-ActiveSlackWindow
    $process = $active.process
    $window = $active.window
    $script:deliveryLog.stage = 'workspace'
    Invoke-SlackNavigation $window { Set-Workspace $process $window $Request } 'workspace'
    $beforeTimes = @()
    if ($Request.scheduled_at) {
        $script:deliveryLog.stage = 'read_scheduled'
        Invoke-SlackNavigation $window { Get-ScheduledList $window } 'scheduled_list'
        $before = Wait-For {
            if (!(Has-Workspace $process $Request.workspace)) { throw 'Slackワークスペースが変わりました。' }
            Get-ScheduledSnapshot $window $Request
        } 'Slackの予約一覧を読み込めません。'
        $beforeTimes = $before.times
    }
    $script:deliveryLog.stage = 'channel'
    Invoke-SlackNavigation $window { Set-Destination $process $window $Request } 'channel'
    Send-ToChannel $process $window $Request $beforeTimes
}

function Send-ToChannel($process, $window, $Request, [string[]]$BeforeTimes = @()) {
    $label = '#' + $Request.channel
    $editor = Invoke-SlackNavigation $window {
        Wait-For {
            if (!(Has-Channel $process $Request.workspace $Request.channel)) { return }
            Get-Element $window @("Message $label", "$label へのメッセージ", "$($Request.channel) へのメッセージ", "$label にメッセージを送信", "メッセージを送信する $label") @('ControlType.Edit', 'ControlType.Document')
        } '指定したSlackチャンネルとメッセージ入力欄を確認できません。'
    } 'composer'
    if (Get-ScheduleDialog $window) {
        $script:deliveryLog.expected_screen = 'composer'
        $script:deliveryLog.observed_screen = 'schedule_dialog'
        throw 'Slackの予約画面が開いているため本文を入力できません。予約画面を閉じてください。'
    }
    $script:deliveryLog.channel_ready_at = Get-Timestamp
    $script:deliveryLog.stage = 'compose'
    $expected = $Request.message.Replace("`r`n", "`n").TrimEnd([char]10)
    $draft = (Get-Text $editor).Replace("`r`n", "`n").TrimEnd([char]10)
    if ($draft.Trim()) {
        if (!$Request.reuse_matching_draft -or $draft -cne $expected) {
            throw '既存のSlack下書きがあります。下書きを確認してください。'
        }
    } else {
        Set-Text $window $editor $Request.message
    }
    [void](Wait-For {
        if (!(Has-Channel $process $Request.workspace $Request.channel)) { throw 'Slackの送信先が一致しません。' }
        (Get-Text $editor).Replace("`r`n", "`n").TrimEnd([char]10) -ceq $expected
    } 'Slackの入力内容が指定した本文と一致しません。')
    if ($Request.scheduled_at) {
        $script:deliveryLog.stage = 'schedule'
        $script:ownedScheduleDialog = $null
        $script:openingScheduleDialog = $false
        try {
            Submit-Scheduled $process $window $Request $editor
        } catch {
            if (!$script:submissionAttempted) {
                Restore-ScheduleDialog $process $window $Request
                throw
            }
            $script:deliveryLog.confirm_error = $_.Exception.Message
        }
        $script:deliveryLog.stage = 'verify_schedule'
        Confirm-Scheduled $process $window $Request $BeforeTimes
        $script:deliveryLog.verified_at = Get-Timestamp
        return @{status = 'scheduled'}
    }
    $send = Wait-For {
        Get-Element $window @('Send now', 'Send message', 'Send', '今すぐ送信', '今すぐ送信する', 'メッセージを送信', '送信') @('ControlType.Button')
    } 'Slackの送信ボタンを確認できません。'
    Assert-Foreground $window
    if (!(Has-Channel $process $Request.workspace $Request.channel)) { throw 'Slackの送信先が一致しません。' }
    if ((Get-Text $editor).Replace("`r`n", "`n").TrimEnd([char]10) -cne $expected) { throw 'Slackの本文が変わりました。' }
    $script:deliveryLog.stage = 'send'
    Invoke-Uia $send
    $script:deliveryLog.confirmed_at = Get-Timestamp
    [void](Wait-For { !(Get-Text $editor).Trim() } '送信結果を確認できません。Slackで投稿の有無を確認してください。')
    return @{status = 'submitted'}
}

if (!$DefineOnly) {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $script:deliveryLog = [ordered]@{started_at = Get-Timestamp; stage = 'activate'}
    $script:submissionAttempted = $false
    try {
        $request = [Console]::In.ReadToEnd() | ConvertFrom-Json
        $result = switch -CaseSensitive ($request.operation) {
            'set_markup_formatting' { Invoke-SlackMarkupSetting $request }
            $null {
                $script:deliveryLog.scheduled_at = $request.scheduled_at
                Invoke-SlackDelivery $request
            }
            default { throw 'Slackの操作が指定されていません。' }
        }
        $script:deliveryLog.stage = 'complete'
        $script:deliveryLog.ended_at = Get-Timestamp
        $result.log = $script:deliveryLog
        $result | ConvertTo-Json -Compress
    } catch {
        $message = $_.Exception.Message
        $status = 'failed'
        if ($script:deliveryLog.actual_scheduled_at) {
            $status = 'schedule_mismatch'
        } elseif ($script:submissionAttempted) {
            $status = 'schedule_unverified'
            $message = "予約の確定操作を試みました。Slackで予約を確認してください。 $message"
        }
        $script:deliveryLog.ended_at = Get-Timestamp
        @{status = $status; error = $message; log = $script:deliveryLog} | ConvertTo-Json -Compress
        exit 1
    }
}
