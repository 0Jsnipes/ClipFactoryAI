# Optional: run this script to install a task for the current Windows user.
$ErrorActionPreference = 'Stop'
$startupScript = Join-Path $PSScriptRoot 'start-clipfactory.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -WindowStyle Hidden -File `"$startupScript`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 2)
Register-ScheduledTask -TaskName 'ClipFactory AI Startup' -Action $action -Trigger $trigger -Settings $settings -Description 'Start ClipFactory after Docker Desktop is available.'
