using System.Text.Json;
using Eto.Drawing;
using Eto.Forms;
using Wpf = System.Windows.Controls;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private void ShowFloorCard()
    {
        var host = new Panel();
        var serial = session.FloorDocument;
        var view = new FloorReviewView(session.FloorDraft, action => SafelyAsync(async () =>
        {
            if (session.Running != null || floorCard != host || session.FloorDocument != serial) return;
            FloorDocument();
            await action();
        }));
        if (session.FloorDraft.Value("agent_analysis") is { ValueKind: JsonValueKind.Object } analysis)
            view.ShowReadings(analysis);
        else
            view.LegacyReadingNote();
        var site = session.FloorDraft.Value("site");
        var approvals = session.FloorDraft.Value("approvals");
        var cases = session.FloorDraft.Value("cases");
        var standards = session.FloorDraft.Value("standards");
        var entries = site.Items("entries").ToList();
        var siteDone = approvals.String("site") != null;
        var casesDone = cases.String("status") is "selected" or "skipped";
        var standardsDone = approvals.String("standards") != null;
        var issues = session.FloorDraft.Items("review_issues").Select(x => x.GetString()!).ToArray();
        var missingRing = floorPreview.Frame == null;

        if (site.Value("pending_redline_m").ValueKind == JsonValueKind.Array)
        {
            var current = view.Current("核对用地红线", "两条用地红线不同。采用 Rhino 红线后，进场点将投影到新红线上，仍需核对。");
            var choices = FloorReviewView.Actions(current);
            view.Action(choices, "保留当前红线", () => FloorAction("edit_site", new { redline_choice = "current" }));
            view.Action(choices, "采用 Rhino 红线", () => FloorAction("edit_site", new { redline_choice = "rhino" }));
        }
        else if (site.Value("pending_footprint_m").ValueKind == JsonValueKind.Array)
        {
            var current = view.Current("核对建筑外轮廓", "所选轮廓与当前建筑轮廓不同。用地红线与进场点单独保留。");
            var choices = FloorReviewView.Actions(current);
            view.Action(choices, "保留当前轮廓", () => FloorAction("edit_site", new { footprint_choice = "current" }));
            view.Action(choices, "采用 Rhino 轮廓", () => FloorAction("edit_site", new { footprint_choice = "rhino" }));
        }
        else if (!siteDone)
        {
            var instruction = missingRing ? "在 Rhino 中选择已有的闭合曲线，或沿用地边界重新绘制红线。" :
                $"请核对视口中的用地红线和 {entries.Count} 个入口。实心箭头指向场地内侧。";
            var current = view.Current("核对用地红线与进场点", instruction);
            var row = FloorReviewView.Actions(current);
            if (missingRing) view.Action(row, "选择自绘红线", PickFloorRedline, true);
            else view.Action(row, "确认红线与进场点", () => FloorAction("confirm_site"), true);
            InspectButton(row);
        }
        else if (!casesDone)
            CaseOptions(view, view.Current("选择参考案例", cases.String("status") == "undecided"
                ? "查找参考案例，或跳过并核对规范。" : "可采用多项设计做法，也可跳过。"), true);
        else if (!standardsDone)
            StandardOptions(view, view.Current("核对适用规范", standards.String("status") == "not_requested"
                ? "尚未检索。请先从项目自建知识库检索相关条文。"
                : "请对照原页，核对规范版本和适用条件。"), true);
        else
        {
            var ready = session.FloorDraft.String("status") == "ready_for_topology";
            var canRelease = issues.Length == 0 && session.FloorDraft.Value("area_account").String("status") == "balanced";
            var current = view.Current(ready ? "首层需求已确认" : canRelease ? "确认首层需求配置" : "复核待处理事项",
                ready ? "拓扑设计将沿用这份清单、场地与流线要求。" : canRelease ? "核对清单和流线后，即可交接给空间拓扑设计。" : "请查看下方核对事项，修正后再交接。");
            var row = FloorReviewView.Actions(current);
            if (canRelease) view.Action(row, ready ? "查看或开始平面拓扑" : "确认配置并交接", () => FloorAction("release"), true);
            if (ready) view.Action(row, "导出需求交接文件", () => FloorAction("export"));
            InspectButton(row);
        }

        if (issues.Length > 0)
        {
            var warnings = view.Disclosure($"需要核对的事项（{issues.Length}）", true);
            foreach (var issue in issues) warnings.Children.Add(view.Text(issue));
        }
        var evidence = view.Disclosure("查看数据依据");
        var sample = session.FloorDraft.Items("spaces").FirstOrDefault();
        view.EvidenceHeading(evidence, "清单来源");
        if (sample.ValueKind == JsonValueKind.Object)
            evidence.Children.Add(view.Text($"清单首项「{sample.String("name")}」　{sample.Value("composition_basis").String("label") ?? sample.String("source")}"));
        evidence.Children.Add(view.Text($"空间关系 {session.FloorDraft.Items("relations").Count()} 条　·　流线任务 {session.FloorDraft.Items("route_tasks").Count()} 项"));
        view.EvidenceHeading(evidence, "入口定位");
        var locations = view.EntryTable(evidence);
        foreach (var e in entries)
        {
            var coords = e.Items("point_m").Select(p => p.ToString()).ToArray();
            var origin = e.String("adopted_from") switch {
                "architect" => "手动指定", "suggestion" => "系统建议",
                _ when e.Value("brief_point_m").ValueKind == JsonValueKind.Array => "已随红线调整",
                _ => e.String("ref") ?? "来源待核对" };
            view.EntryRow(locations, e.String("name")!, coords.Length == 2 ? string.Join(", ", coords) : "位置待定", origin);
        }
        InspectButton(FloorReviewView.Actions(evidence));
        if (session.FloorDraft.Value("review_issues").ValueKind != JsonValueKind.Array)
            foreach (var note in session.FloorDraft.Items("blockers")) evidence.Children.Add(view.Text(note.GetString()!));

        var changes = view.Disclosure("调整场地或空间配置", missingRing);
        var siteTools = FloorReviewView.Actions(changes);
        if (!missingRing || siteDone) view.Action(siteTools, "选择自绘红线", PickFloorRedline);
        view.Action(siteTools, "在视口重画红线", () =>
        {
            var ring = FloorSitePreview.DrawRedline(FloorDocument());
            return ring == null ? Task.CompletedTask : FloorAction("edit_site", new { redline_m = ring });
        });
        if (!missingRing)
        {
            view.Action(siteTools, "撤下当前红线", () => FloorAction("clear_redline"));
            var points = FloorReviewView.Actions(changes);
            foreach (var entry in entries)
                view.Action(points, $"重选{entry.String("name")}", () =>
                {
                    var point = floorPreview.PickEntry(entry.String("name")!);
                    return point == null ? Task.CompletedTask : FloorAction("edit_site", new {
                        entry_points = new Dictionary<string,double[]> { [entry.String("id")!] = point } });
                });
        }
        else if (session.FloorDraft.Value("project").Items("facts").Any(r => r.String("label")?.Contains("用地") == true))
            view.Action(siteTools, "按用地面积暂拟方形红线", () => FloorAction("suggest_redline"));
        view.Action(FloorReviewView.Actions(changes), "更正空间数量或面积", ReviseFloorSpace);
        if (siteDone && casesDone) CaseOptions(view, view.Disclosure("调整参考案例"), false);
        if (siteDone && casesDone && standardsDone) StandardOptions(view, view.Disclosure("查看已核对的规范"), false);
        evidence.Children.Add(view.Text("草稿已保存，可在「＋」中重新打开。", 12, muted: true));
        floorCard = host;
        host.Content = new NativeControlHost(view);
        view.BindHostHeight(host);
        (briefAnalysis ??= NewAnalysis()).SetFloorResult(host, session.FloorDraft);
        chat.Bottom();

        void InspectButton(Wpf.WrapPanel row) =>
            view.Action(row, "查看空间清单与流线", () => { InspectFloor(); return Task.CompletedTask; });
    }

    private void CaseOptions(FloorReviewView view, Wpf.StackPanel group, bool current)
    {
        var cases = session.FloorDraft.Value("cases");
        var choices = view.CaseSources(group, cases, selectable: true);
        var row = FloorReviewView.Actions(group);
        if (choices.Count > 0)
            view.Action(row, "采用所选做法", () => FloorAction("select_cases", new {
                selected = choices.Where(c => c.Box.IsChecked == true).Select(c => c.Id).ToArray() }), current);
        view.Action(row, "查找参考案例", () => FloorAction("recommend_cases"), current && choices.Count == 0);
        view.Action(row, "跳过案例", () => FloorAction("select_cases", new { selected = Array.Empty<string>() }));
        view.Action(row, "从项目链接读取", async () =>
        {
            using var dialog = new Dialog<bool> { Title = "参考案例项目链接", ClientSize = new Size(480, 220) };
            var box = new TextArea { Wrap = true };
            var pick = ButtonFor("读取");
            pick.Click += (_, _) => dialog.Close(true);
            var form = ChatLayout.Column();
            form.Items.Add(Note("每行输入一个项目页链接，支持谷德、ARCHINA、ArchDaily 和设计导航。"));
            form.Items.Add(new StackLayoutItem(box, true));
            form.Items.Add(pick);
            dialog.Content = form;
            if (dialog.ShowModal(composer)) await FloorAction("recommend_cases", new {
                urls = box.Text.Split('\n', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries) });
        });
    }

    private void StandardOptions(FloorReviewView view, Wpf.StackPanel group, bool current)
    {
        var standards = session.FloorDraft.Value("standards");
        var clauses = standards.Items("clauses").ToArray();
        var canConfirm = clauses.Length > 0 && !standards.Items("gaps").Any();
        view.StandardSources(group, standards);
        var row = FloorReviewView.Actions(group);
        if (canConfirm && current)
            view.Action(row, "已核对原页与适用条件", () => FloorAction("confirm_standards"), true);
        view.Action(row, "检索规范条文", () => FloorAction("retrieve_standards"), current && !canConfirm);
    }
}
