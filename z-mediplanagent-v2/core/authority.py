"""Only a pinned publisher can authorize a specific build, scope and service."""

from dataclasses import dataclass
import re
from time import time

from .contracts import ROLES
from .data import Denied, encode, require
from .host import trusted_host
from .store import MAX_REQUESTS


def authenticate(envelope):
    require(envelope is not None, "authorization_required")
    host = trusted_host()
    require(type(envelope) is dict and set(envelope) == {"scope", "signature"}, "invalid_authorization")
    require(type(envelope["signature"]) is str and re.fullmatch("[a-fA-F0-9]{128}", envelope["signature"])
            and type(envelope["scope"]) is dict, "invalid_authorization")
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        key = Ed25519PublicKey.from_public_bytes(host.publisher)
        key.verify(bytes.fromhex(envelope["signature"]), encode(envelope["scope"]))
    except (InvalidSignature, TypeError, ValueError) as error:
        raise Denied("invalid_authorization") from error
    return host, envelope["scope"]


@dataclass(frozen=True)
class Permissions:
    tools: dict[str, tuple[str, ...]]
    parallel: bool
    diagnostic_scope: str = "local"

    def check(self, role, names):
        require(role in self.tools, "role_denied")
        require(self.parallel or len(names) <= 1, "parallel_denied")
        require(all(name in self.tools[role] for name in names), "tool_denied")


def validate(host, scope, action, project, build, catalog):
    fields = {"job", "decision", "action", "revision", "project", "build", "subject", "disclosure",
              "endpoint", "model", "expires", "limit", "tools", "parallel"}
    require(type(scope) is dict and set(scope) == fields, "invalid_scope")
    require(all(type(scope[k]) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,96}", scope[k])
                for k in ("job", "decision")), "invalid_identifier")
    require(scope["action"] == action and action in ("run", "resume")
            and scope["build"] == build and scope["project"] == project
            and type(scope["revision"]) is int and scope["revision"] >= 0
            and (action == "run") == (scope["revision"] == 0), "wrong_scope")
    require(scope["subject"] == host.subject and scope["disclosure"] in
            ("role_context_and_tools", "role_context_tools_same_role_validation"),
            "disclosure_denied")
    require((scope["endpoint"], scope["model"]) == (host.endpoint, host.model),
            "wrong_service")
    require(type(scope["expires"]) is int and time() < scope["expires"], "expired")
    require(type(scope["limit"]) is int and 0 < scope["limit"] <= MAX_REQUESTS, "invalid_limit")
    allowed = scope["tools"]
    require(type(scope["parallel"]) is bool and type(allowed) is dict
            and "Lead" in allowed and allowed.keys() <= set(ROLES), "invalid_permissions")
    for role, tools in allowed.items():
        require(type(tools) is list and all(type(name) is str and name in catalog[role] for name in tools)
                and len(set(tools)) == len(tools), "invalid_permissions")
    return Permissions({k: tuple(v) for k, v in allowed.items()}, scope["parallel"], scope["disclosure"])
