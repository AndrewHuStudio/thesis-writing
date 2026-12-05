using System.Text.Json;
using System.Text.Json.Nodes;
using Eto.Drawing;
using Eto.Forms;
using Rhino;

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
        if (session.Program?["rooms"] is not JsonArray { Count: > 0 }) yield return "房间清单";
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
        var card = ChatLayout.Column(8);
        var title = new Label { Text = "单区空间草稿", TextColor = ChatTimeline.Ink, Font = new Font(SystemFont.Bold, 12) };
        var snapshot = session.Program;
        var serial = Rhino.RhinoDoc.ActiveDoc?.RuntimeSerialNumber;
        var edit = draftEdit = ButtonFor("修改清单");
        bool Current() => draftEdit == edit && session.Program == snapshot && session.Running == null &&
            Rhino.RhinoDoc.ActiveDoc?.RuntimeSerialNumber == serial;
        edit.Click += async (_, _) => { if (Current()) await SafelyAsync(EditProgram); };
        card.Items.Add(title);
        var actions = new StackLayout { Orientation = Orientation.Horizontal, Spacing = 8 };
        if (rooms.Length is >= 2 and <= 12 && DraftHasDimensions() && rooms.All(room =>
            room["id"] != null && room["name"] != null && room["type"] != null))
        {
            var confirm = draftConfirm = ButtonFor("确认空间清单", primary: true);
            confirm.Click += async (_, _) => { if (Current()) await SafelyAsync(() => ReviewProgram(edit: false)); };
            actions.Items.Add(confirm);
        }
        actions.Items.Add(edit);
        card.Items.Add(actions);
        var details = ChatLayout.Column(5);
        foreach (var room in rooms)
        {
            var range = (room["min_area_m2"], room["max_area_m2"]) switch
            {
                (null, null) when room["target_net_m2"] is { } target => $"{target} m²",
                (null, null) => "面积由布局模型建议",
                (var low, null) => $"至少 {low} m²",
                (null, var high) => $"至多 {high} m²",
                (var low, var high) => $"{low}–{high} m²"
            };
            details.Items.Add(ChatTimeline.Text($"{room["id"]}  {room["name"]}　{range}"));
            if (room["source"] is JsonValue source)
                details.Items.Add(ChatTimeline.Text(source.ToString(), muted: true));
        }
        var relations = new List<string>();
        foreach (var (key, label) in new[] { ("required_connections", "必须直连"), ("optional_connections", "允许直连"), ("forbidden_connections", "禁止直连") })
            if (session.Program[key] is JsonArray pairs && pairs.Count > 0)
                relations.Add(label + "：" + string.Join("、", pairs.OfType<JsonArray>().Select(pair => string.Join(" ↔ ", pair))));
        if (relations.Count > 0)
            details.Items.Add(ChatTimeline.Text(string.Join(Environment.NewLine, relations)));
        if (session.Program["missing"] is JsonArray { Count: > 0 } missing)
            details.Items.Add(ChatTimeline.Text(string.Join(Environment.NewLine, missing.Select(item => "• " + item)), muted: true));
        card.Items.Add(new AnalysisDisclosure(details, $"房间面积与依据 · {rooms.Length} 间", false));
        if (briefAnalysis == null) chat.Card(card);
        else briefAnalysis.SetProgramResult(card);
        UpdateButtons();
    }

    private void RetireDraft()
    {
        if (draftEdit is not null)
            draftEdit.Enabled = false;
        if (draftConfirm is not null)
            draftConfirm.Enabled = false;
        draftEdit = draftConfirm = null;
    }

    private Panel? currentResultCard;

    private void ShowResultCard(bool successful, Panel? reuse = null)
    {
        var frame = session.ReportExpired ? null : session.PlacementFrame;
        var schemes = session.Report.Items("schemes").ToArray();
        if (successful && schemes.Length == 0) schemes = [session.Report];
        var concept = session.Report.String("design_scope") == "concept";
        var designLabel = concept ? "首层概念平面" : "平面方案";
        var title = successful ? frame == null ? $"历史{designLabel}" : $"{designLabel} · {schemes.Length} 个可预览" : "本轮未得到可交付的平面";
        var card = ChatLayout.Column(8);
        card.Items.Add(new Label { Text = title, TextColor = ChatTimeline.Ink, Font = new Font(SystemFont.Bold, 12),
            Wrap = WrapMode.Word });
        if (concept && successful)
        {
            var design = session.Report.Value("topology").Value("selected_design");
            var candidate = design.String("selected") switch
            {
                "central" => "中心交通", "separated" => "分流", "axial" => "主轴", "grouped" => "组团",
                var id => id
            };
            var basis = candidate != null ? $"采用第 {design.Number("revision")} 版图谱的{candidate}候选。" : "";
            card.Items.Add(ChatTimeline.Text(basis + "几何已质检，规范适用性待核验。", muted: true));
        }
        if (session.Report.Value("program").String("case_name") is { Length: > 0 } caseName)
            card.Items.Add(ChatTimeline.Text(caseName, muted: true));
        resultState = ChatTimeline.Text(successful ? frame == null ? "已保留报告。重新选择边界后可生成新的预览。" : ""
            : "可导出报告查看未通过的检查。", muted: true);
        if (!successful)
        {
            var issues = session.Report.Items("attempts").SelectMany(attempt => attempt.Items("issues")).Select(Issue).Distinct();
            card.Items.Add(ChatTimeline.Text(string.Join(Environment.NewLine, issues)));
        }
        if (successful && frame != null)
        {
            schemeActions = BuildSchemePicker(schemes, frame);
            card.Items.Add(schemeActions);
            resultWrite = ButtonFor("采用并写入 Rhino", primary: true);
            resultWrite.Click += (_, _) => Safely(WritePlan);
        }
        card.Items.Add(resultState);
        Panel? shown = null;
        if (frame != null && session.Boundary?.Document == RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
        {
            var adjustBoundary = ButtonFor("调整边界");
            adjustBoundary.Click += (_, _) =>
            {
                if (session.Running != null || currentResultCard != shown ||
                    session.Boundary?.Document != RhinoDoc.ActiveDoc?.RuntimeSerialNumber) return;
                ShowBoundaryCard();
                chat.Bottom();
            };
            card.Items.Add(adjustBoundary);
        }
        resultExport = ButtonFor("导出报告");
        resultExport.Click += (_, _) => Safely(ExportReport);
        card.Items.Add(ChatLayout.Row(new TableCell(resultWrite, true), new TableCell(resultExport, true)));
        if (reuse == null) currentResultCard = chat.Card(card, result: true);
        else
        {
            var old = reuse.Content;
            reuse.Content = card;
            old?.Dispose();
            currentResultCard = reuse;
        }
        shown = currentResultCard;
        UpdateButtons();
    }

    private void RetireResult()
    {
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
