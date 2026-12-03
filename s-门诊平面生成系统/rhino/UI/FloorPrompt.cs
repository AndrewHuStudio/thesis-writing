using System.Text.Json;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private void BuildFloorPrompt(FloorReviewView view, JsonElement draft)
    {
        var site = draft.Value("site");
        var approvals = draft.Value("approvals");
        var cases = CurrentReference("cases") ?? draft.Value("cases");
        var standards = CurrentReference("standards") ?? draft.Value("standards");
        var entries = site.Items("entries").Count();
        var missingRing = floorPreview.Frame == null;
        var issues = draft.Items("review_issues").Select(x => x.GetString()!).ToArray();

        if (site.Value("pending_redline_m").ValueKind == JsonValueKind.Array)
        {
            var current = view.Current("核对用地红线", "两条用地红线不同。采用 Rhino 红线后，需重新核对进场点。");
            var choices = FloorReviewView.Actions(current);
            view.Action(choices, "保留当前红线", () => FloorAction("edit_site", new { redline_choice = "current" }));
            view.Action(choices, "采用 Rhino 红线", () => FloorAction("edit_site", new { redline_choice = "rhino" }), true);
        }
        else if (site.Value("pending_footprint_m").ValueKind == JsonValueKind.Array)
        {
            var current = view.Current("核对建筑外轮廓", "所选轮廓与当前建筑轮廓不同，请选择采用哪一条。");
            var choices = FloorReviewView.Actions(current);
            view.Action(choices, "保留当前轮廓", () => FloorAction("edit_site", new { footprint_choice = "current" }));
            view.Action(choices, "采用 Rhino 轮廓", () => FloorAction("edit_site", new { footprint_choice = "rhino" }), true);
        }
        else if (approvals.String("site") == null)
        {
            var current = view.Current("核对用地红线与进场点", missingRing
                ? "请在 Rhino 中选择或绘制闭合的用地红线。"
                : $"请核对视口中的用地红线和 {entries} 个入口，实心箭头指向场地内侧。");
            var actions = FloorReviewView.Actions(current);
            if (missingRing) view.Action(actions, "选择自绘红线", PickFloorRedline, true);
            else view.Action(actions, "确认红线与进场点", () => FloorAction("confirm_site"), true);
        }
        else if (cases.String("status") is not ("selected" or "skipped"))
        {
            var current = view.Current("选择参考案例", cases.Items("options").Any()
                ? $"已找到 {cases.Items("options").Count()} 个参考案例，请选择采用的做法。" : "查找参考案例，或跳过并继续核对规范。");
            var options = cases.Items("options").Where(item => item.String("id") != null)
                .Select(item => (Id: item.String("id")!, Box: new System.Windows.Controls.CheckBox
                {
                    Content = view.Text(item.String("name") ?? item.String("id")!),
                    IsChecked = cases.Items("selected").Any(value => value.ToString() == item.String("id"))
                })).ToArray();
            foreach (var option in options) current.Children.Add(option.Box);
            var actions = FloorReviewView.Actions(current);
            if (options.Length > 0)
            {
                var adopt = view.Action(actions, "采用所选做法", () => FloorAction("select_cases", new
                {
                    selected = options.Where(option => option.Box.IsChecked == true).Select(option => option.Id).ToArray()
                }), true);
                void UpdateSelection() => adopt.IsEnabled = options.Any(option => option.Box.IsChecked == true);
                UpdateSelection();
                foreach (var option in options)
                {
                    option.Box.Checked += (_, _) => UpdateSelection();
                    option.Box.Unchecked += (_, _) => UpdateSelection();
                }
                view.CaseSources(view.Disclosure("查看案例依据"), cases, selectable: false);
            }
            else view.Action(actions, "查找参考案例", () => FloorAction("recommend_cases"), true);
            view.Action(actions, "跳过案例", () => FloorAction("select_cases", new { selected = Array.Empty<string>() }));
        }
        else if (approvals.String("standards") == null)
        {
            var current = view.Current("核对适用规范", !standards.Items("clauses").Any()
                ? "请先检索规范，再核对原页、版本和适用条件。" : "已保留规范检索结果，请核对原页、版本和适用条件。");
            var actions = FloorReviewView.Actions(current);
            if (standards.Items("clauses").Any() || standards.Items("gaps").Any())
                view.StandardSources(view.Disclosure("查看条文、原页与适用条件"), standards);
            if (CanConfirmStandards(standards))
                view.Action(actions, "已核对原页与适用条件", () => FloorAction("confirm_standards"), true);
            else
            {
                if (standards.Items("gaps").Any()) current.Children.Add(view.Text("规范依据仍有缺口，需要补齐后才能确认。"));
                view.Action(actions, "检索规范条文", () => FloorAction("retrieve_standards"), true);
            }
        }
        else
        {
            var ready = draft.String("status") == "ready_for_topology";
            var canRelease = issues.Length == 0 && draft.Value("area_account").String("status") == "balanced";
            var current = view.Current(ready ? "首层需求已确认" : canRelease ? "确认首层需求配置" : "复核待处理事项",
                ready ? "可沿用这份清单、场地与流线要求进入拓扑设计。" : canRelease
                    ? "核对清单和流线后，即可交接给空间拓扑设计。" : $"还有 {issues.Length} 项待核对内容，请处理后再交接。");
            var actions = FloorReviewView.Actions(current);
            if (canRelease) view.Action(actions, ready ? "查看或开始平面拓扑" : "确认配置并交接", () => FloorAction("release"), true);
            if (ready) view.Action(actions, "导出需求交接文件", () => FloorAction("export"));
        }
        var links = FloorReviewView.Actions(view.Disclosure("资料与调整"));
        view.Action(links, "查看需求草稿快照", () => { ShowFloorSnapshot(draft); return Task.CompletedTask; });
        view.Action(links, "调整场地或空间配置", () => { ShowFloorAdjustments(); return Task.CompletedTask; });
        if (issues.Length > 0)
            view.Action(FloorReviewView.Actions(view.Body), $"查看待核对事项（{issues.Length}）", () =>
            {
                OpenFloorDetails("待核对事项", detail =>
                {
                    foreach (var issue in issues) detail.Body.Children.Add(detail.Text(issue));
                });
                return Task.CompletedTask;
            });
    }
}
