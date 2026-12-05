using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using Eto.Forms;
using Rhino;
using Rhino.Commands;
using Rhino.PlugIns;
using Rhino.UI;

[assembly: Guid("b25ca773-4897-48a8-9588-c0800f2a6c17")]
namespace MediPlan;

public sealed class Host : PlugIn
{
    private static Process? server;
    private static Uri? address;

    internal static Uri Connect()
    {
        if (server is { HasExited: false } && address != null) return address;
        var folder = Path.GetDirectoryName(typeof(Host).Assembly.Location)!;
        var info = new ProcessStartInfo(File.ReadAllText(Path.Combine(folder, "python.path")).Trim())
        {
            UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true
        };
        info.ArgumentList.Add("-I");
        info.ArgumentList.Add(Path.Combine(folder, "server.py"));
        var process = Process.Start(info) ?? throw new IOException("无法启动 MediPlan 服务");
        try
        {
            var ready = process.StandardOutput.ReadLineAsync();
            if (!ready.Wait(TimeSpan.FromSeconds(5)) || !Uri.TryCreate(ready.Result, UriKind.Absolute, out var uri)
                || uri.Host != "127.0.0.1") throw new IOException("MediPlan 服务未就绪");
            server?.Dispose();
            server = process;
            return address = uri;
        }
        catch { process.StandardInput.Close(); process.Dispose(); throw; }
    }

    protected override LoadReturnCode OnLoad(ref string errorMessage)
    {
        Panels.RegisterPanel(this, typeof(Workspace), "MediPlan", null, PanelType.System);
        return LoadReturnCode.Success;
    }

    protected override void OnShutdown()
    {
        if (server is { HasExited: false }) server.StandardInput.Close();
        server?.Dispose();
        base.OnShutdown();
    }
}

[Guid("ddbf840d-bf73-4413-aac9-72158edd26db")]
public sealed class Workspace : Panel
{
    public Workspace()
    {
        try { Content = new WebView { Url = Host.Connect() }; }
        catch (Exception ex) { Content = new Label { Text = ex.Message }; }
    }
}

public sealed class OpenWorkspace : Rhino.Commands.Command
{
    public override string EnglishName => "MediPlanWorkspace";
    protected override Result RunCommand(RhinoDoc doc, RunMode mode)
    {
        Panels.OpenPanel(typeof(Workspace).GUID);
        return Result.Success;
    }
}
