using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace OutpatientRhino;

internal static class FloorDraftFile
{
    internal static void Verify(string path, JsonElement expected)
    {
        if (expected.ValueKind != JsonValueKind.Object) return;
        if (File.Exists(path))
        {
            using var saved = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
            if (JsonElement.DeepEquals(saved.RootElement, expected)) return;
        }
        throw new IOException("草稿文件已变更或移走，请重新打开当前版本。本次修改尚未保存。");
    }

    internal static void Save(string path, JsonElement next, JsonElement expected, JsonSerializerOptions format)
    {
        // Serialize compare-and-replace across two MediPlan windows opening the same draft.
        var key = Encoding.UTF8.GetBytes(Path.GetFullPath(path).ToUpperInvariant());
        using var gate = new Mutex(false, "MediPlanDraft-" + Convert.ToHexString(SHA256.HashData(key)));
        try
        {
            if (!gate.WaitOne(TimeSpan.FromSeconds(3))) throw new IOException("另一窗口正在保存草稿，请稍后重试。");
        }
        catch (AbandonedMutexException) { } // Ownership transferred. Verify the file before proceeding.
        try
        {
            Verify(path, expected);
            if (expected.ValueKind == JsonValueKind.Object && JsonElement.DeepEquals(next, expected)) return;
            var tmp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                File.WriteAllText(tmp, JsonSerializer.Serialize(next, format), new UTF8Encoding(false));
                File.Move(tmp, path, expected.ValueKind == JsonValueKind.Object);
            }
            finally { if (File.Exists(tmp)) File.Delete(tmp); }
        }
        finally { gate.ReleaseMutex(); }
    }
}
