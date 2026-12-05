using System.Reflection;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eto.Forms;
using Rhino;
using Rhino.Commands;
using Rhino.Geometry;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private string? restoreSchemeId;
    private bool restoringLive;
    private string? legacyPicker;

    private void RequestBoundary()
    {
        RhinoApp.RunScript(legacyPicker is null ? "_OutpatientSelectBoundary" : $"-_RunPythonScript ({legacyPicker})", false);
    }

    public Result PickLiveBoundary(RhinoDoc doc) => OutpatientSelectBoundaryCommand.Pick(this, doc);

    public bool HasActiveRequest => session.Running != null || pickingFloorEntries || drawingSitePolyline;
    public uint? SessionDocument => session.Document == 0 ? null : session.Document;

    public Dictionary<string, object?> CaptureLiveSession()
        => CapturePanelState(closing: false);

    private Dictionary<string, object?> CapturePanelState(bool closing)
    {
        var data = CaptureCurrentView(closing);
        data["chats"] = new Dictionary<string, Dictionary<string, object?>>(archivedChats);
        data["documents"] = new Dictionary<uint, Dictionary<string, object?>>(documentViews);
        return data;
    }

    private Dictionary<string, object?> CaptureCurrentView(bool closing = false)
    {
        var data = CaptureDesignSnapshot(closing);
        data["historyOnly"] = historicalView != null;
        data["activeChat"] = activeChat;
        data["chatTitle"] = chatTitle;
        data["homeDraft"] = homeDraft;
        return data;
    }

    private Dictionary<string, object?> CaptureDesignSnapshot(bool closing = false)
    {
        if (HasActiveRequest && !closing) throw new InvalidOperationException("请等待当前任务完成后再更新面板。");
        var data = session.Capture();
        if (floorEntryMarking is { } marking)
            data["entryMarking"] = JsonSerializer.SerializeToElement(new { version = session.FloorVersion, path = marking.Path,
                tolerance = marking.Tolerance, choices = marking.Choices, points = marking.Points });
        if (RhinoDoc.ActiveDoc is { } active && active.RuntimeSerialNumber == session.Document &&
            session.DocumentFile != DesignSession.FileIdentity(active)) data["documentFile"] = null;
        data["previousDesign"] = previousDesign;
        data["previousEvidence"] = previousEvidence;
        data["composerText"] = composer.Text;
        data["attachmentPath"] = briefUpload.SelectedPath;
        data["transcript"] = chat.Capture(briefAnalysis, boundaryCard: pendingBoundaryCard).ToArray();
        data["useAdvice"] = useAdvice.Checked;
        data["trackLocalPreview"] = trackLocalPreview;
        data["showOverlays"] = preview.ShowOverlays;
        return data;
    }

    public void RestoreLivePanel(Panel previous, string pickerScript)
    {
        legacyPicker = string.IsNullOrEmpty(pickerScript) ? null : pickerScript;
        var capture = previous.GetType().GetMethod(nameof(CaptureLiveSession));
        object data = previous;
        if (capture != null)
        {
            data = capture.Invoke(previous, null) ?? throw new InvalidOperationException("缺少会话快照。");
            if (LiveStateValues.Read(data, "schema") as string != "mediplan.session.v1") throw new InvalidOperationException("无法识别会话快照版本。");
        }
        RestoreConversationSnapshot(data);
        if (activeChat != null)
            BeginReview("热更新时恢复的已有对话", snapshot: true)?.Dispose();
    }

    private void RestoreConversationSnapshot(object data, bool fromHistory = false)
    {
        if (HasActiveRequest) throw new InvalidOperationException("请等待当前请求结束后再恢复会话。");
        if (activeChat != null || historicalView != null || HasFloor || session.Program != null || session.PlacementFrame != null)
        {
            SaveCurrentConversation();
            ResetView();
        }
        if (data is Dictionary<string, object?> snapshot)
        {
            activeChat = snapshot.GetValueOrDefault("activeChat") as string;
            chatTitle = snapshot.GetValueOrDefault("chatTitle") as string ?? "";
            if (snapshot.GetValueOrDefault("chats") is Dictionary<string, Dictionary<string, object?>> chats)
                foreach (var entry in chats) archivedChats[entry.Key] = entry.Value;
            if (snapshot.GetValueOrDefault("documents") is Dictionary<uint, Dictionary<string, object?>> documents)
                foreach (var entry in documents) documentViews[entry.Key] = entry.Value;
            homeDraft = snapshot.GetValueOrDefault("homeDraft") as Dictionary<string, object?>;
            if (snapshot.GetValueOrDefault("historyOnly") is true && activeChat != null &&
                archivedChats.TryGetValue(activeChat, out var original))
                data = original;
        }
        RestoreSession(data, fromHistory);
        UpdateCaption();
    }

    private void RestoreSession(object previous, bool fromHistory = false)
    {
        var boundary = LiveStateValues.Read(previous, "boundary");
        var boundaryOwner = boundary is Dictionary<string, object?> stored
            ? stored.GetValueOrDefault("Document") as uint? : boundary?.GetType().GetProperty("Document")?.GetValue(boundary) as uint?;
        var floorOwner = LiveStateValues.Read(previous, "floorDraft") is JsonElement { ValueKind: JsonValueKind.Object }
            ? LiveStateValues.Read(previous, "floorDocument") as uint? : null;
        var siteOwner = LiveStateValues.Read(previous, "siteRedline") != null || LiveStateValues.Read(previous, "buildingSetback") != null
            ? LiveStateValues.Read(previous, "siteDocument") as uint? : null;
        var owner = LiveStateValues.Read(previous, "document") as uint? ?? floorOwner ?? boundaryOwner ?? siteOwner;
        var reopened = owner != session.Document && previous is Dictionary<string, object?> &&
            session.DocumentFile is { } file && Equals(LiveStateValues.Read(previous, "documentFile"), file);
        string? staleFile = null;
        if ((owner == session.Document || reopened) && LiveStateValues.Read(previous, "floorSavePath") is string path &&
            LiveStateValues.Read(previous, "floorDraft") is JsonElement { ValueKind: JsonValueKind.Object } savedFloor)
        {
            try { FloorDraftFile.Verify(path, savedFloor); }
            catch (Exception error) when (error is IOException or JsonException or UnauthorizedAccessException)
            {
                staleFile = error.Message;
            }
        }
        if (staleFile != null || owner == null || (!reopened && owner != session.Document) || owner == 0 || (floorOwner.HasValue && floorOwner != owner) ||
            (boundaryOwner.HasValue && boundaryOwner != owner) || (siteOwner.HasValue && siteOwner != owner))
        {
            historicalView = previous as Dictionary<string, object?> ?? new();
            var savedGraph = LiveStateValues.Read(previous, "topology") as JsonElement?;
            if (LiveStateValues.Read(previous, "transcript") is Dictionary<string, object?>[] rows)
                RestoreTranscriptRows(rows, true, savedGraph?.String("checksum"), owner);
            else RestoreLegacyTranscript(previous, false, null);
            if (owner > 0 && savedGraph is { ValueKind: JsonValueKind.Object } graph)
                AddTopologyCard(graph, false, owner);
            ShowStatus(staleFile ?? "这份对话供回看。后续操作使用当前文档中的设计成果。");
            return;
        }
        if (reopened)
        {
            var rebound = new Dictionary<string, object?>((Dictionary<string, object?>)previous) { ["document"] = session.Document };
            if (floorOwner.HasValue) rebound["floorDocument"] = session.Document;
            if (siteOwner.HasValue) rebound["siteDocument"] = session.Document;
            if (boundary is Dictionary<string, object?> shape)
                rebound["boundary"] = new Dictionary<string, object?>(shape) { ["Document"] = session.Document };
            previous = rebound;
        }
        if (LiveStateValues.Read(previous, "sessionId") is string id) session.SessionId = id;
        session.TaskState = LiveStateValues.Read(previous, "taskState") as JsonElement? ?? default;
        session.SiteReview = LiveStateValues.Read(previous, "siteReview") as JsonElement? ?? default;
        session.SiteReviewFloorVersion = LiveStateValues.Read(previous, "siteReviewFloorVersion") as string;
        session.ReferenceStandards = LiveStateValues.Read(previous, "referenceStandards") as JsonElement? ?? default;
        session.ReferenceCases = LiveStateValues.Read(previous, "referenceCases") as JsonElement? ?? default;
        session.ReferenceFloorVersion = LiveStateValues.Read(previous, "referenceFloorVersion") as string;
        previousDesign = LiveStateValues.Read(previous, "previousDesign") as JsonElement? ?? default;
        previousEvidence = LiveStateValues.Read(previous, "previousEvidence") as JsonElement? ?? default;
        RestoreDesign(previous, fromHistory);
        RestoreEntryMarking(previous);
        RestoreDecisionCard(previous, reopened ? owner : null);
    }

    private void RestoreDesign(object previous, bool fromHistory)
    {
        useAdvice.Checked = LiveStateValues.Read(previous, "useAdvice") switch
        {
            bool value => value, CheckMenuItem menu => menu.Checked, CheckBox box => box.Checked == true, _ => false
        };
        if (LiveStateValues.Read(previous, "showOverlays") is bool savedOverlays) preview.ShowOverlays = savedOverlays;
        session.BriefSource = LiveStateValues.Read(previous, "briefSource") as JsonElement? ?? default;
        session.BriefText = LiveStateValues.Read(previous, "briefText") as string ?? "";
        session.Research = LiveStateValues.Read(previous, "research") as JsonElement? ?? default;
        session.CaseReport = LiveStateValues.Read(previous, "caseReport") as JsonElement? ?? default;
        session.SiteDesignRequest = LiveStateValues.Read(previous, "siteDesignRequest") as string;
        session.FailedFeedback = LiveStateValues.Read(previous, "failedFeedback") as string;
        session.AwaitingResearchScope = LiveStateValues.Read(previous, "awaitingResearchScope") is true;
        session.SiteRedline = LiveStateValues.Read(previous, "siteRedline") as double[][];
        session.SiteDocument = LiveStateValues.Read(previous, "siteDocument") as uint? ?? 0;
        session.BuildingSetback = LiveStateValues.Read(previous, "buildingSetback") as double[][];
        session.SiteEntrySelection = LiveStateValues.Read(previous, "siteEntrySelection") as JsonElement? ?? default;
        if (RhinoDoc.ActiveDoc is { } siteDoc && siteDoc.RuntimeSerialNumber == session.SiteDocument &&
            (session.BuildingSetback ?? session.SiteRedline) is { } limits)
        {
            session.SiteFrame = WorldFrame(siteDoc, limits);
            if (LiveStateValues.Read(previous, "siteUnits") is UnitSystem units)
                session.SiteFrame = session.SiteFrame with { Units = units };
            preview.SetSite(session.SiteFrame, session.SiteRedline, session.BuildingSetback);
            preview.Boundary = session.SiteFrame;
            preview.Enabled = true;
            if (session.BuildingSetback != null && session.SiteEntrySelection.ValueKind == JsonValueKind.Array)
                PresentSiteEntryPreview(siteDoc);
        }
        if (LiveStateValues.Read(previous, "briefFindings") is JsonElement { ValueKind: JsonValueKind.Object } findings)
            session.BriefFindings = findings.Clone();
        session.AttachmentName = LiveStateValues.Read(previous, "attachmentName") as string ?? "";
        if (previous is Dictionary<string, object?> snapshot)
        {
            composer.Text = snapshot["composerText"] as string ?? "";
            if (snapshot["attachmentPath"] is string path) briefUpload.SetFile(path);
        }
        else RestoreLegacyComposer(previous);
        var previousReport = LiveStateValues.Read(previous, "report") as JsonElement?;
        var hasResult = previousReport?.ValueKind == JsonValueKind.Object;
        var priorRun = LiveStateValues.Read(previous, "currentResultRun") as Control;
        if (LiveStateValues.Read(previous, "conversationHistory") is Queue<Dictionary<string, string>> history)
            foreach (var item in history) session.ConversationHistory.Enqueue(new(item));
        var floor = LiveStateValues.Read(previous, "floorDraft") as JsonElement?;
        var floorSerial = LiveStateValues.Read(previous, "floorDocument") as uint?;
        var restoreFloor = floor?.ValueKind == JsonValueKind.Object && floorSerial.HasValue &&
            floorSerial == RhinoDoc.ActiveDoc?.RuntimeSerialNumber;
        if (restoreFloor)
        {
            session.FloorDocument = floorSerial!.Value;
            floorPreview.Set(RhinoDoc.ActiveDoc!, floor!.Value.Value("site"));
        }
        var oldBoundary = LiveStateValues.Read(previous, "boundary");
        if (!restoreFloor && oldBoundary != null) RestoreBoundary(previous, oldBoundary);

        if (LiveStateValues.Read(previous, "transcript") is Dictionary<string, object?>[] rows)
            RestoreTranscriptRows(rows, false, (LiveStateValues.Read(previous, "topology") as JsonElement?)?.String("checksum"));
        else
            RestoreLegacyTranscript(previous, hasResult, priorRun);
        if (restoreFloor)
        {
            session.FloorDocument = floorSerial!.Value;
            session.FloorSavePath = LiveStateValues.Read(previous, "floorSavePath") as string;
            PresentFloor(FloorDocument(verifyFile: false), floor!.Value, false);
            RestoreTopology(previous);
            trackLocalPreview = LiveStateValues.Read(previous, "trackLocalPreview") is true;
            return;
        }
        session.Program = (LiveStateValues.Read(previous, "program") as JsonObject)?.DeepClone().AsObject();
        session.ReportExpired = LiveStateValues.Read(previous, "reportExpired") is true || oldBoundary != null && session.Boundary == null;
        session.Confirmed = !session.ReportExpired && LiveStateValues.Read(previous, "confirmed") is true;
        session.Written = LiveStateValues.Read(previous, "written") is true;
        // Older snapshots omitted the boundary row.
        if (session.Boundary != null && pendingBoundaryCard == null) ShowBoundaryCard(!hasResult);
        if (oldBoundary == null || session.Boundary != null) RestoreTopology(previous);
        if (hasResult && previousReport is { } priorReport)
        {
            session.Report = priorReport.Clone();
            var completed = session.Report.String("status") == "completed";
            if (LiveStateValues.Read(previous, "selectedScheme") is JsonElement { ValueKind: JsonValueKind.Object } selected)
            {
                session.SelectedScheme = selected.Clone();
                restoreSchemeId = selected.String("id");
            }
            restoringLive = true;
            try { ShowResultCard(completed); }
            finally { restoringLive = false; restoreSchemeId = null; }
            if (session.Written)
            {
                preview.Plan = null;
                if (resultState != null) resultState.Text = "此方案已写入 Rhino。";
            }
            if (LiveStateValues.Read(previous, "showOverlays") is bool overlays) preview.ShowOverlays = overlays;
            else if (LiveStateValues.Read(previous, "preview") is { } priorPreview &&
                priorPreview.GetType().GetProperty("ShowOverlays", BindingFlags.Instance | BindingFlags.NonPublic)?.GetValue(priorPreview) is bool show)
                preview.ShowOverlays = show;
        }
        else if (session.Program != null && !session.Confirmed) ShowDraftCard();
        trackLocalPreview = session.PlacementFrame != null && LiveStateValues.Read(previous, "trackLocalPreview") is true;
        UpdateButtons();
    }

    private void RestoreBoundary(object previous, object old)
    {
        T Read<T>(string name) => (T)(old is Dictionary<string, object?> saved ? saved[name]! : old.GetType().GetProperty(name)!.GetValue(old)!);
        var boundary = new BoundarySelection(Read<uint>("Document"), Read<Guid>("Source"), Read<uint>("SourceCrc"),
            Read<UnitSystem>("Units"), Read<Plane>("Plane"), Read<double>("MetresPerUnit"), Read<double[][]>("Ring"),
            Read<double>("Area")) { BriefGeometry = old is Dictionary<string, object?> saved ? saved["BriefGeometry"] as JsonElement? : old.GetType().GetProperty("BriefGeometry",
                BindingFlags.Instance | BindingFlags.NonPublic)?.GetValue(old) as JsonElement? };
        if (boundary.DocumentIssue(RhinoDoc.ActiveDoc) is { } reason)
        {
            ShowStatus(reason);
            return;
        }
        session.Boundary = boundary;
        preview.Boundary = boundary;
        if (boundary.Source != Guid.Empty) conversationArea.Enter();
        // Older panels kept the generation input in the boundary card's selector.
        var savedEdge = LiveStateValues.Read(previous, "entranceEdge") as int? ?? (LiveStateValues.Read(previous, "entrance") as DropDown)?.SelectedIndex;
        session.EntranceEdge = savedEdge is int edge && edge >= 0 && edge < boundary.Ring.Length - 1 ? edge : null;
        preview.Enabled = true;
    }
}
