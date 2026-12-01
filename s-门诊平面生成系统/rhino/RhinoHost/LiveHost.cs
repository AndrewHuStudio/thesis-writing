using System.Diagnostics;
using System.Reflection;
using System.Runtime.Loader;
using System.Text.Json;
using Eto.Forms;
using Rhino;
using Rhino.Commands;
using Rhino.Display;
using Rhino.UI;
using Panel = Eto.Forms.Panel;

namespace OutpatientRhino;

// Rhino keeps its registered panel and command objects for the life of a process.
// Only their development view is replaced, on the Rhino UI thread.
public sealed class LiveHost
{
    public const string PickKey = "OutpatientRhino.Live.Pick";
    private const string InstanceKey = "OutpatientRhino.Live.Host";
    private readonly string root, directory;
    private readonly UITimer timer = new() { Interval = 0.8 };
    private readonly int pid = Environment.ProcessId;
    private Panel? shell, mounted;
    private AssemblyLoadContext? activeContext;
    private string? observedBuild, lastStatus;

    public static void Listen(string root)
    {
        if (AppDomain.CurrentDomain.GetData(InstanceKey) != null) return;
        var host = new LiveHost(root);
        AppDomain.CurrentDomain.SetData(InstanceKey, host);
    }

    private LiveHost(string root)
    {
        this.root = root;
        directory = Path.Combine(root, "s-门诊平面生成系统", "rhino", "bin", "Live");
        timer.Elapsed += Poll;
        RhinoApp.Closing += Closing;
        timer.Start();
    }

    private static JsonElement Read(string file)
    {
        using var stream = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
        using var doc = JsonDocument.Parse(stream);
        return doc.RootElement.Clone();
    }

    private void Poll(object? sender, EventArgs args)
    {
        var request = Path.Combine(directory, "watch.json");
        if (!File.Exists(request)) return;
        try
        {
            var watch = Read(request);
            if (watch.Number("rhino_pid") != pid || watch.Number("watcher_pid") is not { } watcherId) return;
            using (var watcher = Process.GetProcessById((int)watcherId))
                if (watcher.HasExited || watcher.StartTime.ToUniversalTime().Ticks.ToString() != watch.String("watcher_started")) return;
            var build = watch.String("build");
            if (build == observedBuild || !Guid.TryParseExact(build, "N", out _)) return;
            var doc = RhinoDoc.ActiveDoc;
            if (doc == null || doc.InCommand(false) != 0 ||
                System.Windows.Interop.ComponentDispatcher.IsThreadModal) return;
            var id = typeof(OutpatientPanel).GUID;
            var registered = Panels.GetPanel(id, doc) as Panel;
            if (registered == null) { Panels.OpenPanel(id); return; }
            var previous = mounted ?? registered;
            if (previous.GetType().GetProperty("HasActiveRequest")?.GetValue(previous) is true || LiveStateValues.Read(previous, "running") != null) { Status("waiting_for_task", build); return; }
            var boundary = LiveStateValues.Read(previous, "boundary");
            var sessionDocument = previous.GetType().GetProperty("SessionDocument")?.GetValue(previous) ??
                boundary?.GetType().GetProperty("Document")?.GetValue(boundary);
            if (sessionDocument is uint serial && serial != doc.RuntimeSerialNumber)
            { Status("waiting_for_document", build); return; }
            observedBuild = build;
            try
            {
                Mount(registered, previous, build!);
                Status("loaded", build);
                RhinoApp.WriteLine($"门诊设计面板已实时更新 · {build![..8]}");
            }
            catch (Exception error)
            {
                var message = error.GetBaseException().Message;
                Status("load_failed", build, message);
                RhinoApp.WriteLine($"实时更新未应用：{message}");
            }
        }
        catch (ArgumentException) { /* The watcher exited before its state file was cleared. */ }
        catch (IOException) { /* Atomic publication or shutdown in progress. */ }
        catch (JsonException error) { RhinoApp.WriteLine($"实时更新请求无法读取：{error.Message}"); }
    }

    private void Mount(Panel registered, Panel previous, string build)
    {
        var file = Path.Combine(directory, build, "OutpatientRhino.rhp");
        var context = new AssemblyLoadContext("OutpatientPanel-" + build, isCollectible: true);
        context.Resolving += ResolveHostAssembly;
        Panel? next = null;
        Func<RhinoDoc, Result> pick;
        try
        {
            var assembly = context.LoadFromAssemblyPath(file);
            var type = assembly.GetType(typeof(OutpatientPanel).FullName!, throwOnError: true)!;
            next = (Panel)Activator.CreateInstance(type)!;
            var legacy = registered.GetType().GetMethod("RestoreLivePanel") == null;
            var script = legacy ? Path.Combine(root, "s-门诊平面生成系统", "rhino", "dev", "PickLiveBoundary.py") : "";
            type.GetMethod("RestoreLivePanel")!.Invoke(next, [previous, script]);
            pick = type.GetMethod("PickLiveBoundary")!.CreateDelegate<Func<RhinoDoc, Result>>(next);
            registered.Content = next;
        }
        catch
        {
            next?.Dispose();
            context.Unload();
            throw;
        }
        var retiring = mounted;
        var retiringContext = activeContext;
        mounted = next;
        activeContext = context;
        shell = registered;
        AppDomain.CurrentDomain.SetData(PickKey, pick);
        if (retiring == null)
        {
            (LiveStateValues.Read(registered, "refreshTimer") as UITimer)?.Stop();
            if (LiveStateValues.Read(registered, "preview") is DisplayConduit original) original.Enabled = false;
            registered.GetType().GetMethod("StopWatchingPinHost", BindingFlags.Instance | BindingFlags.NonPublic)?.Invoke(registered, null);
        }
        else retiring.Dispose();
        retiringContext?.Unload();
        RhinoDoc.ActiveDoc?.Views.Redraw();
    }

    private static Assembly? ResolveHostAssembly(AssemblyLoadContext context, AssemblyName name) =>
        AppDomain.CurrentDomain.GetAssemblies().FirstOrDefault(a => AssemblyName.ReferenceMatchesDefinition(a.GetName(), name) &&
            AssemblyLoadContext.GetLoadContext(a)?.IsCollectible != true);

    private void Status(string state, string? build, string? error = null)
    {
        var key = string.Join("|", state, build, error);
        if (lastStatus == key) return;
        var doc = RhinoDoc.ActiveDoc;
        var status = new { state, build, error, rhino_pid = pid, document = doc?.RuntimeSerialNumber,
            objects = doc?.Objects.Count, view_assembly = mounted?.GetType().Assembly.Location };
        var file = Path.Combine(directory, $"session-{pid}.json");
        File.WriteAllText(file + ".tmp", JsonSerializer.Serialize(status));
        File.Move(file + ".tmp", file, true);
        lastStatus = key;
    }

    private void Closing(object? sender, EventArgs args)
    {
        RhinoApp.Closing -= Closing;
        timer.Stop();
        timer.Dispose();
        AppDomain.CurrentDomain.SetData(PickKey, null);
        AppDomain.CurrentDomain.SetData(InstanceKey, null);
        if (shell != null) shell.Content = null;
        mounted?.Dispose();
        activeContext?.Unload();
    }
}
