param(
    [string]$DockerHubToken = $env:DOCKERHUB_TOKEN,
    [switch]$WithTunnel
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

Write-Host "1/6 Starting Minikube..."
minikube start | Out-Null

Write-Host "2/6 Starting Ollama and connecting to Minikube network..."
docker start ollama | Out-Null
$onNet = docker inspect ollama --format "{{json .NetworkSettings.Networks.minikube}}"
if ($onNet -eq "null") {
    docker network connect minikube ollama | Out-Null
}
$OllamaIp = (docker inspect ollama --format "{{.NetworkSettings.Networks.minikube.IPAddress}}").Trim()
Write-Host "    Ollama Minikube IP: $OllamaIp (syncing K8s endpoints/ollama)"
kubectl -n tracerag patch endpoints ollama --type=merge -p "{`"subsets`":[{`"addresses`":[{`"ip`":`"$OllamaIp`"}],`"ports`":[{`"name`":`"http`",`"port`":11434}]}]}" | Out-Null

Write-Host "3/6 Starting HashiCorp Vault..."
& (Join-Path $RepoRoot "vault\init-vault.ps1") -DockerHubToken $DockerHubToken

Write-Host "4/6 Starting ELK Stack (Elasticsearch, Logstash, Kibana)..."
docker compose -f (Join-Path $RepoRoot "observability\elk\docker-compose.elk.yml") up -d | Out-Null

Write-Host "5/6 Starting NodePort proxy (tracerag-proxy)..."
& (Join-Path $RepoRoot "scripts\port-forward.ps1")

if ($WithTunnel) {
    Write-Host "6/6 Starting Cloudflare GitHub Webhook tunnel..."
    & (Join-Path $RepoRoot "scripts\start-webhook-tunnel.ps1")
} else {
    Write-Host "6/6 Skipping webhook tunnel (pass -WithTunnel to start it)."
}

Write-Host ""
Write-Host "TraceRAG Stack Ready!"
Write-Host "  TraceRAG Studio UI : http://localhost:8000"
Write-Host "  Jaeger Traces      : http://localhost:16686"
Write-Host "  Kibana Logs        : http://localhost:5601"
Write-Host "  Prometheus         : http://localhost:9090"
Write-Host "  HashiCorp Vault    : http://localhost:8200"
