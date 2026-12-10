$ErrorActionPreference = "Stop"

Write-Host "Waiting for Kibana at http://localhost:5601..."
for ($i = 0; $i -lt 30; $i++) {
    try {
        $r = Invoke-WebRequest -Uri "http://localhost:5601/api/status" -UseBasicParsing -TimeoutSec 3
        if ($r.StatusCode -eq 200) { break }
    } catch {
        Start-Sleep -Seconds 2
    }
}

$body = @{
    data_view = @{
        id            = "tracerag-logs-view"
        title         = "tracerag-logs-*"
        name          = "TraceRAG Logs"
        timeFieldName = "@timestamp"
    }
    override = $true
} | ConvertTo-Json -Depth 4

$headers = @{
    "Content-Type" = "application/json"
    "kbn-xsrf"     = "true"
}

Invoke-RestMethod -Method Post -Uri "http://localhost:5601/api/data_views/data_view" -Headers $headers -Body $body | Out-Null
Write-Host "Kibana Data View 'TraceRAG Logs' (tracerag-logs-*) is ready at http://localhost:5601/app/discover"
