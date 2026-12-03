using System.Text.Json;
using Eto.Drawing;
using Eto.Forms;
using Wpf = System.Windows.Controls;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private void CaseOptions(FloorReviewView view, Wpf.StackPanel group, bool current)
    {
        var cases = CurrentReference("cases") ?? session.FloorDraft.Value("cases");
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

    private static bool CanConfirmStandards(JsonElement standards) =>
        standards.Items("clauses").Any() && !standards.Items("gaps").Any();

    private void StandardOptions(FloorReviewView view, Wpf.StackPanel group, bool current)
    {
        var standards = CurrentReference("standards") ?? session.FloorDraft.Value("standards");
        var canConfirm = CanConfirmStandards(standards);
        view.StandardSources(group, standards);
        var row = FloorReviewView.Actions(group);
        if (canConfirm && current)
            view.Action(row, "已核对原页与适用条件", () => FloorAction("confirm_standards"), true);
        view.Action(row, "检索规范条文", () => FloorAction("retrieve_standards"), current && !canConfirm);
    }
}
