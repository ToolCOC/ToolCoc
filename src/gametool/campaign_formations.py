"""Normalize campaign formations from interchangeable sources."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Protocol, cast
from urllib.error import URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

from gametool.tatari_assets import TatariCatalog, TatariReference

STAGE_CODE_PATTERN = re.compile(r"^\s*(\d{1,3})\s*[-–]\s*(\d{1,2})\s*$")

CampaignMatrix = tuple[tuple[TatariReference | None, ...], ...]
EMPTY_CAMPAIGN_DEPLOYMENT_MATRIX: CampaignMatrix = (
    (None, None, None, None, None),
    (None, None, None, None, None),
    (None, None, None, None, None),
    (None, None, None, None, None),
    (None, None, None, None, None),
)


@dataclass(frozen=True, slots=True)
class CampaignFormation:
    chapter: int
    stages: tuple[int, ...]
    level: str
    source_url: str
    board: CampaignMatrix


class CampaignFormationProvider(Protocol):
    def get(self, chapter: int, stage: int) -> CampaignFormation | None: ...


@dataclass(frozen=True, slots=True)
class CampaignPlacement:
    row: int
    column: int
    tatari: TatariReference

    @property
    def position(self) -> str:
        return f"{self.row}-{self.column}"


@dataclass(frozen=True, slots=True)
class CampaignFamilyGroup:
    family: str
    placements: tuple[CampaignPlacement, ...]


@dataclass(frozen=True, slots=True)
class CampaignElementGroup:
    element: str
    families: tuple[CampaignFamilyGroup, ...]


@dataclass(frozen=True, slots=True)
class FormationLookup:
    formation: CampaignFormation | None
    provider: str | None
    errors: tuple[str, ...]

    @property
    def positions(self) -> tuple[CampaignPlacement, ...]:
        if self.formation is None:
            return ()
        return tuple(
            CampaignPlacement(row, column, tatari)
            for row, cells in enumerate(self.formation.board, 1)
            for column, tatari in enumerate(cells, 1)
            if tatari is not None
        )

    @property
    def groups(self) -> tuple[CampaignElementGroup, ...]:
        """Group by element, then family, keeping first appearance on the board."""
        by_element: dict[str, dict[str, list[CampaignPlacement]]] = {}
        for placement in self.positions:
            by_element.setdefault(placement.tatari.element, {}).setdefault(
                placement.tatari.family, []
            ).append(placement)
        return tuple(
            CampaignElementGroup(
                element,
                tuple(
                    CampaignFamilyGroup(family, tuple(placements))
                    for family, placements in families.items()
                ),
            )
            for element, families in by_element.items()
        )


class CampaignFormationResolver:
    def __init__(self, *providers: CampaignFormationProvider):
        if not providers:
            raise ValueError("At least one campaign formation provider is required")
        self.providers = providers

    def resolve(self, chapter: int, stage: int) -> FormationLookup:
        errors: list[str] = []
        for provider in self.providers:
            try:
                formation = provider.get(chapter, stage)
                if formation is None:
                    continue
                if formation.chapter != chapter or stage not in formation.stages:
                    raise ValueError("Provider returned a formation for another stage")
                return FormationLookup(formation, type(provider).__name__, tuple(errors))
            except Exception as error:  # noqa: BLE001 - a failed source must allow the next source
                errors.append(f"{type(provider).__name__}: {error}")
        return FormationLookup(None, None, tuple(errors))


def _resolve_board(board: list[Any], tatari: TatariCatalog) -> CampaignMatrix:
    if len(board) != 5 or any(not isinstance(row, list) or len(row) != 5 for row in board):
        raise ValueError("Campaign formation must use a 5×5 board")
    rows: list[tuple[TatariReference | None, ...]] = []
    for row in board:
        cells: list[TatariReference | None] = []
        for name in row:
            if name is None:
                cells.append(None)
            elif isinstance(name, str):
                matches = tatari.find_name(name)
                if not matches and name.endswith("-glitter"):
                    matches = tatari.find_name(name.removesuffix("-glitter"))
                if len(matches) != 1:
                    raise ValueError(f"Unknown or ambiguous Tatari: {name}")
                cells.append(matches[0])
            else:
                raise ValueError("Invalid campaign formation cell")
        rows.append(tuple(cells))
    return tuple(rows)


class BundledFormationProvider:
    def __init__(self, asset_root: Path, tatari: TatariCatalog | None = None):
        self.asset_root = asset_root
        self.tatari = tatari
        self._by_stage: dict[tuple[int, int], CampaignFormation] | None = None

    def _load(self) -> dict[tuple[int, int], CampaignFormation]:
        path = self.asset_root / "campaign/formations.json"
        data: Any = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise TypeError("Campaign formations must be a list")
        tatari = self.tatari or TatariCatalog(self.asset_root)
        by_stage: dict[tuple[int, int], CampaignFormation] = {}
        for item in data:
            if not isinstance(item, dict):
                raise TypeError("Invalid campaign formation")
            chapter, stages, level, source_url, board = (
                item.get("chapter"),
                item.get("stages"),
                item.get("level"),
                item.get("source_url"),
                item.get("board"),
            )
            if (
                type(chapter) is not int
                or chapter < 1
                or not isinstance(stages, list)
                or not stages
                or any(type(value) is not int or value < 1 for value in stages)
                or not isinstance(level, str)
                or not isinstance(source_url, str)
                or not isinstance(board, list)
            ):
                raise ValueError("Invalid campaign formation data")
            formation = CampaignFormation(
                chapter, tuple(stages), level, source_url, _resolve_board(board, tatari)
            )
            for current_stage in stages:
                key = (chapter, current_stage)
                if key in by_stage:
                    raise ValueError(f"Duplicate campaign formation: {chapter}-{current_stage}")
                by_stage[key] = formation
        return by_stage

    def get(self, chapter: int, stage: int) -> CampaignFormation | None:
        self.preload()
        assert self._by_stage is not None
        return self._by_stage.get((chapter, stage))

    def preload(self) -> None:
        if self._by_stage is None:
            self._by_stage = self._load()


class _CritterStageParser(HTMLParser):
    def __init__(self, chapter: int, stage: int):
        super().__init__(convert_charrefs=True)
        self.chapter = chapter
        self.stage = stage
        self.active = False
        self.stages: tuple[int, ...] = ()
        self.article_id = ""
        self.level = ""
        self.capture_level = False
        self.board_depth = 0
        self.cell_index = -1
        self.cells: list[str | None] = [None] * 25
        self.result: tuple[tuple[int, ...], str, str, list[str | None]] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        classes = (values.get("class") or "").split()
        if tag == "article" and "stage" in classes:
            stages = tuple(
                int(value)
                for value in (values.get("data-stages") or "").split(",")
                if value.isdecimal()
            )
            self.active = values.get("data-chapter") == str(self.chapter) and self.stage in stages
            if self.active:
                self.stages = stages
                self.article_id = values.get("id") or ""
                self.level = ""
                self.cells = [None] * 25
                self.cell_index = -1
            return
        if not self.active:
            return
        if tag == "span" and "level" in classes:
            self.capture_level = True
        if tag == "div":
            if self.board_depth:
                self.board_depth += 1
                if "cell" in classes:
                    self.cell_index += 1
            elif "board" in classes:
                self.board_depth = 1
                self.cell_index = -1
        elif tag == "img" and self.board_depth and 0 <= self.cell_index < 25:
            url = urljoin("https://critterformations.com", values.get("src") or "")
            parsed = urlsplit(url)
            if (
                parsed.scheme == "https"
                and parsed.netloc == "critterformations.com"
                and parsed.path.startswith("/sprites/")
                and parsed.path.endswith(".png")
            ):
                self.cells[self.cell_index] = Path(parsed.path).stem

    def handle_data(self, data: str) -> None:
        if self.active and self.capture_level:
            self.level += data

    def handle_endtag(self, tag: str) -> None:
        if not self.active:
            return
        if tag == "span" and self.capture_level:
            self.capture_level = False
        elif tag == "div" and self.board_depth:
            self.board_depth -= 1
        elif tag == "article":
            if self.cell_index == 24 and any(self.cells):
                self.result = (self.stages, self.article_id, self.level.strip(), self.cells[:])
            self.active = False
            self.board_depth = 0


def _fetch_critter_page(chapter: int) -> str:
    request = Request(
        f"https://critterformations.com/chapter/{chapter}/",
        headers={"User-Agent": "GameTool/2"},
    )
    with urlopen(request, timeout=8) as response:
        if urlsplit(response.geturl()).hostname != "critterformations.com":
            raise ValueError("Campaign source redirected to another host")
        payload = cast(bytes, response.read(4_000_001))
    if len(payload) > 4_000_000:
        raise ValueError("Campaign source page is too large")
    return payload.decode("utf-8")


class CritterFormationsProvider:
    def __init__(
        self,
        asset_root: Path,
        fetch_page: Callable[[int], str] | None = None,
        tatari: TatariCatalog | None = None,
    ):
        self.asset_root = asset_root
        self.fetch_page = fetch_page or _fetch_critter_page
        self._tatari = tatari
        self._pages: dict[int, str] = {}

    def get(self, chapter: int, stage: int) -> CampaignFormation | None:
        page = self._pages.get(chapter)
        if page is None:
            try:
                page = self.fetch_page(chapter)
            except (TimeoutError, URLError):
                page = self.fetch_page(chapter)
        parser = _CritterStageParser(chapter, stage)
        parser.feed(page)
        if parser.result is None:
            return None
        stages, article_id, level, cells = parser.result
        if self._tatari is None:
            self._tatari = TatariCatalog(self.asset_root)
        board = _resolve_board(
            [cells[index : index + 5] for index in range(0, 25, 5)], self._tatari
        )
        url = f"https://critterformations.com/chapter/{chapter}/"
        if article_id:
            url += f"#{article_id}"
        formation = CampaignFormation(chapter, stages, level, url, board)
        self._pages[chapter] = page
        return formation


def resolve_campaign_positions(
    stage_code: str,
    asset_root: Path,
    resolver: CampaignFormationResolver | None = None,
) -> FormationLookup:
    """Resolve a chapter-stage code to 1-based Tatari positions and source details."""
    match = STAGE_CODE_PATTERN.fullmatch(stage_code)
    if match is None:
        raise ValueError("Stage code must look like 35-35")
    chapter, stage = (int(value) for value in match.groups())
    if chapter < 1 or stage < 1:
        raise ValueError("Chapter and stage must be positive")
    selected = resolver or CampaignFormationResolver(
        BundledFormationProvider(asset_root),
        CritterFormationsProvider(asset_root),
    )
    return selected.resolve(chapter, stage)


def get_campaign_deployment_groups(
    stage_code: str,
    asset_root: Path,
    resolver: CampaignFormationResolver | None = None,
) -> tuple[CampaignElementGroup, ...]:
    """Return typed element/family groups for the deployment runtime."""
    lookup = resolve_campaign_positions(stage_code, asset_root, resolver)
    if lookup.formation is None:
        details = "; ".join(lookup.errors)
        raise LookupError(f"No campaign formation for {stage_code}: {details}")
    return lookup.groups
