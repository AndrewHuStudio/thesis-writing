param([Parameter(Mandatory)][string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath $PSScriptRoot).Parent.Parent.FullName
$backendCase = Join-Path $root 's-门诊平面生成系统/backend/examples/jiaxing_nuclear_medicine.json'
$reader = Join-Path $root 'e-实验评估/20261203_儿科单元任务书面积对照/rhino_readback.py'
$env:MEDIPLAN_AREA_PLUGIN = (Resolve-Path -LiteralPath (Join-Path $root 's-门诊平面生成系统/rhino/bin/BriefAreaReview/OutpatientRhino.rhp')).Path
$work = (New-Item -ItemType Directory -Path (Join-Path $env:TEMP ('jiaxing-rhino-' + [guid]::NewGuid().ToString('N')))).FullName
if (Test-Path -LiteralPath $OutputDirectory) {throw 'Provide a new output directory.'}
$case = [IO.File]::ReadAllText($backendCase) | ConvertFrom-Json
$inputJson = @{ site = @{ boundary = $case.boundary; entrance_edge = $case.entrance_edge } } | ConvertTo-Json -Depth 8
[IO.File]::WriteAllText((Join-Path $work 'input.json'), $inputJson)
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'jiaxing_rerank/10020.json') -Destination (Join-Path $work 'report.json')
# Parse original report text in .NET so IronPython never ASCII-encodes the Chinese case assumptions.
$code = [IO.File]::ReadAllText($reader)
$old = 'element(load("report.json"))'
if (-not $code.Contains($old)) {throw 'Check the Rhino reader interface.'}
$code = $code.Replace($old, 'JsonDocument.Parse(io.open(os.path.join(CASE, "report.json"), encoding="utf-8").read(), JsonDocumentOptions()).RootElement.Clone()')
$code = $code.Replace('儿科单元.3dm', '嘉兴核医学_10020.3dm')
$scriptFile = Join-Path $work 'rhino_readback.py'
[IO.File]::WriteAllText($scriptFile, $code)
$env:MEDIPLAN_AREA_CASE = $work
$rhinoDir = (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\McNeel\Rhinoceros\9.0\Install').Path
$process = Start-Process -FilePath (Join-Path $rhinoDir 'Rhino.exe') -ArgumentList @('/new','/nosplash','/notemplate',('/runscript="_-RunPythonScript ('+$scriptFile+')"')) -WindowStyle Hidden -PassThru
$timeout = [datetime]::UtcNow.AddSeconds(110)
while (-not $process.HasExited -and [datetime]::UtcNow -lt $timeout) {Start-Sleep -Milliseconds 400}
$errorFile = Join-Path $work 'rhino-error.txt'
if (Test-Path -LiteralPath $errorFile) {throw [IO.File]::ReadAllText($errorFile)}
if (-not (Test-Path -LiteralPath (Join-Path $work 'readback.json'))) {throw "No Rhino readback in $work"}
$dest = (New-Item -ItemType Directory -Path $OutputDirectory).FullName
foreach ($file in @('readback.json', '嘉兴核医学_10020.3dm')) {
    Copy-Item -LiteralPath (Join-Path $work $file) -Destination $dest
}
