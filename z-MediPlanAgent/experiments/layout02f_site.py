"""Independent site perturbations and a read-only analysis of labelled interfaces."""
from argparse import ArgumentParser
from copy import deepcopy
from collections import Counter
from pathlib import Path
from time import perf_counter

from shapely import box
from experiments.layout02f_run import (F, SOURCES, checked, save, read, generate, adjust, fingerprint,
                                      prepare_layout_input, INPUT_FIELDS, materialize)
from experiments.layout_evidence import DATA, ROOT, shape
import networkx as nx
import json


def site_case(source, fraction, axis):
    inp = deepcopy(source)
    row, = inp["site"]["buildable_areas"]
    poly = shape(row)
    x,y,u,v = poly.bounds
    if axis=="x":
        x += (u-x)*(1-fraction)
    else:
        v -= (v-y)*(1-fraction)
    clipped = poly & box(round(x,3),y,u,round(v,3))
    row["polygon"]["exterior"] = [list(pt) for pt in list(clipped.exterior.coords)[:-1]]
    row["origin"] = dict(kind="test_assumption",reference=f"02F 单向压缩可建范围 {axis} 至 {fraction:.0%}")
    return inp


def typology():
    reviewed = {r["sample_id"]:r for r in map(json.loads,(DATA/"access_review/direct_access.jsonl")
                                              .read_text(encoding="utf-8").splitlines())}
    result = {}
    for sample in read(DATA/"manifest.json")["samples"]:
        key = sample["sample_id"]
        labels = read(ROOT.parent/sample["files"]["annotation"]["path"])
        spaces = {s["id"]:s for s in labels["spaces"]}
        graph = nx.Graph()
        graph.add_nodes_from(reviewed[key]["space_ids"])
        graph.add_edges_from(reviewed[key]["access"])
        def kind(i):
            return spaces[i]["type"]
        def consult(i):
            return kind(i)=="consultation" and spaces[i]["level"]=="room"
        corridors, halls, neighbours = {},{},Counter()
        for i in graph:
            if kind(i)=="corridor":
                rooms = [k for k in graph[i] if consult(k)]
                if rooms:
                    corridors[i] = rooms
            if kind(i)=="hall":
                paths = [k for k in graph[i] if kind(k)=="corridor"]
                if len(paths)>=2:
                    halls[i] = paths
            if consult(i):
                neighbours[graph.degree(i)] += 1
        result[key] = dict(project=sample["project"],consult_degree=neighbours,
                           corridor_clinics=corridors,branching_halls=halls)
    return result


def exercise(root):
    save(root/"interfaces.json",typology())
    for n,mode in [(23,"street"),(63,"street"),(154,"cross")]:
        with checked(SOURCES[n]) as (store,original):
            for key,ratio in [("x",.75),("y",.85),("y",.65)]:
                inp = site_case(original,ratio,key)
                assert prepare_layout_input(store,{k:inp[k] for k in INPUT_FIELDS})==inp
                folder = root/str(n)/"site"/mode/f"{key}{int(ratio*100)}"
                folder.mkdir(exist_ok=False,parents=True)
                save(folder/"inputs.json",inp)
                types = {s["id"]:dict(type=s["semantics"]["type"],name=s["name"])
                         for s in inp["spatial_topology"]["instances"]}
                start = perf_counter()
                layout,rec = generate(inp,mode,2026)
                if layout:
                    layout, rec["moved"] = adjust(layout,types)
                rec.update(phase="site",n=n,input_hash=fingerprint(inp),generation_s=perf_counter()-start,
                           perturbation=folder.name)
                materialize(folder,store,inp,layout,rec)
                print(n,folder.name,rec["status"],rec.get("depth"),rec.get("failures"),flush=True)


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("root",type=Path,nargs="?",default=F)
    exercise(parser.parse_args().root)
