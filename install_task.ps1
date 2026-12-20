# Ставит бота «Черепаха» в Планировщик заданий Windows.
# Запуск: powershell -ExecutionPolicy Bypass -File install_task.ps1
#
# Задача запускает bot.py:
#   - каждый день в 00:05 UTC (время пересчитывается в местное);
#   - при входе в Windows: если компьютер был выключен в 00:05 UTC, день не пропадёт
#     (повторный запуск в тот же день бот пропускает сам).
# Если компьютер спит, задача будит его (при включённых таймерах пробуждения).

$ErrorActionPreference = "Stop"
$name = "Turtle Bot"
$bot = Join-Path $PSScriptRoot "bot.py"

# pythonw.exe работает без чёрного окна
$python = (& python -c "import sys; print(sys.executable)").Trim()
$pythonw = Join-Path (Split-Path $python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "Не найден $pythonw" }

$utc = [DateTime]::SpecifyKind([DateTime]::UtcNow.Date.AddMinutes(5), "Utc")
$local = $utc.ToLocalTime()

$action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$bot`"" -WorkingDirectory $PSScriptRoot
$triggers = @(
    (New-ScheduledTaskTrigger -Daily -At $local),
    (New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME")
)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15) -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $name -Action $action -Trigger $triggers -Settings $settings `
    -Description "Бот «Черепаха»: ежедневный статус BTC/ETH/SOL/BNB в Telegram" -Force | Out-Null

Write-Host "Готово: задача '$name' запускается каждый день в $($local.ToString('HH:mm')) по местному времени (00:05 UTC) и при входе в Windows."
