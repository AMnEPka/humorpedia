# Run as the signed-in Windows user. Never store a Telegram token or Windows password.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$task = 'humorpedia - Telegram news drafts'
$script = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot 'desktop.py')).Path
$python = (& py -3 -c "import pathlib,sys;print(pathlib.Path(sys.executable).with_name('pythonw.exe'))")
if ($LASTEXITCODE -or -not (Test-Path -LiteralPath $python)) {throw 'Python for Windows was not found.'}
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
$action = New-ScheduledTaskAction -Execute $python -Argument ('-B -X utf8 "' + $script + '"') -WorkingDirectory $PSScriptRoot
$existing = Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
if ($existing -and ($existing.Actions.Count -ne 1 -or $existing.Actions[0].Arguments -ne $action.Arguments)) {
    throw 'Another task already has this name.'
}
$start = New-ScheduledTaskTrigger -AtLogOn -User $account
$daily = New-ScheduledTaskTrigger -Daily -At '10:01'
$daily.Repetition = (New-ScheduledTaskTrigger -Once -At '10:01' -RepetitionInterval (New-TimeSpan -Minutes 3) -RepetitionDuration (New-TimeSpan -Minutes 57)).Repetition
$retry = New-ScheduledTaskTrigger -Daily -At '11:01'
$retry.Repetition = (New-ScheduledTaskTrigger -Once -At '11:01' -RepetitionInterval (New-TimeSpan -Hours 1) -RepetitionDuration (New-TimeSpan -Hours 22)).Repetition
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 24)
Register-ScheduledTask -TaskName $task -Action $action -Trigger @($start,$daily,$retry) -Principal $principal -Settings $settings -Description 'Private news draft preparation. No publishing.' -Force | Out-Null
Enable-ScheduledTask -TaskName $task | Out-Null
Get-ScheduledTask -TaskName $task | Select-Object TaskName,State
