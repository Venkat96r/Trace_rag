$ErrorActionPreference = "Stop"

Write-Host "Starting background port-forwards for TraceRAG Kubernetes services..."
Write-Host "  TraceRAG API & UI : http://localhost:8000"
Write-Host "  Kibana (ELK Logs) : http://localhost:5601"
Write-Host "  Jaeger Traces     : http://localhost:16686"
Write-Host "  Prometheus        : http://localhost:9090"
Write-Host "  Grafana           : http://localhost:3000"
Write-Host ""
Write-Host "Press Ctrl+C to stop all port-forwards."

$jobs = @()
$jobs += Start-Job -ScriptBlock { kubectl -n tracerag port-forward svc/tracerag-api 8000:8000 }
$jobs += Start-Job -ScriptBlock { kubectl -n tracerag port-forward svc/kibana 5601:5601 }
$jobs += Start-Job -ScriptBlock { kubectl -n tracerag port-forward svc/jaeger 16686:16686 }
$jobs += Start-Job -ScriptBlock { kubectl -n tracerag port-forward svc/prometheus 9090:9090 }
$jobs += Start-Job -ScriptBlock { kubectl -n tracerag port-forward svc/grafana 3000:3000 }

try {
    while ($true) {
        Start-Sleep -Seconds 2
    }
} finally {
    Write-Host "Stopping port-forwards..."
    $jobs | Stop-Job -PassThru | Remove-Job
}
