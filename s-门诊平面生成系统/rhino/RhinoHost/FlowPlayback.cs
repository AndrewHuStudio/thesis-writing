using System.Drawing;
using System.Text.Json;
using Rhino.Display;
using Rhino.Geometry;

namespace OutpatientRhino;

internal sealed class FlowPlayback
{
    private sealed record Step(double Start, double End, string State, Point3d From, Point3d To);
    private sealed record Segment(Point3d[] Line, (double Start, double End)[] Times);
    private readonly Step[][] tracks;
    private readonly Segment[] segments;
    internal double Time { get; set; }
    internal double End { get; }

    internal FlowPlayback(BoundarySelection boundary, JsonElement sim)
    {
        Point3d Point(JsonElement point) => boundary.ToModel(BoundarySelection.Coordinates(point));
        End = sim.Number("duration_s")!.Value;
        tracks = sim.Items("tracks").Select(track => track.EnumerateArray().Select(step =>
            new Step(step.Number("t0")!.Value, step.Number("t1")!.Value, step.String("state")!,
                Point(step.Value("from")), Point(step.Value("to")))).ToArray()).ToArray();
        segments = sim.Items("hotspots").Select(spot => new Segment(boundary.Path(spot.Value("line")),
            spot.Items("intervals").Select(pair => (pair[0].GetDouble(), pair[1].GetDouble())).ToArray())).ToArray();
    }

    internal void Draw(DisplayPipeline display)
    {
        foreach (var segment in segments)
            if (segment.Times.Any(interval => interval.Start <= Time && Time < interval.End))
                display.DrawPolyline(segment.Line, Color.OrangeRed, 7);
        var groups = new Dictionary<(Point3d, string), int>();
        foreach (var track in tracks)
        {
            var step = Array.Find(track, s => s.Start <= Time && Time < s.End);
            if (step == null) continue;
            var position = step.From + (step.To - step.From) * ((Time - step.Start) / (step.End - step.Start));
            var key = (position, step.State);
            groups[key] = groups.GetValueOrDefault(key) + 1;
        }
        foreach (var ((position, state), count) in groups)
        {
            var (color, label) = state switch
            {
                "waiting" => (Color.DarkOrange, "候诊"), "blocked" => (Color.Firebrick, "受阻"),
                "service" => (Color.SteelBlue, "接诊"), _ => (Color.SeaGreen, "行走")
            };
            display.DrawDot(position, $"{label} {count}", color, Color.White);
        }
    }

    internal Point3d? WaitingPointAt(double time) =>
        tracks.SelectMany(track => track).FirstOrDefault(s => s.State == "waiting" && s.Start <= time && time < s.End)?.From;
}
