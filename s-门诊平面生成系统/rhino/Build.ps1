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
$releaseBuild = !$OutputDirectory -or $Install
$staging = Join-Path $PSScriptRoot "bin/ReleaseBuild-$version"
if ($Install -and $OutputDirectory) {
    $legacy = Join-Path $PSScriptRoot "bin/Host-$version"
    if ([IO.Path]::GetFullPath($OutputDirectory) -notin $legacy, $staging) {
        throw 'Use -Install without a custom output directory to install a release build.'
    }
}
if ($releaseBuild) { $OutputDirectory = $staging }
& $Dotnet build $project -c Release --nologo --output $OutputDirectory "-p:RhinoSystemDir=$($RhinoSystemDir.TrimEnd('\', '/'))"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$plugin = Get-Item -LiteralPath (Join-Path $OutputDirectory 'OutpatientRhino.rhp')
if ($releaseBuild) {
    $published = & (Join-Path $PSScriptRoot 'Publish-Rhino.ps1') -PackageDirectory $plugin.Directory.FullName -IfNewFeatureVersion:(!$Install)
    if ($published) {
        $bin = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'bin')) + [IO.Path]::DirectorySeparatorChar
        $windows = Get-Process -Name Rhino -ErrorAction SilentlyContinue | Where-Object {
            $_.SessionId -eq [Diagnostics.Process]::GetCurrentProcess().SessionId -and $_.MainWindowHandle -ne 0
        }
        foreach ($window in $windows) {
            try {
                $hostPlugin = $window.Modules | Where-Object { $_.ModuleName -eq 'OutpatientRhino.rhp' -and
                    $_.FileName.StartsWith($bin, [StringComparison]::OrdinalIgnoreCase) } | Select-Object -First 1
                if ($hostPlugin -and $hostPlugin.FileName -ne $published) {
                    $null = & (Join-Path $PSScriptRoot 'Watch-Rhino.ps1') -ApplyInstalledOnce -RhinoProcessId $window.Id
                }
            } catch { Write-Warning "Release registered for next start. Rhino $($window.Id): $_" }
        }
        Write-Output $published
        return
    }
}
Write-Output $plugin.FullName
