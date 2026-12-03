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

    public bool HasActiveRequest => session.Running != null;
    public uint? SessionDocument => session.Boundary?.Document ?? (HasFloor ? session.FloorDocument : null);

    public Dictionary<string, object?> CaptureLiveSession()
        => CapturePanelState(closing: false);

    private Dictionary<string, object?> CapturePanelState(bool closing)
    {
        var data = CaptureDesignSnapshot(closing);
        data["chats"] = new Dictionary<string, Dictionary<string, object?>>(archivedChats);
        data["activeChat"] = activeChat;
        data["chatTitle"] = chatTitle;
        data["homeDraft"] = homeDraft;
        return data;
    }

    private Dictionary<string, object?> CaptureDesignSnapshot(bool closing = false)
    {
        if (HasActiveRequest && !closing) throw new InvalidOperationException("请等待当前任务完成后再更新面板。");
        var data = session.Capture();
        data["composerText"] = composer.Text;
        data["attachmentPath"] = briefUpload.SelectedPath;
        data["transcript"] = chat.Capture(briefAnalysis, currentResultRun).ToArray();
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
    }

    private void RestoreConversationSnapshot(object data, bool fromHistory = false)
    {
        if (data is Dictionary<string, object?> snapshot)
        {
            activeChat = snapshot.GetValueOrDefault("activeChat") as string;
            chatTitle = snapshot.GetValueOrDefault("chatTitle") as string ?? "";
            if (snapshot.GetValueOrDefault("chats") is Dictionary<string, Dictionary<string, object?>> chats)
                foreach (var entry in chats) archivedChats[entry.Key] = entry.Value;
            homeDraft = snapshot.GetValueOrDefault("homeDraft") as Dictionary<string, object?>;
        }
        RestoreSession(data, fromHistory);
        UpdateCaption();
    }

    private void RestoreSession(object previous, bool fromHistory = false)
    {
        RestoreDesign(previous, fromHistory);
        RestoreDecisionCard(previous);
    }

    private void RestoreDesign(object previous, bool fromHistory)
    {
        session.BriefText = LiveStateValues.Read(previous, "briefText") as string ?? "";
        session.Research = LiveStateValues.Read(previous, "research") as JsonElement? ?? default;
        session.CaseReport = LiveStateValues.Read(previous, "caseReport") as JsonElement? ?? default;
        session.AwaitingResearchScope = LiveStateValues.Read(previous, "awaitingResearchScope") is true;
        session.SiteRedline = LiveStateValues.Read(previous, "siteRedline") as double[][];
        session.SiteDocument = LiveStateValues.Read(previous, "siteDocument") as uint? ?? 0;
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
        object? generation = priorRun;
        if (LiveStateValues.Read(previous, "transcript") is Dictionary<string, object?>[] rows)
            generation = RestoreTranscript(rows);
        else
            generation = RestoreLegacyTranscript(previous, hasResult, priorRun);
        if (LiveStateValues.Read(previous, "floorDraft") is JsonElement { ValueKind: JsonValueKind.Object } floor &&
            LiveStateValues.Read(previous, "floorDocument") is uint serial && serial == RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
        {
            session.FloorDocument = serial;
            session.FloorSavePath = LiveStateValues.Read(previous, "floorSavePath") as string;
            PresentFloor(FloorDocument(verifyFile: false), floor, false);
            RestoreTopology(previous);
            return;
        }
        var old = LiveStateValues.Read(previous, "boundary");
        if (old != null)
        {
            T Read<T>(string name) => (T)(old is Dictionary<string, object?> saved ? saved[name]! : old.GetType().GetProperty(name)!.GetValue(old)!);
            session.Boundary = new BoundarySelection(Read<uint>("Document"), Read<Guid>("Source"), Read<uint>("SourceCrc"),
                Read<UnitSystem>("Units"), Read<Plane>("Plane"), Read<double>("MetresPerUnit"), Read<double[][]>("Ring"),
                Read<double>("Area")) { BriefGeometry = old is Dictionary<string, object?> saved ? saved["BriefGeometry"] as JsonElement? : old.GetType().GetProperty("BriefGeometry",
                    BindingFlags.Instance | BindingFlags.NonPublic)?.GetValue(old) as JsonElement? };
            if (session.Boundary.DocumentIssue(RhinoDoc.ActiveDoc) is { } reason)
            {
                session.Boundary = null;
                ShowStatus(reason);
            }
            else
            {
                preview.Boundary = session.Boundary;
                if (session.Boundary.Source != Guid.Empty) conversationArea.Enter();
                // Older panels kept the generation input in the boundary card's selector.
                var savedEdge = LiveStateValues.Read(previous, "entranceEdge") as int? ?? (LiveStateValues.Read(previous, "entrance") as DropDown)?.SelectedIndex;
                session.EntranceEdge = savedEdge is int edge && edge >= 0 && edge < session.Boundary.Ring.Length - 1 ? edge : null;
                preview.Enabled = true;
            }
        }
        session.Program = (LiveStateValues.Read(previous, "program") as JsonObject)?.DeepClone().AsObject();
        session.Confirmed = LiveStateValues.Read(previous, "confirmed") is true;
        session.Written = LiveStateValues.Read(previous, "written") is true;
        useAdvice.Checked = LiveStateValues.Read(previous, "useAdvice") switch
        {
            bool value => value, CheckMenuItem menu => menu.Checked, CheckBox box => box.Checked == true, _ => false
        };
        if (session.Boundary != null) ShowBoundaryCard(!hasResult);
        if (old == null || session.Boundary != null) RestoreTopology(previous);
        if (hasResult && previousReport is { } priorReport)
        {
            session.Report = priorReport.Clone();
            var completed = session.Report.String("status") == "completed";
            currentResultRun ??= BeginProgress("平面生成记录");
            if (session.Boundary != null && session.Program != null)
            {
                var inputs = LiveStateValues.Read(generation, "inputs") as JsonObject ?? generation?.GetType().GetProperty("Inputs", BindingFlags.Instance | BindingFlags.NonPublic)?.GetValue(generation) as JsonObject;
                EnableRunInputs(currentResultRun, inputs?.DeepClone().AsObject() ?? GenerationInputs(false));
            }
            currentResultRun.RestoreGeneration(generation, completed ? "方案审查已完成" : "平面生成未通过质检");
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
        trackLocalPreview = session.Boundary != null && LiveStateValues.Read(previous, "trackLocalPreview") is true;
        UpdateButtons();
    }
}
