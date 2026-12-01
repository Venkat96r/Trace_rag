param(
    [string]$GitSha = "",
    [string]$VaultAddr = $(if ($env:VAULT_ADDR) { $env:VAULT_ADDR } else { "http://host.docker.internal:8200" }),
    [string]$VaultToken = $(if ($env:VAULT_TOKEN) { $env:VAULT_TOKEN } else { "tracerag-root-token" }),
    [string]$SkipDockerPush = $(if ($env:SKIP_DOCKER_PUSH) { $env:SKIP_DOCKER_PUSH } else { "false" }),
    [string]$KubeConfigFile = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

if (-not $GitSha) {
    $GitSha = (git -C $RepoRoot rev-parse --short HEAD).Trim()
}

# Build Ansible runner image if missing
$imgExists = docker images -q tracerag-ansible:latest
if (-not $imgExists) {
    Write-Host "Building tracerag-ansible:latest runner image..."
    docker build -t tracerag-ansible:latest (Join-Path $RepoRoot "ansible")
}

# Resolve portable flattened kubeconfig for Minikube
$GeneratedKube = $false
if (-not $KubeConfigFile) {
    if (Test-Path "C:\ProgramData\Jenkins\minikube-kubeconfig.yaml") {
        $KubeConfigFile = "C:\ProgramData\Jenkins\minikube-kubeconfig.yaml"
    } else {
        $KubeConfigFile = Join-Path $RepoRoot ".kubeconfig.minikube.yaml"
        $MinikubeIp = (minikube ip).Trim()
        $RawKube = kubectl config view --context=minikube --minify --flatten --raw
        $FixedKube = $RawKube -replace "https://127\.0\.0\.1:\d+", "https://${MinikubeIp}:8443"
        $Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($KubeConfigFile, ($FixedKube -join "`n"), $Utf8NoBom)
        $GeneratedKube = $true
    }
}

try {
    Write-Host "Running Ansible deployment playbook (GIT_SHA=$GitSha, SKIP_DOCKER_PUSH=$SkipDockerPush)..."
    docker run --rm `
        --network minikube `
        --add-host=host.docker.internal:host-gateway `
        -v /var/run/docker.sock:/var/run/docker.sock `
        -v "${RepoRoot}:/workspace" `
        -v "${KubeConfigFile}:/root/.kube/config:ro" `
        -e "GIT_SHA=$GitSha" `
        -e "PROJECT_ROOT=/workspace" `
        -e "DOCKER_REPO=venkat96r/tracerag-api" `
        -e "VAULT_ADDR=$VaultAddr" `
        -e "VAULT_TOKEN=$VaultToken" `
        -e "SKIP_DOCKER_PUSH=$SkipDockerPush" `
        -e "ANSIBLE_CONFIG=/workspace/ansible/ansible.cfg" `
        tracerag-ansible:latest site.yml
    if ($LASTEXITCODE -ne 0) {
        throw "Ansible playbook failed with exit code $LASTEXITCODE"
    }
} finally {
    if ($GeneratedKube -and (Test-Path $KubeConfigFile)) {
        Remove-Item $KubeConfigFile -Force
    }
}
