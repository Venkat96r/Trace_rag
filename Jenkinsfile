pipeline {
    agent any

    triggers {
        githubPush()
    }

    environment {
        DOCKER_REPO    = 'venkat96r/tracerag-api'
        VAULT_ADDR     = 'http://host.docker.internal:8200'
        VAULT_TOKEN    = 'tracerag-root-token'
        KUBE_CFG       = 'C:\\ProgramData\\Jenkins\\minikube-kubeconfig.yaml'
    }

    stages {
        stage('Checkout & Metadata') {
            steps {
                checkout scm
                script {
                    env.SHORT_SHA = powershell(
                        script: 'git rev-parse --short HEAD',
                        returnStdout: true
                    ).trim()
                    echo "Building TraceRAG commit: ${env.SHORT_SHA}"
                }
            }
        }

        stage('Automated Tests (pytest)') {
            steps {
                powershell '''
                    $ws = (Get-Location).Path
                    docker run --rm -v "${ws}\\services\\api:/srv" -w /srv python:3.11-slim `
                        sh -c "pip install --root-user-action=ignore --no-cache-dir -r requirements-dev.txt > /dev/null 2>&1 && pytest -v"
                    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
                '''
            }
        }

        stage('RAG Quality Gate (eval/)') {
            steps {
                powershell '''
                    $ErrorActionPreference = "Stop"
                    $ws = (Get-Location).Path
                    $cfg = Get-Content (Join-Path $ws "k8s\\01-configmap.yaml") -Raw
                    $chunkSize    = if ($cfg -match 'CHUNK_SIZE:\s*"(\d+)"')    { $matches[1] } else { "900" }
                    $chunkOverlap = if ($cfg -match 'CHUNK_OVERLAP:\s*"(\d+)"') { $matches[1] } else { "150" }
                    $topK         = if ($cfg -match 'TOP_K:\s*"(\d+)"')         { $matches[1] } else { "5" }

                    Write-Host "Running MLOps RAG Quality Gate with ConfigMap: CHUNK_SIZE=$chunkSize, CHUNK_OVERLAP=$chunkOverlap, TOP_K=$topK"
                    docker run --rm `
                        -e "PYTHONPATH=/workspace/services/api" `
                        -e "LLM_MODE=stub" `
                        -e "QDRANT_URL=:memory:" `
                        -e "CHUNK_SIZE=$chunkSize" `
                        -e "CHUNK_OVERLAP=$chunkOverlap" `
                        -e "TOP_K=$topK" `
                        -e "MIN_RECALL=0.85" `
                        -v "${ws}:/workspace:ro" `
                        venkat96r/tracerag-api:latest `
                        python /workspace/eval/run_eval.py
                    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
                '''
            }
        }

        stage('Vault Secrets, Build, Push & Deploy (Ansible Roles)') {
            steps {
                powershell '''
                    $ErrorActionPreference = "Stop"
                    .\\scripts\\run-ansible.ps1 `
                        -GitSha $env:SHORT_SHA `
                        -VaultAddr $env:VAULT_ADDR `
                        -VaultToken $env:VAULT_TOKEN `
                        -KubeConfigFile $env:KUBE_CFG
                '''
            }
        }

        stage('Verify Live Zero-Downtime Deployment') {
            steps {
                powershell '''
                    $ErrorActionPreference = "Stop"
                    $MinikubeIp = docker inspect minikube --format "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}"
                    $ApiUrl = "http://${MinikubeIp}:30800"
                    Write-Host "Checking live deployment via Minikube nodeport: $ApiUrl (and port-forward fallback)..."

                    # Use an ephemeral curl container on the minikube network so it works regardless of Windows routing
                    $health = docker run --rm --network minikube curlimages/curl:8.11.1 -sf "${ApiUrl}/health"
                    $ready  = docker run --rm --network minikube curlimages/curl:8.11.1 -sf "${ApiUrl}/ready"
                    $ver    = docker run --rm --network minikube curlimages/curl:8.11.1 -sf "${ApiUrl}/version"

                    Write-Host "Health : $health"
                    Write-Host "Ready  : $ready"
                    Write-Host "Version: $ver"

                    if ($ver -notmatch $env:SHORT_SHA) {
                        throw "Expected git_sha $env:SHORT_SHA in /version response, got: $ver"
                    }
                    Write-Host "Live patching verification PASSED: /version reports $env:SHORT_SHA"
                '''
            }
        }
    }

    post {
        success {
            echo "TraceRAG CI/CD Pipeline succeeded for SHA ${env.SHORT_SHA}!"
        }
        failure {
            echo "TraceRAG CI/CD Pipeline failed for SHA ${env.SHORT_SHA}."
        }
    }
}
