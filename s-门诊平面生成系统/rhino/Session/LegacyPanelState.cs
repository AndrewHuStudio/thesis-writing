using System.Reflection;
using System.Text.Json;
using Eto.Forms;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private void RestoreLegacyComposer(object previous)
    {
        composer.Text = (LiveStateValues.Read(previous, "composer") as TextArea)?.Text ?? "";
        var legacyIntake = LiveStateValues.Read(previous, "briefComposer") as Panel;
        var upload = LiveStateValues.Read(previous, "briefUpload") ?? LiveStateValues.Read(legacyIntake, "upload");
        var file = upload?.GetType().GetProperty(nameof(BriefUpload.SelectedPath), BindingFlags.Instance | BindingFlags.NonPublic);
        if (file?.GetValue(upload) is string path) briefUpload.SetFile(path);
        else if (legacyIntake is { Visible: true } && LiveStateValues.Read(legacyIntake, "editingText") is true &&
            LiveStateValues.Read(legacyIntake, "textEditor") is TextArea { Text: { Length: > 0 } pasted } && pasted != session.BriefText)
            composer.Text = string.IsNullOrWhiteSpace(composer.Text) ? pasted : composer.Text + Environment.NewLine + pasted;
    }

    private Control? RestoreLegacyTranscript(object previous, bool hasResult, Control? priorRun)
    {
        if (LiveStateValues.Read(LiveStateValues.Read(previous, "chat"), "messages") is StackLayout messages)
        {
            var rows = messages.Items.Select(row => row.Control).ToList();
            if (rows.Any(row => row?.GetType().Name is nameof(CoordinatorTurn) or nameof(MarkdownReply)))
                conversationArea.Enter();
            var lastSuggestions = rows.LastOrDefault();
            var showSuggestions = lastSuggestions?.GetType().Name == nameof(PromptSuggestions);
            var anchor = priorRun ?? LiveStateValues.Read(previous, "currentResultCard") as Control;
            var position = anchor == null ? -1 : rows.IndexOf(anchor);
            if (hasResult && priorRun == null && position > 0 && rows[position - 1]?.GetType().Name == nameof(AgentProgressCard))
            {
                priorRun = rows[--position];
                anchor = priorRun;
            }
            // Older panels put these preparation messages immediately before the run.
            var firstNote = position;
            for (; firstNote > 0 && rows[firstNote - 1] is StackLayout priorBubble &&
                priorBubble.HorizontalContentAlignment != HorizontalAlignment.Right &&
                priorBubble.Items.FirstOrDefault()?.Control is Panel { Content: Label priorLabel }; firstNote--)
            {
                if ((priorLabel.Tag as string ?? priorLabel.Text) is not ("已载入内置边界与四间房的演示清单，这次不发送任务书。" or
                    "开始生成。通过质检后会在 Rhino 视口显示预览；不会自动写入文档。" or "已确认这份清单，继续生成预览。")) break;
            }
            for (var i = 0; i < rows.Count; i++)
            {
                var control = rows[i];
                if (hasResult && i >= firstNote && i < position) continue;
                if (hasResult && control == anchor) currentResultRun = BeginProgress("平面生成记录");
                else if (control?.GetType().Name == nameof(CoordinatorTurn))
                {
                    var turn = new CoordinatorTurn();
                    chat.Add(turn);
                    var owner = turn.Restore(control, LiveStateValues.Read(previous, "briefAnalysis"));
                    if (owner != null) briefAnalysis = owner;
                }
                else if (control?.GetType().Name == nameof(RequirementAnalysisCard))
                {
                    var owner = NewAnalysis();
                    owner.Restore(control);
                    if (ReferenceEquals(control, LiveStateValues.Read(previous, "briefAnalysis"))) briefAnalysis = owner;
                }
                else if (control?.GetType().Name == nameof(AgentProgressCard)
                    && RequirementAnalysisCard.LegacyAction(control) is { } action)
                {
                    var owner = action is "extract" or "resume" ? NewAnalysis() : briefAnalysis ?? NewAnalysis();
                    owner.RestoreLegacy(control, action);
                    if (LiveStateValues.Read(control, "title") as string is not ("运行失败" or "已取消")) briefAnalysis = owner;
                }
                else if (control?.GetType().Name == nameof(AgentProgressCard))
                {
                    var summary = LiveStateValues.Read(control, "title") as string;
                    var recorded = BeginProgress("执行记录");
                    recorded.RestoreGeneration(control, string.IsNullOrEmpty(summary) ? "执行记录" : summary);
                }
                else if (showSuggestions && ReferenceEquals(control, lastSuggestions))
                {
                    if (LiveStateValues.Read(control, "suggestions") is JsonElement suggestions) ShowSuggestions(suggestions);
                    else if (LiveStateValues.Read(control, "prompts") is string[] prompts)
                        ShowSuggestions(JsonSerializer.SerializeToElement(prompts));
                }
                else if (control is Label explanation)
                    chat.Explain(explanation.Text);
                else if (control is StackLayout { HorizontalContentAlignment: HorizontalAlignment.Right } sent &&
                    sent.Items.FirstOrDefault()?.Control is Panel { Tag: string[] parts } && parts.Length == 2)
                    chat.SayAttachment(parts[0], parts[1], animate: false);
                else if (control is StackLayout bubble && bubble.Items.FirstOrDefault()?.Control is Panel { Content: Label label })
                {
                    var text = label.Tag as string ?? label.Text;
                    var user = bubble.HorizontalContentAlignment == HorizontalAlignment.Right;
                    chat.RestoreMessage(text, user);
                }
                else if (control?.GetType().Name == nameof(MarkdownReply) && LiveStateValues.Read(control, "text") is string markdown)
                    chat.RestoreMessage(markdown, false);
            }
        }
        return priorRun;
    }
}
