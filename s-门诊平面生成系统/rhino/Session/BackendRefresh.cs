using Eto.Forms;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private readonly UITimer refreshTimer = new() { Interval = 0.75 };
    private const string DirectoryReadError = "后端目录暂时无法读取，正在等待恢复。";
    private bool directoryUnreadable;
    private string? backendDirectory;
    private string? observedFiles;
    private bool refreshPending;
    private bool trackLocalPreview;

    private void ConnectRefresh()
    {
        var root = BackendClient.FindRoot();
        backendDirectory = root is null ? null : Path.Combine(root, "s-门诊平面生成系统", "backend");
        observedFiles = null;
        refreshPending = false;
        directoryUnreadable = false;
        if (root is null)
            ShowStatus("请右击面板空白处，选择「设置项目目录」。");
        CheckBackend(this, EventArgs.Empty);
    }

    private void CheckBackend(object? sender, EventArgs args)
    {
        if (backendDirectory is null)
            return;
        string snapshot;
        try
        {
            snapshot = string.Join("\n", new DirectoryInfo(backendDirectory).EnumerateFiles("*.py", SearchOption.AllDirectories)
                .Where(file => !file.FullName.StartsWith(Path.Combine(backendDirectory, "tests") + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                .OrderBy(file => file.FullName, StringComparer.Ordinal)
                .Select(file => $"{file.FullName}:{file.Length}:{file.LastWriteTimeUtc.Ticks}"));
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            if (!directoryUnreadable) ShowStatus(DirectoryReadError);
            directoryUnreadable = true;
            refreshPending = true;
            return;
        }
        if (directoryUnreadable && status.Text == DirectoryReadError) ShowStatus("");
        directoryUnreadable = false;
        if (snapshot != observedFiles)
        {
            refreshPending |= observedFiles is not null;
            observedFiles = snapshot;
            return; // Wait for one stable sample after a save or rename.
        }
        if (!refreshPending || session.Running is not null)
            return;
        refreshPending = false;
    }
}
