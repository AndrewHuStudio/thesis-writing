using System.Reflection;

namespace OutpatientRhino;

internal static class LiveStateValues
{
    internal static object? Read(object? owner, string name) =>
        owner is Dictionary<string, object?> snapshot ? snapshot.GetValueOrDefault(name) :
        owner?.GetType().GetField(name, BindingFlags.Instance | BindingFlags.NonPublic)?.GetValue(owner);

}
