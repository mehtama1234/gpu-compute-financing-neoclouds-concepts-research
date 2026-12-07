"""Strict JSON parsing for portable evidence and review inputs.

Python's default decoder accepts duplicate object keys and non-standard numeric
constants. Both create ambiguous evidence across reviewers and implementations.
"""

import json


def _unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("Duplicate JSON object key")
        value[key] = item
    return value


def _reject_constant(value):
    raise ValueError(f"Non-standard JSON number: {value}")


def loads(raw):
    """Decode JSON while rejecting duplicate keys and NaN/Infinity constants."""
    return json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_reject_constant)

