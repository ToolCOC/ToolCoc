"""Runtime access to the local Tatari image catalog."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast


@dataclass(frozen=True, slots=True)
class TatariReference:
    family: str
    tier: int
    name: str
    image_path: Path
    element: Literal["fire", "water", "grass", "rock", "lightning"]


class TatariCatalog:
    def __init__(self, asset_root: Path):
        directory = (asset_root / "tatari").resolve()
        manifest_path = directory / "manifest.json"
        data: Any = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise TypeError("Tatari manifest must contain families")
        element_data: Any = json.loads((directory / "elements.json").read_text(encoding="utf-8"))
        elements = element_data.get("families") if isinstance(element_data, dict) else None
        if not isinstance(elements, dict) or set(elements) != set(data):
            raise ValueError("Tatari element map must cover every family")

        by_family: dict[str, dict[int, TatariReference]] = {}
        by_name: dict[str, list[TatariReference]] = {}
        entries: list[TatariReference] = []
        for family, tiers in data.items():
            if not isinstance(family, str) or not family or not isinstance(tiers, dict):
                raise ValueError("Invalid Tatari family")
            family_key = family.casefold()
            if family_key in by_family:
                raise ValueError(f"Duplicate Tatari family: {family}")
            element = elements[family]
            if element not in ("fire", "water", "grass", "rock", "lightning"):
                raise ValueError(f"Invalid Tatari element: {family}")
            by_family[family_key] = {}
            for tier_text, item in tiers.items():
                if (
                    not isinstance(tier_text, str)
                    or not tier_text.isdecimal()
                    or not isinstance(item, dict)
                    or not isinstance(item.get("name"), str)
                    or not item["name"]
                    or not isinstance(item.get("file"), str)
                ):
                    raise ValueError(f"Invalid Tatari entry: {family}/{tier_text}")
                tier = int(tier_text)
                if tier < 1 or tier in by_family[family_key]:
                    raise ValueError(f"Duplicate or invalid Tatari tier: {family}/{tier_text}")
                relative_path = Path(item["file"])
                image_path = (directory / relative_path).resolve()
                if (
                    relative_path.is_absolute()
                    or not image_path.is_relative_to(directory)
                    or image_path.suffix.lower() != ".png"
                    or not image_path.is_file()
                ):
                    raise ValueError(f"Invalid Tatari image: {item['file']}")
                reference = TatariReference(
                    family,
                    tier,
                    item["name"],
                    image_path,
                    cast(Literal["fire", "water", "grass", "rock", "lightning"], element),
                )
                by_family[family_key][tier] = reference
                by_name.setdefault(reference.name.casefold(), []).append(reference)
                entries.append(reference)

        self.entries = tuple(entries)
        self._by_family = by_family
        self._by_name = {name: tuple(refs) for name, refs in by_name.items()}

    def get(self, family: str, tier: int) -> TatariReference | None:
        return self._by_family.get(family.casefold(), {}).get(tier)

    def find_name(self, name: str) -> tuple[TatariReference, ...]:
        return self._by_name.get(name.casefold(), ())

    def family(self, family: str) -> tuple[TatariReference, ...]:
        return tuple(self._by_family.get(family.casefold(), {}).values())

    def family_representatives(
        self, query: str = "", element: str | None = None
    ) -> tuple[TatariReference, ...]:
        """List one image per family while searching every form name."""
        needle = query.strip().casefold()
        choices = []
        for tiers in self._by_family.values():
            forms = tuple(tiers.values())
            representative = tiers.get(3) or tiers[min(tiers)]
            if element is not None and representative.element != element:
                continue
            if needle and not (
                needle in representative.family.casefold()
                or any(needle in form.name.casefold() for form in forms)
            ):
                continue
            choices.append(representative)
        return tuple(sorted(choices, key=lambda unit: unit.name.casefold()))
