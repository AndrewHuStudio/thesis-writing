using Eto.Forms;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private async Task SendFromComposerAsync()
    {
        if (session.Running is not null)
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
        if (session.Running is not null)
            return;
        PrepareInput();
        using var review = BeginReview(text);
        chat.Bottom();
        chat.Say(text, user: true);
        var command = new string(text.Where(character => !char.IsWhiteSpace(character)).ToArray())
            .TrimEnd('。', '！', '.', '!').ToLowerInvariant();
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
        if (command is "查看空间图谱" or "查看拓扑图")
        {
            if (HasTopology) OpenTopology();
            else chat.Explain("发送「进入平面拓扑」即可开始。");
            return;
        }
        if (command is "进入平面拓扑" or "开始平面拓扑" or "按这版进入拓扑" or "探索平面拓扑")
        {
            if (HasTopology) { OpenTopology(); return; }
            if (HasFloor) await SafelyAsync(() => StartDraftTopology());
            else await SafelyAsync(() => StartZoneTopology());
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
        await CoordinateAsync(text);
    }


    private void ChooseBriefFile()
    {
        if (session.Running != null) return;
        using var dialog = new OpenFileDialog { Title = "选择任务书", MultiSelect = false };
        dialog.Filters.Add(new FileFilter("任务书", BriefUpload.Extensions));
        if (dialog.ShowDialog(composer) == DialogResult.Ok)
            briefUpload.SetFile(dialog.FileName);
    }

    private async Task SendBriefAsync(string path, string text)
    {
        using var review = BeginReview($"{Path.GetFileName(path)}\n{text}");
        briefUpload.Clear();
        chat.Bottom();
        chat.SayAttachment(Path.GetFileName(path), text);
        if (await ImportBriefAsync(path, text) || IsDisposed) return;
        briefUpload.SetFile(path);
        if (text.Length > 0)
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
