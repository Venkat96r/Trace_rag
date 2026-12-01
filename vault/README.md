# HashiCorp Vault Setup for TraceRAG

TraceRAG uses HashiCorp Vault to securely store sensitive CI/CD and deployment credentials (such as Docker Hub tokens) so no passwords or API keys are ever committed to Git or hardcoded in Jenkinsfiles.

## 1. Start Vault (Dev Mode)

```powershell
docker run -d --name tracerag-vault `
  -p 8200:8200 `
  -e VAULT_DEV_ROOT_TOKEN_ID=tracerag-root-token `
  -e VAULT_DEV_LISTEN_ADDRESS=0.0.0.0:8200 `
  hashicorp/vault:1.17
```

## 2. Store Docker Hub Credentials in Vault

```powershell
$env:DOCKERHUB_USERNAME = "venkat96r"
$env:DOCKERHUB_TOKEN = "<your-dockerhub-token>"
.\vault\init-vault.ps1
```

## 3. Verify Secret Retrieval

```powershell
Invoke-RestMethod -Headers @{ "X-Vault-Token" = "tracerag-root-token" } `
  -Uri "http://localhost:8200/v1/secret/data/tracerag/dockerhub"
```
