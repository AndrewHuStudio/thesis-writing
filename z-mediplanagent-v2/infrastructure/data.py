"""Strict JSON at the process, model, and persistent boundaries."""
import hashlib
import json
import math


class Denied(Exception):
    """Only fixed, non-sensitive error codes go to the command line."""


def require(condition, code):
    if not condition:
        raise Denied(code)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def fingerprint(value):
    return hashlib.sha256(encode(value)).hexdigest()


def decode(raw):
    def unique(pairs):
        values = dict(pairs)
        require(len(pairs) == len(values), "duplicate_field")
        return values

    def number(text):
        value = float(text)
        require(math.isfinite(value), "invalid_number")
        return value

    try:
        return json.loads(raw, object_pairs_hook=unique, parse_float=number, parse_constant=number)
    except (ValueError, RecursionError, TypeError) as error:
        raise Denied("invalid_json") from error
