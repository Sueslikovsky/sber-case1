# Windows PowerShell 5.1 and PowerShell 7. The application processes run in Docker.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$action = if ($args.Count) { $args[0] } else { 'all' }
$check = $args -contains '--check'
$noBrowser = $check -or ($args -contains '--no-browser')
$env:DOCKER_CLI_HINTS = 'false'
$env:COMPOSE_PROGRESS = 'plain'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [Console]::OutputEncoding

function Initialize-PulseSettings {
    $file = Join-Path (Get-Location).Path '.env'
    if (-not (Test-Path -LiteralPath $file)) {
        Copy-Item -LiteralPath '.env.example' -Destination $file
        Write-Host 'Создан .env. Заполни ключи Telegram и GigaChat и запусти start-all.bat ещё раз.'
    }
    $utf8 = [System.Text.UTF8Encoding]::new($false,$true)
    $text = [System.IO.File]::ReadAllText($file,$utf8)
    $pending = @()
    $changed = $false
    foreach ($key in @('PULSE_TELEGRAM_TOKEN','GIGACHAT_CREDENTIALS','GIGACHAT_ACCESS_TOKEN','PULSE_DB_PASSWORD')) {
        $pattern = '(?m)^[ \t]*' + $key + '[ \t]*=([^\r\n]*)'
        $found = [regex]::Matches($text, $pattern)
        if ($found.Count -gt 1) {throw "В .env повторяется поле $key."}
        $value = if ($found.Count) { $found[0].Groups[1].Value.Trim() } else { '' }
        if ($key -eq 'PULSE_DB_PASSWORD' -and ($value -in @('','""',"''")) -and -not $env:PULSE_DB_PASSWORD) {
            $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
            $bytes = [byte[]]::new(32)
            try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
            $value = [System.BitConverter]::ToString($bytes).Replace('-','')
            if ($found.Count) {
                $text = [regex]::Replace($text, $pattern, "$key=$value")
                $changed = $true
            }
        }
        if (-not $found.Count) { $pending += "$key=$value" }
    }
    if ($pending.Count) {
        $text = $text.TrimEnd() + [Environment]::NewLine + ($pending -join [Environment]::NewLine) + [Environment]::NewLine
        $changed = $true
    }
    if ($changed) {
        $tmp = $file + '.' + [Guid]::NewGuid().ToString('N')
        [System.IO.File]::WriteAllText($tmp,$text,$utf8)
        # Windows PowerShell 5.1 casts $null to an empty file name for this overload.
        [System.IO.File]::Replace($tmp,$file,[System.Management.Automation.Language.NullString]::Value)
    }
    # Docker Compose doesn't track changes to the values of environment-backed secrets.
    # Only use a file timestamp here. No secret values in labels, arguments or output.
    $env:PULSE_LAUNCH_ID = (Get-Item -Force -LiteralPath $file).LastWriteTimeUtc.Ticks.ToString()
}

function Invoke-PulseCompose {
    & docker.exe compose --env-file .env -f compose.yaml @args
    if ($LASTEXITCODE -ne 0) {throw 'Ошибка Docker Compose. Проверь сообщения выше и DEPLOY.md.'}
}

function Get-PulseAddress {
    if ($action -eq 'documents') {return 'http://127.0.0.1:8794/'}
    $published = Invoke-PulseCompose port app 8783
    if ($published -notmatch '^127\.0\.0\.1:(\d+)$') {throw 'Не найден порт сайта. Сначала запусти start-all.bat.'}
    return "http://127.0.0.1:$($Matches[1])/"
}

