[CmdletBinding()]
param([switch]$Blood, [switch]$AI, [string]$Model = "qwen2.5:3b")
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    py -3 -m compileall -q aegiscode
    if ($LASTEXITCODE -ne 0) { throw 'Syntax gate failed' }
    py -3 -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Python quality gate failed' }
    if ($Blood) {
        if (-not (Get-Command blood -ErrorAction SilentlyContinue)) { throw 'Blood not found in PATH' }
        foreach ($module in @('aegis_math','aegis_algorithms','aegis_policy')) {
            foreach ($command in @('check','test','run')) {
                if ($command -eq 'run') {
                    py -3 -m aegiscode run --project $module --trusted
                } else {
                    py -3 -m aegiscode $command --project $module
                }
                if ($LASTEXITCODE -ne 0) { throw "Blood gate failed: $module / $command" }
            }
        }
    } else { Write-Host 'Blood gate NOT RUN. Use -Blood for native verification.' -ForegroundColor Yellow }
    if ($AI) {
        py -3 -m aegiscode ai ask --model $Model --mode review --task "Explique o codigo sem executar comandos." --project aegis_math --source main.blood --timeout 180
        if ($LASTEXITCODE -ne 0) { throw 'Ollama smoke check failed' }
    } else { Write-Host 'Ollama gate NOT RUN. Use -AI to test a local model.' -ForegroundColor Yellow }
    Write-Host 'QUALITY GATE PASS (selected checks)'  -ForegroundColor Green
} finally { Pop-Location }
