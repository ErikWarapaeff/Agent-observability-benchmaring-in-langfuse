param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$Text,
    [string]$Thread = "my-1",
    [string]$Model = "GigaChat/GigaChat-3-Pro",
    [switch]$Resume
)

$ErrorActionPreference = "Stop"

function Import-LessonEnv {
    foreach ($path in @(
        (Join-Path $PSScriptRoot ".env"),
        (Join-Path (Get-Location) ".env")
    )) {
        if (-not (Test-Path -LiteralPath $path)) { continue }
        foreach ($line in [System.IO.File]::ReadAllLines($path)) {
            $trimmed = $line.Trim()
            if (-not $trimmed -or $trimmed.StartsWith("#") -or -not $trimmed.Contains("=")) { continue }
            $parts = $trimmed.Split("=", 2)
            $name = $parts[0].Trim()
            $value = $parts[1].Trim().Trim('"').Trim("'")
            if (-not $name) { continue }
            if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name))) {
                [Environment]::SetEnvironmentVariable($name, $value, "Process")
            }
        }
        return
    }
}

Import-LessonEnv
$base = ([Environment]::GetEnvironmentVariable("LESSON_BASE_URL") + "").TrimEnd("/")
$token = ([Environment]::GetEnvironmentVariable("LESSON_API_TOKEN") + "").Trim()
if (-not $base) {
    throw "В .env нет LESSON_BASE_URL. Пример: https://ваш-сервис/bench или http://127.0.0.1:8000"
}

if ($Resume) {
    $url = "$base/resume"
    $payload = @{ thread_id = $Thread; answer = $Text }
} else {
    $url = "$base/stream"
    $payload = @{
        user_input       = $Text
        reflector_cycles = 1
        thread_id        = $Thread
        model            = $Model
    }
}

$json = $payload | ConvertTo-Json -Compress
$tmp = Join-Path $env:TEMP ("lesson-" + [guid]::NewGuid().ToString() + ".json")
[System.IO.File]::WriteAllText($tmp, $json, [System.Text.UTF8Encoding]::new($false))
try {
    $curlArgs = @(
        "-sS", "--fail-with-body", "-X", "POST", $url,
        "-H", "Content-Type: application/json; charset=utf-8"
    )
    if ($token) {
        $curlArgs += @("-H", "Authorization: Bearer $token")
    }
    $curlArgs += @("--data-binary", "@$tmp")
    & curl.exe @curlArgs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host ""
} finally {
    Remove-Item -Force $tmp -ErrorAction SilentlyContinue
}
