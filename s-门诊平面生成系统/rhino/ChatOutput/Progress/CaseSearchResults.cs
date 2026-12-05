using System.Text.Json;

namespace OutpatientRhino;

internal static class CaseSearchResults
{
    internal static string Caption(JsonElement report)
    {
        var pages = report.Items("pages").Count();
        var count = report.Items("options").Count();
        var failed = report.Items("evaluation_failures").Count();
        return report.String("status") switch
        {
            "not_requested" => "本轮未检索案例",
            "search_failed" => "案例检索失败",
            "pending" when pages > 0 => $"已核对 {pages} 个项目页，待评价",
            _ when failed > 0 => $"已核对 {pages} 个项目页，筛出 {count} 个可参考案例，{failed} 个评价未通过",
            _ when pages > 0 && count == 0 => "评价后无适用案例",
            _ when pages > 0 => $"筛出 {count} 个可参考案例",
            _ when count > 0 => $"已返回 {count} 个参考案例",
            _ => "未检索到项目页"
        };
    }
}
