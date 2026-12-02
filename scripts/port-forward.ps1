$ErrorActionPreference = "Stop"

$MinikubeIp = (minikube ip).Trim()

$existing = docker ps -a --filter "name=^tracerag-proxy$" --format "{{.Names}}"
if ($existing) {
    docker rm -f tracerag-proxy | Out-Null
}

$NginxConf = @"
worker_processes auto;
events { worker_connections 1024; }
stream {
    server { listen 8000;  proxy_pass ${MinikubeIp}:30800; }
    server { listen 16686; proxy_pass ${MinikubeIp}:30686; }
    server { listen 9090;  proxy_pass ${MinikubeIp}:30090; }
    server { listen 3000;  proxy_pass ${MinikubeIp}:30300; }
}
"@

$ConfPath = Join-Path $env:TEMP "tracerag-nginx-proxy.conf"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($ConfPath, $NginxConf, $Utf8NoBom)

Write-Host "Starting zero-downtime NodePort proxy (tracerag-proxy -> $MinikubeIp)..."
docker run -d --name tracerag-proxy `
    --network minikube `
    -p 8000:8000 `
    -p 16686:16686 `
    -p 9090:9090 `
    -p 3000:3000 `
    -v "${ConfPath}:/etc/nginx/nginx.conf:ro" `
    nginx:alpine | Out-Null

Write-Host "  TraceRAG API & UI : http://localhost:8000"
Write-Host "  Jaeger Traces     : http://localhost:16686"
Write-Host "  Prometheus        : http://localhost:9090"
Write-Host "  Grafana           : http://localhost:3000"
Write-Host "  Kibana (ELK Host) : http://localhost:5601"
