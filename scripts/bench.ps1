# Bench /search and /ask latency + cache behavior (Windows PowerShell)
param(
  [int]$N = 20
)

$searchUrl = "http://127.0.0.1:8000/search?q=university&k=5"
$askUrl = "http://127.0.0.1:8000/ask?q=What%20university%20did%20the%20speaker%20graduate%20from%3F&k=5"

Write-Host "Warming cache..."
curl.exe -s -X POST "$searchUrl" > $null
curl.exe -s -X POST "$searchUrl" > $null
curl.exe -s -X POST "$askUrl" > $null
curl.exe -s -X POST "$askUrl" > $null

function timeCall($cmd) {
  $sw = [System.Diagnostics.Stopwatch]::StartNew()
  iex $cmd | Out-Null
  $sw.Stop()
  return $sw.ElapsedMilliseconds
}

$searchTimes = @()
$askTimes = @()

for ($i=0; $i -lt $N; $i++) {
  $searchTimes += timeCall "curl.exe -s -X POST `"$searchUrl`""
  $askTimes += timeCall "curl.exe -s -X POST `"$askUrl`""
}

$searchSorted = $searchTimes | Sort-Object
$askSorted = $askTimes | Sort-Object

function p($arr, $pct) {
  $idx = [math]::Floor(($pct/100.0) * ($arr.Count-1))
  return $arr[$idx]
}

Write-Host "SEARCH ms: p50=$(p $searchSorted 50)  p95=$(p $searchSorted 95)  min=$($searchSorted[0])  max=$($searchSorted[-1])"
Write-Host "ASK    ms: p50=$(p $askSorted 50)  p95=$(p $askSorted 95)  min=$($askSorted[0])  max=$($askSorted[-1])"

Write-Host "`nDataset stats:"
curl.exe -s http://127.0.0.1:8000/debug/stats
Write-Host "`nCache stats:"
curl.exe -s http://127.0.0.1:8000/debug/cache_stats
