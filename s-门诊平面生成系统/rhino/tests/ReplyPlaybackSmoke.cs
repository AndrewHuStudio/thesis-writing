#:property TargetFramework=net10.0-windows
#:property UseWPF=true
#:property PublishAot=false
// dotnet run --file ReplyPlaybackSmoke.cs -- <built OutpatientRhino.rhp> <Rhino System directory>
using System.IO;
using System.Diagnostics;
using System.Globalization;
using System.Reflection;
using System.Runtime.Loader;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;

internal static class ReplyPlaybackSmoke
{
    private const BindingFlags Private = BindingFlags.Instance | BindingFlags.NonPublic;
    private const string First = "先从首层入口进入候诊区";
    private const string Rest = "，再沿走廊走向诊室。👩🏽‍⚕️";
    private sealed record Frame(string Text, bool Fading, bool HasInk, double FirstOpacity);
    private const string ReadFrame = """
        (() => {
            const root = document.getElementById('root');
            const ink = root.querySelectorAll('[data-sd-animate]');
            const fading = Array.from(ink).slice(-22).some(node => {
                const opacity = Number(getComputedStyle(node).opacity);
                return opacity > 0 && opacity < 1;
            });
            return {Text: root.textContent, Fading: fading, HasInk: ink.length > 0,
                    FirstOpacity: ink.length ? Number(getComputedStyle(ink[0]).opacity) : 1};
        })()
        """;

    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length != 2) throw new ArgumentException("Expected a plug-in build path and the Rhino System directory.");
        var system = Path.GetFullPath(args[1]);
        var profile = Path.Combine(Path.GetTempPath(), "OutpatientRhino-ReplyPlaybackSmoke-WebView2");
        Environment.SetEnvironmentVariable("WEBVIEW2_USER_DATA_FOLDER", profile);
        Environment.SetEnvironmentVariable("PATH", Path.Combine(system, "runtimes/win-x64/native") + ";" +
            Environment.GetEnvironmentVariable("PATH"));
        AssemblyLoadContext.Default.Resolving += (_, name) =>
        {
            var file = Path.Combine(system, name.Name + ".dll");
            return File.Exists(file) ? Assembly.LoadFrom(file) : null;
        };
        var eto = Assembly.LoadFrom(Path.Combine(system, "Eto.dll"));
        var platform = Activator.CreateInstance(Assembly.LoadFrom(Path.Combine(system, "Eto.Wpf.dll"))
            .GetType("Eto.Wpf.Platform", true)!);
        var app = Activator.CreateInstance(eto.GetType("Eto.Forms.Application", true)!, platform);
        var replyType = Assembly.LoadFrom(Path.GetFullPath(args[0])).GetType("OutpatientRhino.MarkdownReply", true)!;
        var dispatcher = Dispatcher.CurrentDispatcher;
        var status = 1;
        dispatcher.InvokeAsync(async () =>
        {
            try
            {
                foreach (var scenario in new[] { "burst", "chunks", "cold", "fallback", "handoff", "markdown", "long", "reduced" })
                    await Check(replyType, scenario);
                await CheckPanelRetirement(replyType.Assembly, eto);
                status = 0;
            }
            catch (Exception error) { Console.Error.WriteLine(error); }
            finally { dispatcher.InvokeShutdown(); }
        });
        Dispatcher.Run();
        GC.KeepAlive(app);
        return status;
    }

    private static async Task CheckPanelRetirement(Assembly plugin, Assembly eto)
    {
        var type = plugin.GetType("OutpatientRhino.ChatTimeline", true)!;
        var timeline = Activator.CreateInstance(type, true)!;
        var panelType = eto.GetType("Eto.Forms.Panel", true)!;
        using var panel = (IDisposable)Activator.CreateInstance(panelType)!;
        panelType.GetProperty("Content")!.SetValue(panel, timeline);
        var window = new Window { Content = panelType.GetProperty("ControlObject")!.GetValue(panel),
            ShowActivated = false, ShowInTaskbar = false, Width = 500, Height = 200,
            WindowStartupLocation = WindowStartupLocation.Manual, Left = SystemParameters.VirtualScreenLeft - 600 };
        try
        {
            window.Show();
            var reply = type.GetMethod("AddMarkdownReply", Private)!.Invoke(timeline, null)!;
            reply.GetType().GetMethod("Update", Private)!.Invoke(reply, [First + Rest, true]);
            await Task.Delay(100);
        }
        finally { window.Close(); }
        type.GetMethod("ReleaseReplies", Private)!.Invoke(timeline, null);
        // The Eto parent still has to walk its child handlers when leaving the live panel.
        panelType.GetProperty("Content")!.SetValue(panel, null);
        ((IDisposable)timeline).Dispose();
        await Task.Delay(50);
        Console.WriteLine("PASS live panel retirement with a reply");
    }

    private static async Task Check(Type type, string scenario)
    {
        using var reply = (IDisposable)Activator.CreateInstance(type, Private, null,
            new object[] { (Action<Action>)(change => change()), (Action<double>)(_ => { }) }, null)!;
        var window = new Window
        {
            Content = type.GetProperty("ControlObject")!.GetValue(reply),
            Width = 540, Height = 180, ShowActivated = false, ShowInTaskbar = false,
            WindowStartupLocation = WindowStartupLocation.Manual, Left = SystemParameters.VirtualScreenLeft - 600
        };
        void Update(string value, bool done) => type.GetMethod("Update", Private)!.Invoke(reply, new object[] { value, done });
        void Fallback() => type.GetMethod("UsePlainText", Private)!.Invoke(reply, null);
        var native = (TextBlock)type.GetField("fallback", Private)!.GetValue(reply)!;
        dynamic view = type.GetField("view", Private)!.GetValue(reply)!;
        var source = scenario switch
        {
            "markdown" => First + "\n\n**诊室入口**",
            "long" => string.Concat(Enumerable.Repeat(First + Rest, 6)),
            _ => First + Rest
        };
        var expected = scenario == "markdown" ? First + "诊室入口" : source;
        var boundaries = StringInfo.ParseCombiningCharacters(expected).Append(expected.Length).ToHashSet();
        var changes = new List<string>();
        var deadline = DateTime.UtcNow.AddSeconds(18);
        try
        {
            if (scenario == "cold") Update(source, true);
            window.Show();
            if (scenario == "fallback") Fallback();
            else
            {
                while (!(bool)type.GetField("ready", Private)!.GetValue(reply)!)
                {
                    if (native.IsVisible || DateTime.UtcNow >= deadline) throw new Exception("WebView did not start.");
                    await Task.Delay(10);
                }
                var preference = scenario == "reduced" ? "reduce" : "no-preference";
                await view.CoreWebView2.CallDevToolsProtocolMethodAsync("Emulation.setEmulatedMedia",
                    JsonSerializer.Serialize(new { features = new[] { new { name = "prefers-reduced-motion", value = preference } } }));
            }
            var watch = Stopwatch.StartNew();
            if (scenario == "chunks") Update(First, false);
            else if (scenario != "cold") Update(source, true);
            var secondSent = false;
            var sawFade = false;
            var settled = false;
            long fullTextMs = -1;
            while (DateTime.UtcNow < deadline)
            {
                var frame = native.IsVisible ? new Frame(native.Text, false, false, 1)
                    : JsonSerializer.Deserialize<Frame>((string)await view.ExecuteScriptAsync(ReadFrame))!;
                var visible = frame.Text;
                sawFade |= frame.Fading;
                if (scenario == "long" && visible.Length >= 50 && frame.FirstOpacity < .99)
                    throw new Exception("Already visible text restarted its animation.");
                if (visible.Length != 0 && (changes.Count == 0 || visible != changes[^1]))
                {
                    if (scenario != "markdown" && (!expected.StartsWith(visible, StringComparison.Ordinal) ||
                        !boundaries.Contains(visible.Length) ||
                        (changes.Count > 0 && !visible.StartsWith(changes[^1], StringComparison.Ordinal))))
                        throw new Exception(scenario + " rewound or changed an already displayed prefix.");
                    changes.Add(visible);
                }
                if (scenario == "chunks" && !secondSent && visible.Length == First.Length - 1)
                {
                    await Task.Delay(160);
                    Update(source, false);
                    type.GetMethod("Finish", Private)!.Invoke(reply, null);
                    secondSent = true;
                }
                if (scenario == "handoff" && !native.IsVisible && visible.Length >= 3) Fallback();
                if (visible == expected)
                {
                    if (fullTextMs < 0) fullTextMs = watch.ElapsedMilliseconds;
                    if (!frame.HasInk) { settled = true; break; }
                }
                await Task.Delay(10);
            }
            if (!settled || changes.Count < (scenario == "long" ? 10 : 3) || changes[0] == expected || changes[^1] != expected)
                throw new Exception($"{scenario}: expected progressive text through the final character, observed [{string.Join(" | ", changes)}]");
            if ((scenario == "long" && !sawFade) || (scenario == "reduced" && sawFade))
                throw new Exception($"{scenario}: unexpected intermediate ink opacity (fade observed: {sawFade}).");
            if (scenario == "long" && watch.Elapsed.TotalSeconds > 2.5)
                throw new Exception($"132 graphemes took {watch.ElapsedMilliseconds} ms to settle.");
            if (scenario == "markdown" && JsonSerializer.Deserialize<string>((string)await view.ExecuteScriptAsync(
                "document.querySelector('#root strong')?.textContent")) != "诊室入口")
                throw new Exception("Final emphasis was lost.");
            Console.WriteLine($"PASS {scenario}: {changes.Count} prefixes, final text {fullTextMs} ms, settled {watch.ElapsedMilliseconds} ms, fade {sawFade}");
        }
        finally { window.Close(); }
    }
}
