using System.Windows;

namespace OutpatientRhino;

// Each letter is one connected room. Edges inside a room disappear, including
// the seams between tiles of an L-shaped room.
internal sealed class WelcomeRoomSplit
{
    internal const double Lifetime = 1.15;
    private static readonly string[][][] Layouts =
    [
        [["AAB", "ABB"], ["AABB", "AABB"], ["AA ", "ABB", " BB"]],
        [["AAB", "ACB", " CC"], ["AABC", "AACC"], ["AAB", " CC", " CC"]],
        [["AABB", "ACDB", " CDD"], ["AABC", "DDBC", "DD C"], ["ABBB", "ACCD", "  DD"]],
        [["AABB", "ACDB", "ECCB", "EE  "], ["ABBC", "ADCC", "DDEE"], ["AA B", "ACCB", "DCEE", "DD  "]]
    ];
    private readonly record struct Edge(Point A, Point B, bool Shared);
    private sealed record Room(Edge[] Edges, Edge Door, Point Center);
    private readonly Room[] rooms;
    internal int Count => rooms.Length;
    internal Point Anchor { get; }
    internal long Started { get; } = System.Diagnostics.Stopwatch.GetTimestamp();

    internal WelcomeRoomSplit(Point anchor, int previousCount, Random random)
    {
        Anchor = anchor;
        int count = random.Next(2, previousCount is >= 2 and <= 5 ? 5 : 6);
        if (count >= previousCount && previousCount >= 2 && previousCount <= 5) count++;
        var choices = Layouts[count - 2];
        var layout = choices[random.Next(choices.Length)];
        int turns = random.Next(4), mirror = random.Next(2) == 0 ? -1 : 1;
        var cells = new Dictionary<(int X, int Y), char>();
        for (int row = 0; row < layout.Length; row++)
        for (int col = 0; col < layout[row].Length; col++)
        {
            var id = layout[row][col];
            if (id == ' ') continue;
            int x = col * mirror, y = row;
            for (int turn = 0; turn < turns; turn++) (x, y) = (-y, x);
            cells.Add((x, y), id);
        }
        int left = cells.Keys.Min(p => p.X), top = cells.Keys.Min(p => p.Y);
        double[] Axis(int length)
        {
            var axis = new double[length + 1];
            for (int i = 1; i <= length; i++) axis[i] = axis[i - 1] + .78 + .48 * random.NextDouble();
            return axis;
        }
        var xs = Axis(cells.Keys.Max(p => p.X) - left + 1);
        var ys = Axis(cells.Keys.Max(p => p.Y) - top + 1);
        double aspect = .73 + .55 * random.NextDouble();
        double scale = (46 + 29 * random.NextDouble()) / Math.Max(xs[^1], ys[^1] * aspect);
        rooms = cells.GroupBy(tile => tile.Value).Select(tiles =>
        {
            var edges = new List<Edge>();
            double cx = 0, cy = 0, area = 0;
            foreach (var ((x, y), id) in tiles)
            {
                double l = (xs[x - left] - xs[^1] / 2) * scale, r = (xs[x - left + 1] - xs[^1] / 2) * scale;
                double t = (ys[y - top] - ys[^1] / 2) * scale * aspect, b = (ys[y - top + 1] - ys[^1] / 2) * scale * aspect;
                double weight = (r - l) * (b - t);
                cx += (l + r) / 2 * weight;
                cy += (t + b) / 2 * weight;
                area += weight;
                void Boundary(int nx, int ny, Point a, Point z)
                {
                    bool shared = cells.TryGetValue((nx, ny), out var adjacent);
                    if (adjacent != id) edges.Add(new(a, z, shared));
                }
                // Clockwise edges keep the door swings on the inside after rotation.
                Boundary(x, y - 1, new(l, t), new(r, t));
                Boundary(x + 1, y, new(r, t), new(r, b));
                Boundary(x, y + 1, new(r, b), new(l, b));
                Boundary(x - 1, y, new(l, b), new(l, t));
            }
            var entries = edges.Where(edge => !edge.Shared).ToArray();
            if (entries.Length == 0) entries = edges.ToArray();
            return new Room(edges.ToArray(), entries[random.Next(entries.Length)], new(cx / area, cy / area));
        }).ToArray();
    }

    internal Point Position(Size size) => new(Anchor.X * size.Width, Anchor.Y * size.Height);

    internal void AddTo(WelcomeRoomScene scene, Size size, double age)
    {
        double progress = age / Lifetime;
        double opacity = .61 * WelcomeRoomScene.Smooth(progress / .18) * (1 - WelcomeRoomScene.Smooth((progress - .26) / .74));
        if (opacity < .005) return;
        var center = Position(size) + new Vector(19 * age, -19 * age * (2.4 / 5.1));
        double scale = size.Width < 390 ? .88 : 1;
        double divide = WelcomeRoomScene.Smooth((progress - .10) / .32), part = WelcomeRoomScene.Smooth((progress - .28) / .64);
        for (int i = 0; i < rooms.Length; i++)
        {
            var room = rooms[i];
            var origin = center + new Vector(6.4 * Math.Tanh(room.Center.X / 16), 3.6 * Math.Tanh(room.Center.Y / 12)) * part;
            Point Map(Point p) => origin + (Vector)p * scale;
            foreach (var edge in room.Edges)
            {
                double gain = opacity * (edge.Shared ? divide : 1);
                if (gain < .003) continue;
                var a = Map(edge.A);
                var b = Map(edge.B);
                if (edge != room.Door)
                {
                    scene.AddWall(new(a, b, !edge.Shared, gain, .73));
                    continue;
                }
                var direction = b - a;
                var hinge = a + .36 * direction;
                double radius = Math.Min(4.8 * scale, .34 * direction.Length);
                direction.Normalize();
                var along = radius * direction;
                var inward = new Vector(-along.Y, along.X);
                double opening = i == 0 ? 1 : divide;
                scene.AddWall(new(a, hinge, false, gain, .73));
                scene.AddWall(new(hinge + along, b, false, gain, .73));
                scene.AddWall(new(hinge, hinge + along, false, gain * (1 - opening), .73));
                scene.Details.Add(new(hinge, hinge + inward, .85 * opening * gain, .73));
                var previous = hinge + along;
                for (int j = 1; j <= 6; j++)
                {
                    double angle = j * Math.PI / 12;
                    var next = hinge + Math.Cos(angle) * along + Math.Sin(angle) * inward;
                    scene.Details.Add(new(previous, next, .64 * opening * gain, .73));
                    previous = next;
                }
                scene.Columns.Add(new(a, gain, .73));
            }
        }
    }
}
