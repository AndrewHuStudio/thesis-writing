using System.Diagnostics;
using System.Text;
using System.Text.Json;
using Eto.Forms;

namespace OutpatientRhino;

internal sealed class BackendClient
{
    private const string BackendRelative = "s-门诊平面生成系统/backend/run.py";
    private const string PythonRelative = ".venv/gcn-win/Scripts/python.exe";
    private const string SettingKey = "OutpatientRepositoryRoot";

    internal static string? FindRoot()
    {
        var candidates = new[] { Environment.GetEnvironmentVariable("OUTPATIENT_REPO_ROOT"),
            Rhino.PlugIns.PlugIn.Find(typeof(OutpatientPlugin).GUID)?.Settings.GetString(SettingKey, ""), Path.GetDirectoryName(typeof(BackendClient).Assembly.Location) };
        foreach (var candidate in candidates)
        {
            if (string.IsNullOrWhiteSpace(candidate) || !Directory.Exists(candidate))
                continue;
            var path = new DirectoryInfo(candidate);
            for (var directory = path; directory is not null; directory = directory.Parent)
                if (IsRoot(directory.FullName))
                    return directory.FullName;
        }
        return null;
    }

    internal static bool IsRoot(string path) => File.Exists(Path.Combine(path, BackendRelative));

    internal static void SetRoot(string path) => Rhino.PlugIns.PlugIn.Find(typeof(OutpatientPlugin).GUID)?.Settings.SetString(SettingKey, path);

    private static string RequireRoot() => FindRoot() ??
        throw new InvalidOperationException("未找到项目后端。请点击「设置项目目录」，选择 thesis-writing 仓库根目录。");

    internal static string ExampleText(bool legacyLShape = false) => File.ReadAllText(Path.Combine(RequireRoot(),
        "s-门诊平面生成系统/backend/examples", legacyLShape ? "l_shape.json" : "jiaxing_nuclear_medicine.json"), Encoding.UTF8);

    private static string BackendEntry(string root)
    {
        var directory = Path.GetDirectoryName(typeof(BackendClient).Assembly.Location)!;
        var bundled = Path.Combine(directory, "BackendRuntime", "run.py");
        return Directory.Exists(Path.Combine(directory, "BackendRuntime")) ? bundled : Path.Combine(root, BackendRelative);
    }

    internal async Task<Dictionary<string, string>> RoomTypesAsync(CancellationToken cancellation)
    {
        var reply = await InvokeAsync("room_types", new { }, false, _ => { }, cancellation);
        return reply.GetProperty("room_types").EnumerateObject()
            .ToDictionary(item => item.Name, item => item.Value.GetString() ?? item.Name);
    }

    internal async Task<JsonElement> InvokeAsync(string operation, object request, bool allowApi,
        Action<JsonElement> progress, CancellationToken cancellation, string? projectRoot = null, string? reviewDirectory = null,
        ExecutionScope? execution = null)
    {
        var recording = reviewDirectory == null ? null : Path.Combine(reviewDirectory, Guid.NewGuid().ToString());
        var root = projectRoot ?? RequireRoot();
        try
        {
            var result = await Task.Run(() =>
            {
                ReviewFile.TryRecord(recording, new { operation, request, execution, started = DateTimeOffset.UtcNow });
                return InvokeCoreAsync(operation, request, allowApi, progress, cancellation, root, recording, execution);
            }, cancellation).ConfigureAwait(false);
            ReviewFile.TryRecord(recording == null ? null : recording + "-end",
                new { ended = DateTimeOffset.UtcNow, status = result.String("status") ?? "returned" });
            return result;
        }
        catch (Exception error)
        {
            ReviewFile.TryRecord(recording == null ? null : recording + "-end", new { ended = DateTimeOffset.UtcNow,
                status = error is OperationCanceledException ? "cancelled" : "failed", error = error.Message });
            throw;
        }
    }

    private async Task<JsonElement> InvokeCoreAsync(string operation, object request, bool allowApi,
        Action<JsonElement> progress, CancellationToken cancellation, string root, string? recording, ExecutionScope? execution)
    {
        var python = Path.Combine(root, PythonRelative);
        if (!File.Exists(python))
            throw new InvalidOperationException("缺少后端 Python 环境。请先按 backend/README.md 配置。");
        var info = new ProcessStartInfo(python)
        {
            WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false), StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        foreach (var argument in new[] { "-E", "-B", "-X", "utf8", BackendEntry(root), operation, "--pipe" })
            info.ArgumentList.Add(argument);
        info.Environment["MEDIPLAN_RESOURCE_ROOT"] = root;
        info.Environment["PYTHONDONTWRITEBYTECODE"] = "1";
        if (allowApi)
            info.ArgumentList.Add("--allow-api");
        if (recording != null) info.Environment["MEDIPLAN_REVIEW_LOG"] = recording + ".jsonl";
        var body = JsonSerializer.Serialize(request);
        string? version = null;
        if (execution != null)
        {
            version = Convert.ToHexStringLower(System.Security.Cryptography.SHA256.HashData(Encoding.UTF8.GetBytes(body)));
            info.Environment["MEDIPLAN_EXECUTION"] = JsonSerializer.Serialize(execution);
        }
        return await BackendProcess.RunAsync(info, body, new BackendResponse(execution, version),
            progress, cancellation, DispatchProgressAsync).ConfigureAwait(false);
    }

    private static Task DispatchProgressAsync(Action work)
    {
        var completion = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        Application.Instance.AsyncInvoke(() =>
        {
            try { work(); completion.SetResult(); }
            catch (Exception error) { completion.SetException(error); }
        });
        return completion.Task;
    }

    internal static void PublishReview(string root, string directory)
    {
        var info = new ProcessStartInfo(Path.Combine(root, PythonRelative)) { UseShellExecute = false,
            CreateNoWindow = true, WorkingDirectory = root };
        info.Environment["MEDIPLAN_RESOURCE_ROOT"] = root;
        info.Environment["PYTHONDONTWRITEBYTECODE"] = "1";
        foreach (var argument in new[] { "-E", "-B", "-X", "utf8", Path.Combine(Path.GetDirectoryName(BackendEntry(root))!,
                     "review_turn.py"), "sync", directory })
            info.ArgumentList.Add(argument);
        Process.Start(info)?.Dispose();
    }
}
