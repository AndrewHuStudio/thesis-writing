param([Parameter(Mandatory)][string]$PackageDirectory, [switch]$IfNewFeatureVersion)

$ErrorActionPreference = 'Stop'
$source = (Get-Item -LiteralPath $PackageDirectory).FullName
$name = 'OutpatientRhino.rhp'
$candidate = Join-Path $source $name
$version = [Reflection.AssemblyName]::GetAssemblyName($candidate).Version
$key = 'HKCU:\Software\McNeel\Rhinoceros\9.0\Plug-Ins\0156ac98-6880-4a24-8584-d461fa55fb78'
$registration = Join-Path $key 'PlugIn'
if (!(Test-Path -LiteralPath $registration)) {
    if ($IfNewFeatureVersion) { Write-Host 'Automatic upgrades start after initial Rhino registration.'; return }
    throw 'Register the plug-in once in Rhino before using the local release publisher.'
}

# Only ship runtime files, including every local WebView resource. Review folders
# may also contain screenshots and handoff notes.
$items = @($name, 'OutpatientRhino.rui', 'OutpatientRhino.deps.json', 'Assets', 'ChatProgress')
if (Test-Path -LiteralPath (Join-Path $source 'OutpatientRhino.pdb')) { $items += 'OutpatientRhino.pdb' }
function PackageDigest([string]$root) {
    $entries = foreach ($item in $items) {
        $path = Join-Path $root $item
        foreach ($file in (Get-ChildItem -LiteralPath $path -File -Recurse)) {
            $relative = $file.FullName.Substring($root.Length + 1)
            $relative + ' ' + (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
        }
    }
    $lines = [string[]]$entries
    [Array]::Sort($lines, [StringComparer]::Ordinal)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes(($lines -join "`n")))).Replace('-', '') }
    finally { $sha.Dispose() }
}

$mutex = [Threading.Mutex]::new($false, 'Local\MediPlan-Rhino9-Publish')
try {
    try { $locked = $mutex.WaitOne(60000) } catch [Threading.AbandonedMutexException] { $locked = $true }
    if (!$locked) { throw 'A previous release is still being published.' }
    $installed = (Get-ItemProperty -LiteralPath $registration).FileName
    if ($IfNewFeatureVersion -and $installed -and [IO.File]::Exists($installed)) {
        $old = [Reflection.AssemblyName]::GetAssemblyName($installed).Version
        if ([version]::new($version.Major, $version.Minor) -le [version]::new($old.Major, $old.Minor)) {
            Write-Host "Registered release stays at $installed"
            return
        }
    }
    foreach ($asset in 'crew.html','crew.js','crew.css','index.html','progress.js','reply.html','reply.js','reply.css','decision.html','decision.js','decision.css','thinking.html','thinking.js') {
        $file = Get-Item -LiteralPath (Join-Path $source "ChatProgress/$asset")
        if (!$file.Length) { throw "Empty WebView resource: $asset" }
    }
    $digest = PackageDigest $source
    $bin = Join-Path $PSScriptRoot 'bin'
    $release = Join-Path $bin ("Host-" + $version.ToString(3) + "-" + $digest.Substring(0,12))
    if (![IO.Directory]::Exists($release)) {
        $stageName = "publish-" + [guid]::NewGuid().ToString('N')
        $stage = [IO.Directory]::CreateDirectory((Join-Path $bin $stageName)).FullName
        try {
            foreach ($item in $items) { Copy-Item -LiteralPath (Join-Path $source $item) -Destination $stage -Recurse }
            if ((PackageDigest $stage) -ne $digest) { throw 'The candidate changed during publication. Rebuild and retry.' }
            [IO.Directory]::Move($stage, $release)
        } finally {
            if ([IO.Directory]::Exists($stage) -and [IO.Path]::GetDirectoryName($stage) -eq [IO.Path]::GetFullPath($bin) -and
                [IO.Path]::GetFileName($stage) -eq $stageName) { Remove-Item -LiteralPath $stage -Recurse -Force }
        }
    } elseif ((PackageDigest $release) -ne $digest) { throw "Published package has changed on disk: $release" }

    $plugin = Join-Path $release $name
    $toolbar = [IO.Path]::ChangeExtension($plugin, '.rui')
    $oldToolbar = (Get-ItemProperty -LiteralPath $key).RuiFile
    Set-ItemProperty -LiteralPath $key -Name RuiFile -Value $toolbar
    try { Set-ItemProperty -LiteralPath $registration -Name FileName -Value $plugin }
    catch {
        if ($null -eq $oldToolbar) { Remove-ItemProperty -LiteralPath $key -Name RuiFile }
        else { Set-ItemProperty -LiteralPath $key -Name RuiFile -Value $oldToolbar }
        throw
    }
    Write-Host "Registered Rhino release: $plugin"
    Write-Output $plugin
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
