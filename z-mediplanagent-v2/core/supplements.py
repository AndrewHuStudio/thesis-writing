"""Append-only user input. Original bytes and project identity never change."""
from .data import fingerprint, require


def validate_history(items):
    require(type(items) is list and items, "invalid_supplements")
    seen = set()
    for version, item in enumerate(items, 2):
        require(type(item) is dict and item.keys() == {"version", "text"}
                and type(item["version"]) is int and item["version"] == version
                and type(item["text"]) is str, "invalid_supplements")
        text = item["text"].replace("\r\n", "\n").strip()
        require(text and text not in seen, "invalid_supplements")
        seen.add(text)
    return fingerprint(items)


def original(project):
    return {k: v for k, v in project.items() if k != "supplements"}


def current(project, items):
    require("supplements" not in project, "invalid_project")
    if items is None:
        return project
    validate_history(items)
    return project | {"supplements": items}


def commission_text(project):
    return "\n".join([project["commission"], *(row["text"] for row in project.get("supplements", ()))])
