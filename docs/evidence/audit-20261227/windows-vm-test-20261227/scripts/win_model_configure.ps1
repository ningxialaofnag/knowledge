param([Parameter(Mandatory = $true)][string]$PayloadPath)

# 临时测试配置脚本：JSON 凭据文件只在测试期间存在于 0600 的临时目录，
# 本脚本只输出 API 的脱敏结果，不打印或回显 apiKey。
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$ErrorActionPreference = 'Stop'

try {
    $payload = Get-Content -LiteralPath $PayloadPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $body = $payload | ConvertTo-Json -Depth 8 -Compress
    $r = Invoke-RestMethod -Uri 'http://127.0.0.1:8766/api/models' -Method Post `
        -ContentType 'application/json' -Body $body -TimeoutSec 30
    Write-Output ("UPSERT_OK id=" + $r.provider.id + " keySet=" + $r.provider.apiKeySet +
        " status=" + $r.provider.status + " source=" + $r.provider.apiKeySource)
} catch {
    Write-Output ("UPSERT_ERR " + $_.Exception.Message)
    exit 1
}

try {
    $r = Invoke-RestMethod -Uri 'http://127.0.0.1:8766/api/models/test' -Method Post `
        -ContentType 'application/json' -Body '{"id":"deepseek","model":"deepseek-flash"}' `
        -TimeoutSec 40
    Write-Output ("MODEL_TEST ok=" + $r.ok + " connected=" + $r.connected +
        " status=" + $r.status + " latency=" + $r.latency_ms +
        " models=" + (@($r.models) -join ','))
} catch {
    Write-Output ("MODEL_TEST_ERR " + $_.Exception.Message)
    exit 2
}
