using System.Text.Json;
using System.Text.Json.Nodes;

namespace OutpatientRhino;

internal sealed class DesignSession
{
    internal readonly uint Document = Rhino.RhinoDoc.ActiveDoc?.RuntimeSerialNumber ?? 0;
    internal string? DocumentFile = FileIdentity(Rhino.RhinoDoc.ActiveDoc);

    internal static string? FileIdentity(Rhino.RhinoDoc? document, bool justSaved = false)
    {
        if (document == null || (!justSaved && document.Modified) || string.IsNullOrEmpty(document.Path)) return null;
        try
        {
            var file = new FileInfo(document.Path);
            return file.Exists
                ? $"{file.FullName.ToUpperInvariant()}|{file.CreationTimeUtc.Ticks}|{file.LastWriteTimeUtc.Ticks}|{file.Length}"
                : null;
        }
        catch (IOException) { return null; }
        catch (UnauthorizedAccessException) { return null; }
    }

    internal string SessionId = Guid.NewGuid().ToString("N");
    internal JsonElement TaskState, SiteReview;
    internal string? SiteReviewFloorVersion;
    internal JsonElement ReferenceStandards, ReferenceCases;
    internal string? ReferenceFloorVersion;
    private JsonElement versionedFloor;
    private string? floorVersion;
    internal string? FloorVersion
    {
        get
        {
            if (FloorDraft.ValueKind != JsonValueKind.Object) return null;
            if (!versionedFloor.Equals(FloorDraft))
            {
                versionedFloor = FloorDraft;
                floorVersion = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(
                    System.Text.Encoding.UTF8.GetBytes(FloorDraft.GetRawText())));
            }
            return floorVersion;
        }
    }

    internal string BriefText = "";
    internal string AttachmentName = "";
    internal JsonElement BriefFindings, BriefSource;
    internal JsonElement Research;
    internal JsonElement CaseReport;
    internal bool AwaitingResearchScope;
    internal string? SiteDesignRequest, FailedFeedback;
    internal JsonElement PendingDecision, SiteEntrySelection;
    internal JsonElement FloorDecisionAnswer;
    internal string? DecisionBasis;
    internal bool DecisionDeferred;
    internal string DecisionDraft = "";
    internal double[][]? SiteRedline;
    internal uint SiteDocument;
    internal double[][]? BuildingSetback;
    internal BoundarySelection? SiteFrame;
    internal BoundarySelection? PlacementFrame => Boundary ?? SiteFrame;
    internal BoundarySelection? Boundary;
    internal int? EntranceEdge;
    internal JsonObject? Program;
    internal JsonElement FloorDraft, Report, SelectedScheme;
    internal JsonElement Topology, TopologyInput;
    internal string? ConfirmedTopology, GeneratedTopology;
    internal uint FloorDocument;
    internal string? FloorSavePath;
    internal bool Confirmed, Written, ReportExpired;
    internal int Revision;
    internal CancellationTokenSource? Running;
    internal readonly Queue<Dictionary<string, string>> ConversationHistory = new();

    internal object CoordinatorRequest(string? message, object? upload, bool selectionOnly, BoundarySelection? selected,
        double[][]? siteRedline, double[][]? footprint = null, object? decisionAnswer = null, object? designResult = null,
        double[][]? setback = null, bool siteAnalysis = false, object? dispatchReceipt = null, string? sitePick = null)
    {
        if (Document != (Rhino.RhinoDoc.ActiveDoc?.RuntimeSerialNumber ?? 0))
            throw new InvalidOperationException("当前设计成果属于另一份 Rhino 文档。");
        return new
        {
            brief_source = BriefSource.ValueKind == JsonValueKind.Object ? (JsonElement?)BriefSource : null,
            session_id = SessionId, floor_version = FloorVersion, site_analysis = siteAnalysis,
            task_state = TaskState.ValueKind == JsonValueKind.Object ? (JsonElement?)TaskState : null,
            message, history = ConversationHistory.ToArray(), upload, site_workflow = true, client_actions = true, selection_only = selectionOnly,
            site_redline = siteRedline, building_setback = setback, building_footprint = footprint, boundary = selected?.Ring, entrance_edge = EntranceEdge,
            example_boundary = selected is { Source: var id, BriefGeometry: null } && id == Guid.Empty,
            program_confirmed = Confirmed, explicit_boundary_roles = true, awaiting_research_scope = AwaitingResearchScope,
            research = Research.ValueKind == JsonValueKind.Object ? (JsonElement?)Research : null,
            case_report = CaseReport.ValueKind == JsonValueKind.Object ? (JsonElement?)CaseReport : null,
            decision_cards = true, decision_answer = decisionAnswer, topology_graphs = true,
            decision_dispatch = true,
            site_entry_selection = FloorDraft.ValueKind != JsonValueKind.Object && SiteEntrySelection.ValueKind == JsonValueKind.Array
                ? (JsonElement?)SiteEntrySelection : null,
            document_id = Document, dispatch_receipt = dispatchReceipt, site_pick = sitePick,
            dispatch_decision = PendingDecision.String("version") != null ? (JsonElement?)PendingDecision : null,
            has_topology = Topology.ValueKind == JsonValueKind.Object,
            topology = Topology.ValueKind == JsonValueKind.Object ? (JsonElement?)Topology : null,
            confirmed_topology = ConfirmedTopology, design_result = designResult,
            report = ReviewForCoordinator(),
            selected_scheme = !ReportExpired && Report.ValueKind == JsonValueKind.Object ? SchemeForCoordinator(SelectedScheme) : null,
            pending_decision = PendingDecision.ValueKind == JsonValueKind.Object && PendingDecision.String("version") == null &&
                PendingDecision.String("blocked_action") is not ("site_next_step" or "mark_floor_entries" or "review_floor_entries" or
                    "collect_entry_type" or "review_site_standards" or "review_topology_standards" or "resolve_standard_conditions")
                ? (JsonElement?)PendingDecision : null,
            entrance_point = selected?.FixedEntrance(EntranceEdge), program = Program, brief = BriefText,
            floor = FloorDraft.ValueKind == JsonValueKind.Object ? (JsonElement?)FloorDraft : null,
            analysis = BriefFindings.ValueKind == JsonValueKind.Object ? (JsonElement?)BriefFindings : null
        };
    }

    // The coordinator reads the selected review. Full geometries and alternatives remain in this session.
    private static Dictionary<string, JsonElement> Fields(JsonElement item, params string[] names) =>
        names.Where(key => item.Value(key).ValueKind != JsonValueKind.Undefined).ToDictionary(key => key, key => item.Value(key));

    private static object? SchemeForCoordinator(JsonElement scheme)
    {
        if (scheme.ValueKind != JsonValueKind.Object) return null;
        var layout = scheme.Value("layout");
        return new
        {
            id = scheme.String("id"),
            layout = layout.ValueKind == JsonValueKind.Object && layout.EnumerateObject().Any()
                ? new { available = true, footprint = Fields(layout.Value("footprint"), "source", "area_m2") } : null,
            evaluation = Fields(scheme.Value("evaluation"), "rooms", "connection_checks", "unreachable_rooms", "scope",
                "patient_route", "staff_route", "visibility", "flow_overlap")
        };
    }

    private object? ReviewForCoordinator()
    {
        if (ReportExpired || Report.ValueKind != JsonValueKind.Object) return null;
        var report = Fields(Report, "status", "attempts", "design_scope", "verification");
        report["topology"] = JsonSerializer.SerializeToElement(Fields(Report.Value("topology"), "review_items", "selected_design"));
        report["boundary"] = JsonSerializer.SerializeToElement(Fields(Report.Value("boundary"), "placement"));
        if (SelectedScheme.ValueKind != JsonValueKind.Object && SchemeForCoordinator(Report) is { } review)
            foreach (var field in JsonSerializer.SerializeToElement(review).EnumerateObject())
                report[field.Name] = field.Value;
        return report;
    }

    internal bool AuthorizedVersion(JsonElement authorization, string action)
    {
        var current = action is "generate_plan" or "generate_concept" ? Topology.String("checksum") : FloorVersion;
        if (action == "generate_concept")
        {
            var candidate = authorization.String("candidate_id");
            var alternatives = Topology.Value("alternatives");
            if (alternatives.ValueKind != JsonValueKind.Array) return false;
            var selected = alternatives.EnumerateArray().FirstOrDefault(item =>
                item.String("id") == (candidate ?? Topology.String("selected")) &&
                item.Value("eligible").ValueKind == JsonValueKind.True);
            if (selected.ValueKind != JsonValueKind.Object) return false;
            if (candidate == null)
            {
                // An older coordinator authorizes just the preferred graph. Block implicit substitution.
                var corridors = selected.Items("nodes").Where(n => n.String("kind")?.EndsWith("corridor", StringComparison.Ordinal) == true);
                if (!corridors.Select(n => n.String("id")).SequenceEqual(new[] { "@corridor" })) return false;
            }
            else if (authorization.String("floor_revision") != Topology.String("floor_draft_revision")) return false;
        }
        return current != null && authorization.String("action") == action && authorization.String("version") == current;
    }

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
        ["schema"] = "mediplan.session.v1", ["document"] = Document, ["documentFile"] = DocumentFile, ["sessionId"] = SessionId,
        ["taskState"] = TaskState, ["siteReview"] = SiteReview, ["siteReviewFloorVersion"] = SiteReviewFloorVersion,
        ["referenceStandards"] = ReferenceStandards,
        ["referenceCases"] = ReferenceCases, ["referenceFloorVersion"] = ReferenceFloorVersion, ["briefText"] = BriefText, ["attachmentName"] = AttachmentName,
        ["briefFindings"] = BriefFindings, ["briefSource"] = BriefSource, ["research"] = Research, ["awaitingResearchScope"] = AwaitingResearchScope,
        ["siteDesignRequest"] = SiteDesignRequest, ["failedFeedback"] = FailedFeedback,
        ["caseReport"] = CaseReport,
        ["pendingDecision"] = PendingDecision, ["decisionBasis"] = DecisionBasis,
        ["floorDecisionAnswer"] = FloorDecisionAnswer,
        ["decisionDeferred"] = DecisionDeferred, ["decisionDraft"] = DecisionDraft,
        ["siteRedline"] = SiteRedline, ["siteDocument"] = SiteDocument,
        ["buildingSetback"] = BuildingSetback, ["siteUnits"] = SiteFrame?.Units, ["siteEntrySelection"] = SiteEntrySelection,
        ["boundary"] = Boundary?.Capture(), ["entranceEdge"] = EntranceEdge,
        ["program"] = Program?.DeepClone(), ["confirmed"] = Confirmed, ["written"] = Written, ["report"] = Report,
        ["floorDraft"] = FloorDraft, ["floorDocument"] = FloorDocument, ["floorSavePath"] = FloorSavePath,
        ["topology"] = Topology, ["topologyInput"] = TopologyInput, ["confirmedTopology"] = ConfirmedTopology,
        ["reportExpired"] = ReportExpired, ["selectedScheme"] = SelectedScheme, ["generatedTopology"] = GeneratedTopology,
        ["conversationHistory"] = new Queue<Dictionary<string, string>>(ConversationHistory.Select(turn => new Dictionary<string, string>(turn)))
    };
}
