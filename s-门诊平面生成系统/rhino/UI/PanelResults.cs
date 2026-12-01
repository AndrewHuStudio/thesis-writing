using System.Text.Json;
using System.Text.Json.Nodes;
using Eto.Drawing;
using Eto.Forms;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    internal static string Issue(JsonElement issue)
    {
        var name = issue.String("code") switch
        {
            "search_failed" => "当前搜索未找到布局",
            "overlap" => "空间重叠",
            "outside_boundary" => "空间越界",
            "room_area" => "房间面积超出范围",
            "corridor_clearance" => "走廊净宽未通过",
            "missing_connection" => "缺少必连门洞",
            "forbidden_connection" => "出现禁连门洞",
            "unreachable_from_entry" => "入口无法到达",
            var other => other ?? "几何质检未通过"
        };
        var detail = issue.String("detail") ?? issue.String("space") ??
            string.Join(" ↔ ", issue.Items("pair").Select(value => value.GetString()));
        return string.IsNullOrEmpty(detail) ? name : $"{name}：{detail}";
    }

    private IEnumerable<string> MissingDraftDimensions()
    {
        if (session.Program?["rooms"] is not JsonArray { Count: > 0 } rooms) yield return "房间清单";
        else if (rooms.Any(room => room?["min_area_m2"] == null || room?["max_area_m2"] == null))
            yield return "房间面积";
        if (session.Program?["door_width_m"] == null) yield return "门宽";
        if (session.Program?["corridor_width_m"] == null) yield return "走廊净宽";
    }

    private bool DraftHasDimensions() => !MissingDraftDimensions().Any();

    private void ShowDraftCard()
    {
        if (session.Program is null)
            return;
        RetireDraft();
        var rooms = (session.Program["rooms"] as JsonArray)?.OfType<JsonObject>().ToArray() ?? [];
        var roomLines = rooms.Select(room =>
            $"{room["id"]} {room["name"]} · {(room["min_area_m2"] is null || room["max_area_m2"] is null
                ? "面积待补充" : $"{room["min_area_m2"]}–{room["max_area_m2"]} m²")}");
        var card = ChatLayout.Column(5);
        card.Items.Add(new Label { Text = $"{rooms.Length} 间房 · 清单待确认", TextColor = ChatTimeline.Ink,
            Font = new Font(SystemFont.Bold, 12) });
        if (session.Program["project_type"] is JsonValue projectType)
            card.Items.Add(ChatTimeline.Text($"医院类型 · {projectType}"));
        var groups = rooms.GroupBy(room => (Type: room["type"]?.ToString(), Name: room["name"]?.ToString()));
        if (groups.Any(group => group.Count() > 1))
            card.Items.Add(ChatTimeline.Text(string.Join(" · ", groups.Select(group =>
                $"{group.Key.Name} {group.Count()} 间")), muted: true));
        card.Items.Add(ChatTimeline.Text(string.Join(Environment.NewLine, roomLines)));
        var sources = rooms.Where(room => !string.IsNullOrWhiteSpace(room["source"]?.ToString()))
            .Select(room => $"{room["id"]} · {room["source"]}").ToArray();
        if (sources.Length > 0)
            card.Items.Add(new Expander { Header = "查看房间要求来源", Content = ChatTimeline.Text(string.Join(Environment.NewLine, sources)) });
        var relations = new List<string>();
        foreach (var (key, label) in new[] { ("required_connections", "必须直连"), ("optional_connections", "允许直连"), ("forbidden_connections", "禁止直连") })
            if (session.Program[key] is JsonArray pairs && pairs.Count > 0)
                relations.Add(label + "：" + string.Join("、", pairs.OfType<JsonArray>().Select(pair => string.Join(" ↔ ", pair))));
        if (relations.Count > 0)
            card.Items.Add(new Expander { Header = "核对连通要求", Content = ChatTimeline.Text(string.Join(Environment.NewLine, relations)) });
        if (session.Program["missing"] is JsonArray { Count: > 0 } missing)
            card.Items.Add(ChatTimeline.Text("待核对：" + string.Join("；", missing.Select(item => item?.ToString())), muted: true));
        draftEdit = ButtonFor("核对清单");
        draftEdit.Click += async (_, _) => await SafelyAsync(EditProgram);
        card.Items.Add(draftEdit);
        if (briefAnalysis == null) chat.Card(card);
        else briefAnalysis.SetProgramResult(card);
        UpdateButtons();
    }

    private void RetireDraft()
    {
        if (draftEdit is not null)
            draftEdit.Enabled = false;
        if (draftGenerate is not null)
            draftGenerate.Enabled = false;
        draftEdit = draftGenerate = null;
    }

    private Panel? currentResultCard;
    private AgentProgressCard? currentResultRun;

    private void ShowResultCard(bool successful, Panel? reuse = null)
    {
        var schemes = session.Report.Items("schemes").ToArray();
        if (successful && schemes.Length == 0) schemes = [session.Report];
        var title = successful ? session.Boundary == null ? "历史平面方案" : $"平面方案 · {schemes.Length} 个可预览" : "本轮未得到可交付的平面";
        var card = ChatLayout.Column(8);
        card.Items.Add(new Label { Text = title, TextColor = ChatTimeline.Ink, Font = new Font(SystemFont.Bold, 12),
            Wrap = WrapMode.Word });
        if (session.Report.Value("program").String("case_name") is { Length: > 0 } caseName)
            card.Items.Add(ChatTimeline.Text(caseName, muted: true));
        resultState = ChatTimeline.Text(successful ? session.Boundary == null ? "已保留报告。重新选择边界后可生成新的预览。" : ""
            : "可导出报告查看未通过的检查。", muted: true);
        if (!successful)
        {
            var issues = session.Report.Items("attempts").SelectMany(attempt => attempt.Items("issues")).Select(Issue).Distinct();
            card.Items.Add(ChatTimeline.Text(string.Join(Environment.NewLine, issues)));
        }
        if (successful && session.Boundary != null)
        {
            schemeActions = BuildSchemePicker(schemes, session.Boundary);
            card.Items.Add(schemeActions);
            resultWrite = ButtonFor("采用并写入 Rhino", primary: true);
            resultWrite.Click += (_, _) => Safely(WritePlan);
        }
        card.Items.Add(resultState);
        resultExport = ButtonFor("导出报告");
        resultExport.Click += (_, _) => Safely(ExportReport);
        card.Items.Add(ChatLayout.Row(new TableCell(resultWrite, true), new TableCell(resultExport, true)));
        if (reuse == null) currentResultCard = chat.Card(card, result: true, owner: currentResultRun);
        else
        {
            var old = reuse.Content;
            reuse.Content = card;
            old?.Dispose();
            currentResultCard = reuse;
        }
        UpdateButtons();
    }

    private void RetireResult()
    {
        currentResultRun?.DisableInputEditing();
        currentResultRun = null;
        currentResultCard = null;
        StopPlayback();
        if (schemeActions is not null) schemeActions.Enabled = false;
        schemeActions = null;
        session.SelectedScheme = default;
        if (resultWrite is not null)
            resultWrite.Enabled = false;
        if (resultExport is not null)
            resultExport.Enabled = false;
        if (resultState is not null && !session.Written)
            resultState.Text = "历史结果，不是当前预览。";
        resultWrite = resultExport = null;
        resultState = null;
    }

    private static string Summarize(JsonElement report)
    {
        var roomCount = report.Number("room_count") ?? 0;
        var unreachable = report.Items("unreachable_rooms").Count();
        var visibility = report.Value("visibility").String("status") switch
        {
            "visible" => "无遮挡",
            "blocked" => "受阻",
            _ => "未评估"
        };
        var shared = report.Value("flow_overlap").Number("shared_length_m");
        return $"从入口沿走廊和门洞可到达 {roomCount - unreachable:0} / {roomCount:0} 间房\n" +
               $"入口视线：{visibility}；患者路径：{Route("patient_route")}；医护路径：{Route("staff_route")}\n" +
               $"流线共用：{(shared is null ? "未评估" : $"{shared:0.##} m")}。概念评估，不代表建筑规范合规。";

        string Route(string key)
        {
            var route = report.Value(key);
            return route.Number("length_m") is { } metres ? $"{metres:0.##} m"
                : route.String("status") == "unreachable" ? "不可达" : "未评估";
        }
    }
}
