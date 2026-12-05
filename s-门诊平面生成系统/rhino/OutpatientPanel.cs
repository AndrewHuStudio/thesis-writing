using System.Runtime.InteropServices;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eto.Drawing;
using Eto.Forms;
using Rhino;
using Rhino.Geometry;

namespace OutpatientRhino;

[Guid("1d710de3-fcb6-478b-9b95-69231350ee79")]
public sealed partial class OutpatientPanel : Panel
{
    private DesignSession session = new();
    private readonly BackendClient backend = new();
    private readonly PlanPreview preview = new();
    private readonly ChatTimeline chat = new();
    private readonly Button add = ChatChrome.AddButton();
    private readonly ButtonMenuItem select = new() { Text = "选择已有固定轮廓" };
    private readonly ButtonMenuItem configure = new() { Text = "设置项目目录" };
    private readonly ButtonMenuItem settings = new() { Text = "查看建筑边界" };
    private StackLayout options = ChatLayout.Column();
    private readonly ButtonMenuItem editProgram = new() { Text = "手工录入清单" };
    private readonly Button composerAction = ChatChrome.ComposerActionButton();
    private readonly CheckMenuItem useAdvice = new() { Text = "生成时使用 API 易布局建议" };
    private readonly TextArea composer = new() { Wrap = true, AcceptsTab = false };
    private readonly BriefUpload briefUpload = new();
    private readonly Label status = Note("");
    private RequirementAnalysisCard? briefAnalysis;
    private Label? resultState;
    private Button? resultWrite, resultExport;
    private Button? draftEdit, draftConfirm;
    private RhinoPlan? plan;
    private bool trackLocalPreview;

