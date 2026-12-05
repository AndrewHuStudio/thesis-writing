using System.Text.Json;
using System.Text.RegularExpressions;
using Eto.Forms;

namespace OutpatientRhino;

internal sealed class PromptSuggestions : Panel
{
    private readonly JsonElement suggestions;
    internal JsonElement Items => suggestions;
    private static readonly Regex PickPrompt = new(
        @"^(?:(?:我(?:现在)?(?:想要|想|要|来)|请(?:帮我)?|帮我))?(?:重新|再|去)?(?:从Rhino(?:中)?)?(?:选取|选择|重选|更换|替换)(?:一个|一条|新的)?(?:建筑(?:外)?)?(?:红线|边界)$",
        RegexOptions.IgnoreCase);
    private static readonly Regex UploadPrompt = new(
        @"^(?:(?:我(?:现在)?(?:想要|想|要|来)|请(?:帮我)?|帮我))?(?:重新|再|去)?(?:上传|添加|附上|更换|替换)(?:一份|新的)?(?:建筑)?(?:设计)?任务书$");

    internal PromptSuggestions(JsonElement suggestions, Action<string, string?> select)
    {
        this.suggestions = suggestions.Clone();
        var choices = ChatLayout.Column(4);
        foreach (var item in this.suggestions.EnumerateArray())
        {
            var text = item.ValueKind == JsonValueKind.String ? item.GetString() : item.String("text");
            if (string.IsNullOrWhiteSpace(text)) continue;
            var action = ResolveAction(text, item.String("action"));
            if (action == "collect_site") text = "录入场地并拟定首层需求";
            var button = ChatChrome.FollowUpButton(text);
            button.Click += (_, _) => select(text, action);
            choices.Items.Add(new StackLayoutItem(button, HorizontalAlignment.Left));
        }
        Content = choices;
    }

    private static string? ResolveAction(string text, string? action)
    {
        if (action is "analyze_site" or "collect_site" or "collect_setback" or "pick_boundary" or "pick_site_redline" or "pick_setback" or "attach_brief") return action;
        // Archived suggestions used text only. Interpret short, explicit requests from those replies.
        var caption = string.Concat(text.Where(ch => !char.IsWhiteSpace(ch))).TrimEnd('。', '！', '.', '!');
        if (caption is "选择建筑退线" or "更换建筑退线") return "pick_setback";
        if (caption is "选择用地红线" or "更换用地红线" || PickPrompt.IsMatch(caption) && caption.EndsWith("红线")) return "pick_site_redline";
        if (PickPrompt.IsMatch(caption)) return "pick_boundary";
        return UploadPrompt.IsMatch(caption) ? "attach_brief" : null;
    }
}
