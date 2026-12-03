"""JSON Schema validation for tool arguments. Messages name pointers and keywords, never argument values."""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


def validate_arguments(schema: dict[str, Any], arguments: dict[str, Any]) -> list[str]:
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    problems = []
    for error in sorted(validator.iter_errors(arguments), key=lambda e: list(e.path)):
        pointer = "/".join(str(part) for part in error.path) or "$"
        problems.append(f"{pointer}: {error.validator}")
    return problems
