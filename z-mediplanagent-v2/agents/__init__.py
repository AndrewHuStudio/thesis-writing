"""The application discovers all four V2 roles here."""
from .analyst import role as analyst
from .layout import role as layout
from .lead import role as lead
from .topology import role as topology


def build_roles():
    return {role.name: role for role in (lead, analyst, topology, layout)}


def study_roles(method):
    """Offline only. Bind the topology proof and the layout representation together."""
    from .layout import make_role as make_layout
    from .topology import make_role as make_topology
    return {**build_roles(), "Layout": make_layout(method=method),
            "Topology": make_topology(single_box=method == "rectangle")}
