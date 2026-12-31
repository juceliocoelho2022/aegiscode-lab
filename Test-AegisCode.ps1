[CmdletBinding()]
param(
    [switch]$Blood,
    [switch]$AI,
    [switch]$Sandbox,
    [switch]$Wasm,
    [switch]$CompareNative,
    [switch]$MultiAgent,
    [switch]$Observability,
    [switch]$Rag,
    [string]$Model = 'qwen2.5:3b',
    [string]$Image = 'aegiscode-blood:0.0.26'
)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    py -3 -m compileall -q aegiscode
    if ($LASTEXITCODE -ne 0) { throw 'Syntax gate failed' }
    py -3 -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Python quality gate failed' }
    if ($Blood) {
        foreach ($project in @('aegis_math','aegis_algorithms','aegis_policy','aegis_workflow','aegis_security','aegis_agents','aegis_observability','aegis_rag')) {
            py -3 -m aegiscode workflow validate --project $project --trusted --run --timeout 180
            if ($LASTEXITCODE -ne 0) { throw "Blood workflow gate failed: $project" }
        }
    } else { Write-Host 'Blood gate NOT RUN.' -ForegroundColor Yellow }
    if ($AI) {
        py -3 -m aegiscode ai ask --model $Model --mode review --task 'Explique o codigo sem executar comandos.' --project aegis_math --source main.blood --timeout 180
        if ($LASTEXITCODE -ne 0) { throw 'Ollama smoke check failed' }
    } else { Write-Host 'Ollama gate NOT RUN.' -ForegroundColor Yellow }
    if ($Sandbox) {
        py -3 -m aegiscode sandbox validate --project aegis_security --image $Image --approved --run --timeout 180
        if ($LASTEXITCODE -ne 0) { throw 'Docker sandbox gate failed' }
    } else { Write-Host 'Docker gate NOT RUN.' -ForegroundColor Yellow }
    if ($CompareNative -and -not $Wasm) { throw 'CompareNative requires -Wasm' }
    if ($Wasm) {
        if ($CompareNative) {
            py -3 -m aegiscode wasm validate --trusted --compare --timeout 180
        } else {
            py -3 -m aegiscode wasm validate --trusted --timeout 180
        }
        if ($LASTEXITCODE -ne 0) { throw 'WASM gate failed' }
    } else { Write-Host 'WASM gate NOT RUN.' -ForegroundColor Yellow }
    if ($MultiAgent) {
        py -3 -m aegiscode orchestrate start --model $Model --task 'Revise as funcoes matematicas em Blood e indique testes. Nao execute comandos.' --project aegis_math --source main.blood --budget 4096 --quota 512 --timeout 180
        if ($LASTEXITCODE -ne 0) { throw 'Multi-Agent smoke check failed; consulte orchestrate history' }
    } else { Write-Host 'Multi-Agent gate NOT RUN.' -ForegroundColor Yellow }
    if ($Observability) {
        py -3 -m aegiscode observe summary
        if ($LASTEXITCODE -ne 0) { throw 'Observability summary failed' }
        py -3 -m aegiscode observe metrics
        if ($LASTEXITCODE -ne 0) { throw 'Observability metrics failed' }
        Write-Host 'Telemetry smoke PASS (not a semantic evaluation).' -ForegroundColor Green
    } else { Write-Host 'Observability gate NOT RUN.' -ForegroundColor Yellow }
    if ($Rag) {
        $temp = Join-Path ([IO.Path]::GetTempPath()) ("aegis-rag-" + [Guid]::NewGuid().ToString('N') + ".sqlite3")
        try {
            py -3 -m aegiscode --db $temp rag index --confirm-reviewed
            if ($LASTEXITCODE -ne 0) { throw 'RAG index failed' }
            py -3 -m aegiscode --db $temp rag evaluate --lexical
            if ($LASTEXITCODE -ne 0) { throw 'RAG evaluation failed' }
        } finally {
            if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force }
        }
    } else { Write-Host 'RAG gate NOT RUN.' -ForegroundColor Yellow }
    Write-Host 'QUALITY GATE PASS (selected checks)'  -ForegroundColor Green
} finally {
    Pop-Location
}
