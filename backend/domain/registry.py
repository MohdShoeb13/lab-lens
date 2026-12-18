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
    plausibility_range: tuple[float, float] | None = None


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
        printed_names: list[tuple[str, str | None]] = []

        for raw_key, info in data.get("ambiguous_names", {}).items():
            self._ambiguous[_norm_key(raw_key)] = AmbiguousMatch(
                raw_name=raw_key,
                reason=info["reason"],
                candidates=tuple(info["candidates"]),
            )
            printed_names.append((raw_key, None))

        for item in data["assays"]:
            pr_raw = item.get("plausibility_range")
            plausibility_range = (
                (float(pr_raw[0]), float(pr_raw[1])) if pr_raw and len(pr_raw) == 2 else None
            )
            assay = AssayDef(
                code=item["code"],
                display_name=item["display_name"],
                category=item["category"],
                canonical_unit=item["canonical_unit"],
                value_kind=item["value_kind"],
                aliases=tuple(item["aliases"]),
                unit_conversions={k.lower(): float(v) for k, v in item["unit_conversions"].items()},
                anti_collision_group=item.get("anti_collision_group"),
                plausibility_range=plausibility_range,
            )
            if assay.code in self._assays_by_code:
                raise ValueError(f"Duplicate assay code in registry: '{assay.code}'")
            self._assays_by_code[assay.code] = assay

            for candidate_alias in (assay.display_name, assay.code, *assay.aliases):
                norm = _norm_key(candidate_alias)
                if norm in self._ambiguous:
                    raise ValueError(
                        f"Alias '{candidate_alias}' for assay '{assay.code}' collides with ambiguous_names entry."
                    )
                existing = self._alias_to_code.get(norm)
                if existing is not None and existing != assay.code:
                    raise ValueError(
                        f"Duplicate alias '{candidate_alias}' mapped to both '{existing}' and '{assay.code}'."
                    )
                self._alias_to_code[norm] = assay.code
            printed_names.extend((name, assay.code) for name in (assay.display_name, *assay.aliases))

        self._printed_names: tuple[tuple[str, str | None], ...] = tuple(printed_names)
        self._known_units: frozenset[str] = frozenset(
            unit.strip().lower().replace("μ", "µ")
            for assay in self._assays_by_code.values()
            for unit in (assay.canonical_unit, *assay.unit_conversions.keys())
            if unit.strip()
        )

    def all_assays(self) -> list[AssayDef]:
        return list(self._assays_by_code.values())

    def printed_names(self) -> tuple[tuple[str, str | None], ...]:
        """Every name a report may print for a test, with its assay code (None for an ambiguous name)."""
        return self._printed_names

    def known_units(self) -> frozenset[str]:
        """Every unit any assay accepts, lower-cased (e.g. "mg/dl", "mmol/l", "%")."""
        return self._known_units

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
            was_converted = abs(factor - 1.0) > 1e-9
            return converted, was_converted, None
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
