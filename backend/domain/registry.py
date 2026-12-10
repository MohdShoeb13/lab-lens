"""Canonical assay registry with anti-collision rules and deterministic unit conversion."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


REGISTRY_PATH = Path(__file__).parent / "assay_registry.json"


def _norm_key(text: str) -> str:
    cleaned = text.strip().lower()
    cleaned = cleaned.replace("—", "-").replace("–", "-")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


@dataclass(frozen=True)
class AssayDef:
    code: str
    display_name: str
    category: str
    canonical_unit: str
    value_kind: str
    aliases: tuple[str, ...]
    unit_conversions: dict[str, float]
    anti_collision_group: str | None = None


@dataclass(frozen=True)
class AmbiguousMatch:
    raw_name: str
    reason: str
    candidates: tuple[str, ...]


class AssayRegistry:
    def __init__(self, path: Path = REGISTRY_PATH) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        self.version: str = data["version"]
        self._assays_by_code: dict[str, AssayDef] = {}
        self._alias_to_code: dict[str, str] = {}
        self._ambiguous: dict[str, AmbiguousMatch] = {}

        for raw_key, info in data.get("ambiguous_names", {}).items():
            self._ambiguous[_norm_key(raw_key)] = AmbiguousMatch(
                raw_name=raw_key,
                reason=info["reason"],
                candidates=tuple(info["candidates"]),
            )

        for item in data["assays"]:
            assay = AssayDef(
                code=item["code"],
                display_name=item["display_name"],
                category=item["category"],
                canonical_unit=item["canonical_unit"],
                value_kind=item["value_kind"],
                aliases=tuple(item["aliases"]),
                unit_conversions={k.lower(): float(v) for k, v in item["unit_conversions"].items()},
                anti_collision_group=item.get("anti_collision_group"),
            )
            self._assays_by_code[assay.code] = assay
            self._alias_to_code[_norm_key(assay.display_name)] = assay.code
            self._alias_to_code[_norm_key(assay.code)] = assay.code
            for alias in assay.aliases:
                self._alias_to_code[_norm_key(alias)] = assay.code

    def all_assays(self) -> list[AssayDef]:
        return list(self._assays_by_code.values())

    def get(self, code: str) -> AssayDef | None:
        return self._assays_by_code.get(code)

    def resolve(self, raw_test_name: str) -> AssayDef | AmbiguousMatch | None:
        key = _norm_key(raw_test_name)
        if key in self._ambiguous:
            return self._ambiguous[key]
        code = self._alias_to_code.get(key)
        if code:
            return self._assays_by_code[code]
        return None

    def convert_unit(self, assay: AssayDef, value: float, raw_unit: str) -> tuple[float | None, bool, str | None]:
        """Convert value from raw_unit into assay.canonical_unit deterministically.

        Returns: (converted_value_or_none, was_converted, error_message_or_none)
        """
        unit_key = raw_unit.strip().lower().replace("μ", "µ")
        if assay.value_kind == "qualitative":
            return None, False, None
        if not unit_key and assay.canonical_unit == "":
            return value, False, None
        if unit_key in assay.unit_conversions:
            factor = assay.unit_conversions[unit_key]
            converted = round(value * factor, 3)
            was_converted = abs(factor - 1.0) > 1e-9 or (
                unit_key != assay.canonical_unit.lower() and unit_key != ""
            )
            return converted, abs(factor - 1.0) > 1e-9, None
        return (
            None,
            False,
            f"Unrecognized unit '{raw_unit}' for {assay.display_name} (supported: {sorted(assay.unit_conversions.keys())})",
        )

    def conversion_factor(self, assay: AssayDef, raw_unit: str) -> float | None:
        unit_key = raw_unit.strip().lower().replace("μ", "µ")
        return assay.unit_conversions.get(unit_key)


@lru_cache(maxsize=1)
def get_registry() -> AssayRegistry:
    return AssayRegistry()
