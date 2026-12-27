"""Run-local adapter for registered Topology publications and Layout compilers."""
from contextlib import contextmanager, ExitStack
from unittest.mock import patch
from agents import commission_design, layer_design, brief_design
from tools import commission_floor
from tools.group_brief import current, BRIEF
from layout_engine.validation import fingerprint
from network import propose, expand
from baseline import ROOT as JOINT
import sys
sys.path.insert(0, str(JOINT))
from regional import experiment as clinical


@contextmanager
def experiment(n):
    agent = {193:commission_design, 80:brief_design, 46:layer_design}[n]
    original = agent.organize
    compile_original = commission_floor.compile_floor
    variants_original = layer_design.variants

    def publish(a, read, **kw):
        record = original(a,read,**kw)
        i = record["intent"]
        b = current(read, BRIEF, a["brief_revision"])
        if n == 193:
            d = compile_original(b["problem"],i)
            net = propose(d["problem"],d)
            plans = {"0":net}
        else:
            plans = {str(r["variant"]):propose(d.get("effective",b["problem"]),d)
                     for d,r in variants_original(i,b) if d}
        if not plans:
            raise ValueError("No compiled graph")
        i["staff_network"] = plans
        i["binding"] = fingerprint({k:v for k,v in i.items() if k!="binding"})
        print("topology", n, {k:v["nodes"] for k,v in plans.items()}, flush=True)
        return record

    def receive(p, i):
        original = compile_original(p,i)
        if "staff_network" not in i:
            return original
        d = expand(original, i["staff_network"]["0"])
        print("compiled", len(d["graph"]["nodes"]), len(d["graph"]["relations"]),flush=True)
        return d

    def variants(i, b):
        for d,r in variants_original(i,b):
            if d and "staff_network" in i:
                d = expand(d,i["staff_network"][str(r["variant"])])
                print("variant",r["variant"],len(d["graph"]["nodes"]),len(d["graph"]["relations"]),flush=True)
            yield d,r

    with ExitStack() as stack:
        stack.enter_context(patch.object(agent,"organize",publish))
        stack.enter_context(patch.object(commission_floor,"compile_floor",receive))
        stack.enter_context(patch.object(layer_design,"variants",variants))
        stack.enter_context(clinical(n,"corner"))
        yield