    public OutpatientPanel()
    {
        conversationArea = new ConversationArea(chat);
        Content = CreateChatPanel();
        chat.UserTextAdded += StartConversation;
        playbackTimer.Elapsed += TickPlayback;
        WatchPinHost();
        if (BackendClient.FindRoot() == null) ShowStatus("请右击面板空白处，选择「设置项目目录」。");

        select.Click += (_, _) => RequestBoundary();
        configure.Click += (_, _) => Safely(Configure);
        editProgram.Click += async (_, _) => await SafelyAsync(EditProgram);
        composer.TextChanged += (_, _) => UpdateComposerAction();
        composer.KeyDown += async (_, args) =>
        {
            if (args.Key != Keys.Enter || (args.Modifiers & Keys.Shift) != Keys.None)
                return;
            args.Handled = true;
            await SendFromComposerAsync();
        };
        composerAction.Click += async (_, _) =>
        {
            if (session.Running is null)
                await SendFromComposerAsync();
            else
            {
                session.Running.Cancel();
                UpdateComposerAction();
            }
        };
        RhinoDoc.EndSaveDocument += SavedDocument;
        RhinoDoc.CloseDocument += ClosingDocument;
        RhinoDoc.ActiveDocumentChanged += DocumentChanged;
        UpdateButtons();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            CloseGraphWindows();
            StopWatchingPinHost();
            RhinoDoc.EndSaveDocument -= SavedDocument;
            RhinoDoc.CloseDocument -= ClosingDocument;
            RhinoDoc.ActiveDocumentChanged -= DocumentChanged;
            session.Running?.Cancel();
            StopPlayback();
            playbackTimer.Dispose();
            chat.DisposeRows();
            decisionCardHost.Content?.Dispose();
            preview.Enabled = false;
            floorPreview.Enabled = false;
        }
        base.Dispose(disposing);
    }

    private void SavedDocument(object? sender, DocumentSaveEventArgs args)
    {
        if (args.Document?.RuntimeSerialNumber == session.Document && !args.ExportSelected &&
            string.Equals(args.FileName, args.Document.Path, StringComparison.OrdinalIgnoreCase))
            session.DocumentFile = DesignSession.FileIdentity(args.Document, justSaved: true);
    }

    private void ClosingDocument(object? sender, DocumentEventArgs args)
    {
        if (args.Document is { } closing) CloseGraphWindows(closing.RuntimeSerialNumber);
        if (args.Document?.RuntimeSerialNumber != session.Document) return;
        if (session.DocumentFile != DesignSession.FileIdentity(args.Document)) session.DocumentFile = null;
        session.Running?.Cancel();
    }

    private void DocumentChanged(object? sender, DocumentEventArgs args) =>
        HandleDocumentChange(args.Document?.RuntimeSerialNumber ?? 0);

    private void HandleDocumentChange(uint document)
    {
        if (document != session.Document)
        {
            CloseGraphWindows();
            session.Running?.Cancel();
        }
        Application.Instance.AsyncInvoke(() => { if (!IsDisposed) SyncDocument(); });
    }

    private static Button ButtonFor(string text, bool primary = false) => ChatChrome.Button(text, primary);
    private static Label Note(string text) => new() { Text = text, Wrap = WrapMode.Word, TextColor = ChatTimeline.Muted };

    internal void ShowStatus(string text) {
        status.Text = text;
        status.Visible = text.Length > 0;
    }

    internal bool AcceptBoundary(BoundarySelection selected)
    {
        PrepareInput();
        if (session.Running is not null)
        {
            ShowStatus("请先完成或取消当前运行。");
            return false;
        }
        DismissSuggestions();
        StartConversation("已有固定轮廓");
        conversationArea.Enter(animate: true);
        if (HasFloor)
        {
            var ring = WorldFootprint(selected, FloorDocument()) ??
                throw new InvalidOperationException("请选择项目 XY 平面上的建筑外轮廓。");
            _ = SafelyAsync(() => FloorAction("edit_site", new { footprint_m = ring }));
            return true;
        }
        var doc = RhinoDoc.ActiveDoc;
        var priorLayout = session.SelectedScheme.Value("layout");
        var priorFrame = session.PlacementFrame;
        var priorId = session.SelectedScheme.String("id");
        SetBoundary(selected, showEditor: true, retainProgram: true);
        if (SelectedSiteRedline(doc) != null || SelectedSetback(doc) != null)
        {
            var compare = priorFrame?.Document == doc?.RuntimeSerialNumber && priorLayout.Value("footprint").ValueKind == JsonValueKind.Object;
            AddSiteMap("已选择已有固定轮廓", SelectedSiteRedline(doc), SelectedSetback(doc), compare ? priorLayout : default,
                compare ? priorFrame : null, comparison: compare, schemeId: priorId);
        }
        _ = CoordinateAsync(null, selectionOnly: true);
        return true;
    }

    private void SetBoundary(BoundarySelection selected, bool showEditor, int? edge = null, bool retainProgram = false)
    {
        if (session.Boundary == null || retainProgram) InvalidateDesign();
        else ClearTopology();
        if (session.Boundary != selected && !retainProgram) session.ConversationHistory.Clear();
        var carryDraft = (session.Boundary is null || retainProgram) && session.Program is not null;
        session.Boundary = selected;
        preview.Boundary = selected;
        preview.Enabled = true;
        if (!carryDraft) session.Program = null;
        session.Confirmed = false;
        RetireDraft();
        session.EntranceEdge = edge;
        ClearPlan();
        ShowBoundaryCard(showEditor);
        ShowStatus(carryDraft ? "已保留原空间清单。请根据新边界核对面积和入口。" : "");
        if (carryDraft && showEditor) ShowDraftCard();
        UpdateButtons();
    }

    private void LoadExample(bool legacyLShape)
    {
        PrepareInput();
        session.Research = default;
        session.CaseReport = default;
        session.SiteRedline = session.BuildingSetback = null;
        session.SiteFrame = null;
        preview.SetSite(null, null, null);
        session.AwaitingResearchScope = false;
        if (HasFloor) ClearFloor();
        briefAnalysis = null;
        var doc = RhinoDoc.ActiveDoc ?? throw new InvalidOperationException("请先新建或打开 Rhino 文档。");
        using var document = JsonDocument.Parse(BackendClient.ExampleText(legacyLShape));
        var source = document.RootElement;
        var sampleProgram = JsonNode.Parse(source.GetProperty("program").GetRawText())!.AsObject();
        SetBoundary(BoundarySelection.FromRing(doc, source), showEditor: false, edge: (int?)source.Number("entrance_edge"));
        session.BriefText = session.AttachmentName = "";
        session.Program = sampleProgram;
        session.Confirmed = true;
        ZoomBoundary(doc, session.Boundary!);
        ShowStatus("已载入内置演示边界和预设清单，未写入文档。");
        UpdateButtons();
    }

    private static void ZoomBoundary(RhinoDoc doc, BoundarySelection selected)
    {
        var bounds = new BoundingBox(selected.Ring.Select(selected.ToModel));
        bounds.Inflate(1 / selected.MetresPerUnit);
        if (doc.Views.ActiveView is { Maximized: false } && doc.Views.GetViewList(Rhino.Display.ViewTypeFilter.Model)
            .FirstOrDefault(view => view.ActiveViewport.IsParallelProjection &&
                view.ActiveViewport.CameraDirection.IsParallelTo(-Vector3d.ZAxis) == 1) is { } top)
            doc.Views.ActiveView = top;
        doc.Views.ActiveView?.ActiveViewport.ZoomBoundingBox(bounds);
        doc.Views.Redraw();
    }

    private void Configure()
    {
        using var dialog = new SelectFolderDialog { Title = "选择 thesis-writing 项目根目录", Directory = BackendClient.FindRoot() };
        if (dialog.ShowDialog(composer) != DialogResult.Ok)
            return;
        if (dialog.Directory is not { } directory || !BackendClient.IsRoot(directory))
            throw new InvalidOperationException("此目录不是包含平面生成后端的项目根目录。");
        BackendClient.SetRoot(directory);
        ShowStatus("项目目录已设置。");
    }

    private Task<bool> ImportBriefAsync(string path, string text)
    {
        var name = Path.GetFileName(path);
        return CoordinateAsync(text.Length == 0 ? $"解读并核对{name}" : text,
            upload: new { path, report_progress = true }, uploadName: name);
    }

    private Task EditProgram() => ReviewProgram(edit: true);

    private async Task ReviewProgram(bool edit)
    {
        if (session.Running != null) return;
        var document = RhinoDoc.ActiveDoc?.RuntimeSerialNumber;
        using var cancellation = new CancellationTokenSource();
        session.Running = cancellation;
        UpdateButtons();
        Dictionary<string, string> types;
        try { types = await backend.RoomTypesAsync(cancellation.Token); }
        catch (OperationCanceledException) { return; }
        finally { session.Running = null; if (!IsDisposed) UpdateButtons(); }
        if (IsDisposed || cancellation.IsCancellationRequested || document != RhinoDoc.ActiveDoc?.RuntimeSerialNumber) return;
        using var dialog = new ProgramEditor(session.Program, types);
        var edited = edit ? dialog.ShowModal(composer) : dialog.ReadProgram();
        if (edited is null)
            return;
        InvalidateDesign();
        session.Program = edited;
        session.Confirmed = true;
        RetireDraft();
        ClearPlan();
        chat.Say("空间清单已确认。");
        ShowSuggestions(JsonSerializer.SerializeToElement(session.PlacementFrame != null
            ? new[] { "进入平面拓扑" } : new[] { "选择用地红线", "选择建筑退线" }));
        ShowStatus("清单已确认。");
        UpdateButtons();
    }


    private void WritePlan()
    {
        if (plan is null || session.PlacementFrame is not { } frame || session.Written)
            return;
        using var review = BeginReview("写入 Rhino");
        var document = RhinoDoc.ActiveDoc;
        frame.VerifyDocument(document);
        int count = plan.Write(document!);
        StopPlayback();
        session.Written = true;
        preview.Plan = null;
        document!.Views.Redraw();
        if (resultState is not null)
            resultState.Text = $"已写入 {count} 个对象，可一次撤销。";
        ShowStatus($"已写入 {count} 个对象，可用 Rhino Undo 一次撤销。");
        UpdateButtons();
    }

    private void ExportReport()
    {
        if (session.Report.ValueKind != JsonValueKind.Object)
            return;
        using var dialog = new SaveFileDialog { Title = "导出医院首层平面与评估报告", FileName = "医院首层平面报告.json" };
        dialog.Filters.Add(new FileFilter("JSON 报告", ".json"));
        if (dialog.ShowDialog(composer) != DialogResult.Ok)
            return;
        var options = new JsonSerializerOptions { WriteIndented = true, Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };
        var output = JsonNode.Parse(session.Report.GetRawText())!.AsObject();
        if (session.SelectedScheme.String("id") is { } id)
        {
            output["selected_scheme_id"] = id;
            output["layout"] = JsonNode.Parse(session.SelectedScheme.Value("layout").GetRawText());
            output["evaluation"] = JsonNode.Parse(session.SelectedScheme.Value("evaluation").GetRawText());
        }
        File.WriteAllText(dialog.FileName, output.ToJsonString(options), new UTF8Encoding(false));
        ShowStatus($"报告已保存：{dialog.FileName}");
    }

    private void ClearPlan()
    {
        trackLocalPreview = false;
        RetireResult();
        plan = null;
        preview.Plan = null;
        session.Report = default;
        session.ReportExpired = false;
        session.Written = false;
        RhinoDoc.ActiveDoc?.Views.Redraw();
        UpdateButtons();
    }

    private void UpdateButtons()
    {
        SyncDocument();
        UpdateCaption();
        UpdateDecisionCard();
        var idle = session.Running is null && !drawingSitePolyline;
        activeSiteMap?.EnablePickActions(idle && waitingForBoundary == null);
        if (floorCard != null) floorCard.Enabled = idle && session.FloorDocument == RhinoDoc.ActiveDoc?.RuntimeSerialNumber;
        attachBrief.Enabled = selectBoundary.Enabled = generatePlan.Enabled = idle;
        var current = session.PlacementFrame is { } frame && frame.Document == RhinoDoc.ActiveDoc?.RuntimeSerialNumber;
        add.Enabled = select.Enabled = configure.Enabled = useAdvice.Enabled = idle;
        editProgram.Enabled = idle && current;
        UpdateComposerAction();
        if (resultWrite is not null)
            resultWrite.Enabled = idle && current && plan is not null && !session.Written;
        if (resultExport is not null)
            resultExport.Enabled = idle && session.Report.ValueKind == JsonValueKind.Object;
        if (draftEdit is not null)
            draftEdit.Enabled = idle && (current || session.Boundary is null);
        if (draftConfirm is not null)
            draftConfirm.Enabled = idle && (current || session.Boundary is null) && !session.Confirmed;
        editProgram.Visible = current;
        settings.Visible = current && session.Boundary != null;
        options.Enabled = idle && current;
        if (schemeActions is not null) schemeActions.Enabled = idle && current && !session.Written;
        editProgram.Text = session.Program is null ? "手工录入清单" : "编辑清单";
    }

    private void UpdateComposerAction()
    {
        var enabled = session.Running != null ? !session.Running.IsCancellationRequested :
            !drawingSitePolyline && (briefUpload.SelectedPath is not null || !string.IsNullOrWhiteSpace(composer.Text));
        ChatChrome.SetComposerAction(composerAction, session.Running is not null, enabled);
    }

    private void Safely(Action action)
    {
        try { action(); }
        catch (Exception error) { ShowStatus(error.Message); }
    }

    private Task SafelyAsync(Func<Task> action)
    {
        try { return action(); }
        catch (Exception error)
        {
            ShowStatus(error.Message);
            return Task.CompletedTask;
        }
    }
}
