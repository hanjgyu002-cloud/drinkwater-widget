"""Entry point for the desktop water tracker widget."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6 import QtWidgets

from characters import discover_characters
from tracker import (
    WaterTracker,
    WidgetConfig,
    get_bundle_dir,
    resolve_data_dir,
)
from widget_ui import WaterWidget


def main() -> int:
    bundle_dir = get_bundle_dir()
    data_dir = resolve_data_dir()
    config_path = data_dir / "config.json"
    state_path = data_dir / "state.json"

    characters = discover_characters(bundle_dir / "characters")
    if getattr(sys, "frozen", False):
        external_chars = Path(sys.executable).resolve().parent / "characters"
        characters.update(discover_characters(external_chars))

    if not characters:
        raise RuntimeError(f"No valid character packs found in {bundle_dir / 'characters'}")

    config = WidgetConfig.load(config_path)
    tracker = WaterTracker(config=config, state_path=state_path)

    app = QtWidgets.QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    widget = WaterWidget(
        config=config,
        config_path=config_path,
        tracker=tracker,
        characters=characters,
    )
    widget.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
