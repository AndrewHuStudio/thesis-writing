using System.Text.Json;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private void BuildFloorPrompt(FloorReviewView view, JsonElement draft)
    {
        var site = draft.Value("site");
        var cases = CurrentReference("cases") ?? draft.Value("cases");
        var missingRing = floorPreview.Frame == null;

        if (site.Value("pending_redline_m").ValueKind == JsonValueKind.Array)
        {
            var current = view.Current("用地红线待确认", "当前红线与 Rhino 候选不同，请核对采用哪条。");
            if (session.PendingDecision.String("operation") != "choose_redline")
                view.Action(FloorReviewView.Actions(current), "核对用地红线",
                    () => CoordinateAsync("请核对当前首层草稿中待采用的用地红线。"), true);
        }
        else if (site.Value("pending_footprint_m").ValueKind == JsonValueKind.Array)
        {
            var current = view.Current("核对建筑外轮廓", "所选轮廓与当前建筑轮廓不同，请选择采用哪一条。");
            var choices = FloorReviewView.Actions(current);
            view.Action(choices, "保留当前轮廓", () => FloorAction("edit_site", new { footprint_choice = "current" }));
            view.Action(choices, "采用 Rhino 轮廓", () => FloorAction("edit_site", new { footprint_choice = "rhino" }), true);
        }
        else if (!floorPreview.CanMark)
        {
            var operation = missingRing ? "pick_site_redline" : "pick_setback";
            var current = view.Current("补充场地边界", missingRing ? "请在 Rhino 中选择或绘制闭合的用地红线。" : "请先选定或核对建筑退线。");
            if (session.PendingDecision.String("operation") != operation)
                view.Action(FloorReviewView.Actions(current), missingRing ? "选择自绘红线" : "选择建筑退线",
                    missingRing ? PickFloorRedline : PickSetback, true);
        }
        if (!DiscussingSite && !HasReviewedSite &&
            cases.Items("options").Any() && cases.String("status") is not ("selected" or "skipped"))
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
    }
}
