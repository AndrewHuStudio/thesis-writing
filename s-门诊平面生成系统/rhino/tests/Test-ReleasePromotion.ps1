$ErrorActionPreference = 'Stop'
$id = [guid]::NewGuid().ToString('N')
$tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$work = [IO.Directory]::CreateDirectory((Join-Path $tempRoot "MediPlanPublish-$id")).FullName
$registryPath = "Software\MediPlanPublishTest-$id"
$sandbox = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($registryPath)
$sandbox.Dispose()
try {
    # Shadow HKCU only in this script's scope. Publication exercises the real
    # registry provider against disposable keys.
    $null = New-PSDrive -Name HKCU -Scope Local -PSProvider Registry -Root "HKEY_CURRENT_USER\$registryPath"
    $key = 'HKCU:\Software\McNeel\Rhinoceros\9.0\Plug-Ins\0156ac98-6880-4a24-8584-d461fa55fb78'
    $registration = Join-Path $key 'PlugIn'
    $null = New-Item -Path $registration -Force
    $publisher = Join-Path $work 'Publish-Rhino.ps1'
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot '../Publish-Rhino.ps1') -Destination $publisher
    function MakePackage([string]$version) {
        $dir = [IO.Directory]::CreateDirectory((Join-Path $work $version)).FullName
        $type = 'Release' + $version.Replace('.','') + $id
        Add-Type -TypeDefinition "[assembly: System.Reflection.AssemblyVersion(`"$version`")] public class $type {}" -OutputAssembly (Join-Path $dir 'OutpatientRhino.rhp')
        $null = [IO.Directory]::CreateDirectory((Join-Path $dir 'ChatProgress'))
        $null = [IO.Directory]::CreateDirectory((Join-Path $dir 'Assets'))
        foreach ($asset in 'crew.html','crew.js','crew.css','index.html','progress.js','reply.html','reply.js','reply.css','decision.html','decision.js','decision.css','thinking.html','thinking.js') {
            [IO.File]::WriteAllText((Join-Path $dir "ChatProgress/$asset"), $asset)
        }
        foreach ($file in 'OutpatientRhino.rui','OutpatientRhino.deps.json','Assets/test.txt') {
            [IO.File]::WriteAllText((Join-Path $dir $file), $file)
        }
        return $dir
    }
    function CheckRegistered([string]$expected) {
        $actual = (Get-ItemProperty $registration).FileName
        if (!$expected -or $actual -ne $expected) { throw "Unexpected registration: $actual (expected $expected)" }
        if ((Get-ItemProperty $key).RuiFile -ne [IO.Path]::ChangeExtension($expected,'.rui')) { throw 'Toolbar mismatch' }
    }
    $original = MakePackage '0.5.30'
    $first = & $publisher $original
    CheckRegistered $first
    $patch = MakePackage '0.5.31'
    $null = & $publisher $patch -IfNewFeatureVersion
    CheckRegistered $first
    $minor = MakePackage '0.6.0'
    $second = & $publisher $minor -IfNewFeatureVersion
    CheckRegistered $second
    $null = & $publisher $original -IfNewFeatureVersion
    CheckRegistered $second
    $major = MakePackage '1.0.0'
    $third = & $publisher $major -IfNewFeatureVersion
    CheckRegistered $third
    if ((& $publisher $major) -ne $third) { throw 'Repeated publication changed the installed path' }
    [IO.File]::WriteAllText((Join-Path $major 'ChatProgress/crew.js'), 'new bundle')
    $different = & $publisher $major
    CheckRegistered $different
    if ($different -eq $third) { throw 'A changed WebView bundle reused a published directory' }
    [IO.File]::WriteAllText((Join-Path $major 'ChatProgress/crew.js'), '')
    $rejected = $false
    try { $null = & $publisher $major } catch { $rejected = $true }
    if (!$rejected) { throw 'Incomplete package was accepted' }
    CheckRegistered $different
    Write-Output 'PASS: major/minor auto-upgrade, patch and downgrade skipped, matching toolbar, repeat install, WebView-only update, failed publication retains release.'
} finally {
    [Microsoft.Win32.Registry]::CurrentUser.DeleteSubKeyTree($registryPath)
    if ([IO.Path]::GetDirectoryName($work) -eq $tempRoot.TrimEnd('\') -and
        [IO.Path]::GetFileName($work) -eq "MediPlanPublish-$id") {
        Remove-Item -LiteralPath $work -Recurse -Force
    }
}
