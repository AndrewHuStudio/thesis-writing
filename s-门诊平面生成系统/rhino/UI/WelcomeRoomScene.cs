using System.Windows;

namespace OutpatientRhino;

internal sealed class WelcomeRoomScene
{
    internal readonly record struct Wall(Point A, Point B, bool Double, double Gain = 1, double Emphasis = 0)
    {
        internal bool Vertical => A.X == B.X;
    }

    private readonly record struct Suite(double Phase, double Lane, double CentreLane, int Rooms,
        int Slot, double Scale, double Offset, bool Turn = false);
    private static readonly Suite[] Suites =
    [
        new(.34, .15, .127, 5, 0, 1.19, .88), new(.85, .14, .118, 3, 1, .96, 2.1),
        new(.18, .38, .225, 2, 0, .75, 4.2, true), new(.90, .63, .78, 0, 0, .74, 5.3, true),
        new(.30, .81, .857, 2, 0, 1, .56), new(.71, .85, .878, 4, 2, 1.12, 3.85),
        new(.97, .87, .894, 0, 0, .65, 1.72, true)
    ];

    internal readonly record struct Detail(Point A, Point B, double Gain = 1, double Emphasis = 0);
    internal readonly record struct Column(Point Position, double Gain = 1, double Emphasis = 0);
    internal readonly List<Wall> Walls = [];
    internal readonly List<Detail> Details = [];
    internal readonly HashSet<Column> Columns = [];
    private Point mergingCenter;
    private double mergingStrength, mergingScale;
    private List<Wall>?[] bins = [];
    private int cols, rows;
    private Point origin;
    private double scale;
    private bool turned;

    internal static double Smooth(double t)
    {
        t = Math.Clamp(t, 0, 1);
        return t * t * (3 - 2 * t);
    }

    internal void Arrange(Size size, double time)
    {
        Walls.Clear();
        Columns.Clear();
        Details.Clear();
        mergingStrength = 0;
        int w = (int)Math.Ceiling(size.Width / 32), h = (int)Math.Ceiling(size.Height / 32);
        if (w != cols || h != rows) { cols = w; rows = h; bins = new List<Wall>?[w * h]; }
        else foreach (var bin in bins) bin?.Clear();

        var margin = Math.Clamp(size.Width * .18, 100, 118);
        var span = size.Width + 2 * margin;
        var turn = Math.Tau * (time - 1.85) / 30;
        foreach (var suite in Suites)
        {
            if (size.Width < 390 && suite.Turn) continue;
            var phase = Math.Tau * suite.Lane;
            var travel = span * (time - 1.85) / 30 + 4 * (Math.Sin(turn + phase) - Math.Sin(phase));
            var x = (suite.Phase * span + travel) % span - margin;
            var nx = x / size.Width;
            var bend = (suite.CentreLane - suite.Lane) * Math.Exp(-Math.Pow((nx - .5) / .38, 2));
            var y = suite.Lane + bend + .025 * Math.Sin(nx * 5.8 + phase + .36 * Math.Sin(turn))
                + .009 * Math.Cos(nx * 8.4 - phase + .48 * Math.Cos(turn)) - .056 * (nx - .5);
            origin = new Point(x, size.Height * y);
            scale = suite.Scale * (size.Width < 390 ? .85 : 1);
            turned = suite.Turn;
            if (suite.Rooms == 0) WaitingRoom(time + suite.Offset);
            else if (suite.Rooms == 2) Pair(time + suite.Offset);
            else Group(suite.Rooms, suite.Slot, time);
        }
    }

    private Point Map(double x, double y) => origin + (turned ? new Vector(-y, x) : new Vector(x, y)) * scale;

    private void Line(double x, double y, double ex, double ey, bool doubled = false)
        => AddWall(new(Map(x, y), Map(ex, ey), doubled));

    internal void AddWall(Wall wall)
    {
        if (wall.Gain < .003 || (wall.A - wall.B).LengthSquared < .01) return;
        Walls.Add(wall);
        var left = Math.Max(0, (int)Math.Floor((Math.Min(wall.A.X, wall.B.X) - 17) / 32));
        var top = Math.Max(0, (int)Math.Floor((Math.Min(wall.A.Y, wall.B.Y) - 17) / 32));
        var right = Math.Min(cols - 1, (int)Math.Floor((Math.Max(wall.A.X, wall.B.X) + 17) / 32));
        var bottom = Math.Min(rows - 1, (int)Math.Floor((Math.Max(wall.A.Y, wall.B.Y) + 17) / 32));
        for (int r = top; r <= bottom; r++)
        for (int c = left; c <= right; c++)
            (bins[r * cols + c] ??= []).Add(wall);
    }

    internal double Attract(Point p, out Point nearest, out bool vertical)
    {
        nearest = p;
        vertical = false;
        int c = (int)Math.Floor(p.X / 32), r = (int)Math.Floor(p.Y / 32);
        if (c < 0 || r < 0 || c >= cols || r >= rows || bins[r * cols + c] is not { } near) return 0;
        double best = 17 * 17, gain = 0;
        foreach (var wall in near)
        {
            var a = wall.A;
            var b = wall.B;
            var q = wall.Vertical ? new Point(a.X, Math.Clamp(p.Y, Math.Min(a.Y, b.Y), Math.Max(a.Y, b.Y)))
                : new Point(Math.Clamp(p.X, Math.Min(a.X, b.X), Math.Max(a.X, b.X)), a.Y);
            var d = (q - p).LengthSquared;
            if (d >= best) continue;
            best = d;
            gain = wall.Gain;
            nearest = q;
            vertical = wall.Vertical;
        }
        return gain * Smooth(1 - Math.Sqrt(best) / 17);
    }

