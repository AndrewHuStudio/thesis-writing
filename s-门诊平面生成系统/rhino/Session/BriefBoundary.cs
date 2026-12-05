using System.Text.Json;
using Rhino;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private bool ApplyRequirementsReceipt(string? action, JsonElement payload, string? uploadName, RhinoDoc? document,
        RequirementAnalysisCard agent)
    {
        if (action is "design_research" or "recommend_cases" or "retrieve_standards")
            return false;
        if (action == "extract")
        {
            if (payload.String("status") == "reference")
            {
                if (payload.Value("agent_analysis") is { ValueKind: JsonValueKind.Object } reference)
                    session.BriefFindings = reference.Clone();
                return true;
            }
            ApplyBriefResult(payload, uploadName ?? "任务书", document, agent);
            if (payload.Value("source") is { ValueKind: JsonValueKind.Object } source)
                session.BriefSource = source.Clone();
            if (payload.String("site_notice") is { } notice) chat.Explain(notice);
            return true;
        }
        else if (payload.String("status") == "floor_update" &&
                 payload.Value("draft") is { ValueKind: JsonValueKind.Object } floor)
        {
            if (HasFloor)
            {
                if (agent != briefAnalysis) briefAnalysis?.SetFloorResult(null);
                briefAnalysis = agent;
                AcceptFloor(floor, showCard: false);
            }
            else if (action == "propose_floor")
                BeginFloor(floor, document ?? throw new InvalidOperationException("请打开 Rhino 文档以保存首层草稿。"),
                    agent, preserveMaterials: true, showCard: false);
            else
                throw new InvalidOperationException("当前 Rhino 文档没有可更新的首层草稿。");
        }
        else if (payload.Value("draft").ValueKind == JsonValueKind.Object)
        {
            InvalidateDesign();
            ClearPlan();
            session.AcceptProgramDraft(payload.GetProperty("draft"));
            briefAnalysis = agent;
            ShowDraftCard();
        }
        return false;
    }

    private JsonElement? CurrentReference(string key)
    {
        if (!HasFloor || session.ReferenceFloorVersion != session.FloorVersion) return null;
        var report = key == "standards" ? session.ReferenceStandards : session.ReferenceCases;
        return report.ValueKind == JsonValueKind.Object ? report : null;
    }

    private void StoreReferenceResult(JsonElement payload)
    {
        var research = payload.Value("research");
        if (research.ValueKind == JsonValueKind.Object)
        {
            session.Research = research.Clone();
            var assessed = research.Value("cases");
            if (assessed.Value("pages").ValueKind == JsonValueKind.Array) session.CaseReport = assessed.Clone();
        }
        var cases = payload.Value("cases");
        var standards = payload.Value("standards");
        if (standards.ValueKind != JsonValueKind.Object)
            standards = research.Value("standards");
        if (cases.ValueKind != JsonValueKind.Object && standards.ValueKind != JsonValueKind.Object) return;
        if (session.ReferenceFloorVersion != session.FloorVersion)
            session.ReferenceCases = session.ReferenceStandards = default;
        session.ReferenceFloorVersion = session.FloorVersion;
        var cache = session.Research.ValueKind == JsonValueKind.Object
            ? System.Text.Json.Nodes.JsonNode.Parse(session.Research.GetRawText())!.AsObject() : new System.Text.Json.Nodes.JsonObject();
        if (cases.ValueKind == JsonValueKind.Object)
        {
            session.CaseReport = session.ReferenceCases = cases.Clone();
            cache["cases"] = System.Text.Json.Nodes.JsonNode.Parse(cases.GetRawText());
        }
        if (standards.ValueKind == JsonValueKind.Object)
        {
            session.ReferenceStandards = standards.Clone();
            cache["standards"] = System.Text.Json.Nodes.JsonNode.Parse(standards.GetRawText());
        }
        session.Research = JsonSerializer.SerializeToElement(cache);
        if (standards.ValueKind == JsonValueKind.Object) OfferDiscoveredSiteStandards();
        if (floorCard is FloorStreamMessage { Active: true } row) BindFloorPrompt(row);
    }

    private void ApplyBriefResult(JsonElement result, string name, RhinoDoc? document, RequirementAnalysisCard owner)
    {
        var floor = result.String("status") == "floor_draft";
        var analysis = (floor ? result.Value("draft") : result).Value("agent_analysis");
        if (!analysis.Items("findings").Any())
            throw new InvalidOperationException("未收到需求智能体的解读。请核对后端版本，再重新分析。");
        if (floor)
        {
            if (document == null || document.RuntimeSerialNumber != RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
                throw new InvalidOperationException("请回到目标 Rhino 文档后重新打开任务书。");
            BeginFloor(result.GetProperty("draft"), document, owner, showCard: false);
            return;
        }
        var text = result.String("brief") ?? "";
        var geometry = result.Value("design_boundary");
        if (session.BriefText != text) session.Program = null;
        SetBrief(text, name);
        session.BriefFindings = analysis.Clone();
        briefAnalysis = owner;
        var choices = ChatLayout.Column();
        var contents = new Eto.Forms.Panel();
        var readings = new AnalysisDisclosure(contents, "查看任务书解读", false);
        readings.Opened += () => contents.Content ??= FloorReviewView.BriefReadings(analysis);
        choices.Items.Add(readings);
        owner.SetProgramResult(choices);
        owner.AddLine("任务书解读已生成。发送「拟定清单」可继续整理空间需求。");
        if (geometry.String("status") != "ready")
        {
            owner.AddLine(geometry.String("reason") ?? "尚未确定设计边界。");
            return;
        }
        if (document == null || document.RuntimeSerialNumber != RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
        {
            owner.AddLine("已保留任务书文字。请在目标 Rhino 文档中重新读取边界。");
            return;
        }
        var proposed = BoundarySelection.FromRing(document, geometry) with { BriefGeometry = geometry.Clone() };
        var edge = (int?)geometry.Number("entrance_edge");
        owner.AddLine($"任务书给出的{geometry.String("scope")}面积为 {proposed.Area:0.##} m²。");
        if (session.Boundary?.BriefGeometry != null && session.Boundary.Document == proposed.Document)
            return;
        if (session.Boundary == null)
        {
            SetBoundary(proposed, true, edge);
            ZoomBoundary(document, proposed);
            return;
        }
        var existing = session.Boundary;
        var useBrief = ButtonFor("改用任务书边界");
        choices.Items.Add(ChatTimeline.Text($"当前边界为 {existing.Area:0.##} m²，任务书边界为 {proposed.Area:0.##} m²。可选择要采用的轮廓。"));
        choices.Items.Add(useBrief);
        useBrief.Click += (_, _) => Safely(() =>
        {
            if (session.Running != null) return;
            useBrief.Enabled = false;
            if (session.BriefText != text || session.Boundary != existing) return;
            proposed.VerifyDocument(RhinoDoc.ActiveDoc);
            SetBoundary(proposed, true, edge, retainProgram: true);
            ZoomBoundary(document, proposed);
        });
    }
}
