using System.Text;
using System.Text.Json;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private readonly AsyncLocal<string?> reviewDirectory = new();

    private IDisposable? BeginReview(string? input, bool snapshot = false)
    {
        if (reviewDirectory.Value != null || BackendClient.FindRoot() is not { } root) return null;
        var home = Environment.GetEnvironmentVariable("MEDIPLAN_REVIEW_HOME") ?? Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OutpatientRhino", "review");
        var settings = Path.Combine(home, "settings.json");
        if (!File.Exists(settings)) return null;
        try
        {
            using var config = JsonDocument.Parse(File.ReadAllText(settings));
            if (!string.Equals(config.RootElement.String("repository"), root, StringComparison.OrdinalIgnoreCase)) return null;
            var configCloud = config.RootElement.Value("cloud").ValueKind == JsonValueKind.True;
            var id = Guid.NewGuid();
            var directory = Path.Combine(home, "turns", id.ToString());
            Directory.CreateDirectory(directory);
            ReviewFile.Write(directory, "turn", new { id, input, kind = snapshot ? "panel_snapshot" : "interaction", started = DateTimeOffset.UtcNow,
                view_assembly = typeof(OutpatientPanel).Assembly.Location, view_build = typeof(OutpatientPanel).Module.ModuleVersionId,
                view_version = typeof(OutpatientPanel).Assembly.GetName().Version?.ToString(),
                document = RhinoDoc.ActiveDoc?.RuntimeSerialNumber, process = Environment.ProcessId });
            var previousRows = chat.CurrentRows();
            reviewDirectory.Value = directory;
            return new ReviewCompletion(() =>
            {
                reviewDirectory.Value = null;
                ReviewFile.Write(directory, "panel", new { ended = DateTimeOffset.UtcNow, chat_id = activeChat,
                    title = chatTitle, disposed = IsDisposed, status = IsDisposed ? null : status.Text,
                    rows = IsDisposed ? null : chat.Capture(briefAnalysis, previousRows).ToArray(),
                    transcript = IsDisposed ? null : ConversationMarkdown(), written = session.Written,
                    topology = session.Topology.ValueKind == JsonValueKind.Object ? (JsonElement?)session.Topology : null,
                    selected_scheme = session.SelectedScheme.String("id") });
                if (configCloud) BackendClient.PublishReview(root, directory);
            });
        }
        catch (Exception error) { RhinoApp.WriteLine($"调试记录未开启：{error.Message}"); return null; }
    }

    private sealed class ReviewCompletion(Action finish) : IDisposable
    {
        public void Dispose()
        {
            try { finish(); }
            catch (Exception error) { RhinoApp.WriteLine($"调试记录未完整保存：{error.Message}"); }
        }
    }
}

internal static class ReviewFile
{
    internal static void TryRecord(string? file, object value)
    {
        if (file == null) return;
        try { Write(Path.GetDirectoryName(file)!, Path.GetFileName(file), value); }
        catch (Exception error) { System.Diagnostics.Trace.TraceWarning($"MediPlan review: {error.Message}"); }
    }

    internal static void Write(string directory, string name, object value)
    {
        var file = Path.Combine(directory, name + ".json");
        var temporary = file + ".tmp";
        File.WriteAllText(temporary, JsonSerializer.Serialize(value), new UTF8Encoding(false));
        File.Move(temporary, file, true);
    }
}
