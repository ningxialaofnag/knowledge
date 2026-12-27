param([Parameter(Mandatory = $true)][string]$PayloadPath)

# 测试实例专用：通过产品设置 API 配置智能写作模型。
# 凭据只在 0600 临时 JSON 中，输出仅含脱敏字段、UUID、模型名与结果码。
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$ErrorActionPreference = 'Stop'
$base = 'http://127.0.0.1:8766'

function Call-Api {
    param([string]$Method, [string]$Path, $Body = $null, [int]$TimeoutSec = 30)
    $req = @{
        Uri = ($base + $Path); Method = $Method; TimeoutSec = $TimeoutSec
        Headers = @{ Accept = 'application/json'; 'X-KB-Shell' = '1' }
    }
    if ($null -ne $Body) {
        $req['Body'] = ($Body | ConvertTo-Json -Depth 10 -Compress)
        $req['ContentType'] = 'application/json'
    }
    return Invoke-RestMethod @req
}

try {
    $payload = Get-Content -LiteralPath $PayloadPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $key = [string]$payload.apiKey
    if (-not $key) { throw 'empty apiKey' }
    $providerPayload = @{
        name = 'DeepSeek'
        requester = 'deepseek-chat-completions'
        base_url = 'https://api.deepseek.com'
        api_keys = @($key)
    }
    $current = Call-Api GET '/api/product/settings/models/providers'
    $existing = @($current.providers | Where-Object {
        $_.requester -eq 'deepseek-chat-completions' -and $_.base_url -eq 'https://api.deepseek.com'
    })
    if ($existing.Count -gt 0) {
        $uuid = [string]$existing[0].uuid
        $r = Call-Api PUT ("/api/product/settings/models/providers/" + $uuid) $providerPayload
        Write-Output ("AGENT_PROVIDER_UPDATED uuid=" + $uuid + " keysSet=" + $r.provider.api_keys_set)
    } else {
        $r = Call-Api POST '/api/product/settings/models/providers' $providerPayload
        $uuid = [string]$r.provider.uuid
        Write-Output ("AGENT_PROVIDER_CREATED uuid=" + $uuid + " keysSet=" + $r.provider.api_keys_set)
    }
} catch {
    Write-Output ("AGENT_PROVIDER_ERR " + $_.Exception.Message)
    exit 1
}

try {
    $scan = Call-Api GET ("/api/product/settings/models/providers/" + $uuid + "/scan-models") -TimeoutSec 60
    $names = @($scan.models | ForEach-Object { [string]$_.name })
    Write-Output ("AGENT_SCAN count=" + $names.Count + " names=" + ($names -join ','))
} catch {
    Write-Output ("AGENT_SCAN_ERR " + $_.Exception.Message)
    $names = @()
}

try {
    $wanted = @('deepseek-flash', 'deepseek-v4-pro') | Where-Object { $names -contains $_ }
    if (@($wanted).Count -eq 0) { $wanted = @($names | Select-Object -First 1) }
    if (@($wanted).Count -eq 0) { throw 'no scanned model name available' }
    $imp = Call-Api POST ("/api/product/settings/models/providers/" + $uuid + "/import-models") @{ names = @($wanted) }
    $created = @($imp.created | ForEach-Object { [string]$_.name + "=" + [string]$_.uuid })
    Write-Output ("AGENT_IMPORT created=" + ($created -join ';') + " default=" + $imp.default_model_uuid)
} catch {
    Write-Output ("AGENT_IMPORT_ERR " + $_.Exception.Message)
    exit 2
}

try {
    $llm = Call-Api GET '/api/product/settings/models/llm'
    $target = @($llm.models | Where-Object { $_.name -eq 'deepseek-flash' }) | Select-Object -First 1
    if (-not $target) { $target = @($llm.models) | Select-Object -First 1 }
    if (-not $target) { throw 'no llm model saved' }
    $muuid = [string]$target.uuid
    if ([string]$llm.default_model_uuid -ne $muuid) {
        $def = Call-Api PUT '/api/product/settings/models/default' @{ model_uuid = $muuid }
        Write-Output ("AGENT_DEFAULT_SET model=" + $target.name + " uuid=" + $def.default_model_uuid)
    } else {
        Write-Output ("AGENT_DEFAULT_ALREADY model=" + $target.name + " uuid=" + $muuid)
    }
    $t = Call-Api POST ("/api/product/settings/models/llm/" + $muuid + "/test") @{} -TimeoutSec 60
    Write-Output ("AGENT_MODEL_TEST ok=" + $t.ok)
} catch {
    Write-Output ("AGENT_MODEL_TEST_ERR " + $_.Exception.Message)
    exit 3
}
