from search import *


def trace(f, event, value):
    if event == "return" and f.f_code.co_name == "expand":
        v = f.f_locals
        print(
            v["h"],
            len(v["todo"]),
            v["space"],
            v["turns"],
            len(value),
            [(round(x[0], 1), len(x[1]), x[2]) for x in value[:2]],
        )


for i, r, g, t in draws():
    if i == int(sys.argv[1]):
        z = partition(t, r, g, True)
        print(z)
        sys.setprofile(trace)
        print(place(t, z, r, g, True, "feedback", s := Counter())[0], s)
        break
