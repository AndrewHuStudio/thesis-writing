using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
using OutpatientRhino;

internal static class ProcessChecks
{
    [DllImport("kernel32", SetLastError = true)]
    private static extern bool GetExitCodeProcess(SafeProcessHandle process, out uint code);

    private static string ExitStatus(Process process) =>
        OperatingSystem.IsWindows() && GetExitCodeProcess(process.SafeHandle, out var code) ? $"exit={code}" : $"exited={process.HasExited}";

    internal static async Task Run()
    {
        var directory = new DirectoryInfo(AppContext.BaseDirectory);
        while (directory != null && !File.Exists(Path.Combine(directory.FullName, "backend", "run.py")))
            directory = directory.Parent;
        if (directory?.Parent == null) throw new Exception("Could not locate the backend under test");
        var python = Path.Combine(directory.Parent.FullName, ".venv", "gcn-win", "Scripts", "python.exe");
        if (!File.Exists(python)) python = OperatingSystem.IsWindows() ? "python" : "python3";
        foreach (var fault in new[] { "callback", "cancel", "malformed", "backend_error", "early_exit" })
        {
            var start = new ProcessStartInfo(python) { UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
                StandardInputEncoding = new UTF8Encoding(false) };
            start.ArgumentList.Add("-c");
            start.ArgumentList.Add("""
                import json, os, subprocess, sys, time
                json.load(sys.stdin)
                leaf = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(45)"],
                    stdin=subprocess.DEVNULL)
                print(json.dumps(dict(kind="stage", worker=os.getpid(), leaf=leaf.pid)), flush=True)
                time.sleep(0.2)
                fault = sys.argv[1]
                if fault == "malformed": print("{", flush=True)
                if fault == "backend_error":
                    print(json.dumps(dict(kind="error", message="actual backend error")), flush=True)
                    sys.exit(1)
                if fault == "early_exit":
                    print("underlying load failure", file=sys.stderr)
                    sys.exit(17)
                time.sleep(45)
                """);
            start.ArgumentList.Add(fault);
            using var cancel = new CancellationTokenSource(TimeSpan.FromSeconds(12));
            Process? worker = null, leaf = null;
            try
            {
                await BackendProcess.RunAsync(start, "{}", new BackendResponse(), item =>
                {
                    worker = Process.GetProcessById((int)item.Number("worker")!);
                    leaf = Process.GetProcessById((int)item.Number("leaf")!);
                    if (OperatingSystem.IsWindows()) { _ = worker.SafeHandle; _ = leaf.SafeHandle; }
                    if (fault == "cancel") cancel.Cancel();
                    if (fault == "callback") throw new InvalidOperationException("UI document changed");
                }, cancel.Token);
                throw new Exception("Expected process failure " + fault);
            }
            catch (Exception error) when (fault switch
            {
                "cancel" => error is OperationCanceledException,
                "callback" => error.Message == "UI document changed",
                "malformed" => error is JsonException,
                "backend_error" => error.Message == "actual backend error",
                _ => error.Message.Contains("underlying load failure") && error.Message.Contains("17")
            })
            {
                if (worker == null || leaf == null) throw;
                using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(2));
                await Task.WhenAll(worker.WaitForExitAsync(timeout.Token), leaf.WaitForExitAsync(timeout.Token));
                Console.WriteLine($"{fault}: worker PID {worker.Id} {ExitStatus(worker)}, child PID {leaf.Id} {ExitStatus(leaf)}");
            }
            finally
            {
                foreach (var p in new[] { worker, leaf })
                    if (p != null)
                    {
                        if (!p.HasExited) p.Kill(entireProcessTree: true);
                        p.Dispose();
                    }
            }
        }
    }
}
