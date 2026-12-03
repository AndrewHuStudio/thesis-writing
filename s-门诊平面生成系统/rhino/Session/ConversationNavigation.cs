using System.Globalization;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using Eto.Forms;
using Native = System.Windows.Controls;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private readonly Dictionary<string, Dictionary<string, object?>> archivedChats = new();
    private Dictionary<string, object?>? homeDraft;
    private string? activeChat;
    private string chatTitle = "";

    private void UpdateCaption() => caption?.Update(activeChat == null ? "" : chatTitle,
        pinnedByPanel != 0, activeChat != null, !HasActiveRequest);

    private void StartConversation(string message)
    {
        if (activeChat != null) return;
        var first = string.Join(" ", message.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries));
        var title = new StringInfo(first);
        chatTitle = title.LengthInTextElements == 0 ? "新对话" : title.SubstringByTextElements(0, Math.Min(32, title.LengthInTextElements));
        activeChat = Guid.NewGuid().ToString("N");
        homeDraft = null;
        UpdateCaption();
    }

    private void SaveCurrentConversation()
    {
        var snapshot = CaptureDesignSnapshot();
        if (activeChat == null && !conversationArea.CenterWelcome) StartConversation("设计对话");
        if (activeChat == null) homeDraft = snapshot;
        else
        {
            snapshot["chatTitle"] = chatTitle;
            archivedChats[activeChat] = snapshot;
        }
    }

    private void GoHome() => OpenConversation(null);

    private void OpenConversation(string? id)
    {
        if (HasActiveRequest || (id == activeChat && (id != null || conversationArea.CenterWelcome)))
        {
            if (!HasActiveRequest && id == null) composer.Focus();
            return;
        }
        SaveCurrentConversation();
        var next = id == null ? homeDraft : archivedChats[id];
        DismissSuggestions();
        RetireDraft();
        RemoveBoundaryCard();
        ClearPlan();
        ClearFloor();
        preview.Boundary = null;
        preview.Enabled = false;
        preview.ShowOverlays = false;
        latestProgress = null;
        chat.ClearConversation();
        session = new DesignSession();
        RenderDecisionCard();
        composer.Text = "";
        briefUpload.Clear();
        useAdvice.Checked = false;
        ShowStatus("");
        activeChat = id;
        chatTitle = next?.GetValueOrDefault("chatTitle") as string ?? "";
        conversationArea.ReturnHome();
        if (next != null) RestoreSession(next, fromHistory: true);
        UpdateButtons();
        if (id == null) composer.Focus();
    }

    private static Native.ContextMenu Menu(Native.Button anchor) => new()
    {
        PlacementTarget = anchor,
        Placement = System.Windows.Controls.Primitives.PlacementMode.Bottom
    };

    private void AddCommand(Native.ContextMenu menu, string name, Action invoke)
    {
        var item = new Native.MenuItem { Header = name };
        item.Click += (_, _) => Safely(invoke);
        menu.Items.Add(item);
    }

    private void ShowHistory(Native.Button anchor)
    {
        var menu = Menu(anchor);
        if (activeChat != null)
            menu.Items.Add(new Native.MenuItem { Header = chatTitle, IsCheckable = true, IsChecked = true, IsEnabled = false });
        foreach (var (id, data) in archivedChats.Reverse())
            if (id != activeChat) AddCommand(menu, (string)data["chatTitle"]!, () => OpenConversation(id));
        if (menu.Items.Count == 0) menu.Items.Add(new Native.MenuItem { Header = "暂无对话", IsEnabled = false });
        menu.IsOpen = true;
    }

    private void ShowConversationMenu(Native.Button anchor)
    {
        if (activeChat == null || HasActiveRequest) return;
        var menu = Menu(anchor);
        AddCommand(menu, "重命名", RenameConversation);
        AddCommand(menu, "复制整个对话", () => System.Windows.Clipboard.SetText(ConversationMarkdown()));
        AddCommand(menu, "导出对话…", ExportConversation);
        menu.IsOpen = true;
    }

    private void RenameConversation()
    {
        if (Rhino.UI.Dialogs.ShowEditBox("重命名对话", "对话名称", chatTitle, false, out var value)
            && !string.IsNullOrWhiteSpace(value))
        {
            chatTitle = value.Trim();
            UpdateCaption();
        }
    }

    private void ExportConversation()
    {
        using var dialog = new SaveFileDialog { Title = "导出整个对话", FileName =
            string.Concat(chatTitle.Take(80).Select(c => Path.GetInvalidFileNameChars().Contains(c) ? '_' : c)) + ".md" };
        dialog.Filters.Add(new FileFilter("Markdown", ".md"));
        if (dialog.ShowDialog(composer) == DialogResult.Ok)
            File.WriteAllText(dialog.FileName, ConversationMarkdown(), new UTF8Encoding(false));
    }

    private string ConversationMarkdown()
    {
        var text = new StringBuilder().Append("# ").AppendLine(chatTitle);
        foreach (var row in chat.Capture(briefAnalysis, currentResultRun))
        {
            var (role, content) = (row["kind"], row["value"]) switch
            {
                ("user", string message) => ("你", message),
                ("attachment", string[] parts) => ("你", string.Join(Environment.NewLine, parts.Where(s => s.Length > 0))),
                ("reply" or "note", string message) => ("MediPlan", message),
                ("reply", Dictionary<string, object?> answer) => ("MediPlan", answer.GetValueOrDefault("text") as string ?? ""),
                ("suggestions", var data) => ("后续建议", MarkdownData(data)),
                (_, var data) => ("工作记录", MarkdownData(data))
            };
            text.AppendLine().Append("## ").AppendLine(role).AppendLine().AppendLine(content);
        }
        void Appendix(string name, object value) =>
            text.AppendLine().Append("## ").AppendLine(name).AppendLine().AppendLine(MarkdownData(value));
        if (session.Boundary is { } boundary) Appendix("建筑边界", new { boundary.Area, boundary.Ring });
        if (session.Program != null) Appendix("空间清单", session.Program);
        if (HasFloor) Appendix("首层需求草稿", session.FloorDraft);
        if (session.Report.ValueKind == JsonValueKind.Object) Appendix("方案与评估", session.Report);
        return text.ToString();
    }

    private static string MarkdownData(object? value) => "```json\n" + JsonSerializer.Serialize(value,
        new JsonSerializerOptions { WriteIndented = true, Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping }) + "\n```";
}
