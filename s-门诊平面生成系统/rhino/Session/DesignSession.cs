using System.Text.Json;
using System.Text.Json.Nodes;

namespace OutpatientRhino;

internal sealed class DesignSession
{
    internal string BriefText = "";
    internal string AttachmentName = "";
    internal JsonElement BriefFindings;
    internal JsonElement Research;
    internal JsonElement CaseReport;
    internal bool AwaitingResearchScope;
    internal JsonElement PendingDecision;
    internal string? DecisionBasis;
    internal bool DecisionDeferred;
    internal string DecisionDraft = "";
    internal double[][]? SiteRedline;
    internal uint SiteDocument;
    internal BoundarySelection? Boundary;
    internal int? EntranceEdge;
    internal JsonObject? Program;
    internal JsonElement FloorDraft, Report, SelectedScheme;
    internal JsonElement Topology, TopologyInput;
    internal string? ConfirmedTopology;
    internal uint FloorDocument;
    internal string? FloorSavePath;
    internal bool Confirmed, Written;
    internal int Revision;
    internal CancellationTokenSource? Running;
    internal readonly Queue<Dictionary<string, string>> ConversationHistory = new();

    internal object CoordinatorRequest(string? message, object? upload, bool selectionOnly, BoundarySelection? selected,
        double[][]? siteRedline, double[][]? footprint = null, object? decisionAnswer = null, object? designResult = null) => new
    {
        message, history = ConversationHistory.ToArray(), upload, client_actions = true, selection_only = selectionOnly,
        site_redline = siteRedline, building_footprint = footprint, boundary = selected?.Ring, entrance_edge = EntranceEdge,
        example_boundary = selected is { Source: var id, BriefGeometry: null } && id == Guid.Empty,
        program_confirmed = Confirmed, explicit_boundary_roles = true, awaiting_research_scope = AwaitingResearchScope,
        research = Research.ValueKind == JsonValueKind.Object ? (JsonElement?)Research : null,
        case_report = CaseReport.ValueKind == JsonValueKind.Object ? (JsonElement?)CaseReport : null,
        decision_cards = true, decision_answer = decisionAnswer, topology_graphs = true,
        has_topology = Topology.ValueKind == JsonValueKind.Object,
        topology = Topology.ValueKind == JsonValueKind.Object ? (JsonElement?)Topology : null,
        confirmed_topology = ConfirmedTopology, design_result = designResult,
        report = Report.ValueKind == JsonValueKind.Object ? (JsonElement?)Report : null,
        selected_scheme = Report.ValueKind == JsonValueKind.Object && SelectedScheme.ValueKind == JsonValueKind.Object
            ? (JsonElement?)SelectedScheme : null,
        pending_decision = PendingDecision.ValueKind == JsonValueKind.Object ? (JsonElement?)PendingDecision : null,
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
        ["caseReport"] = CaseReport,
        ["pendingDecision"] = PendingDecision, ["decisionBasis"] = DecisionBasis,
        ["decisionDeferred"] = DecisionDeferred, ["decisionDraft"] = DecisionDraft,
        ["siteRedline"] = SiteRedline, ["siteDocument"] = SiteDocument,
        ["boundary"] = Boundary?.Capture(), ["entranceEdge"] = EntranceEdge,
        ["program"] = Program?.DeepClone(), ["confirmed"] = Confirmed, ["written"] = Written, ["report"] = Report,
        ["floorDraft"] = FloorDraft, ["floorDocument"] = FloorDocument, ["floorSavePath"] = FloorSavePath,
        ["topology"] = Topology, ["topologyInput"] = TopologyInput, ["confirmedTopology"] = ConfirmedTopology,
        ["selectedScheme"] = SelectedScheme,
        ["conversationHistory"] = new Queue<Dictionary<string, string>>(ConversationHistory.Select(turn => new Dictionary<string, string>(turn)))
    };
}
