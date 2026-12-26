# Installs tools/aiza-keywatch.ps1 on a Windows machine as the SYSTEM Scheduled
# Task "aiza-keywatch" (the deployment notes). Run by root through aiops:
#   ssh <machine-aiops> 'cat > /c/ProgramData/aiza-keywatch/aiza-keywatch.ps1' < tools/aiza-keywatch.ps1
#   ssh <machine-aiops> 'powershell -NoProfile -ExecutionPolicy Bypass -Command -' < tools/aiza-keywatch-install.ps1
$ErrorActionPreference = 'Stop'
$dir = Join-Path $env:ProgramData 'aiza-keywatch'
$ps1 = Join-Path $dir 'aiza-keywatch.ps1'
if (-not (Test-Path $ps1)) { throw "$ps1 is missing" }
# Only SYSTEM and administrators write here; users may read the events.
& icacls.exe $dir /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-32-545:(OI)(CI)RX' | Out-Null
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$ps1`""
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
$principal = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName 'aiza-keywatch' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
Stop-ScheduledTask -TaskName 'aiza-keywatch' -ErrorAction SilentlyContinue
Start-ScheduledTask -TaskName 'aiza-keywatch'
Start-Sleep 5
"state=" + (Get-ScheduledTask -TaskName 'aiza-keywatch').State
