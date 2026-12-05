using Eto.Forms;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private async Task SendFromComposerAsync()
    {
        if (HasActiveRequest)
        {
            if (!string.IsNullOrWhiteSpace(composer.Text))
                ShowStatus("草稿已保留。当前任务结束后，按 Enter 发送。");
            return;
        }
        var path = briefUpload.SelectedPath;
        var text = (composer.Text ?? "").Trim();
        if (text.Length == 0 && path is null)
            return;
        if (text.Length > 2000)
        {
            ShowStatus("单条消息最多 2,000 字。较长的任务说明请附为任务书。");
            return;
        }
        if (path is not null && !File.Exists(path))
        {
            ShowStatus("找不到所选任务书，请重新选择文件。");
            return;
        }
        PrepareInput();
        composer.Text = "";
        if (path is null) await SubmitAsync(text);
        else await SendBriefAsync(path, text);
    }

    private async Task SubmitAsync(string text)
    {
        if (HasActiveRequest)
            return;
        PrepareInput();
        using var review = BeginReview(text);
        chat.Bottom();
        chat.Say(text, user: true);
        var command = new string(text.Where(character => !char.IsWhiteSpace(character)).ToArray())
            .TrimEnd('。', '！', '.', '!', '；', ';').ToLowerInvariant();
        if (session.PendingDecision.String("blocked_action") is "mark_floor_entries" or "review_floor_entries" &&
            command is "一个都不需要" or "一个入口都不需要" or "本阶段不设置入口" or "不需要入口")
        {
            DeferFloorEntries();
            return;
        }
        if (CurrentFloorTopologyReview is { } pendingReview && text.StartsWith("补充规范适用条件", StringComparison.Ordinal))
        {
            var previous = session.FloorVersion;
            await CoordinateAsync(text);
            if (CurrentFloorTopologyReview == pendingReview && previous != session.FloorVersion &&
                session.PendingDecision.ValueKind != System.Text.Json.JsonValueKind.Object)
            {
                await ApplyFloorAction("retrieve_standards", null, null, pendingReview.Turn);
                await ResumeFloorTopologyReview();
            }
            return;
        }
        if (text.StartsWith("修改拓扑（", StringComparison.Ordinal))
        {
            var prefix = HasTopology ? RevisionPrefix(session.Topology) : null;
            if (prefix == null || !text.StartsWith(prefix, StringComparison.Ordinal))
                chat.Explain("修改依据已过期，请从当前版本的图谱卡片重新提出修改。");
            else await SafelyAsync(() => ReviseTopology(text[prefix.Length..]));
            return;
        }
        if (command == "重试上次未完成的请求" && session.FailedFeedback is { } feedback)
        {
            await CoordinateAsync(feedback);
            return;
        }
        if (IsEntrySelectionCommand(command))
        {
            await SafelyAsync(RequestFloorEntryTypes);
            return;
        }
        if (command is "选择建筑退线" or "更换建筑退线" or "选择退线")
        {
            await SafelyAsync(PickSetback);
            return;
        }
        if (command is "选择用地红线" or "更换用地红线" or "我想选择建筑红线" or "选择建筑红线" or "更换建筑红线")
        {
            await SafelyAsync(PickSiteRedline);
            return;
        }
        if (command == "用示例建筑轮廓拟单区清单")
        {
            if (HasFloor || session.PlacementFrame != null || SelectedSiteRedline(Rhino.RhinoDoc.ActiveDoc) != null)
            {
                chat.Explain("当前已有项目场地或建筑轮廓。请按当前项目拟定清单。");
                return;
            }
            var doc = Rhino.RhinoDoc.ActiveDoc ?? throw new InvalidOperationException("请打开 Rhino 文档。");
            using var example = System.Text.Json.JsonDocument.Parse(BackendClient.ExampleText(legacyLShape: true));
            var selected = BoundarySelection.FromRing(doc, example.RootElement);
            SetBoundary(selected, true, edge: (int?)example.RootElement.Number("entrance_edge"), retainProgram: true);
            await CoordinateAsync("用示例建筑轮廓拟单区清单");
            return;
        }
        if (command is "选择已有固定轮廓" or "选择建筑外轮廓" or "更换建筑外轮廓")
        {
            Safely(RequestBoundary);
            return;
        }
        if (command is "我想上传任务书" or "上传任务书" or "更换任务书")
        {
            Safely(ChooseBriefFile);
            return;
        }
        if (HasFloor && command is ("查看需求草稿快照" or "查看空间配置" or "查看任务书解读" or "查看数据依据" or "查看空间清单与流线"))
        {
            if (command == "查看数据依据") ShowFloorEvidence(session.FloorDraft);
            else if (command == "查看空间清单与流线") InspectFloor();
            else ShowFloorSnapshot(session.FloorDraft);
            return;
        }
        if (command is "分析场地" or "重新分析场地")
        {
            await CoordinateAsync(text, siteAnalysis: true);
            return;
        }
        if (HasFloor && command is ("确认首层需求并交接" or "确认配置并交接" or "导出需求交接文件"))
        {
            await SafelyAsync(() => FloorAction(command == "导出需求交接文件" ? "export" : "release"));
            return;
        }
        if (command is "查看空间图谱" or "查看拓扑图")
        {
            if (HasTopology) OpenTopology();
            else chat.Explain("发送「进入平面拓扑」即可开始。");
            return;
        }
        if (command == "确认拓扑并生成平面")
        {
            if (HasTopology && !HasFloor) await SafelyAsync(GenerateFromTopology);
            else chat.Explain("请先生成并核对单区空间图谱。");
            return;
        }
        if (command is "确认清单" or "编辑清单" or "手工录入" && session.Program != null)
        {
            if (command == "确认清单" && draftConfirm is { Enabled: true } && DraftHasDimensions())
                await SafelyAsync(() => ReviewProgram(edit: false));
            else await SafelyAsync(EditProgram);
            return;
        }
        if (DiscussingSite)
        {
            if (command is "退出场地讨论" or "结束场地讨论")
            {
                session.SiteReview = default;
                session.SiteReviewFloorVersion = null;
                chat.Explain("已结束这次场地讨论。回复「分析场地」可以重新开始。");
            }
            else await SafelyAsync(() => ReviewSiteInChat(text));
            return;
        }
        await CoordinateAsync(text);
    }


    private void ChooseBriefFile() => TryChooseBriefFile();

    private bool TryChooseBriefFile()
    {
        if (session.Running != null) return false;
        using var dialog = new OpenFileDialog { Title = "选择任务书", MultiSelect = false };
        dialog.Filters.Add(new FileFilter("任务书", BriefUpload.Extensions));
        if (dialog.ShowDialog(composer) != DialogResult.Ok) return false;
        briefUpload.SetFile(dialog.FileName);
        return briefUpload.SelectedPath == dialog.FileName;
    }

    private bool attachmentChoicePending;

    private async Task SendBriefAsync(string path, string text)
    {
        using var review = BeginReview($"{Path.GetFileName(path)}\n{text}");
        var owner = session;
        attachmentChoicePending = false;
        briefUpload.Clear();
        chat.Bottom();
        chat.SayAttachment(Path.GetFileName(path), text);
        if (await ImportBriefAsync(path, text) || IsDisposed || owner != session) return;
        briefUpload.SetFile(path);
        if (!attachmentChoicePending && text.Length > 0)
            composer.Text = string.IsNullOrWhiteSpace(composer.Text) ? text : text + Environment.NewLine + composer.Text;
    }

    private void SetBrief(string text, string name)
    {
        session.Research = default;
        session.CaseReport = default;
        session.BriefFindings = session.BriefSource = default;
        if (HasFloor) ClearFloor();
        else if (briefAnalysis != null)
        {
            briefAnalysis.SetFloorResult(null);
            RetireDraft();
        }
        briefAnalysis = null;
        if (text != session.BriefText)
        {
            ClearTopology();
            if (session.Boundary?.Source == Guid.Empty)
            {
                session.Boundary = preview.Boundary = null;
                session.EntranceEdge = null;
                session.Program = null;
                RemoveBoundaryCard();
            }
            session.Confirmed = false;
            RetireDraft();
            ClearPlan();
        }
        session.BriefText = text;
        session.AttachmentName = name;
        UpdateButtons();
    }
}
