using System.Text.Json;
using System.Text.RegularExpressions;

namespace OutpatientRhino;

internal static class DecisionCardCopy
{
    // Saved decisions and model output can contain provenance inside otherwise useful prose.
    // Project only the fields the card displays. The session keeps the original decision.
    private const string Digest = @"(?<![a-z0-9])(?:[0-9a-f]{32,128}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(?![a-z0-9])";
    private static readonly Regex Fingerprint = new(
        @"(?:版本(?:号)?|校验和|哈希(?:值)?|指纹|checksum|sha[-_]?256)?[\s:=：]*" + Digest, RegexOptions.IgnoreCase);
    private static readonly Regex Metadata = new(
        @"(?:(?<![a-z0-9_])(?:[a-z][a-z0-9_]*_(?:id|ref|version|checksum)|blocked_action|checksum|uuid|id)(?![a-z0-9_])" +
        @"|(?:内部|任务|调用|会话|决策)(?:编号|ID))\s*[:=：#]?\s*[\x27""\x60]?[a-z0-9_.-]+[\x27""\x60]?",
        RegexOptions.IgnoreCase);

    // A file extension can terminate an unquoted path containing spaces before the next words.
    private const string PathStart = @"(?:[a-z]:[/\\]|\\\\|file:///|(?<![\p{L}\p{N}:/])/(?=[^/\s，。；（）]+(?:/|\.[a-z0-9]))|(?<![\w/:])(?:backend|rhino|contracts|artifacts)[/\\]|\.\.?[/\\])";
    private const string PathChars = """[^\r\n，。；、（）()<>【】‘’“”"'|,;?？！]""";
    private const string PathEnd = """(?=$|[\r\n，。；、（）()<>【】‘’“”"'|,;?？！])""";
    private static readonly Regex FileLocation = new(
        """(?:详见|文件路径|保存路径|存储路径|路径|(?:[a-z]+_)*path)?\s*[:=：]?\s*['"“]?""" +
        PathStart + PathChars + """*?(?:\.[a-z0-9]{1,8}(?=\s)|""" + PathEnd + """)['"”]?""",
        RegexOptions.IgnoreCase);
    private static readonly IReadOnlyDictionary<string, string> ActionLabels = new Dictionary<string, string>
    {
        ["propose_floor"] = "拟定首层需求", ["revise_floor"] = "调整首层需求",
        ["start_topology"] = "探索空间拓扑", ["revise_topology"] = "调整空间拓扑",
        ["confirm_topology"] = "确认空间拓扑", ["generate_plan"] = "生成平面"
    };
    private static readonly Regex ActionName = new(
        @"(?<![a-z0-9_])(?:" + string.Join("|", ActionLabels.Keys) + @")(?![a-z0-9_])");
    private static readonly Regex EmptyGroup = new(@"[（(【\[]\s*[）)】\]]");

    internal static string Text(string? value)
    {
        if (string.IsNullOrEmpty(value)) return "";
        var clean = FileLocation.Replace(value, "");
        clean = Metadata.Replace(clean, "");
        clean = Fingerprint.Replace(clean, "");
        clean = ActionName.Replace(clean, match => ActionLabels[match.Value]);
        clean = EmptyGroup.Replace(clean, "");
        clean = Regex.Replace(clean, @"\s+([，。；、？！])", "$1");
        return clean.Trim().TrimStart('，', '；', '、', ',', ';').TrimStart();
    }

    internal static string Label(JsonElement option)
    {
        var label = Text(option.String("label"));
        return label.Length > 0 ? label : Text(option.String("effect"));
    }

    internal static object ForDisplay(JsonElement card) => new
    {
        id = card.String("id"), blocked_action = card.String("blocked_action"), operation = card.String("operation"),
        site_intake = card.Value("site_intake").ValueKind == JsonValueKind.True,
        items = card.Value("items").ValueKind == JsonValueKind.Array ? card.Items("items").Select(ForDisplay).ToArray() : null,
        question = Text(card.String("question")), reason = Text(card.String("reason")),
        requirements = card.Value("requirements").ValueKind == JsonValueKind.Array
            ? card.Items("requirements").Select(row => new
            {
                id = row.String("id"), title = Text(row.String("title")),
                detail = Text(row.String("detail")), required = row.Value("required").ValueKind == JsonValueKind.True
            }).ToArray() : null,
        entry_progress = card.String("blocked_action") == "review_floor_entries" ? card.Items("entry_progress").Select(row =>
            new { id = row.String("id"), name = Text(row.String("name")), marked = row.Value("marked").ValueKind == JsonValueKind.True }) : null,
        entry_options = card.String("blocked_action") == "mark_floor_entries" ? card.Items("entry_options").Select(row => new
        {
            id = row.String("id"), name = Text(row.String("name")),
            marked = card.Value("autosave_entries").ValueKind == JsonValueKind.True
                ? row.Value("marked").ValueKind == JsonValueKind.True
                : row.String("choice") != "decline" && row.Value("reusable").ValueKind == JsonValueKind.True
        }).ToArray() : null,
        options = card.Items("options").Select(row => new
        {
            id = row.String("id"), label = Label(row), effect = Text(row.String("effect"))
        })
    };
}
