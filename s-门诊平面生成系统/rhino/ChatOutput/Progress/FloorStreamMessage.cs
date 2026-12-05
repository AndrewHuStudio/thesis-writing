using System.Text.Json;
using Eto.Forms;

namespace OutpatientRhino;

// A transcript row owns one result or decision, never the complete evolving worksheet.
internal sealed class FloorStreamMessage : Panel
{
    internal JsonElement Draft { get; private set; }
    internal string Kind { get; }
    internal bool Active { get; private set; }
    internal string? Receipt { get; private set; }

    private readonly Action<JsonElement> inspect;

    internal FloorStreamMessage(string kind, JsonElement draft, bool active, Action<JsonElement> inspect)
    {
        this.inspect = inspect;
        Kind = kind;
        Draft = draft.Clone();
        Active = active;
    }

    internal void UpdateDraft(JsonElement draft) => Draft = draft.Clone();

    internal void Archive(string receipt = "已由后续配置替代")
    {
        Visible = true;
        Active = false;
        Receipt = receipt;
        var note = ChatTimeline.Text(receipt, muted: true);
        var details = ChatChrome.Button("查看快照", primary: false);
        details.Click += (_, _) => inspect(Draft);
        var inline = Content as ThreadCard;
        Content = ChatLayout.Row(new TableCell(note, true), details);
        inline?.Dispose();
        Height = -1;
    }

    internal Dictionary<string, object?> Capture() => new()
    {
        ["kind"] = Kind, ["draft"] = Draft, ["active"] = Active, ["receipt"] = Receipt
    };
}
