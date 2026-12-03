using System.Diagnostics;
using System.Text.Json;
using Eto.Drawing;
using Eto.Forms;
using Rhino;
using Rhino.Geometry;

namespace OutpatientRhino;

public sealed partial class OutpatientPanel
{
    private Control? schemeActions;
    private readonly UITimer playbackTimer = new() { Interval = 0.1 };
    private readonly Stopwatch playbackClock = new();
    private double startAt;
    private Label? clockLabel;
    private Button? playButton;

    private Control BuildSchemePicker(JsonElement[] schemes, BoundarySelection selectedBoundary)
    {
        var column = ChatLayout.Column(6);
        var inspector = new Panel();
        var buttons = new List<Button>();
        var surfaces = new List<Panel>();
        if (schemes.Length == 2) column.Items.Add(Note(Compare(schemes[0], schemes[1])));
        foreach (var (candidate, index) in schemes.Select((s, i) => (s, i)))
        {
            var review = candidate.Value("evaluation");
            var simulation = review.Value("simulation");
            var pick = ButtonFor($"预览方案 {(char)('A' + index)}");
            buttons.Add(pick);
            var copy = ChatLayout.Column(3);
            copy.Items.Add(pick);
            copy.Items.Add(Note($"患者路线 {Metres(review.Value("patient_route").Number("length_m"))} · " +
                $"医患共用 {Metres(review.Value("flow_overlap").Number("shared_length_m"))}"));
            if (simulation.Number("peak_queue") is { } peak)
                copy.Items.Add(Note($"候诊峰值 {peak:0} 人 · 平均等候 {simulation.Number("mean_wait_s"):0} 秒"));
            else copy.Items.Add(Note(simulation.String("reason") ?? "未运行客流模拟"));
            var row = ChatLayout.Row(SchemeThumbnail.Create(candidate.Value("layout"), selectedBoundary),
                new TableCell(copy, true));
            var surface = ChatChrome.Rounded(row, Colors.White, new Padding(8), 8, outlined: true);
            surfaces.Add(surface);
            column.Items.Add(surface);
            pick.Click += (_, _) => Safely(() =>
            {
                using var review = BeginReview($"预览方案 {(char)('A' + index)}");
                Select(index);
            });
        }
        column.Items.Add(inspector);
        Select(Math.Max(0, Array.FindIndex(schemes, s => restoreSchemeId != null && s.String("id") == restoreSchemeId)));
        return column;

        void Select(int index)
        {
            selectedBoundary.VerifyDocument(RhinoDoc.ActiveDoc);
            StopPlayback();
            session.SelectedScheme = schemes[index];
            plan = new RhinoPlan(selectedBoundary, session.SelectedScheme);
            preview.Plan = plan;
            preview.Enabled = true;
            preview.ShowOverlays = true;
            for (var i = 0; i < buttons.Count; i++)
            {
                ChatChrome.SetCaption(buttons[i], (i == index ? "正在预览 " : "预览方案 ") + (char)('A' + i));
                buttons[i].Enabled = i != index;
                if (surfaces[i].ControlObject is System.Windows.Controls.Border frame)
                    frame.BorderBrush = i == index ? System.Windows.Media.Brushes.SeaGreen : System.Windows.Media.Brushes.Gainsboro;
            }
            resultState!.Text = $"Rhino 正在预览方案 {(char)('A' + index)}";
            var old = inspector.Content;
            inspector.Content = SchemeDetails(session.SelectedScheme.Value("evaluation"), selectedBoundary);
            old?.Dispose();
            if (!restoringLive)
            {
                RecordSchemeMap(index, selectedBoundary);
                Zoom(selectedBoundary, selectedBoundary.Ring.Select(selectedBoundary.ToModel).ToArray());
            }
        }
    }

    private static string Metres(double? length) => length is null ? "未评估" : $"{length:0.#} m";

    private static string Compare(JsonElement first, JsonElement second)
    {
        var a = first.Value("evaluation");
        var b = second.Value("evaluation");
        var lines = new List<string>();
        foreach (var (group, metric, label, unit) in new[] {
            ("patient_route", "length_m", "患者路线短", "m"), ("flow_overlap", "shared_length_m", "医患共用路段少", "m"),
            ("staff_route", "length_m", "医护路线短", "m") })
        {
            if (a.Value(group).Number(metric) is not { } left || b.Value(group).Number(metric) is not { } right ||
                Math.Abs(left - right) < 0.1) continue;
            lines.Add($"方案 {(left < right ? "A" : "B")} 的{label} {Math.Abs(left - right):0.#} {unit}");
        }
        return lines.Count == 0 ? "切换预览可比较房间位置和门洞布置。" : string.Join("；", lines.Take(2)) + "。";
    }

