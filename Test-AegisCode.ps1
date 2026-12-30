[CmdletBinding()]
param(
    [switch]$Blood,
    [switch]$AI,
    [string]$Model = "qwen2.5:3b"
)

$ErrorActionPreference = "Stop"

Push-Location $PSScriptRoot

try {
    Write-Host "AEGISCODE LAB v0.4.0" -ForegroundColor Cyan

    py -3 -m compileall -q aegiscode
    if ($LASTEXITCODE -ne 0) {
        throw "Syntax gate failed"
    }

    py -3 -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) {
        throw "Python quality gate failed"
    }

    if ($Blood) {
        $projects = @(
            "aegis_math",
            "aegis_algorithms",
            "aegis_policy",
            "aegis_workflow"
        )

        foreach ($project in $projects) {
            Write-Host "Validating $project" -ForegroundColor Cyan

            py -3 -m aegiscode workflow validate --project $project --trusted --run

            if ($LASTEXITCODE -ne 0) {
                throw "Blood workflow failed: $project"
            }
        }
    }

    if ($AI) {
        py -3 -m aegiscode ai ask --model $Model --mode review --task "Explique o codigo sem executar comandos." --project aegis_math --source main.blood --timeout 180

        if ($LASTEXITCODE -ne 0) {
            throw "Ollama quality gate failed"
        }
    }

    Write-Host "QUALITY GATE PASS (selected checks)" -ForegroundColor Green
}
finally {
    Pop-Location
}
