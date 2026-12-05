using System.Text.Json;
using System.Text.RegularExpressions;

namespace OutpatientRhino;

internal sealed record CasePresentation(string? name, string? url, string? image_url, string summary)
{
    private const int Limit = 88;
    private static readonly Regex SentenceEnd = new(@"[。！？!?；;]|\.(?=\s|$)");
    private static readonly Regex Whitespace = new(@"\s+");

    internal static CasePresentation From(JsonElement item)
    {
        var fit = item.Value("applicability");
        var details = new[] { fit.String("use"), fit.String("decision"), item.String("highlight") };
        var text = details.Select(value => value?.Trim())
            .FirstOrDefault(value => !string.IsNullOrWhiteSpace(value) && value is not ("无" or "暂无" or "无。"));
        return new(item.String("name"), item.String("url"), item.String("image_url"), OneSentence(text));
    }

    private static string OneSentence(string? text)
    {
        if (text == null) return "暂无案例摘要。";
        var summary = Whitespace.Replace(text, " ");
        var end = SentenceEnd.Match(summary);
        if (end.Success) summary = summary[..(end.Index + end.Length)];
        if (summary.Length > Limit)
        {
            var clause = summary[..Limit].LastIndexOfAny(['；', ';', '，', '、']);
            if (clause >= 24) return summary[..clause].TrimEnd() + "。";
            var boundary = char.IsHighSurrogate(summary[Limit - 1]) ? Limit - 1 : Limit;
            return summary[..boundary].TrimEnd() + "…";
        }
        return end.Success && !summary.EndsWith('；') && !summary.EndsWith(';')
            ? summary : summary.TrimEnd('；', ';', '，', ',') + "。";
    }
}
