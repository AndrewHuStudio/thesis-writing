using System.Windows.Threading;
using Rhino;
using Rhino.Commands;
using Rhino.DocObjects;
using Rhino.Geometry;

namespace OutpatientRhino;

internal static class NativeSitePolyline
{
    internal static async Task<Guid?> DrawAsync(RhinoDoc doc)
    {
        if (doc.InCommand(false) != 0)
            throw new InvalidOperationException("请先结束当前 Rhino 命令，再绘制场地边界。");

        var result = new TaskCompletionSource<Guid?>(TaskCreationOptions.RunContinuationsAsynchronously);
        var created = new HashSet<Guid>();
        var started = false;
        var startup = new DispatcherTimer { Interval = TimeSpan.FromSeconds(5) };
        bool IsPolyline(CommandEventArgs e) => e.DocumentRuntimeSerialNumber == doc.RuntimeSerialNumber &&
            e.CommandEnglishName.Equals("Polyline", StringComparison.OrdinalIgnoreCase);

        void Begin(object? sender, CommandEventArgs e)
        {
            if (!IsPolyline(e)) return;
            started = true;
            startup.Stop();
        }

        void Added(object? sender, RhinoObjectEventArgs e)
        {
            if (started && e.TheObject.Document?.RuntimeSerialNumber == doc.RuntimeSerialNumber &&
                e.TheObject.Geometry is Curve)
                created.Add(e.ObjectId);
        }

        void End(object? sender, CommandEventArgs e)
        {
            if (!started || !IsPolyline(e)) return;
            started = false;
            if (e.CommandResult != Result.Success)
                result.TrySetResult(null);
            else if (created.Count == 1)
                result.TrySetResult(created.Single());
            else
                result.TrySetException(new InvalidOperationException("Rhino 未返回唯一的新折线，请重试绘制或选择已有折线。"));
        }

        void Closing(object? sender, DocumentEventArgs e)
        {
            if (e.Document?.RuntimeSerialNumber == doc.RuntimeSerialNumber) result.TrySetResult(null);
        }

        startup.Tick += (_, _) =>
        {
            startup.Stop();
            result.TrySetException(new InvalidOperationException("Rhino 未启动 Polyline，请重试绘制。"));
        };
        Command.BeginCommand += Begin;
        Command.EndCommand += End;
        RhinoDoc.AddRhinoObject += Added;
        RhinoDoc.CloseDocument += Closing;
        try
        {
            startup.Start();
            if (!RhinoApp.RunScript(doc.RuntimeSerialNumber, "_Polyline", false))
                throw new InvalidOperationException("Rhino 无法启动 Polyline，请重试绘制。");
            return await result.Task;
        }
        finally
        {
            startup.Stop();
            Command.BeginCommand -= Begin;
            Command.EndCommand -= End;
            RhinoDoc.AddRhinoObject -= Added;
            RhinoDoc.CloseDocument -= Closing;
        }
    }
}
