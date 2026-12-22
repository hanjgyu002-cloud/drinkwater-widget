"""Character pack discovery and metadata loading."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

REQUIRED_BASE_STATES = ("idle",)
ALL_STATES = ("idle", "blink", "drink", "curious", "remind", "done")
SUPPORTED_EXTENSIONS = (".svg", ".png")

DEFAULT_BUBBLE_MESSAGES = [
    "물 마실 시간입니다",
    "수분을 보충하세요",
    "남은 물을 확인하세요",
]


@dataclass(frozen=True)
class CharacterPack:
    """Visual assets and palette configuration for a character pack."""

    pack_id: str
    name: str
    directory: Path
    water_top_color: str
    water_bottom_color: str
    water_surface_color: str
    accent_color: str
    bubble_messages: list[str]
    done_message: str
    assets: dict[str, Path]

    def asset_for(self, state: str) -> Path:
        """Return asset path for the requested state, falling back to idle."""
        return self.assets.get(state) or self.assets["idle"]


def _find_state_asset(folder: Path, state: str) -> Path | None:
    for ext in SUPPORTED_EXTENSIONS:
        candidate = folder / f"{state}{ext}"
        if candidate.is_file():
            return candidate
    return None


def load_character_pack(folder: Path) -> CharacterPack | None:
    """Load a character pack from a directory if it contains at least an idle asset."""
    assets: dict[str, Path] = {}
    for state in ALL_STATES:
        found = _find_state_asset(folder, state)
        if found is not None:
            assets[state] = found

    if not all(state in assets for state in REQUIRED_BASE_STATES):
        return None

    meta: dict = {}
    meta_path = folder / "meta.json"
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            meta = {}

    raw_messages = meta.get("bubble_messages")
    messages = (
        [str(m) for m in raw_messages if str(m).strip()]
        if isinstance(raw_messages, list)
        else []
    )
    if not messages:
        messages = list(DEFAULT_BUBBLE_MESSAGES)

    return CharacterPack(
        pack_id=str(meta.get("id") or folder.name),
        name=str(meta.get("name") or folder.name),
        directory=folder,
        water_top_color=str(meta.get("water_top_color") or "#7CCBFF"),
        water_bottom_color=str(meta.get("water_bottom_color") or "#45A7F5"),
        water_surface_color=str(meta.get("water_surface_color") or "#BCE6FF"),
        accent_color=str(meta.get("accent_color") or "#45A7F5"),
        bubble_messages=messages,
        done_message=str(meta.get("done_message") or "목표량 달성 완료"),
        assets=assets,
    )


def discover_characters(characters_dir: Path) -> dict[str, CharacterPack]:
    """Scan subdirectories for valid character packs."""
    packs: dict[str, CharacterPack] = {}
    if not characters_dir.is_dir():
        return packs

    for child in sorted(characters_dir.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir():
            continue
        pack = load_character_pack(child)
        if pack is not None:
            packs[pack.pack_id] = pack
    return packs