    private Control SchemeDetails(JsonElement review, BoundarySelection selectedBoundary)
    {
        var column = ChatLayout.Column(5);
        var simulation = review.Value("simulation");
        if (simulation.String("status") == "completed")
        {
            var playback = new FlowPlayback(selectedBoundary, simulation);
            var play = ButtonFor("播放客流");
            var peak = ButtonFor("候诊峰值");
            var hotspot = ButtonFor("拥堵位置");
            var spot = simulation.Items("hotspots").FirstOrDefault();
            hotspot.Enabled = spot.ValueKind == JsonValueKind.Object;
            playButton = play;
            clockLabel = Note("演示客流 · 12 人分三批到达 · 1 个接诊位");
            void Seek(double time)
            {
                selectedBoundary.VerifyDocument(RhinoDoc.ActiveDoc);
                playback.Time = time;
                preview.Playback = playback;
                UpdatePlaybackLabel(playback);
                RhinoDoc.ActiveDoc?.Views.Redraw();
            }
            play.Click += (_, _) => Safely(() =>
            {
                if (playbackClock.IsRunning) { PausePlayback(); return; }
                startAt = playback.Time >= playback.End ? 0 : playback.Time;
                Seek(startAt);
                playbackClock.Restart();
                ChatChrome.SetCaption(play, "暂停回放");
                playbackTimer.Start();
            });
            peak.Enabled = simulation.Number("peak_queue") > 0;
            peak.Click += (_, _) => Safely(() =>
            {
                PausePlayback();
                Seek(simulation.Number("peak_queue_s") ?? 0);
                if (playback.WaitingPointAt(playback.Time) is { } point) Zoom(selectedBoundary, [point]);
            });
            hotspot.Click += (_, _) => Safely(() =>
            {
                PausePlayback();
                Seek(spot.Items("intervals").First()[0].GetDouble());
                Zoom(selectedBoundary, selectedBoundary.Path(spot.Value("line")));
            });
            column.Items.Add(clockLabel);
            column.Items.Add(ChatLayout.Row(play, peak, hotspot));
        }
        var extra = ChatLayout.Column(5);
        extra.Items.Add(Note(Summarize(review)));
        if (simulation.String("status") == "completed")
        {
            var spots = simulation.Items("hotspots").ToArray();
            extra.Items.Add(Note($"模拟等候位置：{simulation.String("holding")}。每批 4 人，相隔 12 秒；步速 1 m/s，接诊每人 30 秒。" +
                $"走廊每段按 {simulation.Number("corridor_slots"):0} 人同时通行估算，达到容量后的延迟计为受阻。" +
                $"本情景出现 {spots.Length} 个受阻路段。"));
        }
        var overlay = ButtonFor("隐藏流线与视线");
        overlay.Click += (_, _) =>
        {
            preview.ShowOverlays = !preview.ShowOverlays;
            ChatChrome.SetCaption(overlay, preview.ShowOverlays ? "隐藏流线与视线" : "显示流线与视线");
            RhinoDoc.ActiveDoc?.Views.Redraw();
        };
        var rooms = plan!.Parts.Where(part => part.Group == "房间").ToArray();
        var picker = new DropDown();
        foreach (var room in rooms) picker.Items.Add(room.Label);
        picker.SelectedIndex = 0;
        var locate = ButtonFor("定位房间");
        locate.Click += (_, _) => Safely(() =>
        {
            if (picker.SelectedIndex >= 0) Zoom(selectedBoundary, rooms[picker.SelectedIndex].Points);
        });
        extra.Items.Add(ChatLayout.Row(new TableCell(picker, true), locate));
        extra.Items.Add(overlay);
        extra.Visible = false;
        var details = ButtonFor("查看分析与定位");
        details.Click += (_, _) =>
        {
            extra.Visible = !extra.Visible;
            ChatChrome.SetCaption(details, extra.Visible ? "收起分析与定位" : "查看分析与定位");
        };
        column.Items.Add(details);
        column.Items.Add(extra);
        return column;
    }

    private static void Zoom(BoundarySelection boundary, Point3d[] points)
    {
        var doc = RhinoDoc.ActiveDoc;
        boundary.VerifyDocument(doc);
        var box = new BoundingBox(points);
        box.Inflate(2 / boundary.MetresPerUnit);
        doc!.Views.ActiveView?.ActiveViewport.ZoomBoundingBox(box);
        doc.Views.Redraw();
    }

    private void TickPlayback(object? sender, EventArgs args)
    {
        if (preview.Playback is not { } flow || session.PlacementFrame?.Document != RhinoDoc.ActiveDoc?.RuntimeSerialNumber)
        { StopPlayback(); return; }
        flow.Time = Math.Min(flow.End, startAt + playbackClock.Elapsed.TotalSeconds * 8);
        UpdatePlaybackLabel(flow);
        RhinoDoc.ActiveDoc?.Views.Redraw();
        if (flow.Time >= flow.End) PausePlayback();
    }

    private void UpdatePlaybackLabel(FlowPlayback flow)
    {
        if (clockLabel != null) clockLabel.Text = $"演示客流 · {flow.Time:0} / {flow.End:0} 秒 · 8 倍速";
    }

    private void PausePlayback()
    {
        playbackTimer.Stop();
        playbackClock.Reset();
        if (playButton != null) ChatChrome.SetCaption(playButton, "播放客流");
    }

    private void StopPlayback()
    {
        PausePlayback();
        preview.Playback = null;
        playButton = null;
        clockLabel = null;
    }
}
