param([int]$RhinoProcessId = 0, [switch]$Stop, [switch]$ApplyInstalledOnce)

$ErrorActionPreference = 'Stop'
$liveDir = Join-Path $PSScriptRoot 'bin/Live'
$null = [IO.Directory]::CreateDirectory($liveDir)
$lockPath = Join-Path $liveDir 'watch.lock'
$watchPath = Join-Path $liveDir 'watch.json'
$stopPath = Join-Path $liveDir 'stop.txt'

if ($Stop) {
    if (Test-Path -LiteralPath $watchPath) {
        $watch = Get-Content -Raw -Encoding UTF8 -LiteralPath $watchPath | ConvertFrom-Json
        [IO.File]::WriteAllText($stopPath, [string]$watch.watcher_started)
        Write-Host '已请求停止实时更新。当前 Rhino 与模型文档会继续打开。'
    }
    return
}
if ($ApplyInstalledOnce -and !$RhinoProcessId) { throw 'Specify the Rhino process for this one-time panel update.' }
try { $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None') }
catch [IO.IOException] {
    if ($ApplyInstalledOnce) { throw 'A development watcher is using the panel update channel.' }
    Write-Host "此项目的监听已在运行。状态记录在 $watchPath"; return
}

$started = (Get-Process -Id $PID).StartTime.ToUniversalTime().Ticks.ToString()
$encoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $encoding
$staging = Join-Path $liveDir 'stage'
$rhinoSystem = (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\McNeel\Rhinoceros\9.0\Install').Path
$rhinoCode = Join-Path $rhinoSystem 'RhinoCode.exe'
$buildId = ''
$targetPid = -1

function SourceStamp {
    # Traverse source directories, excluding package stores and build products before descending.
    $pending = [Collections.Generic.Stack[string]]::new()
    $pending.Push($PSScriptRoot)
    $list = [Collections.Generic.List[string]]::new()
    while ($pending.Count) {
        $dir = $pending.Pop()
        foreach ($item in [IO.DirectoryInfo]::new($dir).EnumerateFileSystemInfos()) {
            if ($item -is [IO.DirectoryInfo]) {
                if ($item.Name -notin 'bin','obj','dist','node_modules','tests','.git','dev' -and
                    -not ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { $pending.Push($item.FullName) }
            } elseif ($item.Extension -in '.cs','.csproj','.xaml','.png','.js','.jsx','.css','.html','.json','.rui') {
                $list.Add("$($item.FullName)|$($item.Length)|$($item.LastWriteTimeUtc.Ticks)")
            }
        }
    }
    $list.Sort([StringComparer]::Ordinal)
    return ($list -join "`n")
}

function PublishWatch {
    $data = [ordered]@{watcher_pid=$PID; watcher_started=$started; rhino_pid=$targetPid; build=$buildId}
    $temp = $watchPath + '.tmp'
    [IO.File]::WriteAllText($temp, ($data | ConvertTo-Json -Compress), $encoding)
    if ([IO.File]::Exists($watchPath)) { [IO.File]::Replace($temp,$watchPath,[System.Management.Automation.Language.NullString]::Value) }
    else { [IO.File]::Move($temp,$watchPath) }
}

function FindTarget {
    $all = @(Get-Process -Name Rhino -ErrorAction SilentlyContinue | Where-Object {
        $_.SessionId -eq [Diagnostics.Process]::GetCurrentProcess().SessionId })
    if ($RhinoProcessId) {
        if ($all.Id -contains $RhinoProcessId) { return $RhinoProcessId }
        return 0
    }
    if ($targetPid -gt 0 -and $all.Id -contains $targetPid) { return $targetPid }
    if ($all.Count -eq 1) { return $all[0].Id }
    return 0
}

function AttachExisting {
    # Modern RHPs discover watch.json on their UI timer. For older loaded RHPs
    # use Rhino's instance-addressed script server, never launch a Rhino instance.
    $instances = (& $rhinoCode list --json | Out-String) | ConvertFrom-Json
    $target = @($instances | Where-Object { $_.processId -eq $targetPid }) | Select-Object -First 1
    if ($null -ne $target -and $target.pipeId) {
        $path = Join-Path $PSScriptRoot 'dev/AttachLive.py'
        & $rhinoCode -r $target.pipeId command ("-_RunPythonScript (" + $path + ")")
    }
}

function CopyPanelBuild([string]$from) {
    $revision = [guid]::NewGuid().ToString('N')
    $destination = [IO.Directory]::CreateDirectory((Join-Path $liveDir $revision)).FullName
    foreach ($name in 'OutpatientRhino.rhp','ChatProgress') {
        Copy-Item -LiteralPath (Join-Path $from $name) -Destination $destination -Recurse
    }
    if (Test-Path -LiteralPath (Join-Path $from 'BackendRuntime')) {
        Copy-Item -LiteralPath (Join-Path $from 'BackendRuntime') -Destination $destination -Recurse
    }
    $symbols = Join-Path $from 'OutpatientRhino.pdb'
    if (Test-Path -LiteralPath $symbols) { Copy-Item -LiteralPath $symbols -Destination $destination }
    [IO.File]::WriteAllText((Join-Path $destination '.outpatient-build'), $revision, $encoding)
    return $revision
}

function RemoveIdleBuilds {
    if (Get-Process -Name Rhino -ErrorAction SilentlyContinue) { return }
    $root = [IO.Path]::GetFullPath($liveDir)
    foreach ($dir in (Get-Item -LiteralPath $root).EnumerateDirectories()) {
        if ($dir.Name -eq $buildId -or $dir.Name -notmatch '^[a-f0-9]{32}$' -or
            $dir.Parent.FullName -ne $root -or ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint)) { continue }
        $marker = Join-Path $dir.FullName '.outpatient-build'
        if (![IO.File]::Exists($marker) -or [IO.File]::ReadAllText($marker) -ne $dir.Name) { continue }
        # Remove only the published files. Leave unrecognised user additions in place.
        $web = Join-Path $dir.FullName 'ChatProgress'
        if (Test-Path -LiteralPath $web -PathType Container) {
            if ((Get-Item -LiteralPath $web).Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
            foreach ($asset in 'index.html','progress.js','thinking.html','thinking.js','reply.html','reply.js','reply.css',
                               'topology.html','topology.js','topology.css','decision.html','decision.js','decision.css','crew.html','crew.js','crew.css','agent-marks.svg',
                               'avatar-task.png','avatar-gcn.png','avatar-generation.png','avatar-evaluation.png') {
                [IO.File]::Delete((Join-Path $web $asset))
            }
            if (![IO.Directory]::GetFileSystemEntries($web).Length) { [IO.Directory]::Delete($web) }
        }
        foreach ($name in 'OutpatientRhino.rhp','OutpatientRhino.pdb','.outpatient-build') {
            [IO.File]::Delete((Join-Path $dir.FullName $name))
        }
        if (![IO.Directory]::GetFileSystemEntries($dir.FullName).Length) { [IO.Directory]::Delete($dir.FullName) }
    }
}

try {
    if ($ApplyInstalledOnce) {
        $targetPid = FindTarget
        if (!$targetPid) { throw "Rhino process $RhinoProcessId is no longer running." }
        $key = 'HKCU:\Software\McNeel\Rhinoceros\9.0\Plug-Ins\0156ac98-6880-4a24-8584-d461fa55fb78\PlugIn'
        $installed = Get-Item -LiteralPath (Get-ItemProperty -LiteralPath $key).FileName
        $buildId = CopyPanelBuild $installed.Directory.FullName
        PublishWatch
        $deadline = [DateTime]::UtcNow.AddSeconds(60)
        $statusPath = Join-Path $liveDir "session-$targetPid.json"
        do {
            if (Test-Path -LiteralPath $statusPath) {
                $status = Get-Content -LiteralPath $statusPath -Encoding UTF8 -Raw | ConvertFrom-Json
                if ($status.build -eq $buildId) {
                    if ($status.state -eq 'loaded') {
                        $expected = Join-Path (Join-Path $liveDir $buildId) 'OutpatientRhino.rhp'
                        if ($status.rhino_pid -ne $targetPid -or $status.view_assembly -ne $expected -or
                            (Get-FileHash -LiteralPath $expected).Hash -ne (Get-FileHash -LiteralPath $installed.FullName).Hash) {
                            throw 'Rhino acknowledged a different panel assembly.'
                        }
                        Write-Output $status; return
                    }
                    if ($status.state -eq 'load_failed') { throw $status.error }
                }
            }
            Start-Sleep -Milliseconds 500
        } while ([DateTime]::UtcNow -lt $deadline -and (FindTarget))
        throw 'Rhino has not acknowledged the panel update; the installed release will load on next start.'
    }
    PublishWatch
    $previous = $null
    $attempted = $null
    $lastAttach = [DateTime]::MinValue
    $notice = ''
    while ($true) {
        try {
            if ([IO.File]::Exists($stopPath) -and [IO.File]::ReadAllText($stopPath) -eq $started) { break }
            $stamp = SourceStamp
            if ($stamp -eq $previous -and $stamp -ne $attempted) {
                $attempted = $stamp
                Write-Host '正在构建 Rhino 面板…'
                # Invoke the build in its own PowerShell process: a failed build must
                # not exit the watcher or affect the published revision.
                & powershell.exe -NoProfile -File (Join-Path $PSScriptRoot 'Build.ps1') -OutputDirectory $staging
                if ($LASTEXITCODE -eq 0 -and (SourceStamp) -eq $stamp) {
                    $buildId = CopyPanelBuild $staging
                    PublishWatch
                    Write-Host ("已发布 " + $buildId.Substring(0,8))
                } elseif ($LASTEXITCODE -ne 0) { Write-Host '构建未通过，Rhino 保留上一次成功的面板；下次保存后重试。' }
            }
            $previous = $stamp
            $nextPid = FindTarget
            if ($nextPid -ne $targetPid) {
                $targetPid = $nextPid
                PublishWatch
                $lastAttach = [DateTime]::MinValue
                if ($targetPid) { Write-Host "连接已打开的 Rhino PID $targetPid" }
                else {
                    Write-Host '等待已打开的 Rhino。多个窗口时可指定 -RhinoProcessId。'
                    RemoveIdleBuilds
                }
            }
            if ($targetPid -gt 0 -and $buildId) {
                $statusPath = Join-Path $liveDir "session-$targetPid.json"
                $status = if ([IO.File]::Exists($statusPath)) { Get-Content -Raw -Encoding UTF8 -LiteralPath $statusPath | ConvertFrom-Json }
                if ($status -and $status.build -eq $buildId) {
                    $message = "$($status.state) · Rhino $targetPid · $($buildId.Substring(0,8)) $($status.error)"
                    if ($notice -ne $message) { Write-Host $message; $notice=$message }
                } elseif ((!$status -or (Get-Item -LiteralPath $statusPath).LastWriteTime -lt (Get-Process -Id $targetPid -ErrorAction SilentlyContinue).StartTime) -and
                          ([DateTime]::UtcNow - $lastAttach).TotalSeconds -gt 12) {
                    $lastAttach = [DateTime]::UtcNow
                    AttachExisting
                }
            }
        } catch [IO.IOException] {
            Write-Warning $_.Exception.Message
            $attempted = $null
        }
        Start-Sleep -Milliseconds 650
    }
} finally {
    if ([IO.File]::Exists($watchPath)) { [IO.File]::Delete($watchPath) }
    $lock.Dispose()
}
