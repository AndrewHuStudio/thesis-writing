"""The application discovers all four V2 roles here."""
from .analyst import role as analyst
from .layout import role as layout
from .lead import role as lead
from .topology import role as topology


def build_roles():
    return {role.name: role for role in (lead, analyst, topology, layout)}
