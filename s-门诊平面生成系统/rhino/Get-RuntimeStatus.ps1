param([string[]]$PackageDirectory, [string]$ReviewDirectory = (Join-Path $env:LOCALAPPDATA 'OutpatientRhino/review'), [int]$RhinoProcessId)
$ErrorActionPreference = 'Stop'
$key = 'HKCU:\Software\McNeel\Rhinoceros\9.0\Plug-Ins\0156ac98-6880-4a24-8584-d461fa55fb78\PlugIn'
$registered = (Get-ItemProperty -LiteralPath $key).FileName
$source = ([xml](Get-Content -LiteralPath (Join-Path $PSScriptRoot 'OutpatientRhino.csproj') -Raw)).Project.PropertyGroup.Version
function Identity([string]$file) {
    if (!$file -or !(Test-Path -LiteralPath $file -PathType Leaf)) { return }
    $rhp = Get-Item -LiteralPath $file
    $assets = [ordered]@{}
    foreach ($name in 'ChatProgress/crew.js','ChatProgress/progress.js','ChatProgress/reply.js','ChatProgress/agent-marks.svg','BackendRuntime/run.py') {
        $path = Join-Path $rhp.Directory.FullName $name
        if (Test-Path -LiteralPath $path -PathType Leaf) { $assets[$name] = (Get-FileHash -LiteralPath $path).Hash }
    }
    [ordered]@{path=$rhp.FullName; version=[Reflection.AssemblyName]::GetAssemblyName($file).Version.ToString()
        assembly_sha256=(Get-FileHash -LiteralPath $file).Hash; written_utc=$rhp.LastWriteTimeUtc.ToString('o'); resources=$assets}
}
$turns = Join-Path $ReviewDirectory 'turns'
$recent = if (Test-Path -LiteralPath $turns) { Get-ChildItem -LiteralPath $turns -Directory | Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 100 }
$observations = foreach ($rhino in Get-Process Rhino -ErrorAction SilentlyContinue) {
    if ($RhinoProcessId -and $rhino.Id -ne $RhinoProcessId) { continue }
    $hostPath = @($rhino.Modules | Where-Object ModuleName -eq 'OutpatientRhino.rhp' | ForEach-Object FileName)
    $sessionFile = Join-Path $PSScriptRoot ("bin/Live/session-" + $rhino.Id + ".json")
    $ack = if ((Test-Path -LiteralPath $sessionFile) -and (Get-Item $sessionFile).LastWriteTimeUtc -ge $rhino.StartTime.ToUniversalTime()) {
        Get-Content -LiteralPath $sessionFile -Raw -Encoding UTF8 | ConvertFrom-Json
    }
    $turn = $null
    $runtime = $null
    foreach ($folder in $recent) {
        $header = Join-Path $folder.FullName 'turn.json'
        if ($folder.LastWriteTimeUtc -lt $rhino.StartTime.ToUniversalTime() -or !(Test-Path -LiteralPath $header)) { continue }
        $candidate = Get-Content -LiteralPath $header -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($candidate.process -ne $rhino.Id) { continue }
        $turn = $candidate
        foreach ($log in Get-ChildItem -LiteralPath $folder.FullName -Filter '*.jsonl') {
            $line = Get-Content -LiteralPath $log.FullName -Encoding UTF8 | Select-String -Pattern '"kind":\s*"runtime"' | Select-Object -First 1
            if ($line) { $runtime = $line.Line | ConvertFrom-Json; break }
        }
        if ($runtime) { break }
    }
    $readOnlyProbe = $null
    $probeRoot = Join-Path $PSScriptRoot ("bin/Live/probes/" + $rhino.Id)
    if (Test-Path -LiteralPath $probeRoot) {
        $probeFile = Get-ChildItem -LiteralPath $probeRoot -Recurse -Filter 'panel.json' |
            Where-Object LastWriteTimeUtc -ge $rhino.StartTime.ToUniversalTime() | Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
        if ($probeFile) {
            $readOnlyProbe = Get-Content -LiteralPath $probeFile.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($readOnlyProbe.result -eq 'returned' -and (!$ack -or $readOnlyProbe.assembly -eq $ack.view_assembly)) {
                $probeLog = Get-ChildItem -LiteralPath $probeFile.DirectoryName -Filter '*.jsonl' | Select-Object -First 1
                $line = Get-Content -LiteralPath $probeLog.FullName -Encoding UTF8 | Select-String -Pattern '"kind":\s*"runtime"' | Select-Object -First 1
                if ($line) { $runtime = $line.Line | ConvertFrom-Json }
            }
        }
    }
    [ordered]@{pid=$rhino.Id; started_utc=$rhino.StartTime.ToUniversalTime().ToString('o')
        host=@($hostPath | ForEach-Object { Identity $_ }); hot_update=$ack; read_only_probe=$readOnlyProbe
        recorded_view=$turn.view_assembly; recorded_build=$turn.view_build; observed_backend=$runtime}
}
[ordered]@{source_version=$source; registered=(Identity $registered); processes=@($observations)
    candidates=@(foreach ($dir in $PackageDirectory) { Identity (Join-Path $dir 'OutpatientRhino.rhp') })} | ConvertTo-Json -Depth 8
