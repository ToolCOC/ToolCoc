"""Print the recommended Tatari and board positions for a campaign stage."""

from __future__ import annotations

import argparse
import json
import sys
from pprint import pprint

from gametool.features.campaign.formations import resolve_campaign_positions
from gametool.desktop.session import resource_root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tra cứu đội hình Tatari theo mã màn Chiến dịch")
    parser.add_argument("stage", nargs="?", help="Mã màn dạng chương-màn, ví dụ 35-35")
    parser.add_argument("--json", action="store_true", help="In dữ liệu JSON cho chương trình khác")
    args = parser.parse_args(argv)

    try:
        stage = args.stage or input("Nhập mã màn (ví dụ 35-35): ")
        lookup = resolve_campaign_positions(stage, resource_root() / "assets")
    except (EOFError, ValueError) as error:
        print(f"Mã màn không hợp lệ: {error}", file=sys.stderr)
        return 2

    if lookup.formation is None:
        print(f"Chưa tìm được đội hình cho màn {stage.strip()}.", file=sys.stderr)
        for error in lookup.errors:
            print(f"Nguồn dữ liệu: {error}", file=sys.stderr)
        return 1

    if args.json:
        print(
            json.dumps(
                {
                    "stage": stage.strip(),
                    "level": lookup.formation.level,
                    "provider": lookup.provider,
                    "source_url": lookup.formation.source_url,
                    "groups": [
                        {
                            "element": group.element,
                            "families": [
                                {
                                    "family": family.family,
                                    "placements": [
                                        {
                                            "name": placement.tatari.name,
                                            "tier": placement.tatari.tier,
                                            "row": placement.row,
                                            "column": placement.column,
                                            "position": placement.position,
                                            "image_path": str(placement.tatari.image_path),
                                        }
                                        for placement in family.placements
                                    ],
                                }
                                for family in group.families
                            ],
                        }
                        for group in lookup.groups
                    ],
                    "errors": lookup.errors,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        pprint(
            [
                {
                    "element": group.element,
                    "families": [
                        {
                            "family": family.family,
                            "placements": [
                                {"name": placement.tatari.name, "position": placement.position}
                                for placement in family.placements
                            ],
                        }
                        for family in group.families
                    ],
                }
                for group in lookup.groups
            ],
            sort_dicts=False,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
