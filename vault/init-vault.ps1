param(
    [string]$VaultAddr = $(if ($env:VAULT_ADDR) { $env:VAULT_ADDR } else { "http://localhost:8200" }),
    [string]$VaultToken = $(if ($env:VAULT_TOKEN) { $env:VAULT_TOKEN } else { "tracerag-root-token" }),
    [string]$DockerHubUser = $(if ($env:DOCKERHUB_USERNAME) { $env:DOCKERHUB_USERNAME } else { "venkat96r" }),
    [string]$DockerHubToken = $env:DOCKERHUB_TOKEN
)

$ErrorActionPreference = "Stop"

# Start Vault container if not running
$existing = docker ps -a --filter "name=^tracerag-vault$" --format "{{.Names}}"
if (-not $existing) {
    Write-Host "Starting HashiCorp Vault container..."
    docker run -d --name tracerag-vault `
        -p 8200:8200 `
        -e "VAULT_DEV_ROOT_TOKEN_ID=$VaultToken" `
        -e "VAULT_DEV_LISTEN_ADDRESS=0.0.0.0:8200" `
        hashicorp/vault:1.17 | Out-Null
    Start-Sleep -Seconds 3
} elseif ((docker inspect -f "{{.State.Running}}" tracerag-vault) -ne "true") {
    Write-Host "Starting existing tracerag-vault container..."
    docker start tracerag-vault | Out-Null
    Start-Sleep -Seconds 3
}

# Wait for Vault API
for ($i = 0; $i -lt 15; $i++) {
    try {
        $health = Invoke-RestMethod -Uri "$VaultAddr/v1/sys/health" -ErrorAction Stop
        break
    } catch {
        Start-Sleep -Seconds 1
    }
}

if (-not $DockerHubToken) {
    Write-Warning "DOCKERHUB_TOKEN env var not set. Skipping secret write for dockerhub; set DOCKERHUB_TOKEN and re-run to store credentials."
    exit 0
}

$headers = @{
    "X-Vault-Token" = $VaultToken
    "Content-Type"  = "application/json"
}

$dockerPayload = @{
    data = @{
        username = $DockerHubUser
        token    = $DockerHubToken
    }
} | ConvertTo-Json

Invoke-RestMethod -Method Post -Uri "$VaultAddr/v1/secret/data/tracerag/dockerhub" -Headers $headers -Body $dockerPayload | Out-Null
Write-Host "Stored Docker Hub credentials in Vault at secret/data/tracerag/dockerhub"
