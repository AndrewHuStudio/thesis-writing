param([string]$RhinoSystemDir, [string]$Dotnet, [string]$OutputDirectory, [switch]$Install)

$ErrorActionPreference = 'Stop'
if (-not $RhinoSystemDir) {
    $RhinoSystemDir = (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\McNeel\Rhinoceros\9.0\Install').Path
}
if (-not $Dotnet) {
    $userDotnet = Join-Path $env:LOCALAPPDATA 'Microsoft/dotnet/dotnet.exe'
    $Dotnet = if (Test-Path -LiteralPath $userDotnet -PathType Leaf) { $userDotnet } else { 'dotnet' }
}
$project = Join-Path $PSScriptRoot 'OutpatientRhino.csproj'
$version = ([xml](Get-Content -Raw -LiteralPath $project)).Project.PropertyGroup.Version
$stable = Join-Path $PSScriptRoot "bin/Host-$version"
if (-not $OutputDirectory) { $OutputDirectory = $stable }
if ($Install -and [IO.Path]::GetFullPath($OutputDirectory) -ne [IO.Path]::GetFullPath($stable)) {
    throw 'Use the versioned release output directory when installing the plugin.'
}
& $Dotnet build $project -c Release --nologo --output $OutputDirectory "-p:RhinoSystemDir=$($RhinoSystemDir.TrimEnd('\', '/'))"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$plugin = Get-Item -LiteralPath (Join-Path $OutputDirectory 'OutpatientRhino.rhp')
if ($Install) {
    $key = 'HKCU:\Software\McNeel\Rhinoceros\9.0\Plug-Ins\0156ac98-6880-4a24-8584-d461fa55fb78'
    $registration = Join-Path $key 'PlugIn'
    if (-not (Test-Path -LiteralPath $registration)) {
        throw 'For a first installation, drag the generated OutpatientRhino.rhp into Rhino to register the plugin.'
    }
    $toolbar = Get-Item -LiteralPath ([IO.Path]::ChangeExtension($plugin.FullName, '.rui'))
    Set-ItemProperty -LiteralPath $key -Name RuiFile -Value $toolbar.FullName
    Set-ItemProperty -LiteralPath $registration -Name FileName -Value $plugin.FullName
}
Write-Output $plugin.FullName
