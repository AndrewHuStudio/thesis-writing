using System.Text.Json;
using Eto.Drawing;
using Eto.Forms;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private void ShowFloorSnapshot(JsonElement draft) => OpenFloorDetails("需求草稿快照", view =>
    {
        view.ShowMetrics(draft);
        if (draft.Value("agent_analysis") is { ValueKind: JsonValueKind.Object } analysis)
            view.ShowReadings(analysis, expandDetails: true);
        var cases = draft.Value("cases");
        if (cases.Items("options").Any() || cases.String("status") == "skipped")
        {
            var group = view.Disclosure("当时的案例与选择");
            var selected = cases.Items("selected").Select(value => value.ToString()).ToHashSet();
            var names = cases.Items("options").Where(item => selected.Contains(item.String("id") ?? ""))
                .Select(item => item.String("name"));
            group.Children.Add(view.Text(cases.String("status") switch
            {
                "selected" => "已采用 " + string.Join("、", names), "skipped" => "已跳过参考案例", _ => "待选择参考案例"
            }));
            view.CaseSources(group, cases, selectable: false);
        }
        var standards = draft.Value("standards");
        if (standards.Items("clauses").Any() || standards.Items("gaps").Any())
            view.StandardSources(view.Disclosure("当时的规范依据"), standards);
        var links = FloorReviewView.Actions(view.Body);
        view.Action(links, "查看空间清单与流线", () => { InspectFloor(draft); return Task.CompletedTask; });
        view.Action(links, "查看数据依据", () => { ShowFloorEvidence(draft); return Task.CompletedTask; });
    });

    private void OpenFloorDetails(string title, Action<FloorReviewView> build, bool editable = false)
    {
        var draft = session.FloorDraft;
        var serial = session.FloorDocument;
        using var dialog = new Dialog { Title = title, ClientSize = new Size(680, 600) };
        var view = new FloorReviewView(action => SafelyAsync(async () =>
        {
            if (editable && (session.Running != null || serial != session.FloorDocument ||
                !SameFloorValue(draft, session.FloorDraft)))
            {
                ShowStatus("配置已更新，请关闭后重新打开当前操作。");
                return;
            }
            if (editable) { FloorDocument(); dialog.Close(); }
            await action();
        }));
        view.BorderThickness = new System.Windows.Thickness(0);
        build(view);
        var host = new Panel { Content = new NativeControlHost(view) };
        view.BindHostHeight(host);
        dialog.Content = new Scrollable { Content = host, Border = BorderType.None };
        dialog.ShowModal(composer);
    }

    private void ShowFloorCases() => OpenFloorDetails("选择参考案例", view =>
        CaseOptions(view, view.Current("参考案例", "核对案例来源，选择可采用的设计做法。"), true), editable: true);

    private void ShowFloorStandards() => OpenFloorDetails("核对适用规范", view =>
        StandardOptions(view, view.Current("适用规范", "对照原页，核对版本、条文及适用条件。"),
            session.FloorDraft.Value("approvals").String("standards") == null), editable: true);

    private void ShowFloorEvidence(JsonElement draft) => OpenFloorDetails("首层需求数据依据", view =>
    {
        var content = view.Current("数据依据", "以下内容对应这条消息生成时的需求配置。");
        var sample = draft.Items("spaces").FirstOrDefault();
        view.EvidenceHeading(content, "清单来源");
        if (sample.ValueKind == JsonValueKind.Object)
            content.Children.Add(view.Text($"清单首项「{sample.String("name")}」　{sample.Value("composition_basis").String("label") ?? sample.String("source")}"));
        content.Children.Add(view.Text($"空间关系 {draft.Items("relations").Count()} 条 · 流线任务 {draft.Items("route_tasks").Count()} 项"));
        view.EvidenceHeading(content, "入口定位");
        var table = view.EntryTable(content);
        foreach (var entry in draft.Value("site").Items("entries"))
        {
            var point = entry.Items("point_m").Select(p => p.ToString()).ToArray();
            var origin = entry.String("adopted_from") switch
            {
                "architect" => "手动指定", "suggestion" => "系统建议",
                _ when entry.Value("brief_point_m").ValueKind == JsonValueKind.Array => "已随红线调整",
                _ => entry.String("ref") ?? "来源待核对"
            };
            view.EntryRow(table, entry.String("name")!, point.Length == 2 ? string.Join(", ", point) : "位置待定", origin);
        }
        content.Children.Add(view.Text("草稿已保存，可在「＋」中重新打开。", 12, muted: true));
    });

    private void ShowFloorAdjustments() => OpenFloorDetails("调整场地或空间配置", view =>
    {
        var site = session.FloorDraft.Value("site");
        var missingRing = floorPreview.Frame == null;
        var tools = FloorReviewView.Actions(view.Current("场地与空间配置", "修改后，相关确认状态和后续方案会重新核对。"));
        view.Action(tools, "选择自绘红线", PickFloorRedline);
        view.Action(tools, "选择建筑退线", PickSetback);
        view.Action(tools, "在视口重画红线", () =>
        {
            var ring = FloorSitePreview.DrawRedline(FloorDocument());
            return ring == null ? Task.CompletedTask : FloorAction("edit_site", new { redline_m = ring });
        });
        if (!missingRing)
        {
            view.Action(tools, "撤下当前红线", () => FloorAction("clear_redline"));
            var points = FloorReviewView.Actions(view.Body);
            foreach (var entry in site.Items("entries"))
                view.Action(points, $"重选{entry.String("name")}", () =>
                {
                    var point = floorPreview.PickEntry(entry.String("name")!);
                    return point == null ? Task.CompletedTask : FloorAction("edit_site", new
                    {
                        entry_points = new Dictionary<string, double[]> { [entry.String("id")!] = point }
                    });
                });
        }
        else if (session.FloorDraft.Value("project").Items("facts").Any(r => r.String("label")?.Contains("用地") == true))
            view.Action(tools, "按用地面积暂拟方形红线", () => FloorAction("suggest_redline"));
        view.Action(FloorReviewView.Actions(view.Body), "更正空间数量或面积", ReviseFloorSpace);
        var approvals = session.FloorDraft.Value("approvals");
        var casesDone = session.FloorDraft.Value("cases").String("status") is "selected" or "skipped";
        if (approvals.String("site") != null && casesDone)
            view.Action(FloorReviewView.Actions(view.Body), "调整参考案例", () => { ShowFloorCases(); return Task.CompletedTask; });
        if (approvals.String("site") != null && casesDone && approvals.String("standards") != null)
            view.Action(FloorReviewView.Actions(view.Body), "查看已核对的规范", () => { ShowFloorStandards(); return Task.CompletedTask; });
    }, editable: true);
}
