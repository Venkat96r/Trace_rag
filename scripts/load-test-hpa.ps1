param(
    [int]$Requests = 200,
    [int]$Concurrency = 8
)

$MinikubeIp = (minikube ip).Trim()
$Url = "http://${MinikubeIp}:30800/ask"

Write-Host "Sending load to $Url ($Requests requests across $Concurrency workers) to trigger HPA..."
docker run --rm --network minikube python:3.11-slim python -c "
import concurrent.futures, urllib.request, json

url = '$Url'
data = json.dumps({'question': 'How does Kubernetes HPA scale TraceRAG?'}).encode()
headers = {'Content-Type': 'application/json'}

def hit(_):
    req = urllib.request.Request(url, data=data, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except Exception as e:
        return str(e)

with concurrent.futures.ThreadPoolExecutor(max_workers=$Concurrency) as ex:
    results = list(ex.map(hit, range($Requests)))

ok = sum(1 for r in results if r == 200)
print(f'Completed {len(results)} requests ({ok} HTTP 200)')
"
kubectl -n tracerag get hpa,pods
