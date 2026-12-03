param([Parameter(Mandatory)][string]$PluginDirectory, [int]$TimeoutSeconds = 210)

$ErrorActionPreference = 'Stop'
$product = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$root = Split-Path $product -Parent
$build = (Resolve-Path (Join-Path $PluginDirectory 'OutpatientRhino.rhp')).Path
$work = Join-Path $env:TEMP ('MediPlanDocument-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $work
$fixture = Join-Path (Join-Path $work (Split-Path $product -Leaf)) 'backend'
$null = New-Item -ItemType Directory -Path $fixture -Force
$python = Join-Path $root '.venv/gcn-win/Scripts/python.exe'
& $python -m venv --without-pip (Join-Path $work '.venv/gcn-win')
if ($LASTEXITCODE -ne 0) { throw 'Could not create the isolated test interpreter.' }
@'
import json
import os
import sys
import time

request = json.load(sys.stdin)
with open(os.path.join(os.environ['MEDIPLAN_DOCUMENT_TEST'], 'requests.jsonl'), 'a', encoding='utf8') as stream:
    print(json.dumps(dict(operation=sys.argv[1], request=request)), file=stream)
if request.get('message') == 'wait-switch':
    time.sleep(60)
print(json.dumps(dict(kind='result', message='Read-only fixture receipt', action='final', status='completed')), flush=True)
'@ | Set-Content -LiteralPath (Join-Path $fixture 'run.py') -Encoding UTF8
$keys = @('OUTPATIENT_REPO_ROOT','MEDIPLAN_DOCUMENT_TEST','MEDIPLAN_DOCUMENT_RHP','MEDIPLAN_REVIEW_HOME')
$prior = @{}
foreach ($key in $keys) { $prior[$key] = [Environment]::GetEnvironmentVariable($key, 'Process') }
try {
    $env:OUTPATIENT_REPO_ROOT = $work
    $env:MEDIPLAN_DOCUMENT_TEST = $work
    $env:MEDIPLAN_DOCUMENT_RHP = $build
    $env:MEDIPLAN_REVIEW_HOME = Join-Path $work 'review'
    $rhino = Join-Path (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\McNeel\Rhinoceros\9.0\Install').Path 'Rhino.exe'
    $script = Join-Path $PSScriptRoot 'DocumentOwnershipSmoke.py'
    $proc = Start-Process $rhino -ArgumentList @('/new','/nosplash','/notemplate',('/runscript="_-RunPythonScript (' + $script + ')"')) -WindowStyle Hidden -PassThru
    $record = Join-Path $work 'result.txt'
    Write-Output "Disposable Rhino PID $($proc.Id) - $work"
    $limit = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    while (-not (Test-Path $record) -and -not $proc.HasExited -and [DateTime]::UtcNow -lt $limit) {
        Start-Sleep -Milliseconds 400
    }
    if (-not (Test-Path $record)) {
        if (-not $proc.HasExited) { $proc.Kill() }
        throw "No result from disposable Rhino. See $work"
    }
    $result = Get-Content -Raw -LiteralPath $record -Encoding UTF8
    Write-Output $result
    if (-not $result.StartsWith('PASS:')) { throw 'Document ownership acceptance failed.' }
}
finally {
    foreach ($key in $keys) { [Environment]::SetEnvironmentVariable($key, $prior[$key], 'Process') }
}
