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

    internal async Task<Dictionary<string, string>> RoomTypesAsync(CancellationToken cancellation)
    {
        var reply = await InvokeAsync("room_types", new { }, false, _ => { }, cancellation);
        return reply.GetProperty("room_types").EnumerateObject()
            .ToDictionary(item => item.Name, item => item.Value.GetString() ?? item.Name);
    }

    internal async Task<JsonElement> InvokeAsync(string operation, object request, bool allowApi,
        Action<JsonElement> progress, CancellationToken cancellation, string? projectRoot = null)
    {
        var root = projectRoot ?? RequireRoot();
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
        foreach (var argument in new[] { "-B", "-X", "utf8", Path.Combine(root, BackendRelative), operation, "--pipe" })
            info.ArgumentList.Add(argument);
        if (allowApi)
            info.ArgumentList.Add("--allow-api");
        using var child = Process.Start(info) ?? throw new InvalidOperationException("无法启动后端进程。");
        using var registration = cancellation.Register(() =>
        {
            try
            {
                if (!child.HasExited)
                    child.Kill(entireProcessTree: true);
            }
            catch (InvalidOperationException) { }
            catch (System.ComponentModel.Win32Exception) { }
        });
        var stderr = child.StandardError.ReadToEndAsync();
        await child.StandardInput.WriteAsync(JsonSerializer.Serialize(request).AsMemory(), cancellation).ConfigureAwait(false);
        child.StandardInput.Close();
        var response = new BackendResponse();
        while (await child.StandardOutput.ReadLineAsync(cancellation).ConfigureAwait(false) is { } line)
            response.Accept(line, update => Application.Instance.Invoke(() => progress(update)));
        await child.WaitForExitAsync(cancellation).ConfigureAwait(false);
        await stderr.ConfigureAwait(false);
        return response.Complete(child.ExitCode);
    }
}
