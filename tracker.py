"""Daily sequential cup water tracker and persistent configuration."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path


def get_bundle_dir() -> Path:
    """Return the read-only resource directory (supports PyInstaller onefile)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent


def get_bootstrap_dir() -> Path:
    """Return the directory where the data-location pointer is stored."""
    if getattr(sys, "frozen", False):
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / "WaterWidget"
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home()
        return base / "WaterWidget"
    return Path(__file__).resolve().parent


def resolve_data_dir(bootstrap_dir: Path | None = None) -> Path:
    """Resolve the active directory for config.json and state.json."""
    boot_dir = bootstrap_dir or get_bootstrap_dir()
    pointer = boot_dir / "location.json"
    if pointer.is_file():
        try:
            raw = json.loads(pointer.read_text(encoding="utf-8"))
            custom = raw.get("data_dir")
            if isinstance(custom, str) and custom.strip():
                return Path(custom)
        except (OSError, json.JSONDecodeError):
            pass
    return boot_dir


def save_data_dir_choice(data_dir: Path, bootstrap_dir: Path | None = None) -> None:
    """Persist the user's chosen save directory in location.json."""
    boot_dir = bootstrap_dir or get_bootstrap_dir()
    boot_dir.mkdir(parents=True, exist_ok=True)
    pointer = boot_dir / "location.json"
    pointer.write_text(
        json.dumps({"data_dir": str(data_dir)}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


@dataclass
class WidgetConfig:
    """User-configurable settings stored in config.json."""

    character: str = "cat"
    cups_count: int = 3
    steps_per_cup: int = 4
    ml_per_step: int = 150
    always_on_top: bool = True
    reminder_enabled: bool = True
    reminder_minutes: int = 45
    window_x: int | None = None
    window_y: int | None = None

    def normalized(self) -> WidgetConfig:
        """Clamp numeric fields to safe bounds."""
        return WidgetConfig(
            character=str(self.character or "cat"),
            cups_count=max(1, min(5, int(self.cups_count))),
            steps_per_cup=max(1, min(10, int(self.steps_per_cup))),
            ml_per_step=max(10, min(1000, int(self.ml_per_step))),
            always_on_top=bool(self.always_on_top),
            reminder_enabled=bool(self.reminder_enabled),
            reminder_minutes=max(1, min(360, int(self.reminder_minutes))),
            window_x=int(self.window_x) if self.window_x is not None else None,
            window_y=int(self.window_y) if self.window_y is not None else None,
        )

    @classmethod
    def load(cls, path: Path) -> WidgetConfig:
        """Load configuration from JSON, falling back to defaults on missing/invalid fields."""
        if not path.exists():
            cfg = cls()
            cfg.save(path)
            return cfg
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()

        defaults = asdict(cls())
        merged = {key: raw.get(key, default) for key, default in defaults.items()}
        return cls(**merged).normalized()

    def save(self, path: Path) -> None:
        """Persist configuration to JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(asdict(self.normalized()), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


class WaterTracker:
    """Tracks sequential cup consumption with daily automatic reset."""

    def __init__(self, config: WidgetConfig, state_path: Path) -> None:
        self.config = config
        self.state_path = state_path
        self.current_date: str = self._today_str()
        self.cups: list[int] = self._full_cups()
        self.last_action_time: datetime | None = None
        self.load()

    @staticmethod
    def _today_str() -> str:
        return date.today().isoformat()

    def _full_cups(self) -> list[int]:
        return [self.config.steps_per_cup] * self.config.cups_count

    def load(self) -> None:
        """Load saved daily state, resetting if the date changed or schema mismatches."""
        today = self._today_str()
        if not self.state_path.exists():
            self.current_date = today
            self.cups = self._full_cups()
            self.last_action_time = datetime.now()
            self.save()
            return

        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self.reset_today()
            return

        saved_date = str(raw.get("date", ""))
        saved_cups = raw.get("cups")
        valid_shape = (
            isinstance(saved_cups, list)
            and len(saved_cups) == self.config.cups_count
            and all(isinstance(v, int) and 0 <= v <= self.config.steps_per_cup for v in saved_cups)
        )

        if saved_date != today or not valid_shape:
            self.current_date = today
            self.cups = self._full_cups()
            self.last_action_time = datetime.now()
            self.save()
            return

        self.current_date = saved_date
        self.cups = list(saved_cups)
        last_iso = raw.get("last_action_time")
        if isinstance(last_iso, str):
            try:
                self.last_action_time = datetime.fromisoformat(last_iso)
            except ValueError:
                self.last_action_time = datetime.now()
        else:
            self.last_action_time = datetime.now()

    def save(self) -> None:
        """Write current daily state to disk."""
        payload = {
            "date": self.current_date,
            "cups": self.cups,
            "last_action_time": (
                self.last_action_time.isoformat()
                if self.last_action_time is not None
                else datetime.now().isoformat()
            ),
        }
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def ensure_today(self, today_str: str | None = None) -> bool:
        """Reset cups when a new calendar day starts. Returns True if reset occurred."""
        target = today_str or self._today_str()
        if self.current_date != target:
            self.current_date = target
            self.cups = self._full_cups()
            self.last_action_time = datetime.now()
            self.save()
            return True
        return False

    def active_cup_index(self) -> int | None:
        """Return the index of the leftmost cup that still contains water."""
        for idx, remaining in enumerate(self.cups):
            if remaining > 0:
                return idx
        return None

    def drink_one_step(self, now: datetime | None = None) -> tuple[bool, int | None]:
        """Decrease the active cup by one step. Returns (changed, affected_cup_index)."""
        self.ensure_today()
        idx = self.active_cup_index()
        if idx is None:
            return False, None

        self.cups[idx] -= 1
        self.last_action_time = now or datetime.now()
        self.save()
        return True, idx

    def undo_one_step(self, now: datetime | None = None) -> tuple[bool, int | None]:
        """Restore one step on the rightmost drained cup. Returns (changed, affected_cup_index)."""
        self.ensure_today()
        for idx in range(len(self.cups) - 1, -1, -1):
            if self.cups[idx] < self.config.steps_per_cup:
                self.cups[idx] += 1
                self.last_action_time = now or datetime.now()
                self.save()
                return True, idx
        return False, None

    def reset_today(self, now: datetime | None = None) -> None:
        """Refill all cups for today."""
        self.current_date = self._today_str()
        self.cups = self._full_cups()
        self.last_action_time = now or datetime.now()
        self.save()

    def total_steps(self) -> int:
        return self.config.cups_count * self.config.steps_per_cup

    def remaining_steps(self) -> int:
        return sum(self.cups)

    def total_ml(self) -> int:
        return self.total_steps() * self.config.ml_per_step

    def remaining_ml(self) -> int:
        return self.remaining_steps() * self.config.ml_per_step

    def is_completed(self) -> bool:
        return self.remaining_steps() == 0

    def cup_ratios(self) -> list[float]:
        """Return fill ratio (0.0 to 1.0) for each cup."""
        denom = float(self.config.steps_per_cup)
        return [value / denom for value in self.cups]

    def minutes_since_last_action(self, now: datetime | None = None) -> float:
        """Return elapsed minutes since the last recorded drink or reset."""
        if self.last_action_time is None:
            return 0.0
        current = now or datetime.now()
        delta = current - self.last_action_time
        return max(0.0, delta.total_seconds() / 60.0)
