param([int]$TimeoutSeconds = 240, [string]$PluginDirectory = 'bin/FlowReview')

$ErrorActionPreference = 'Stop'
$rhino = (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\McNeel\Rhinoceros\9.0\Install').Path
$pluginRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$output = Join-Path $pluginRoot ('bin/StreamReviewTests/' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$null = New-Item -ItemType Directory -Path $output -Force
$names = @('MEDIPLAN_STREAM_TEST_DIR','MEDIPLAN_STREAM_TEST_RHP','MEDIPLAN_STREAM_FIXTURE','MEDIPLAN_REVIEW_HOME')
$before = @{}
foreach ($name in $names) { $before[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
try {
    $env:MEDIPLAN_STREAM_TEST_DIR = $output
    $env:MEDIPLAN_STREAM_TEST_RHP = Join-Path (Join-Path $pluginRoot $PluginDirectory) 'OutpatientRhino.rhp'
    $env:MEDIPLAN_STREAM_FIXTURE = [IO.Path]::GetFullPath((Join-Path $pluginRoot '../backend/examples/片区综合医院_首层需求草稿.json'))
    $env:MEDIPLAN_REVIEW_HOME = Join-Path $output 'review-disabled'
    if (-not (Test-Path -LiteralPath $env:MEDIPLAN_STREAM_TEST_RHP)) { throw "Build $PluginDirectory first." }
    $script = Join-Path $PSScriptRoot 'FloorConversationSmoke.py'
    $arguments = @('/new', '/nosplash', '/notemplate', ('/runscript="_-RunPythonScript (' + $script + ')"'))
    $process = Start-Process -FilePath (Join-Path $rhino 'Rhino.exe') -ArgumentList $arguments -WindowStyle Hidden -PassThru
    $record = @{ process=$process.Id; directory=$output }
    $record | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $pluginRoot 'bin/StreamReviewTests/current.json') -Encoding UTF8
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    $result = Join-Path $output 'result.txt'
    while (-not (Test-Path -LiteralPath $result) -and [DateTime]::UtcNow -lt $deadline) {
        if ($process.HasExited) { break }
        Start-Sleep -Milliseconds 500
    }
    if (-not (Test-Path -LiteralPath $result)) {
        # Only this disposable /new process inherits the fixture settings above.
        if (-not $process.HasExited) { Stop-Process -Id $process.Id }
        throw "Disposable Rhino did not finish. Inspect $output"
    }
    $message = Get-Content -Raw -LiteralPath $result -Encoding UTF8
    $record['result'] = $message
    $record['fixture_only'] = $true
    $record['passed'] = $message.StartsWith('PASS:')
    $record | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $output 'validation.json') -Encoding UTF8
    Write-Output $message
    Write-Output $output
    if (-not $record.passed) { throw 'Rhino conversation stream checks failed.' }
}
finally {
    foreach ($name in $names) { [Environment]::SetEnvironmentVariable($name, $before[$name], 'Process') }
}