    internal double MergeLight(Point p)
    {
        if (mergingStrength == 0) return 0;
        double x = (p.X - mergingCenter.X) / (105 * mergingScale), y = (p.Y - mergingCenter.Y) / (57 * mergingScale);
        double d = x * x + y * y;
        return d < 6 ? mergingStrength * Math.Exp(-d) : 0;
    }

    private void DoorWall(double x, double y, double width, int side, double opening)
    {
        var hinge = x + width * .4;
        var gap = 6 * opening;
        Line(x, y, hinge, y, true);
        Line(hinge + gap, y, x + width, y, true);
        if (gap < .1) return;
        var point = Map(hinge, y + side * gap);
        Details.Add(new(Map(hinge, y), point));
        for (var i = 1; i <= 8; i++)
        {
            var angle = (1 - i / 8d) * Math.PI / 2;
            var next = Map(hinge + gap * Math.Cos(angle), y + side * gap * Math.Sin(angle));
            Details.Add(new(point, next));
            point = next;
        }
    }

    // Shared walls withdraw from their centres after the adjacent rooms meet.
    private void Partition(double x, double y, double w, double h, double opened, double stub = 0)
    {
        var cap = (1 - opened) / 2;
        var extra = stub * opened;
        Line(x, y, x + w * cap + (w > 0 ? extra : 0), y + h * cap + (h > 0 ? extra : 0));
        Line(x + w * (1 - cap), y + h * (1 - cap), x + w, y + h);
    }

    private void Group(int count, int slot, double time)
    {
        var beat = (time - 1.65 - slot * 10 + 30) % 30;
        var stage = Math.Clamp(Math.Min((beat - .35) / 4.4, (8.5 - beat) / 2.6), 0, 1);
        var dockTop = Smooth(stage / .19);
        var openTop = Smooth((stage - .19) / .21);
        var dockBottom = Smooth((stage - .44) / .25);
        var openRest = Smooth((stage - .69) / .31);
        double strength = .18 * dockTop + .25 * openTop + .30 * openRest;
        if (strength > mergingStrength) (mergingCenter, mergingScale, mergingStrength) = (origin, scale, strength);
        const double w = 41, h = 26;
        for (var i = 0; i < count; i++)
        {
            int r = i < 2 ? 0 : 1, c = i < 2 ? i : i - 2;
            var free = 1 - (r == 0 ? dockTop : dockBottom);
            var x = (c - (count == 5 ? 1.5 : 1)) * w + (c - .55) * 9 * free;
            var y = (r - 1) * h + ((r == 0 ? -3 : 9) + c % 2 * 2.8) * free;
            var joined = free == 0;
            if (c == 0 || !joined) Line(x, y, x, y + h, true);
            bool last = r == 0 ? c == 1 : i == count - 1;
            if (last || !joined) Line(x + w, y, x + w, y + h, true);
            else Partition(x + w, y, 0, h, r == 0 ? openTop : openRest, 2);
            var entry = r == 1 && c == 0 ? 1 : 1 - (r == 0 && c == 1 ? openTop : openRest);
            DoorWall(x, r == 0 ? y : y + h, w, r == 0 ? 1 : -1, entry);
            if (r == 0 && dockBottom == 1 && c < count - 2) Partition(x, y + h, w, 0, openRest);
            else if (r == 0 || dockBottom < 1 || c > 1)
                Line(x, r == 0 ? y + h : y, x + w, r == 0 ? y + h : y, true);
            Columns.Add(new(Map(x, y)));
            Columns.Add(new(Map(x + w, y + h)));
        }
    }

    private static double Cycle(double time, double period)
    {
        var u = (time / period) % 1;
        return u < .12 ? 0 : u < .46 ? Smooth((u - .12) / .34) : u < .63 ? 1 : 1 - Smooth((u - .63) / .37);
    }

    private void Room(double x, double y, double w, double h, double left = 1, double right = 1, double door = 1)
    {
        Line(x, y, x + w, y, true);
        DoorWall(x, y + h, w, -1, door);
        Partition(x, y, 0, h, 1 - left);
        Partition(x + w, y, 0, h, 1 - right);
        Columns.Add(new(Map(x, y)));
        Columns.Add(new(Map(x + w, y + h)));
    }

    private void Pair(double time)
    {
        var phase = Cycle(time, 6.9);
        var dock = Smooth(phase / .58);
        var split = 1 - Smooth((phase - .58) / .42);
        Room(-38 + 8 * dock, -11 - dock, 30, 24, right: split);
        Room(9 * (1 - dock), -23 + 11 * dock, 30, 24, left: dock == 1 ? 0 : split, door: split);
    }

    private void WaitingRoom(double time)
    {
        var phase = Cycle(time, 8.4);
        var end = 8 + 24 * Smooth(phase / .70);
        var dock = Smooth((phase - .1) / .9);
        Line(-34, 0, -34, 15, true);
        DoorWall(-34, 15, end + 34, -1, 1);
        Line(end, 15, end, 0);
        Line(-7, 0, Math.Min(end, 4), 0);
        Columns.Add(new(Map(-34, 15)));
        Columns.Add(new(Map(end, 15)));
        Room(-34, -20, 27, 20);
        Room(22 - 18 * dock, -43 + 23 * dock, 28, 20);
        for (var i = 0; i < 3; i++)
        {
            double x = -28.4 + 5.5 * i;
            Details.Add(new(Map(x, 6.5), Map(x, 4)));
            Details.Add(new(Map(x, 4), Map(x + 3.5, 4)));
            Details.Add(new(Map(x + 3.5, 4), Map(x + 3.5, 6.5)));
        }
    }
}
