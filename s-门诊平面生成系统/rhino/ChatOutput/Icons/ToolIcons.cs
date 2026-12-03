namespace OutpatientRhino;

internal static class ToolIcons
{
    internal static string GeometryFor(string toolId) => toolId switch
    {
        "measure" or "测量建筑边界" =>
            "M1,11 L11,1 17,7 7,17 Z M4,8 L6,10 M7,5 L10,8 M10,2 L12,4",
        "read_brief" or "读取任务书文字" =>
            "M4,1 H11 L15,5 V17 H4 Z M11,1 V5 H15 M7,8 H12 M7,11 H12 M7,14 H10",
        "interpret_brief" =>
            "M2,6 V3 H5 M13,3 H16 V6 M16,12 V15 H13 M5,15 H2 V12 M5,7 H13 M5,11 H11",
        "recommend_cases" =>
            "M13,7 A6,6 0 1 0 1,7 A6,6 0 1 0 13,7 M11.5,11.5 L17,17",
        "case_results" =>
            "M9,1 A8,8 0 1 0 9,17 A8,8 0 1 0 9,1 M1,9 H17 M9,1 C4,5 4,13 9,17 M9,1 C14,5 14,13 9,17",
        "retrieve_standards" =>
            "M3,15 V3 Q3,1 5,1 H15 V17 H5 Q3,17 3,15 Q3,13 5,13 H15 M8,1 V8 L10,6 12,8 V1",
        "draft_program" or "inspect" or "查阅需求资料" =>
            "M2,2 H16 V16 H2 Z M2,7 H16 M7,7 V16 M2,11.5 H16",
        "解析设计边界" =>
            "M7,2 H2 V7 M11,2 H16 V7 M2,11 V16 H7 M16,11 V16 H11 M6,6 H12 V12 H6 Z",
        "interpret_journeys" =>
            "M3,12 A2,2 0 1 0 3,16 A2,2 0 1 0 3,12 M15,2 A2,2 0 1 0 15,6 A2,2 0 1 0 15,2 M5,14 H13 Q17,14 17,11 Q17,8 13,8 H6 Q3,8 3,6 Q3,4 6,4 H13",
        _ => "M1,4 L3,6 6,2 M8,4 H17 M1,10 L3,12 6,8 M8,10 H17 M1,16 L3,18 6,14 M8,16 H17"
    };
}