function Show-PulseState {
    $url = Get-PulseAddress
    $state = Invoke-RestMethod -Uri ($url+'api/health') -TimeoutSec 12
    if ($state.status -ne 'ok') {throw 'Сайт не готов. Посмотри docker compose logs app.'}
    Write-Host "Сайт  $url    База  $($state.database)    GigaChat  $($state.gigachat)"
    if ($action -eq 'documents') {
        Write-Host 'Учебное расписание. Для проверки документа выбери «Аналитик SQL и VBA».'
    } else {
        $services = @(Invoke-PulseCompose ps --services --status running)
        if ($services -contains 'telegram') {
            $bot = Invoke-PulseCompose exec -T telegram cat /tmp/pulse-bot-state
            switch ($bot) {
                'ready' {Write-Host 'Telegram подключён.'}
                'waiting_token' {Write-Host 'Telegram ждёт PULSE_TELEGRAM_TOKEN в .env. После заполнения запусти start-all.bat повторно.'}
                'error' {throw 'Бот не подключился. Посмотри docker compose logs telegram.'}
                default {Write-Host 'Telegram подключается.'}
            }
        }
        if ($state.gigachat -eq 'disabled') {Write-Host 'Ключ GigaChat пока не задан. Доступен подбор по каталогу.'}
    }
    if (-not $noBrowser) { Start-Process -FilePath $url }
}

try {
    if ($action -notin @('all','web','stop','bot','documents')) {throw 'Неизвестный режим запуска.'}
    if (-not (Get-Command docker.exe -ErrorAction SilentlyContinue)) {throw 'Установи Docker Desktop с поддержкой Linux-контейнеров.'}
    if ($args -contains '--port') {
        $index = [Array]::IndexOf($args, '--port') + 1
        if ($index -ge $args.Count -or $args[$index] -notmatch '^\d{4,5}$' -or [int]$args[$index] -lt 1024 -or [int]$args[$index] -gt 65535) {throw 'Проверь номер порта.'}
        $env:PULSE_PORT = $args[$index]
    }
    if ($action -eq 'bot') {
        $mode = if ($args.Count -ge 2) { $args[1] } else { 'preview' }
        if ($mode -notin @('run','preview','configure','demo','status')) {throw 'Доступные команды telegram.cmd — preview, demo, run, configure, status.'}
        $noBrowser = $true
        if ($mode -eq 'run') { $action = 'all' }
        if ($mode -eq 'status') { $check = $true }
    }
    if ($action -ne 'stop' -and -not $check) {
        Initialize-PulseSettings
        if ($action -in @('all','web')) {
            [void][System.IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot '..\backend\.runtime'))
        }
    } elseif (-not (Test-Path -LiteralPath '.env')) {
        throw 'Нет файла .env. Запусти start-all.bat в папке проекта.'
    }
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & docker.exe info --format '{{.ServerVersion}}' *> $null
    $running = $LASTEXITCODE -eq 0
    $ErrorActionPreference = $previous
    if (-not $running) {
        if ($action -eq 'stop' -or $check) { throw 'Docker Desktop остановлен.' }
        Write-Host 'Запускаю Docker Desktop…'
        & docker.exe desktop start --timeout 100
        if ($LASTEXITCODE) {throw 'Запусти Docker Desktop и дождись готовности движка Linux.'}
    }
    if ($action -eq 'stop') {
        Invoke-PulseCompose --profile documents stop
        Write-Host 'Контейнеры Пульса остановлены. База и ключи сохранены.'
        exit 0
    }
    if ($check) {
        Invoke-PulseCompose ps -a
        Show-PulseState
        exit 0
    }
    if ($action -eq 'bot') {
        Invoke-PulseCompose --profile tools run --rm --no-deps -T --build bot-tools pulse_bot.py $mode --port 8783
        exit 0
    }
    if ($action -eq 'documents') {
        Invoke-PulseCompose --profile documents up -d --build --wait --wait-timeout 120 documents
    } else {
        $targets = @('postgres','app')
        $active = @(Invoke-PulseCompose ps --services --status running)
        if ($action -eq 'all' -or $active -contains 'telegram') { $targets += 'telegram' }
        Write-Host 'Запускаю в Docker  ' ($targets -join ', ')
        & docker.exe compose --env-file .env -f compose.yaml up -d --build --wait --wait-timeout 150 @targets
        if ($LASTEXITCODE -ne 0) {
            Invoke-PulseCompose ps -a
            throw 'Проверь docker compose logs --tail 15 app telegram и доступность портов. Данные не удалены.'
        }
    }
    Show-PulseState
    Write-Host 'Сервисы работают в Docker. Окно можно закрыть. Для остановки используй stop-all.bat.'
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
