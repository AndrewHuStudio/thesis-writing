param([string]$Python = (Get-Command python).Source)
$ErrorActionPreference = 'Stop'
$system = (Get-ItemProperty 'HKLM:/SOFTWARE/McNeel/Rhinoceros/9.0/Install').Path.TrimEnd('\')
$sdk = Join-Path $env:LOCALAPPDATA 'Microsoft/dotnet/dotnet.exe'
if (!(Test-Path $sdk)) { $sdk = 'dotnet' }
$out = Join-Path $PSScriptRoot 'dist'
& $sdk build "$PSScriptRoot/rhino/Host.csproj" -c Release -o $out "-p:RhinoSystemDir=$system"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Copy-Item "$PSScriptRoot/runtime/server.py" $out
[IO.File]::WriteAllText("$out/python.path", $Python)
& $Python "$PSScriptRoot/release.py"
exit $LASTEXITCODE
