"""Freeze the generated diff between consecutive API versions.

The diff is derived from the committed OpenAPI snapshots (see
``test_openapi_schema_frozen.py``), never from a live app, so it cannot describe a
contract the code no longer serves. When the contract changes intentionally, refresh the
snapshots with `make api-snapshot-update` and this document with `make api-diff-update`.
"""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path
from typing import Any

import pytest
from app.api.domain_registry import API_DOMAINS, ApiDomain

from tests.api.test_openapi_schema_frozen import snapshot_path

DIFF_PATH = Path(__file__).resolve().parents[3] / "docs" / "API_DIFF_TECH.md"

# A Markdown link without a scheme, e.g. "[STR v2](../v2/docs)"
_RELATIVE_LINK = re.compile(r"\[([^\]]+)\]\((?![a-z]+:)[^)]+\)")

# Consecutive version pairs to document. One line per additional pair.
VERSION_PAIRS: tuple[tuple[str, str], ...] = (
    ("auth_v1", "auth_v2"),
    ("ca_v1", "ca_v2"),
    ("str_v1", "str_v2"),
    ("ama_v1", "ama_v2"),
    ("sta_v1", "sta_v2"),
)

HTTP_METHODS = frozenset(
    {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
)


def _domain(snapshot_name: str) -> ApiDomain:
    """Resolve a snapshot name ("ca_v2") to its registry entry, for labels."""
    domain, _, version = snapshot_name.rpartition("_")
    root_path = f"/api/{domain}/{version}"

    return next(entry for entry in API_DOMAINS if entry.root_path == root_path)


def _load(snapshot_name: str) -> dict[str, Any]:
    return json.loads(snapshot_path(snapshot_name).read_text())


def _operations(schema: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    """Flatten paths into {(METHOD, path): operation}."""
    operations = {}
    for path, path_item in schema.get("paths", {}).items():
        for method, operation in path_item.items():
            if method.lower() in HTTP_METHODS:
                operations[(method.upper(), path)] = operation

    return operations


def _type_label(schema: dict[str, Any]) -> str:
    """Short type name for a parameter schema.

    Optional query parameters are generated as ``anyOf: [T, null]``, so the null branch is
    dropped to keep the rendered type readable.
    """
    if not schema:
        return "unknown"

    variants = [
        variant for variant in schema.get("anyOf", []) if variant.get("type") != "null"
    ]
    if variants:
        return " or ".join(_type_label(variant) for variant in variants)

    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]

    type_name = schema.get("type", "object")
    if type_name == "array":
        return f"array of {_type_label(schema.get('items', {}))}"

    output_format = schema.get("format")

    return f"{type_name}, {output_format}" if output_format else type_name


def _parameter_label(parameter: dict[str, Any]) -> str:
    requirement = "required" if parameter.get("required") else "optional"
    location = parameter.get("in", "query")
    type_label = _type_label(parameter.get("schema", {}))

    return f"{requirement} {location} parameter `{parameter['name']}` ({type_label})"


def _by_name(operation: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        parameter["name"]: parameter for parameter in operation.get("parameters", [])
    }


def _code_list(values: list[str]) -> str:
    return ", ".join(f"`{value}`" for value in values)


def _schema_labels(part: dict[str, Any]) -> str:
    """Schema names in the `content` of a request body or response."""
    labels = {
        _type_label(media.get("schema", {}))
        for media in part.get("content", {}).values()
    }
    return _code_list(sorted(labels)) or "none"


def _diff_content(label: str, old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    if old.get("content") == new.get("content"):
        return []
    old_labels, new_labels = _schema_labels(old), _schema_labels(new)
    if old_labels != new_labels:
        return [f"Changed the schema of {label} from {old_labels} to {new_labels}"]
    return [f"Changed the content of {label}"]


def _diff_request_body(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    changes: list[str] = []
    if bool(old.get("required")) != bool(new.get("required")):
        state = "required" if new.get("required") else "optional"
        changes.append(f"Made the request body {state}")
    changes += _diff_content("the request body", old, new)
    if old.get("description") != new.get("description"):
        changes.append("Updated the description of the request body")
    return changes


def _diff_responses(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Say what changed in the responses, and group the codes with the same change."""
    added, removed = sorted(set(new) - set(old)), sorted(set(old) - set(new))
    shared = sorted(set(old) & set(new))

    changes = [f"Added the `{code}` response" for code in added]
    changes += [f"Removed the `{code}` response" for code in removed]

    # {(verb, codes): headers}, so headers with the same change share one line
    header_codes: dict[tuple[str, str], list[str]] = {}
    for code in shared:
        old_headers = old[code].get("headers", {})
        new_headers = new[code].get("headers", {})
        for name in sorted(set(old_headers) | set(new_headers)):
            if old_headers.get(name) == new_headers.get(name):
                continue
            verb = (
                "Added"
                if name not in old_headers
                else "Removed"
                if name not in new_headers
                else "Changed"
            )
            header_codes.setdefault((verb, name), []).append(code)

    grouped: dict[tuple[str, tuple[str, ...]], list[str]] = {}
    for (verb, name), codes in header_codes.items():
        grouped.setdefault((verb, tuple(codes)), []).append(name)
    for (verb, codes), names in grouped.items():
        if len(codes) > 1 and list(codes) == shared and not added:
            where = "every response"
        else:
            plural = "s" if len(codes) > 1 else ""
            where = f"the {_code_list(list(codes))} response{plural}"
        noun = "header" if len(names) == 1 else "headers"
        preposition = {"Added": "to", "Removed": "from", "Changed": "in"}[verb]
        changes.append(f"{verb} the {noun} {_code_list(names)} {preposition} {where}")

    for code in shared:
        label = f"the `{code}` response"
        changes += _diff_content(label, old[code], new[code])
        if old[code].get("description") != new[code].get("description"):
            changes.append(
                f'Updated the description of {label}: "{new[code].get("description")}"'
            )
        # Anything else (e.g. `links`) is at least mentioned, so no change goes unseen
        told = ("headers", "content", "description")
        if {k: v for k, v in old[code].items() if k not in told} != {
            k: v for k, v in new[code].items() if k not in told
        }:
            changes.append(f"Changed {label}")

    return changes


def _requirement_label(requirement: dict[str, list[str]]) -> str:
    """One security requirement: its scheme, and the roles it lists."""
    return " and ".join(
        f"`{scheme}`" + (f" with the roles {_code_list(roles)}" if roles else "")
        for scheme, roles in requirement.items()
    )


def _diff_security(
    old: list[dict[str, list[str]]], new: list[dict[str, list[str]]]
) -> list[str]:
    changes = [
        f"Added the security requirement {_requirement_label(requirement)}"
        for requirement in new
        if requirement not in old
    ]
    changes += [
        f"Removed the security requirement {_requirement_label(requirement)}"
        for requirement in old
        if requirement not in new
    ]
    return changes


def _diff_operation(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Return one sentence per difference between two versions of the same operation."""
    changes: list[str] = []

    if old.get("operationId") != new.get("operationId"):
        changes.append(
            f"Renamed `operationId` from `{old.get('operationId')}` "
            f"to `{new.get('operationId')}`"
        )

    if bool(old.get("deprecated")) != bool(new.get("deprecated")):
        state = "deprecated" if new.get("deprecated") else "no longer deprecated"
        changes.append(f"Marked {state}")

    old_parameters, new_parameters = _by_name(old), _by_name(new)

    for name in sorted(set(new_parameters) - set(old_parameters)):
        changes.append(f"Added {_parameter_label(new_parameters[name])}")

    for name in sorted(set(old_parameters) - set(new_parameters)):
        changes.append(f"Removed {_parameter_label(old_parameters[name])}")

    for name in sorted(set(old_parameters) & set(new_parameters)):
        old_parameter, new_parameter = old_parameters[name], new_parameters[name]
        if bool(old_parameter.get("required")) != bool(new_parameter.get("required")):
            state = "required" if new_parameter.get("required") else "optional"
            changes.append(f"Made parameter `{name}` {state}")
        changes += _diff_parameter_schema(
            name, old_parameter.get("schema", {}), new_parameter.get("schema", {})
        )

    changes += _diff_request_body(
        old.get("requestBody", {}), new.get("requestBody", {})
    )
    changes += _diff_responses(old.get("responses", {}), new.get("responses", {}))
    changes += _diff_security(old.get("security", []), new.get("security", []))

    if old.get("summary") != new.get("summary"):
        changes.append("Updated the endpoint summary")

    if old.get("description") != new.get("description"):
        changes.append("Updated the endpoint description")

    return changes


# Property keys that carry a contract rule; a change in one of these is spelled out
# with its old and new value. Everything else on a property counts as "updated".
_CONSTRAINT_KEYS = (
    "type",
    "format",
    "$ref",
    "maxLength",
    "minLength",
    "maximum",
    "minimum",
    "exclusiveMaximum",
    "exclusiveMinimum",
    "maxItems",
    "minItems",
    "pattern",
    "enum",
    "default",
)


def _value_label(value: Any) -> str:
    if isinstance(value, str) and value.startswith("#/components/schemas/"):
        return f"`{value.rsplit('/', 1)[-1]}`"
    if isinstance(value, float) and value.is_integer():
        return f"`{int(value)}`"
    return f"`{value}`"


def _unwrap_optional(schema: dict[str, Any]) -> dict[str, Any]:
    """Merge the single non-null ``anyOf`` branch of an optional property into it.

    Optional fields are generated as ``anyOf: [T, null]``, which would hide a changed
    constraint on ``T`` behind "updated anyOf".
    """
    variants = [v for v in schema.get("anyOf", []) if v.get("type") != "null"]
    if len(variants) != 1:
        return schema
    merged = {k: v for k, v in schema.items() if k != "anyOf"}
    return variants[0] | merged


def _is_nullable(schema: dict[str, Any]) -> bool:
    return any(v.get("type") == "null" for v in schema.get("anyOf", []))


def _diff_parameter_schema(
    name: str, old: dict[str, Any], new: dict[str, Any]
) -> list[str]:
    """Type change first, then the constraint details of a parameter schema."""
    if old == new:
        return []
    changes: list[str] = []
    old_type, new_type = _type_label(old), _type_label(new)
    if old_type != new_type:
        changes.append(
            f"Changed the type of parameter `{name}` from `{old_type}` to `{new_type}`"
        )
    details = _property_changes(old, new)
    if _is_nullable(old) != _is_nullable(new):
        details.append(
            "now accepts null" if _is_nullable(new) else "no longer accepts null"
        )
    if details:
        changes.append(f"Changed parameter `{name}`: {', '.join(details)}")
    return changes


def _diff_property(name: str, old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Human-readable changes of one property, constraint keys first."""
    changes = _property_changes(old, new)
    return [f"Property `{name}`: {', '.join(changes)}"] if changes else []


def _property_changes(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Constraint, description and other key changes between two (unwrapped) schemas."""
    old, new = _unwrap_optional(old), _unwrap_optional(new)
    changes: list[str] = []
    for key in _CONSTRAINT_KEYS:
        if key not in old and key in new:
            changes.append(f"added `{key}` {_value_label(new[key])}")
        elif key in old and key not in new:
            changes.append(f"removed `{key}` {_value_label(old[key])}")
        elif key in old and old[key] != new[key]:
            changes.append(
                f"changed `{key}` from {_value_label(old[key])} to {_value_label(new[key])}"
            )

    if old.get("description") != new.get("description"):
        changes.append("updated the description")

    rest_old = {
        k: v for k, v in old.items() if k not in (*_CONSTRAINT_KEYS, "description")
    }
    rest_new = {
        k: v for k, v in new.items() if k not in (*_CONSTRAINT_KEYS, "description")
    }
    for key in sorted(set(rest_old) | set(rest_new)):
        if rest_old.get(key) != rest_new.get(key):
            changes.append(f"updated `{key}`")

    return changes


def _diff_schema(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """What changed inside one component schema, one line per property."""
    changes: list[str] = []
    old_props = old.get("properties", {})
    new_props = new.get("properties", {})

    for name in sorted(set(new_props) - set(old_props)):
        changes.append(f"Added property `{name}` ({_type_label(new_props[name])})")
    for name in sorted(set(old_props) - set(new_props)):
        changes.append(f"Removed property `{name}`")
    for name in sorted(set(old_props) & set(new_props)):
        changes += _diff_property(name, old_props[name], new_props[name])

    old_required = set(old.get("required", []))
    new_required = set(new.get("required", []))
    for name in sorted(new_required - old_required):
        changes.append(f"Property `{name}` became required")
    for name in sorted(old_required - new_required):
        changes.append(f"Property `{name}` became optional")

    if old.get("description") != new.get("description"):
        changes.append("Updated the schema description")

    rest_old = {
        k: v
        for k, v in old.items()
        if k not in ("properties", "required", "description")
    }
    rest_new = {
        k: v
        for k, v in new.items()
        if k not in ("properties", "required", "description")
    }
    for key in sorted(set(rest_old) | set(rest_new)):
        if rest_old.get(key) != rest_new.get(key):
            changes.append(f"Updated `{key}`")

    return changes


def _changed_schemas(old: dict[str, Any], new: dict[str, Any]) -> dict[str, list[str]]:
    old_schemas = old.get("components", {}).get("schemas", {})
    new_schemas = new.get("components", {}).get("schemas", {})

    return {
        "added": sorted(set(new_schemas) - set(old_schemas)),
        "removed": sorted(set(old_schemas) - set(new_schemas)),
        "modified": sorted(
            name
            for name in set(old_schemas) & set(new_schemas)
            if old_schemas[name] != new_schemas[name]
        ),
        "unchanged": sorted(
            name
            for name in set(old_schemas) & set(new_schemas)
            if old_schemas[name] == new_schemas[name]
        ),
    }


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    """Render a GitHub table padded the way mdformat would leave it."""
    widths = [
        max(len(row[column]) for row in [header, *rows])
        for column in range(len(header))
    ]
    separator = ["-" * width for width in widths]

    return [
        "| " + " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)) + " |"
        for row in [header, separator, *rows]
    ]


def _anchor(heading: str) -> str:
    """Heading anchor as GitHub and GitLab build it: lowercase, spaces to hyphens."""
    kept = "".join(c for c in heading.lower() if c.isalnum() or c in " -_")
    return kept.replace(" ", "-")


def _table_of_contents(body: list[str]) -> list[str]:
    """TOC of every `##` and `###` heading, as md-lint `toc-complete` requires.

    A repeated heading gets `-1`, `-2`, ... on its anchor, as GitHub and GitLab do.
    """
    seen: dict[str, int] = {}
    toc: list[str] = []
    for line in body:
        level, _, heading = line.partition(" ")
        if level not in ("##", "###"):
            continue
        anchor = _anchor(heading)
        count = seen.get(anchor, 0)
        seen[anchor] = count + 1
        indent = "  " if level == "###" else ""
        suffix = f"-{count}" if count else ""
        toc.append(f"{indent}- [{heading}](#{anchor}{suffix})")
    return toc


def _section(heading: str, content: list[str]) -> list[str]:
    """Render one `###` section. Always present, so every version pair reads the same."""
    return ["---", "", f"### {heading}", "", *(content or ["No changes."]), ""]


def _modified_operations(
    modified: list[tuple[tuple[str, str], list[str]]],
) -> list[str]:
    """Render the changes per operation. A change in all of them is told only once."""
    common: list[str] = []
    if len(modified) > 1:
        common = [
            change
            for change in modified[0][1]
            if all(change in changes for _, changes in modified)
        ]

    blocks: list[tuple[str, list[str]]] = []
    if common:
        blocks.append(("All modified operations", common))
    only_common = [
        f"`{method} {path}`"
        for (method, path), changes in modified
        if all(change in common for change in changes)
    ]
    if only_common:
        blocks.append(("Operations with only these changes", only_common))
    for (method, path), changes in modified:
        own = [change for change in changes if change not in common]
        if own:
            blocks.append((f"`{method} {path}`", own))

    lines: list[str] = []
    for title, items in blocks:
        if lines:
            lines.append("")
        lines += ["---", "", f"**{title}**", "", *(f"- {item}" for item in items)]
    return lines


def _render_pair(old_name: str, new_name: str) -> list[str]:
    return _render_body(
        _load(old_name),
        _load(new_name),
        _domain(old_name).label,
        _domain(new_name).label,
    )


def _render_body(
    old: dict[str, Any], new: dict[str, Any], old_label: str, new_label: str
) -> list[str]:
    """Render one version pair. Takes loaded documents so it is testable in isolation."""
    old_operations, new_operations = _operations(old), _operations(new)
    added = sorted(set(new_operations) - set(old_operations))
    removed = sorted(set(old_operations) - set(new_operations))

    modified: list[tuple[tuple[str, str], list[str]]] = []
    unchanged = 0
    for key in sorted(set(old_operations) & set(new_operations)):
        changes = _diff_operation(old_operations[key], new_operations[key])
        if changes:
            modified.append((key, changes))
        else:
            unchanged += 1

    schemas = _changed_schemas(old, new)
    old_security = old.get("components", {}).get("securitySchemes", {})
    new_security = new.get("components", {}).get("securitySchemes", {})

    # "CA v1 to v2": the new label repeats the code, so keep only its version.
    new_version = new_label.rsplit(" ", 1)[-1]
    lines = [f"## {old_label} to {new_version}", ""]
    lines += _table(
        ["Category", "Added", "Removed", "Modified", "Unchanged"],
        [
            [
                "Operations",
                str(len(added)),
                str(len(removed)),
                str(len(modified)),
                str(unchanged),
            ],
            [
                "Component schemas",
                str(len(schemas["added"])),
                str(len(schemas["removed"])),
                str(len(schemas["modified"])),
                str(len(schemas["unchanged"])),
            ],
            [
                "Security schemes",
                str(len(set(new_security) - set(old_security))),
                str(len(set(old_security) - set(new_security))),
                str(
                    sum(
                        1
                        for name in set(old_security) & set(new_security)
                        if old_security[name] != new_security[name]
                    )
                ),
                str(
                    sum(
                        1
                        for name in set(old_security) & set(new_security)
                        if old_security[name] == new_security[name]
                    )
                ),
            ],
        ],
    )
    lines.append("")

    operation_lines = [f"- Added `{method} {path}`" for method, path in added]
    operation_lines += [f"- Removed `{method} {path}`" for method, path in removed]
    lines += _section("Added and removed operations", operation_lines)

    lines += _section("Modified operations", _modified_operations(modified))

    schema_lines = [f"- Added `{name}`" for name in schemas["added"]]
    schema_lines += [f"- Removed `{name}`" for name in schemas["removed"]]
    for name in schemas["modified"]:
        schema_lines.append(f"- Changed `{name}`")
        schema_lines += [
            f"  - {change}"
            for change in _diff_schema(
                old["components"]["schemas"][name], new["components"]["schemas"][name]
            )
        ]
    lines += _section("Component schemas", schema_lines)

    description_lines: list[str] = []
    old_description = old.get("info", {}).get("description", "")
    new_description = new.get("info", {}).get("description", "")
    if old_description != new_description:
        # A description holds paragraphs and a list, indent it under its bullet
        for label, text in ((old_label, old_description), (new_label, new_description)):
            # A relative link points into the served docs, keep only its text here
            text = _RELATIVE_LINK.sub(r"\1", text)
            first, *rest = text.split("\n")
            if label == new_label:
                description_lines.append("")  # Items with paragraphs make a loose list
            description_lines.append(f"- {label}: {first}")
            description_lines += [f"  {line}" if line else "" for line in rest]
    lines += _section("API description", description_lines)

    return lines


def render_version_diff() -> str:
    """Render the full diff document for every configured version pair."""
    lines = [
        "<h1>API version diff</h1>",
        "",
        "Differences between consecutive API versions, generated from the committed OpenAPI",
        "snapshots in `backend/tests/api/fixtures/`. Refresh with `make api-diff-update` from",
        "`backend/`. Do not edit by hand.",
        "",
        "For the versioning rules behind these differences, see [API](API_TECH.md).",
        "",
    ]

    body: list[str] = []
    for old_name, new_name in VERSION_PAIRS:
        body += _render_pair(old_name, new_name)

    lines += ["<h2>Table of contents</h2>", "", *_table_of_contents(body), ""]
    lines += body

    return "\n".join(lines).rstrip("\n") + "\n"


def write_version_diff() -> Path | None:
    """Write the generated diff document when it changed. Returns the path if rewritten."""
    content = render_version_diff()
    if DIFF_PATH.exists() and DIFF_PATH.read_text() == content:
        return None

    DIFF_PATH.write_text(content)

    return DIFF_PATH


def report_version_diff() -> str:
    """Write the diff and describe what changed. Entry point for `make api-diff-update`."""
    written = write_version_diff()
    if written is None:
        return "✅ API version diff already up to date, no changes made"

    return f"✅ API version diff updated: {written}"


def test_version_diff_is_current() -> None:
    """Detect a generated version diff that no longer matches the frozen snapshots."""
    expected = DIFF_PATH.read_text()
    actual = render_version_diff()

    if actual != expected:
        diff = "\n".join(
            difflib.unified_diff(
                expected.splitlines(),
                actual.splitlines(),
                fromfile="docs/API_DIFF_TECH.md",
                tofile="generated",
                lineterm="",
            )
        )
        banner = "=" * 72
        # First line is visible in `make test` (--tb=line); full diff shows in `make test-verbose`
        pytest.fail(
            "docs/API_DIFF_TECH.md is out of date. "
            "Run `make api-diff-update` to refresh it."
            f"\n\n{banner}\n  API version diff\n{banner}\n\n{diff}\n\n{banner}"
        )


def _spec(
    paths: dict[str, Any], schemas: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Minimal OpenAPI document, enough to exercise the diff logic."""
    return {
        "info": {"description": "Test API."},
        "paths": paths,
        "components": {"schemas": schemas or {}},
    }


def _activities(parameters: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "/activities": {
            "get": {
                "operationId": "getActivities",
                "parameters": parameters or [],
                "responses": {"200": {"description": "OK"}},
            }
        }
    }


OPTIONAL_FILTER = {
    "name": "areaId",
    "in": "query",
    "required": False,
    "schema": {"anyOf": [{"type": "string"}, {"type": "null"}]},
}


class TestDiffOperation:
    """Unit coverage for the per-operation comparison."""

    def test_identical_operations_report_no_changes(self) -> None:
        operation = _activities([OPTIONAL_FILTER])["/activities"]["get"]

        assert _diff_operation(operation, operation) == []

    def test_added_optional_parameter_is_reported_with_its_type(self) -> None:
        old = _activities()["/activities"]["get"]
        new = _activities([OPTIONAL_FILTER])["/activities"]["get"]

        assert _diff_operation(old, new) == [
            "Added optional query parameter `areaId` (string)"
        ]

    def test_removed_parameter_is_reported(self) -> None:
        old = _activities([OPTIONAL_FILTER])["/activities"]["get"]
        new = _activities()["/activities"]["get"]

        assert _diff_operation(old, new) == [
            "Removed optional query parameter `areaId` (string)"
        ]

    def test_parameter_becoming_required_is_reported(self) -> None:
        old = _activities([OPTIONAL_FILTER])["/activities"]["get"]
        new = _activities([{**OPTIONAL_FILTER, "required": True}])["/activities"]["get"]

        assert _diff_operation(old, new) == ["Made parameter `areaId` required"]

    def test_changed_response_is_reported(self) -> None:
        old = _activities()["/activities"]["get"]
        new = _activities()["/activities"]["get"] | {
            "responses": {"200": {"description": "Changed"}, "404": {}}
        }

        assert _diff_operation(old, new) == [
            "Added the `404` response",
            'Updated the description of the `200` response: "Changed"',
        ]

    def test_response_headers_are_grouped_by_response(self) -> None:
        """The same header on every response is one line, not one line per response."""
        old = {"responses": {"200": {}, "503": {"headers": {"Old": {}}}}}
        new = {
            "responses": {
                "200": {"headers": {"A": {}, "B": {}}},
                "503": {"headers": {"A": {}, "B": {}, "Retry-After": {}}},
            }
        }

        assert _diff_operation(old, new) == [
            "Added the headers `A`, `B` to every response",
            "Removed the header `Old` from the `503` response",
            "Added the header `Retry-After` to the `503` response",
        ]

    def test_other_response_change_is_still_mentioned(self) -> None:
        old = {"responses": {"200": {}}}
        new = {"responses": {"200": {"links": {"next": {}}}}}

        assert _diff_operation(old, new) == ["Changed the `200` response"]

    def test_header_on_some_responses_names_them(self) -> None:
        old = {"responses": {"200": {}, "400": {}, "503": {}}}
        new = {
            "responses": {
                "200": {"headers": {"A": {}}},
                "400": {"headers": {"A": {}}},
                "503": {},
            }
        }

        assert _diff_operation(old, new) == [
            "Added the header `A` to the `200`, `400` responses"
        ]

    def test_schema_change_of_request_and_response_is_spelled_out(self) -> None:
        def body(name: str) -> dict[str, Any]:
            schema = {"$ref": f"#/components/schemas/{name}"}
            return {"content": {"application/json": {"schema": schema}}}

        old = {"requestBody": body("A"), "responses": {"200": body("B")}}
        new = {
            "requestBody": body("A2") | {"required": True},
            "responses": {"200": body("B2")},
        }

        assert _diff_operation(old, new) == [
            "Made the request body required",
            "Changed the schema of the request body from `A` to `A2`",
            "Changed the schema of the `200` response from `B` to `B2`",
        ]

    def test_security_requirement_names_its_roles(self) -> None:
        old = {"security": [{"OAuth2": []}]}
        new = {"security": [{"Bearer": ["sdep_ca", "sdep_read"]}]}

        assert _diff_operation(old, new) == [
            "Added the security requirement `Bearer` with the roles `sdep_ca`, `sdep_read`",
            "Removed the security requirement `OAuth2`",
        ]

    def test_parameter_default_and_nullability_changes_are_spelled_out(self) -> None:
        """A same-type schema change must not read as "from integer to integer"."""
        old_limit = {
            "name": "limit",
            "in": "query",
            "schema": {
                "anyOf": [{"type": "integer", "maximum": 1000}, {"type": "null"}]
            },
        }
        new_limit = {
            "name": "limit",
            "in": "query",
            "schema": {"type": "integer", "maximum": 1000, "default": 1000},
        }
        old = _activities([old_limit])["/activities"]["get"]
        new = _activities([new_limit])["/activities"]["get"]

        assert _diff_operation(old, new) == [
            "Changed parameter `limit`: added `default` `1000`, no longer accepts null"
        ]

    def test_parameter_type_change_is_reported_with_details(self) -> None:
        old = _activities(
            [{"name": "areaId", "in": "query", "schema": {"type": "integer"}}]
        )
        new = _activities(
            [
                {
                    "name": "areaId",
                    "in": "query",
                    "schema": {"type": "string", "maxLength": 64},
                }
            ]
        )

        assert _diff_operation(
            old["/activities"]["get"], new["/activities"]["get"]
        ) == [
            "Changed the type of parameter `areaId` from `integer` to `string`",
            "Changed parameter `areaId`: changed `type` from `integer` to `string`, added `maxLength` `64`",
        ]

    def test_renamed_operation_id_is_reported(self) -> None:
        old = _activities()["/activities"]["get"]
        new = _activities()["/activities"]["get"] | {"operationId": "getActivitiesV2"}

        assert _diff_operation(old, new) == [
            "Renamed `operationId` from `getActivities` to `getActivitiesV2`"
        ]


class TestDiffDocument:
    """Unit coverage for the rendered document."""

    def test_added_and_removed_paths_are_listed(self) -> None:
        old = _spec(_activities())
        new = _spec({"/areas": {"get": {"operationId": "getAreas", "responses": {}}}})

        rendered = "\n".join(_render_body(old, new, "v1", "v2"))

        assert "- Added `GET /areas`" in rendered
        assert "- Removed `GET /activities`" in rendered

    def test_change_in_all_operations_is_told_once(self) -> None:
        rendered = _modified_operations(
            [
                (("GET", "/areas"), ["Shared"]),
                (("POST", "/areas"), ["Shared", "Own"]),
            ]
        )

        assert [line for line in rendered if line and line != "---"] == [
            "**All modified operations**",
            "- Shared",
            "**Operations with only these changes**",
            "- `GET /areas`",
            "**`POST /areas`**",
            "- Own",
        ]

    def test_changed_component_schema_is_listed(self) -> None:
        old = _spec(_activities(), {"Activity": {"type": "object"}})
        new = _spec(
            _activities(), {"Activity": {"type": "object", "title": "Activity"}}
        )

        rendered = "\n".join(_render_body(old, new, "v1", "v2"))

        assert "- Changed `Activity`" in rendered
        assert "  - Updated `title`" in rendered

    def test_changed_component_schema_spells_out_property_changes(self) -> None:
        old = {
            "type": "object",
            "description": "Activity",
            "required": ["url"],
            "properties": {
                "url": {"type": "string", "description": "URL"},
                "name": {"type": "string", "maxLength": 64},
                "gone": {"type": "string"},
                "area": {"$ref": "#/components/schemas/AreaA"},
            },
        }
        new = {
            "type": "object",
            "description": "Activity, documented",
            "required": ["url", "name"],
            "properties": {
                "url": {
                    "type": "string",
                    "maxLength": 2048,
                    "description": "URL (max 2048 chars)",
                },
                "name": {"type": "string", "maxLength": 128, "examples": ["x"]},
                "added": {"type": "integer"},
                "area": {"$ref": "#/components/schemas/AreaB"},
            },
        }

        assert _diff_schema(old, new) == [
            "Added property `added` (integer)",
            "Removed property `gone`",
            "Property `area`: changed `$ref` from `AreaA` to `AreaB`",
            "Property `name`: changed `maxLength` from `64` to `128`, updated `examples`",
            "Property `url`: added `maxLength` `2048`, updated the description",
            "Property `name` became required",
            "Updated the schema description",
        ]

    def test_optional_property_constraints_are_unwrapped(self) -> None:
        old = {
            "properties": {
                "letter": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                "guests": {"type": "integer"},
            }
        }
        new = {
            "properties": {
                "letter": {
                    "anyOf": [{"type": "string", "maxLength": 10}, {"type": "null"}]
                },
                "guests": {"type": "integer", "maximum": 1024.0},
            }
        }

        assert _diff_schema(old, new) == [
            "Property `guests`: added `maximum` `1024`",
            "Property `letter`: added `maxLength` `10`",
        ]

    def test_property_constraint_removal_is_reported(self) -> None:
        old = {"properties": {"url": {"type": "string", "maxLength": 128}}}
        new = {"properties": {"url": {"type": "string"}}}

        assert _diff_schema(old, new) == ["Property `url`: removed `maxLength` `128`"]

    def test_identical_specs_say_no_changes_in_every_section(self) -> None:
        spec = _spec(_activities([OPTIONAL_FILTER]), {"Activity": {"type": "object"}})

        lines = _render_body(spec, spec, "v1", "v2")
        rendered = "\n".join(lines)

        assert [line for line in lines if line.startswith("### ")] == [
            "### Added and removed operations",
            "### Modified operations",
            "### Component schemas",
            "### API description",
        ]
        assert lines.count("No changes.") == 4
        assert (
            "| Operations        | 0     | 0       | 0        | 1         |" in rendered
        )

    def test_table_of_contents_links_to_every_heading(self) -> None:
        body = ["## A to B", "", "### Added", "## C to D", "### Added"]

        assert _table_of_contents(body) == [
            "- [A to B](#a-to-b)",
            "  - [Added](#added)",
            "- [C to D](#c-to-d)",
            "  - [Added](#added-1)",
        ]

    def test_anchor_follows_heading_slug_rules(self) -> None:
        assert _anchor("STR v1 to v2") == "str-v1-to-v2"
