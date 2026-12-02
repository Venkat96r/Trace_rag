$ErrorActionPreference = "Stop"

$existing = docker ps -a --filter "name=^tracerag-tunnel$" --format "{{.Names}}"
if ($existing) {
    docker rm -f tracerag-tunnel | Out-Null
}

Write-Host "Starting Cloudflare Quick Tunnel to Jenkins (http://localhost:8080)..."
docker run -d --name tracerag-tunnel `
    --add-host=host.docker.internal:host-gateway `
    cloudflare/cloudflared:latest `
    tunnel --no-autoupdate --protocol http2 --url http://host.docker.internal:8080 | Out-Null

$url = $null
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 1
    $logs = cmd /c "docker logs tracerag-tunnel 2>&1" | Out-String
    if ($logs -match "https://[a-z0-9-]+\.trycloudflare\.com") {
        $url = $matches[0]
        break
    }
}

if ($url) {
    Write-Host ""
    Write-Host "Public Jenkins Webhook URL:"
    Write-Host "  ${url}/github-webhook/"
    Write-Host ""
    Write-Host "Paste this Payload URL into GitHub Repo -> Settings -> Webhooks -> Add webhook"
    Write-Host "  Content type: application/json"
    Write-Host "  Events: Just the push event"
} else {
    Write-Warning "Tunnel URL not yet visible. Run: docker logs tracerag-tunnel"
}
