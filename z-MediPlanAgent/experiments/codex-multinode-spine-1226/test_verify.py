"""Independent geometric counterexamples, in metres."""
from verify import measure_faces


def test_face_capacity_after_posts_and_occupied_corner():
    plan = dict(boxes=dict(spine=[0, 0, 10, 3], arm=[-2, 3, 6, 8], flank=[10, 0, 12, 5]),
                columns=[[2, 3], [5, 3], [6, 0]],
                doors=[dict(id="d", point=[3.5, 3], axis=1, width=1.2, a="spine", b="arm", kind="door")])
    result = measure_faces(plan, ["spine"], {"spine": {"short": 2.4}}, {"d"})["spine"]
    assert result["axis_m"] == 26
    assert result["adjacent_m"] == 9
    assert result["strip_m"] == 2.64
    assert result["corners"]["NW"]["past"] == ["arm"]
    assert result["corners"]["NE"]["past"] == ["flank"]
    assert result["sides"]["N"]["adjacent"][0]["clear_m"] == 2.48
    assert result["sides"]["N"]["cuts"][0]["width_m"] == 1.2
    assert result["sides"]["N"]["cuts"][0]["verified"]


def test_window_is_only_a_terminal_and_unverified_openings_do_not_count():
    from verify import walks
    doors = [dict(id="gate", a="lobby", b="@main", kind="interface", axis=0,
                  point=[0, 2], roles=["patient"]),
             dict(id="service", a="lobby", b="rx", kind="window", axis=0,
                  point=[5, 2], roles=["patient"])]
    p = dict(trips=[], rooms={"rx": {}}, source_contract=dict(destination_obligations={
        "rx": dict(roles=["patient"], anchor_ids={"patient": ["main"]}, patient_service_window=True)}))
    g = dict(nodes=dict(lobby=dict(kind="traffic", transit=True), rx=dict(kind="room")), relations=[])
    plan = dict(boxes=dict(lobby=[0, 0, 5, 4], rx=[5, 0, 10, 4]), columns=[[0, 0]], doors=doors)
    result = walks(p, g, plan, {"gate", "service"})
    assert result["roles"]["rx"]["patient"] is None
    assert result["windows"]["rx"]["indoor_m"] == 5
    assert result["windows"]["rx"]["polyline"][-1] == [5, 2]
    assert not walks(p, g, plan, {"gate"})["windows"]["rx"]


def test_contract_separates_removed_doors_and_pending_destinations():
    from verify import hard_edges
    door = dict(id="d", a="root", b="work", type="door", roles=["staff"], level="must")
    gate = dict(id="g", a="root", b="@staff", type="interface", roles=["staff"], level="must")
    original = dict(nodes=dict(root={}, work={}, closed={}), relations=[
        door, gate, door | dict(id="absent", b="closed")])
    branch = door | dict(a="branch")
    link = door | dict(id="new", a="root", b="branch", type="open")
    graph = dict(nodes=dict(root={}, branch={}, work={}), relations=[gate, branch, link])
    report = hard_edges(original, graph, {"g", "d", "new"}, ["root", "branch"])
    assert report["changed"] == report["omitted"] == []
    assert report["outside"] == ["absent"] and report["verified"] == 2
    graph["relations"] = [link, branch | dict(roles=["staff", "patient"])]
    report = hard_edges(original, graph, {"d", "new"}, ["root", "branch"])
    assert report["omitted"] == ["g"] and report["changed"] == ["d"]


def test_external_opening_splits_residual_face_before_another_group_can_land():
    from verify import pending_faces
    plan = dict(boxes=dict(s=[0, 0, 3, 3], west=[-3, 0, 0, 3], east=[3, 0, 6, 3],
                          north=[0, 3, 3, 6]), columns=[], doors=[
        dict(id="gate", a="s", b="@staff", axis=1, point=[1.5, 0], width=1.6, kind="interface")])
    faces = measure_faces(plan, ["s"], {"s": {"short": 2.4}}, {"gate"})
    full = dict(relations=[dict(id="work", a="s", b="office", type="door", level="must")])
    pending = pending_faces(dict(plan=plan, faces=faces), full)["s"]
    assert pending["raw"]["S"] == [[0, .7], [2.3, 3]]
    assert pending["remaining"]["work"]["width_m"] == 1.1
    assert pending["remaining"]["work"]["longest_axis_m"] == .7
    assert pending["remaining"]["work"]["blocked_before_posts"]


def test_two_sided_rigid_contact_rejects_corner_material_after_leaving_single_door_space():
    from verify import pending_faces
    full = dict(relations=[dict(id="work", a="staff", b="office", type="door", face="W", level="must"),
                           dict(id="wait", a="hall", b="waiting", type="door", level="must")])
    rooms = dict(office=[0, 0, 3, 3], waiting=[0, 3, 3, 6])
    rows = [dict(ports=dict(work="E", wait="E"), result=dict(plan=dict(boxes=rooms)))]
    groups = dict(dept=dict(h=dict(feedback=dict(service="clinical")), rows=rows))
    plan = dict(boxes=dict(staff=[3, 0, 6, 3], hall=[3, 3, 6, 6]), columns=[], doors=[])

    def measured():
        faces = measure_faces(plan, ["staff"], {"staff": {"short": 2.4}}, set())
        return pending_faces(dict(plan=plan, faces=faces), full, groups)["staff"]["remaining"]["work"]

    result = measured()
    assert result["rigid"]["joint_no_overlap"] == 25
    plan["boxes"]["opposite"] = [-1, 0, 1, 6]
    result = measured()
    assert result["longest_axis_m"] == 3
    assert result["rigid"]["joint"] == 25
    assert result["rigid"]["joint_no_overlap"] == 0
