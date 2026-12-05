using System.Diagnostics;
using System.Text.Json;

namespace OutpatientRhino;

internal static class BackendProcess
{
    internal static async Task<JsonElement> RunAsync(ProcessStartInfo info, string request,
        BackendResponse response, Action<JsonElement> progress, CancellationToken cancellation, Func<Action, Task>? dispatch = null)
    {
        cancellation.ThrowIfCancellationRequested();
        using var child = Process.Start(info) ?? throw new InvalidOperationException("无法启动后端进程。");
        WindowsProcessJob? job = null;
        Task? exited = null;
        try
        {
            // The worker waits for stdin. Assign it before it can launch any design tools.
            job = WindowsProcessJob.Attach(child);
            async Task ReapDescendantsOnExit()
            {
                await child.WaitForExitAsync().ConfigureAwait(false);
                job?.Dispose();
            }
            exited = ReapDescendantsOnExit();
            using var registration = cancellation.Register(() =>
            {
                try
                {
                    if (job != null) job.Dispose();
                    else if (!child.HasExited) child.Kill(entireProcessTree: true);
                }
                catch (InvalidOperationException) when (child.HasExited) { }
            });
            var stderr = child.StandardError.ReadToEndAsync();
            await child.StandardInput.WriteAsync(request.AsMemory(), cancellation).ConfigureAwait(false);
            child.StandardInput.Close();
            var batch = new List<JsonElement>(16);
            var first = true;
            var read = child.StandardOutput.ReadLineAsync(cancellation);
            while (await read.ConfigureAwait(false) is { } line)
            {
                try
                {
                    // Only collect lines already in the pipe. A slow producer never delays a UI event.
                    for (var count = 0; count < 16; count++)
                    {
                        cancellation.ThrowIfCancellationRequested();
                        response.Accept(line, dispatch == null ? progress : batch.Add);
                        read = child.StandardOutput.ReadLineAsync(cancellation);
                        if ((first && batch.Count != 0) || !read.IsCompletedSuccessfully || read.Result is not { } next)
                            break;
                        line = next;
                    }
                }
                finally
                {
                    if (batch.Count != 0 && !cancellation.IsCancellationRequested)
                    {
                        await dispatch!(() =>
                        {
                            foreach (var update in batch)
                            {
                                cancellation.ThrowIfCancellationRequested();
                                progress(update);
                            }
                        }).ConfigureAwait(false);
                        batch.Clear();
                        first = false;
                    }
                }
            }
            await exited.WaitAsync(cancellation).ConfigureAwait(false);
            cancellation.ThrowIfCancellationRequested();
            return response.Complete(child.ExitCode, await stderr.ConfigureAwait(false));
        }
        catch (Exception original)
        {
            try
            {
                job?.Dispose();
                if (!child.HasExited)
                {
                    try { child.Kill(entireProcessTree: true); }
                    catch (InvalidOperationException) when (child.HasExited) { }
                }
                await (exited ?? child.WaitForExitAsync()).ConfigureAwait(false);
            }
            catch (Exception cleanup)
            {
                original.Data["BackendCleanup"] = cleanup.Message;
                Trace.TraceError("Backend cleanup: " + cleanup.Message);
            }
            throw;
        }
        finally { job?.Dispose(); }
    }
}
