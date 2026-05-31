from __future__ import annotations


def parse_key_values(parts: list[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    current_key: str | None = None
    for part in parts:
        if "=" in part:
            key, value = part.split("=", 1)
            current_key = key.lower()
            values[current_key] = value
        elif current_key:
            values[current_key] += f" {part}"
    return values
