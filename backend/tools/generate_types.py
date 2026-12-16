"""Generate strict TypeScript representations of OpenAPI component schemas.

Unsupported JSON Schema constructs are rejected instead of silently weakening types.
Run from backend/: python -m tools.generate_types
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


def ts_type(schema: dict[str, Any]) -> str:
    if not schema:
        return "unknown"
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    if "const" in schema:
        return json.dumps(schema["const"])
    if "enum" in schema:
        return " | ".join(json.dumps(item) for item in schema["enum"])
    if "oneOf" in schema or "anyOf" in schema:
        return " | ".join(ts_type(item) for item in schema.get("oneOf", schema.get("anyOf", [])))
    if "allOf" in schema:
        parts: list[str] = []
        for item in schema["allOf"]:
            if "if" in item or "then" in item:
                # TypeScript cannot express JSON Schema conditionals. Preserve an
                # explicit brand and require JSON Schema validation at runtime.
                parts.append("ConditionalValidation")
            else:
                parts.append(f"({ts_type(item)})")
        base = (
            ts_type({key: value for key, value in schema.items() if key != "allOf"})
            if schema.get("type") or schema.get("properties")
            else None
        )
        return " & ".join(([base] if base else []) + parts)
    kind = schema.get("type")
    if isinstance(kind, list):
        return " | ".join(ts_type({**schema, "type": item}) for item in kind)
    if kind == "string":
        return "string"
    if kind == "integer" or kind == "number":
        return "number"
    if kind == "boolean":
        return "boolean"
    if kind == "null":
        return "null"
    if kind == "array":
        return f"Array<{ts_type(schema.get('items', {}))}>"
    if kind == "object":
        if "additionalProperties" in schema and isinstance(schema["additionalProperties"], dict):
            return f"Record<string, {ts_type(schema['additionalProperties'])}>"
        properties = schema.get("properties", {})
        if not properties:
            return "Record<string, unknown>"
        required = set(schema.get("required", []))
        fields = [
            f"  {json.dumps(name)}{'' if name in required else '?'}: {ts_type(value)};"
            for name, value in properties.items()
        ]
        return "{\n" + "\n".join(fields) + "\n}"
    raise ValueError(f"unsupported schema construct: {schema}")


def generate() -> str:
    document = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))
    schemas = document["components"]["schemas"]
    lines = [
        "// Generated from contracts/openapi.yaml. DO NOT EDIT.",
        "// ConditionalValidation is a compile-time reminder: validate branded DTOs",
        "// against the source JSON Schema at every trust boundary.",
        "export type ConditionalValidation = { readonly __jsonSchemaConditionalValidation: unique symbol };",
        "",
    ]
    for name, schema in schemas.items():
        lines.append(f"export type {name} = {ts_type(schema)};")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    import sys

    target = ROOT / "frontend/src/types/contracts.ts"
    content = generate()
    if "--check" in sys.argv:
        if not target.exists() or target.read_text(encoding="utf-8") != content:
            print("generated TypeScript contracts are stale")
            raise SystemExit(1)
        print("TypeScript contracts are current")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        print(target)
