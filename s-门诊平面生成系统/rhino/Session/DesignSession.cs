using System.Text.Json;
using System.Text.Json.Nodes;

namespace OutpatientRhino;

internal sealed class DesignSession
{
    internal string BriefText = "";
    internal string AttachmentName = "";
    internal JsonElement BriefFindings;
    internal JsonElement Research;
    internal bool AwaitingResearchScope;
    internal double[][]? SiteRedline;
    internal uint SiteDocument;
    internal BoundarySelection? Boundary;
    internal int? EntranceEdge;
    internal JsonObject? Program;
    internal JsonElement FloorDraft, Report, SelectedScheme;
    internal uint FloorDocument;
    internal string? FloorSavePath;
    internal bool Confirmed, Written;
    internal int Revision;
    internal CancellationTokenSource? Running;
    internal readonly Queue<Dictionary<string, string>> ConversationHistory = new();

    internal object CoordinatorRequest(string? message, object? upload, bool selectionOnly, BoundarySelection? selected,
        double[][]? siteRedline, double[][]? footprint = null) => new
    {
        message, history = ConversationHistory.ToArray(), upload, client_actions = true, selection_only = selectionOnly,
        site_redline = siteRedline, building_footprint = footprint, boundary = selected?.Ring, entrance_edge = EntranceEdge,
        example_boundary = selected is { Source: var id, BriefGeometry: null } && id == Guid.Empty,
        program_confirmed = Confirmed, explicit_boundary_roles = true, awaiting_research_scope = AwaitingResearchScope,
        research = Research.ValueKind == JsonValueKind.Object ? (JsonElement?)Research : null,
        entrance_point = selected?.FixedEntrance(EntranceEdge), program = Program, brief = BriefText,
        floor = FloorDraft.ValueKind == JsonValueKind.Object ? (JsonElement?)FloorDraft : null,
        analysis = BriefFindings.ValueKind == JsonValueKind.Object ? (JsonElement?)BriefFindings : null
    };

    internal void RecordExchange(string? text, string answer, bool selectionOnly)
    {
        var entry = new Dictionary<string, string> { ["assistant"] = answer[..Math.Min(answer.Length, 2000)] };
        if (selectionOnly) entry["event"] = "boundary_selected";
        else entry["user"] = text!;
        ConversationHistory.Enqueue(entry);
        if (ConversationHistory.Count > 6) ConversationHistory.Dequeue();
    }

    internal void AcceptProgramDraft(JsonElement draft)
    {
        Program = JsonNode.Parse(draft.GetRawText())!.AsObject();
        Confirmed = false;
    }

    // Shared CLR types can cross plugin load contexts without retaining the old assembly.
    internal Dictionary<string, object?> Capture() => new()
    {
        ["schema"] = "mediplan.session.v1", ["briefText"] = BriefText, ["attachmentName"] = AttachmentName,
        ["briefFindings"] = BriefFindings, ["research"] = Research, ["awaitingResearchScope"] = AwaitingResearchScope,
        ["siteRedline"] = SiteRedline, ["siteDocument"] = SiteDocument,
        ["boundary"] = Boundary?.Capture(), ["entranceEdge"] = EntranceEdge,
        ["program"] = Program?.DeepClone(), ["confirmed"] = Confirmed, ["written"] = Written, ["report"] = Report,
        ["floorDraft"] = FloorDraft, ["floorDocument"] = FloorDocument, ["floorSavePath"] = FloorSavePath,
        ["selectedScheme"] = SelectedScheme,
        ["conversationHistory"] = new Queue<Dictionary<string, string>>(ConversationHistory.Select(turn => new Dictionary<string, string>(turn)))
    };
}
