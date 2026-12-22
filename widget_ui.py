"""Frameless transparent desktop widget for sequential water tracking."""

from __future__ import annotations

import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6 import QtCore, QtGui, QtSvg, QtWidgets

from characters import CharacterPack
from tracker import WaterTracker, WidgetConfig, save_data_dir_choice

UI_FONT_FAMILY = "Apple SD Gothic Neo" if sys.platform == "darwin" else "Malgun Gothic"

WIDGET_WIDTH = 420
WIDGET_HEIGHT = 340

BUBBLE_RECT = QtCore.QRectF(14, 4, 180, 30)
CAT_RECT = QtCore.QRectF(42, 38, 124, 234)
TAIL_RECT = QtCore.QRectF(34, 232, 78, 96)
DESK_LEFT = 40.0
DESK_RIGHT = 406.0
DESK_TOP_Y = 248.0
DESK_FRONT_Y = 266.0
DESK_BOTTOM_Y = 284.0
DESK_HIT_RECT = QtCore.QRectF(34, 176, 372, 108)

STATUS_PILL_RECT = QtCore.QRectF(108, 290, 118, 24)
UNDO_BTN_RECT = QtCore.QRectF(340, 290, 26, 24)
MENU_BTN_RECT = QtCore.QRectF(372, 290, 26, 24)

OUTLINE_COLOR = QtGui.QColor("#36261E")
GLASS_OUTLINE_COLOR = QtGui.QColor(58, 68, 82, 210)
WOOD_TOP_LIGHT = QtGui.QColor("#E7A464")
WOOD_TOP_DARK = QtGui.QColor("#CC8447")
WOOD_FRONT_TOP = QtGui.QColor("#B66E36")
WOOD_FRONT_BOTTOM = QtGui.QColor("#965524")
WOOD_GRAIN_COLOR = QtGui.QColor(145, 78, 32, 65)
WOOD_HIGHLIGHT = QtGui.QColor(250, 212, 165, 160)


@dataclass
class HeartParticle:
    """Floating pink heart spawned when drinking water."""

    x: float
    y: float
    vx: float
    vy: float
    size: float
    alpha: float
    phase: float


class CharacterRenderer:
    """Renders SVG or PNG character frames cleanly at arbitrary DPI."""

    def __init__(self, pack: CharacterPack) -> None:
        self.pack = pack
        self._svg_cache: dict[str, QtSvg.QSvgRenderer] = {}
        self._pixmap_cache: dict[str, QtGui.QPixmap] = {}

    def set_pack(self, pack: CharacterPack) -> None:
        self.pack = pack
        self._svg_cache.clear()
        self._pixmap_cache.clear()

    def paint_state(self, painter: QtGui.QPainter, state: str, target_rect: QtCore.QRectF) -> None:
        asset_path: Path = self.pack.asset_for(state)
        key = str(asset_path)

        if asset_path.suffix.lower() == ".svg":
            renderer = self._svg_cache.get(key)
            if renderer is None:
                renderer = QtSvg.QSvgRenderer(key)
                self._svg_cache[key] = renderer
            if renderer.isValid():
                renderer.render(painter, target_rect)
            return

        pixmap = self._pixmap_cache.get(key)
        if pixmap is None:
            pixmap = QtGui.QPixmap(key)
            self._pixmap_cache[key] = pixmap
        if not pixmap.isNull():
            dpr = painter.device().devicePixelRatioF() if painter.device() else 1.0
            target_size = (target_rect.size() * dpr).toSize()
            scaled = pixmap.scaled(
                target_size,
                QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                QtCore.Qt.TransformationMode.SmoothTransformation,
            )
            scaled.setDevicePixelRatio(dpr)
            logical_w = scaled.width() / dpr
            logical_h = scaled.height() / dpr
            x = target_rect.x() + (target_rect.width() - logical_w) / 2.0
            y = target_rect.bottom() - logical_h
            painter.drawPixmap(QtCore.QPointF(x, y), scaled)


class WaterWidget(QtWidgets.QWidget):
    """Floating desktop widget with a wooden desk, full-body cat, and 3 glass cups."""

    def __init__(
        self,
        config: WidgetConfig,
        config_path: Path,
        tracker: WaterTracker,
        characters: dict[str, CharacterPack],
    ) -> None:
        super().__init__()
        self.config = config
        self.config_path = config_path
        self.tracker = tracker
        self.characters = characters

        pack_id = config.character if config.character in characters else next(iter(characters))
        self.pack = characters[pack_id]
        self.char_renderer = CharacterRenderer(self.pack)

        # Animation state
        self.display_ratios: list[float] = self.tracker.cup_ratios()
        self.target_ratios: list[float] = self.tracker.cup_ratios()
        self.slosh_energies: list[float] = [0.0] * len(self.display_ratios)
        self.wave_phase: float = 0.0
        self.hearts: list[HeartParticle] = []

        self.char_state: str = "done" if self.tracker.is_completed() else "idle"
        self.pose_remaining_ms: int = 0
        self.curious_timer_ms: int = 0
        self.curious_duration_ms: int = 1550
        self.curious_blend: float = 0.0

        # Speech bubble state
        self.bubble_text: str = ""
        self.bubble_opacity: float = 0.0
        self.bubble_target_opacity: float = 0.0
        self._bubble_hide_timer = QtCore.QTimer(self)
        self._bubble_hide_timer.setSingleShot(True)
        self._bubble_hide_timer.timeout.connect(self.hide_bubble)

        # Drag & hover state
        self._press_pos: QtCore.QPoint | None = None
        self._drag_offset: QtCore.QPoint | None = None
        self._was_dragged: bool = False
        self._hover_pos: QtCore.QPointF | None = None

        self._setup_window()
        self._setup_timers()
        self._setup_tray()

    def _setup_window(self) -> None:
        self.setFixedSize(WIDGET_WIDTH, WIDGET_HEIGHT)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self._apply_window_flags(initial=True)

        if self.config.window_x is not None and self.config.window_y is not None:
            saved_rect = QtCore.QRect(self.config.window_x, self.config.window_y, WIDGET_WIDTH, WIDGET_HEIGHT)
            if QtGui.QGuiApplication.screenAt(saved_rect.center()) is not None:
                self.move(self.config.window_x, self.config.window_y)
                return

        screen = QtWidgets.QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.move(
                avail.right() - WIDGET_WIDTH - 28,
                avail.bottom() - WIDGET_HEIGHT - 28,
            )

    def _apply_window_flags(self, initial: bool = False) -> None:
        flags = QtCore.Qt.WindowType.FramelessWindowHint
        if sys.platform != "darwin":
            flags |= QtCore.Qt.WindowType.Tool
        if self.config.always_on_top:
            flags |= QtCore.Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        if not initial:
            self.show()

    def _setup_timers(self) -> None:
        self._anim_timer = QtCore.QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._tick_animation)

        self._blink_timer = QtCore.QTimer(self)
        self._blink_timer.setInterval(4500)
        self._blink_timer.timeout.connect(self._trigger_blink)
        self._blink_timer.start()

        self._blink_end_timer = QtCore.QTimer(self)
        self._blink_end_timer.setSingleShot(True)
        self._blink_end_timer.timeout.connect(self._end_blink)

        self._check_timer = QtCore.QTimer(self)
        self._check_timer.setInterval(30_000)
        self._check_timer.timeout.connect(self._periodic_check)
        self._check_timer.start()

    def _setup_tray(self) -> None:
        self._tray = QtWidgets.QSystemTrayIcon(self)
        self._tray.setIcon(self._build_tray_icon())
        self._tray.setToolTip("물 마시기 위젯")
        self._tray.activated.connect(self._on_tray_activated)
        self._tray_menu = QtWidgets.QMenu(self)
        self._tray_menu.aboutToShow.connect(self._populate_tray_menu)
        self._populate_tray_menu()
        self._tray.setContextMenu(self._tray_menu)
        self._tray.show()

    def _build_tray_icon(self) -> QtGui.QIcon:
        pixmap = QtGui.QPixmap(64, 64)
        pixmap.fill(QtCore.Qt.GlobalColor.transparent)
        painter = QtGui.QPainter(pixmap)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        drop = QtGui.QPainterPath()
        drop.moveTo(32, 8)
        drop.cubicTo(48, 28, 52, 38, 52, 42)
        drop.arcTo(12, 22, 40, 34, 0, -180)
        drop.cubicTo(12, 38, 16, 28, 32, 8)
        painter.fillPath(drop, QtGui.QColor(self.pack.water_bottom_color))
        painter.setPen(QtGui.QPen(OUTLINE_COLOR, 4))
        painter.drawPath(drop)
        painter.end()
        return QtGui.QIcon(pixmap)

    def _populate_tray_menu(self) -> None:
        self._tray_menu.clear()
        self._populate_menu(self._tray_menu)

    def _on_tray_activated(self, reason: QtWidgets.QSystemTrayIcon.ActivationReason) -> None:
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger:
            self.show()
            self.raise_()

    # --- Actions ---

    def _char_display_rect(self) -> QtCore.QRectF:
        """Return character bounding rect, sizing and layering lying-down packs behind Cup 1."""
        if self.pack.pack_id == "black_cat":
            return QtCore.QRectF(42, 100, 221, 166)
        return CAT_RECT

    def _char_head_top_y(self) -> float:
        """Estimate top Y of the currently displayed character for hearts, '?', and bubble."""
        rect = self._char_display_rect()
        if self.pack.pack_id == "black_cat":
            return rect.bottom() - 138.0
        return rect.top()

    def _char_head_center_x(self) -> float:
        """Return horizontal center of the character's head."""
        rect = self._char_display_rect()
        if self.pack.pack_id == "black_cat":
            return rect.left() + 56.0
        return rect.center().x()

    def _spawn_hearts(self) -> None:
        rect = self._char_display_rect()
        head_top = self._char_head_top_y()
        if self.pack.pack_id == "black_cat":
            base_x = self._char_head_center_x() + 34.0
            base_y = head_top + 22.0
        else:
            base_x = rect.right() - 8.0
            base_y = head_top + 38.0
        self.hearts.append(
            HeartParticle(x=base_x, y=base_y, vx=0.22, vy=-1.05, size=8.5, alpha=1.0, phase=0.0)
        )
        self.hearts.append(
            HeartParticle(x=base_x + 11.0, y=base_y + 14.0, vx=0.35, vy=-0.85, size=6.2, alpha=0.92, phase=1.4)
        )

    def drink_step(self) -> None:
        changed, cup_idx = self.tracker.drink_one_step()
        if not changed or cup_idx is None:
            self._show_bubble(self.pack.done_message, duration_ms=2600)
            self.char_state = "done"
            self.update()
            return

        self._sync_targets(affected_idx=cup_idx, slosh=1.0)
        self._spawn_hearts()
        self.pose_remaining_ms = 750
        self.char_state = "drink"
        self.hide_bubble()
        self._start_animation()

    def react_curious(self) -> None:
        """Show smooth curious '?' reaction when clicking the cat directly."""
        self.curious_timer_ms = self.curious_duration_ms
        self._start_animation()

    def undo_step(self) -> None:
        changed, cup_idx = self.tracker.undo_one_step()
        if not changed or cup_idx is None:
            return
        self._sync_targets(affected_idx=cup_idx, slosh=0.55)
        self.char_state = "idle"
        self.pose_remaining_ms = 0
        self._start_animation()

    def reset_today(self) -> None:
        self.tracker.reset_today()
        self.target_ratios = self.tracker.cup_ratios()
        self.slosh_energies = [0.65] * len(self.target_ratios)
        self.hearts.clear()
        self.char_state = "idle"
        self.pose_remaining_ms = 0
        self.hide_bubble()
        self._start_animation()

    def toggle_always_on_top(self, checked: bool) -> None:
        self.config.always_on_top = checked
        self.config.save(self.config_path)
        self._apply_window_flags(initial=False)

    def toggle_reminder(self, checked: bool) -> None:
        self.config.reminder_enabled = checked
        self.config.save(self.config_path)
        if not checked:
            self.hide_bubble()
            if not self.tracker.is_completed():
                self.char_state = "idle"
                self.update()

    def select_character(self, pack_id: str) -> None:
        if pack_id not in self.characters:
            return
        self.pack = self.characters[pack_id]
        self.char_renderer.set_pack(self.pack)
        self.config.character = pack_id
        self.config.save(self.config_path)
        self._tray.setIcon(self._build_tray_icon())
        self.update()

    def preview_bubble(self) -> None:
        msg = random.choice(self.pack.bubble_messages)
        if not self.tracker.is_completed():
            self.char_state = "remind"
        self._show_bubble(msg, duration_ms=5000)

    def change_save_location(self) -> None:
        """Let the user choose a folder where config.json and state.json are stored."""
        current_dir = self.tracker.state_path.parent
        chosen = QtWidgets.QFileDialog.getExistingDirectory(
            self,
            "기록 저장 위치 선택",
            str(current_dir),
        )
        if not chosen:
            return
        new_dir = Path(chosen)
        if new_dir.resolve() == current_dir.resolve():
            return

        new_dir.mkdir(parents=True, exist_ok=True)
        save_data_dir_choice(new_dir)
        self.config_path = new_dir / "config.json"
        self.tracker.state_path = new_dir / "state.json"
        self.config.save(self.config_path)
        self.tracker.save()
        self._show_bubble("저장 위치가 변경되었습니다", duration_ms=3000)

    def open_save_folder(self) -> None:
        """Open the active data directory in the system file manager."""
        folder = self.tracker.state_path.parent
        folder.mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder)))

    def _show_bubble(self, text: str, duration_ms: int = 12000) -> None:
        self.bubble_text = text
        self.bubble_target_opacity = 1.0
        self._bubble_hide_timer.start(duration_ms)
        self._start_animation()

    def hide_bubble(self) -> None:
        self._bubble_hide_timer.stop()
        self.bubble_target_opacity = 0.0
        if self.char_state == "remind":
            self.char_state = "done" if self.tracker.is_completed() else "idle"
        self._start_animation()

    def _sync_targets(self, affected_idx: int, slosh: float) -> None:
        self.target_ratios = self.tracker.cup_ratios()
        if len(self.display_ratios) != len(self.target_ratios):
            self.display_ratios = list(self.target_ratios)
            self.slosh_energies = [0.0] * len(self.target_ratios)
        if 0 <= affected_idx < len(self.slosh_energies):
            self.slosh_energies[affected_idx] = max(self.slosh_energies[affected_idx], slosh)

    def _start_animation(self) -> None:
        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self.update()

    def _tick_animation(self) -> None:
        still_active = False
        self.wave_phase += 0.24

        for i in range(len(self.display_ratios)):
            diff = self.target_ratios[i] - self.display_ratios[i]
            if abs(diff) > 0.0015:
                self.display_ratios[i] += diff * 0.16
                still_active = True
            else:
                self.display_ratios[i] = self.target_ratios[i]

            if self.slosh_energies[i] > 0.004:
                self.slosh_energies[i] *= 0.93
                still_active = True
            else:
                self.slosh_energies[i] = 0.0

        # Update floating pink heart particles
        next_hearts: list[HeartParticle] = []
        for h in self.hearts:
            h.phase += 0.14
            h.x += h.vx + math.sin(h.phase) * 0.28
            h.y += h.vy
            h.alpha -= 0.017
            if h.alpha > 0.02:
                next_hearts.append(h)
                still_active = True
        self.hearts = next_hearts

        if self.pose_remaining_ms > 0:
            self.pose_remaining_ms -= 16
            still_active = True
            if self.pose_remaining_ms <= 0:
                was_drink = self.char_state == "drink"
                self.pose_remaining_ms = 0
                self.char_state = "done" if self.tracker.is_completed() else "idle"
                if was_drink and self.tracker.is_completed():
                    self._show_bubble(self.pack.done_message, duration_ms=3200)

        if self.curious_timer_ms > 0:
            self.curious_timer_ms = max(0, self.curious_timer_ms - 16)
            target_blend = 1.0 if self.curious_timer_ms > 160 else 0.0
            self.curious_blend += (target_blend - self.curious_blend) * 0.24
            still_active = True
        elif self.curious_blend > 0.005:
            self.curious_blend *= 0.78
            still_active = True
        else:
            self.curious_blend = 0.0

        bubble_diff = self.bubble_target_opacity - self.bubble_opacity
        if abs(bubble_diff) > 0.01:
            self.bubble_opacity += bubble_diff * 0.2
            still_active = True
        else:
            self.bubble_opacity = self.bubble_target_opacity

        self.update()
        if not still_active:
            self._anim_timer.stop()

    def _trigger_blink(self) -> None:
        if self.char_state == "idle":
            self.char_state = "blink"
            self.update()
            self._blink_end_timer.start(160)

    def _end_blink(self) -> None:
        if self.char_state == "blink":
            self.char_state = "done" if self.tracker.is_completed() else "idle"
            self.update()

    def _periodic_check(self) -> None:
        if self.tracker.ensure_today():
            self.target_ratios = self.tracker.cup_ratios()
            self.slosh_energies = [0.5] * len(self.target_ratios)
            self.char_state = "idle"
            self.hide_bubble()
            self._start_animation()
            return

        if (
            self.config.reminder_enabled
            and not self.tracker.is_completed()
            and self.bubble_target_opacity == 0.0
            and self.tracker.minutes_since_last_action() >= self.config.reminder_minutes
        ):
            self.char_state = "remind"
            self._show_bubble(random.choice(self.pack.bubble_messages), duration_ms=14000)

    # --- Context Menu ---

    def _build_context_menu(self) -> QtWidgets.QMenu:
        menu = QtWidgets.QMenu(self)
        self._populate_menu(menu)
        return menu

    def _populate_menu(self, menu: QtWidgets.QMenu) -> None:
        undo_action = menu.addAction("한 단계 되돌리기")
        undo_action.setEnabled(self.tracker.remaining_steps() < self.tracker.total_steps())
        undo_action.triggered.connect(self.undo_step)

        reset_action = menu.addAction("오늘 기록 초기화")
        reset_action.triggered.connect(self.reset_today)

        menu.addSeparator()

        top_action = menu.addAction("항상 위에 고정")
        top_action.setCheckable(True)
        top_action.setChecked(self.config.always_on_top)
        top_action.triggered.connect(self.toggle_always_on_top)

        remind_action = menu.addAction("알림 말풍선 사용")
        remind_action.setCheckable(True)
        remind_action.setChecked(self.config.reminder_enabled)
        remind_action.triggered.connect(self.toggle_reminder)

        preview_action = menu.addAction("말풍선 미리보기")
        preview_action.triggered.connect(self.preview_bubble)

        menu.addSeparator()

        char_menu = menu.addMenu("캐릭터 선택")
        for pack_id, pack in self.characters.items():
            act = char_menu.addAction(pack.name)
            act.setCheckable(True)
            act.setChecked(pack_id == self.pack.pack_id)
            act.triggered.connect(lambda _checked=False, pid=pack_id: self.select_character(pid))

        menu.addSeparator()

        change_dir_action = menu.addAction("저장 위치 변경...")
        change_dir_action.triggered.connect(self.change_save_location)

        open_dir_action = menu.addAction("저장 폴더 열기")
        open_dir_action.triggered.connect(self.open_save_folder)

        menu.addSeparator()

        exit_action = menu.addAction("종료")
        exit_action.triggered.connect(self._quit_app)

    def _quit_app(self) -> None:
        self._tray.hide()
        QtWidgets.QApplication.quit()

    # --- Mouse Events ---

    def leaveEvent(self, event: QtCore.QEvent) -> None:
        self._hover_pos = None
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._drag_offset = self._press_pos - self.frameGeometry().topLeft()
            self._was_dragged = False
            event.accept()
            return
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            menu = self._build_context_menu()
            menu.exec(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        self._hover_pos = event.position()
        if (
            event.buttons() & QtCore.Qt.MouseButton.LeftButton
            and self._press_pos is not None
            and self._drag_offset is not None
        ):
            current = event.globalPosition().toPoint()
            if (current - self._press_pos).manhattanLength() > 5:
                self._was_dragged = True
                self.move(current - self._drag_offset)
        else:
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            if self._was_dragged:
                pos = self.pos()
                self.config.window_x = pos.x()
                self.config.window_y = pos.y()
                self.config.save(self.config_path)
            else:
                local_pos = event.position()
                if UNDO_BTN_RECT.contains(local_pos):
                    self.undo_step()
                elif MENU_BTN_RECT.contains(local_pos):
                    menu = self._build_context_menu()
                    menu.exec(event.globalPosition().toPoint())
                elif BUBBLE_RECT.contains(local_pos) and self.bubble_opacity > 0.1:
                    self.hide_bubble()
                elif any(self._cup_geometry(i).contains(local_pos) for i in range(len(self.display_ratios))):
                    self.drink_step()
                elif self._char_display_rect().contains(local_pos):
                    self.react_curious()
                elif DESK_HIT_RECT.contains(local_pos):
                    self.drink_step()

            self._press_pos = None
            self._drag_offset = None
            self._was_dragged = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # --- Painting ---

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)

        self._paint_wooden_desk(painter)
        if self.pack.pack_id == "cat":
            self._paint_hanging_left_tail(painter)
        self._paint_character(painter)
        if self.curious_blend > 0.01 or self.curious_timer_ms > 0:
            self._paint_curious_mark(painter)
        self._paint_cups(painter)
        self._paint_hearts(painter)
        self._paint_under_desk_bar(painter)
        if self.bubble_opacity > 0.01 and self.bubble_text:
            self._paint_bubble(painter)

        painter.end()

    def _paint_wooden_desk(self, painter: QtGui.QPainter) -> None:
        # Drop shadow beneath wooden shelf
        shadow = QtGui.QPainterPath()
        shadow.addRoundedRect(QtCore.QRectF(DESK_LEFT + 2, DESK_BOTTOM_Y - 2, DESK_RIGHT - DESK_LEFT - 4, 9), 5, 5)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(20, 16, 12, 55))
        painter.drawPath(shadow)

        # Top surface trapezoid
        top_poly = QtGui.QPolygonF([
            QtCore.QPointF(DESK_LEFT + 12, DESK_TOP_Y),
            QtCore.QPointF(DESK_RIGHT - 12, DESK_TOP_Y),
            QtCore.QPointF(DESK_RIGHT, DESK_FRONT_Y),
            QtCore.QPointF(DESK_LEFT, DESK_FRONT_Y),
        ])
        top_grad = QtGui.QLinearGradient(0, DESK_TOP_Y, 0, DESK_FRONT_Y)
        top_grad.setColorAt(0.0, WOOD_TOP_DARK)
        top_grad.setColorAt(1.0, WOOD_TOP_LIGHT)
        painter.setBrush(top_grad)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.drawPolygon(top_poly)

        # Subtle painted wood grain lines on top surface
        painter.save()
        top_clip = QtGui.QPainterPath()
        top_clip.addPolygon(top_poly)
        painter.setClipPath(top_clip)
        painter.setPen(QtGui.QPen(WOOD_GRAIN_COLOR, 1.4, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
        painter.drawLine(QtCore.QPointF(DESK_LEFT + 26, DESK_TOP_Y + 5), QtCore.QPointF(DESK_LEFT + 112, DESK_TOP_Y + 5))
        painter.drawLine(QtCore.QPointF(DESK_LEFT + 145, DESK_TOP_Y + 9), QtCore.QPointF(DESK_RIGHT - 36, DESK_TOP_Y + 9))
        painter.drawLine(QtCore.QPointF(DESK_LEFT + 32, DESK_TOP_Y + 13), QtCore.QPointF(DESK_LEFT + 210, DESK_TOP_Y + 13))
        painter.restore()

        # Front vertical thickness face
        front_path = QtGui.QPainterPath()
        front_path.moveTo(DESK_LEFT, DESK_FRONT_Y)
        front_path.lineTo(DESK_RIGHT, DESK_FRONT_Y)
        front_path.lineTo(DESK_RIGHT, DESK_BOTTOM_Y - 5)
        front_path.quadTo(DESK_RIGHT, DESK_BOTTOM_Y, DESK_RIGHT - 5, DESK_BOTTOM_Y)
        front_path.lineTo(DESK_LEFT + 5, DESK_BOTTOM_Y)
        front_path.quadTo(DESK_LEFT, DESK_BOTTOM_Y, DESK_LEFT, DESK_BOTTOM_Y - 5)
        front_path.closeSubpath()

        front_grad = QtGui.QLinearGradient(0, DESK_FRONT_Y, 0, DESK_BOTTOM_Y)
        front_grad.setColorAt(0.0, WOOD_FRONT_TOP)
        front_grad.setColorAt(1.0, WOOD_FRONT_BOTTOM)
        painter.setBrush(front_grad)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.drawPath(front_path)

        # Warm bevel highlight along front top edge
        painter.setPen(QtGui.QPen(WOOD_HIGHLIGHT, 1.8, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
        painter.drawLine(QtCore.QPointF(DESK_LEFT + 3, DESK_FRONT_Y), QtCore.QPointF(DESK_RIGHT - 3, DESK_FRONT_Y))

        # Outer stylized outline around entire shelf
        shelf_outline = QtGui.QPainterPath()
        shelf_outline.moveTo(DESK_LEFT + 12, DESK_TOP_Y)
        shelf_outline.lineTo(DESK_RIGHT - 12, DESK_TOP_Y)
        shelf_outline.lineTo(DESK_RIGHT, DESK_FRONT_Y)
        shelf_outline.lineTo(DESK_RIGHT, DESK_BOTTOM_Y - 5)
        shelf_outline.quadTo(DESK_RIGHT, DESK_BOTTOM_Y, DESK_RIGHT - 5, DESK_BOTTOM_Y)
        shelf_outline.lineTo(DESK_LEFT + 5, DESK_BOTTOM_Y)
        shelf_outline.quadTo(DESK_LEFT, DESK_BOTTOM_Y, DESK_LEFT, DESK_BOTTOM_Y - 5)
        shelf_outline.lineTo(DESK_LEFT, DESK_FRONT_Y)
        shelf_outline.closeSubpath()

        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        painter.setPen(QtGui.QPen(OUTLINE_COLOR, 2.2, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(shelf_outline)

        # Contact shadow under cat
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(82, 46, 18, 60))
        if self.pack.pack_id == "black_cat":
            painter.drawEllipse(QtCore.QRectF(52, DESK_TOP_Y + 8, 188, 11))
        else:
            painter.drawEllipse(QtCore.QRectF(48, DESK_TOP_Y + 13, 98, 9))

    def _paint_hanging_left_tail(self, painter: QtGui.QPainter) -> None:
        """Draw the extracted painted calico tail draping off the left desk edge."""
        tail_path = self.pack.directory / "tail.png"
        if not tail_path.is_file():
            return
        pix = QtGui.QPixmap(str(tail_path))
        if pix.isNull():
            return
        painter.drawPixmap(TAIL_RECT.toRect(), pix)

    def _paint_character(self, painter: QtGui.QPainter) -> None:
        # Subtle upward bounce when curious reaction starts
        bounce_y = 0.0
        if self.curious_timer_ms > 0:
            elapsed = self.curious_duration_ms - self.curious_timer_ms
            if elapsed < 260:
                bounce_y = -3.0 * math.sin(math.pi * (elapsed / 260.0))

        rect = self._char_display_rect().translated(0.0, bounce_y)
        if self.curious_blend <= 0.01:
            self.char_renderer.paint_state(painter, self.char_state, rect)
            return
        if self.curious_blend >= 0.99:
            self.char_renderer.paint_state(painter, "curious", rect)
            return

        painter.save()
        painter.setOpacity(1.0 - self.curious_blend)
        self.char_renderer.paint_state(painter, self.char_state, rect)
        painter.setOpacity(self.curious_blend)
        self.char_renderer.paint_state(painter, "curious", rect)
        painter.restore()

    def _paint_curious_mark(self, painter: QtGui.QPainter) -> None:
        """Draw a smoothly animated '?' mark next to the tilted cat's head."""
        elapsed = self.curious_duration_ms - self.curious_timer_ms if self.curious_timer_ms > 0 else self.curious_duration_ms
        t = max(0.0, min(1.0, elapsed / 320.0))
        # Gentle pop scale (0.55 -> 1.08 -> 1.0)
        pop = 0.55 + 0.45 * (1.0 - (1.0 - t) ** 3) + 0.08 * math.sin(math.pi * t)
        float_y = -7.0 * max(0.0, min(1.0, elapsed / float(self.curious_duration_ms)))

        q_font = QtGui.QFont(UI_FONT_FAMILY, 18)
        q_font.setBold(True)
        path = QtGui.QPainterPath()
        path.addText(QtCore.QPointF(0, 0), q_font, "?")
        bounds = path.boundingRect()
        path.translate(-bounds.center())

        painter.save()
        painter.setOpacity(max(0.0, min(1.0, self.curious_blend)))
        char_rect = self._char_display_rect()
        if self.pack.pack_id == "black_cat":
            anchor_x = self._char_head_center_x() - 42.0
            anchor_y = self._char_head_top_y() + 18.0 + float_y
        else:
            anchor_x = char_rect.right() - 8.0
            anchor_y = self._char_head_top_y() + 26.0 + float_y
        painter.translate(anchor_x, anchor_y)
        painter.scale(pop, pop)

        painter.setPen(QtGui.QPen(OUTLINE_COLOR, 3.8, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(QtGui.QColor("#FFFDF9"))
        painter.drawPath(path)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.drawPath(path)
        painter.restore()

    def _paint_hearts(self, painter: QtGui.QPainter) -> None:
        for h in self.hearts:
            painter.save()
            painter.setOpacity(h.alpha)
            painter.translate(h.x, h.y)

            s = h.size
            heart = QtGui.QPainterPath()
            heart.moveTo(0, s * 0.35)
            heart.cubicTo(-s * 0.1, -s * 0.25, -s * 0.95, -s * 0.25, -s * 0.95, s * 0.35)
            heart.cubicTo(-s * 0.95, s * 0.8, -s * 0.35, s * 1.15, 0, s * 1.45)
            heart.cubicTo(s * 0.35, s * 1.15, s * 0.95, s * 0.8, s * 0.95, s * 0.35)
            heart.cubicTo(s * 0.95, -s * 0.25, s * 0.1, -s * 0.25, 0, s * 0.35)
            heart.closeSubpath()

            painter.setBrush(QtGui.QColor("#FF7CA8"))
            painter.setPen(QtGui.QPen(OUTLINE_COLOR, 1.4, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(heart)

            # Tiny glossy highlight dot
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor("#FFD2E2"))
            painter.drawEllipse(QtCore.QPointF(-s * 0.42, s * 0.25), s * 0.16, s * 0.16)
            painter.restore()

    def _cup_geometry(self, idx: int) -> QtCore.QRectF:
        count = len(self.display_ratios)
        cup_w = 50.0
        cup_h = 66.0
        gap = 18.0 if count <= 3 else 10.0
        total_w = count * cup_w + (count - 1) * gap
        start_x = 184.0 + (206.0 - total_w) / 2.0
        top_y = DESK_TOP_Y - cup_h + 12.0
        return QtCore.QRectF(start_x + idx * (cup_w + gap), top_y, cup_w, cup_h)

    @staticmethod
    def _cup_body_path(rect: QtCore.QRectF, inset: float = 0.0) -> QtGui.QPainterPath:
        top_half = rect.width() / 2.0 - inset
        bot_half = rect.width() * 0.37 - inset
        cx = rect.center().x()
        y_top = rect.top() + 6.0 + inset * 0.6
        y_bot = rect.bottom() - 4.0 - inset * 0.7

        path = QtGui.QPainterPath()
        path.moveTo(cx - top_half, y_top)
        path.lineTo(cx + top_half, y_top)
        path.lineTo(cx + bot_half, y_bot)
        path.quadTo(cx, rect.bottom() + 2.0 - inset * 0.7, cx - bot_half, y_bot)
        path.closeSubpath()
        return path

    def _paint_cups(self, painter: QtGui.QPainter) -> None:
        active_idx = self.tracker.active_cup_index()
        top_color = QtGui.QColor(self.pack.water_top_color)
        bottom_color = QtGui.QColor(self.pack.water_bottom_color)
        surface_color = QtGui.QColor(self.pack.water_surface_color)
        accent_color = QtGui.QColor(self.pack.accent_color)

        for idx, ratio in enumerate(self.display_ratios):
            rect = self._cup_geometry(idx)
            cx = rect.center().x()
            is_active = idx == active_idx
            is_empty = self.target_ratios[idx] == 0 and ratio <= 0.01

            # Contact shadow on wooden desk under each cup
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(82, 46, 18, 55))
            painter.drawEllipse(QtCore.QRectF(cx - 21, rect.bottom() - 4, 42, 7))

            outer_path = self._cup_body_path(rect, inset=0.0)
            inner_path = self._cup_body_path(rect, inset=2.6)

            # Translucent glass body backdrop
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(228, 240, 250, 95) if is_empty else QtGui.QColor(235, 247, 255, 130))
            painter.drawPath(outer_path)

            # Back oval rim
            rim_rect = QtCore.QRectF(rect.left(), rect.top(), rect.width(), 12.0)
            painter.setPen(QtGui.QPen(GLASS_OUTLINE_COLOR, 1.5))
            painter.setBrush(QtGui.QColor(245, 250, 255, 75))
            painter.drawEllipse(rim_rect)

            # Thick glass base puck
            base_ellipse = QtCore.QRectF(cx - rect.width() * 0.35, rect.bottom() - 9.0, rect.width() * 0.70, 8.5)
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(200, 222, 240, 120))
            painter.drawEllipse(base_ellipse)

            # 60fps 3D perspective animated sky-blue water
            if ratio > 0.005:
                painter.save()
                painter.setClipPath(inner_path)

                y_full = rect.top() + 13.0
                y_empty = rect.bottom() - 6.5
                water_y = y_empty - (y_empty - y_full) * ratio

                t = (water_y - (rect.top() + 6.0)) / max(1.0, (rect.bottom() - 4.0) - (rect.top() + 6.0))
                t = max(0.0, min(1.0, t))
                half_w = (rect.width() / 2.0 - 2.6) * (1.0 - t) + (rect.width() * 0.37 - 2.6) * t

                amp = 0.8 + self.slosh_energies[idx] * 3.8
                phase = self.wave_phase + idx * 1.4

                wave_path = QtGui.QPainterPath()
                left_x = cx - half_w - 2.0
                right_x = cx + half_w + 2.0
                x = left_x
                wave_path.moveTo(x, water_y + math.sin(x * 0.14 + phase) * amp)
                while x < right_x:
                    x = min(x + 2.5, right_x)
                    wave_path.lineTo(x, water_y + math.sin(x * 0.14 + phase) * amp)
                wave_path.lineTo(right_x, rect.bottom() + 4.0)
                wave_path.lineTo(left_x, rect.bottom() + 4.0)
                wave_path.closeSubpath()

                grad = QtGui.QLinearGradient(0, water_y, 0, rect.bottom())
                grad.setColorAt(0.0, top_color)
                grad.setColorAt(1.0, bottom_color)
                painter.fillPath(wave_path, grad)

                # 3D elliptical water meniscus surface
                tilt = math.sin(phase) * amp * 0.45
                meniscus_rect = QtCore.QRectF(cx - half_w, water_y - 4.2 + tilt * 0.25, half_w * 2.0, 8.4)
                meniscus_grad = QtGui.QLinearGradient(0, meniscus_rect.top(), 0, meniscus_rect.bottom())
                meniscus_grad.setColorAt(0.0, QtGui.QColor("#B6EBFF"))
                meniscus_grad.setColorAt(1.0, top_color)
                painter.setBrush(meniscus_grad)
                painter.setPen(QtGui.QPen(surface_color, 1.4))
                painter.drawEllipse(meniscus_rect)
                painter.restore()

            # Front glossy specular glass highlights
            painter.save()
            painter.setClipPath(outer_path)
            shine_grad = QtGui.QLinearGradient(rect.left(), 0, rect.right(), 0)
            shine_grad.setColorAt(0.0, QtGui.QColor(255, 255, 255, 10))
            shine_grad.setColorAt(0.16, QtGui.QColor(255, 255, 255, 145))
            shine_grad.setColorAt(0.28, QtGui.QColor(255, 255, 255, 35))
            shine_grad.setColorAt(0.86, QtGui.QColor(255, 255, 255, 15))
            shine_grad.setColorAt(0.94, QtGui.QColor(255, 255, 255, 90))
            shine_grad.setColorAt(1.0, QtGui.QColor(255, 255, 255, 0))
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(shine_grad)
            painter.drawPath(outer_path)
            painter.restore()

            # Crisp Cup B outer bevel & rim (U-shaped side/bottom wall + oval rim)
            u_wall = QtGui.QPainterPath()
            top_half = rect.width() / 2.0
            bot_half = rect.width() * 0.37
            y_top = rect.top() + 6.0
            y_bot = rect.bottom() - 4.0
            u_wall.moveTo(cx - top_half, y_top)
            u_wall.lineTo(cx - bot_half, y_bot)
            u_wall.quadTo(cx, rect.bottom() + 2.0, cx + bot_half, y_bot)
            u_wall.lineTo(cx + top_half, y_top)

            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.setPen(QtGui.QPen(GLASS_OUTLINE_COLOR, 2.0 if is_active else 1.7, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(u_wall)
            painter.drawEllipse(rim_rect)

            # Beveled white rim highlight
            painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 210), 1.5))
            painter.drawEllipse(rim_rect.adjusted(1.0, 1.0, -1.0, -1.0))

            # Completed subtle check mark in empty glass
            if is_empty:
                cy = rect.center().y() + 4.0
                check = QtGui.QPainterPath()
                check.moveTo(cx - 6, cy)
                check.lineTo(cx - 1.5, cy + 4.5)
                check.lineTo(cx + 7, cy - 5.5)
                painter.setPen(QtGui.QPen(accent_color, 2.3, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
                painter.drawPath(check)

            # Active cup indicator dot on the desk front edge
            if is_active:
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(accent_color)
                painter.drawEllipse(QtCore.QPointF(cx, DESK_FRONT_Y + 9.0), 3.2, 3.2)

    def _paint_under_desk_bar(self, painter: QtGui.QPainter) -> None:
        remaining_ml = self.tracker.remaining_ml()
        label = "오늘 목표 달성" if remaining_ml == 0 else f"남은 물 {remaining_ml:,} ml"

        painter.setPen(QtGui.QPen(OUTLINE_COLOR, 1.4))
        painter.setBrush(QtGui.QColor(255, 253, 249, 228))
        painter.drawRoundedRect(STATUS_PILL_RECT, 11, 11)

        font = QtGui.QFont(UI_FONT_FAMILY, 8)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(self.pack.accent_color) if remaining_ml == 0 else OUTLINE_COLOR)
        painter.drawText(STATUS_PILL_RECT, QtCore.Qt.AlignmentFlag.AlignCenter, label)

        self._paint_desk_icon_button(painter, UNDO_BTN_RECT, "undo")
        self._paint_desk_icon_button(painter, MENU_BTN_RECT, "menu")

        email_font = QtGui.QFont(UI_FONT_FAMILY, 6.5)
        painter.setFont(email_font)
        painter.setPen(QtGui.QColor(154, 150, 145, 220))
        email_rect = QtCore.QRectF(
            STATUS_PILL_RECT.right() + 4.0,
            STATUS_PILL_RECT.top(),
            UNDO_BTN_RECT.left() - STATUS_PILL_RECT.right() - 8.0,
            STATUS_PILL_RECT.height(),
        )
        painter.drawText(
            email_rect,
            QtCore.Qt.AlignmentFlag.AlignCenter,
            "hanjgyu@naver.com",
        )

    def _paint_desk_icon_button(self, painter: QtGui.QPainter, rect: QtCore.QRectF, kind: str) -> None:
        hovered = self._hover_pos is not None and rect.contains(self._hover_pos)
        painter.setPen(QtGui.QPen(OUTLINE_COLOR, 1.4))
        painter.setBrush(QtGui.QColor(255, 245, 232, 245) if hovered else QtGui.QColor(255, 253, 249, 228))
        painter.drawRoundedRect(rect, 11, 11)

        cx = rect.center().x()
        cy = rect.center().y()
        if kind == "undo":
            pen = QtGui.QPen(OUTLINE_COLOR, 1.8, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            arc_rect = QtCore.QRectF(cx - 5.0, cy - 4.5, 10.0, 9.0)
            painter.drawArc(arc_rect, 20 * 16, -240 * 16)
            painter.drawLine(QtCore.QPointF(cx - 5.0, cy - 1.5), QtCore.QPointF(cx - 7.5, cy - 4.2))
            painter.drawLine(QtCore.QPointF(cx - 5.0, cy - 1.5), QtCore.QPointF(cx - 1.8, cy - 3.3))
        else:
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(OUTLINE_COLOR)
            for dx in (-4.5, 0.0, 4.5):
                painter.drawEllipse(QtCore.QPointF(cx + dx, cy), 1.5, 1.5)

    def _paint_bubble(self, painter: QtGui.QPainter) -> None:
        painter.save()
        painter.setOpacity(self.bubble_opacity)

        y_offset = (1.0 - self.bubble_opacity) * 6.0
        char_rect = self._char_display_rect()
        bubble_bottom = max(34.0, self._char_head_top_y() - 12.0)
        rect = QtCore.QRectF(BUBBLE_RECT.left(), bubble_bottom - BUBBLE_RECT.height(), BUBBLE_RECT.width(), BUBBLE_RECT.height()).translated(0, y_offset)

        tail_x = self._char_head_center_x()
        tail_y = rect.bottom()

        bubble_path = QtGui.QPainterPath()
        bubble_path.addRoundedRect(rect, 13, 13)

        tail_path = QtGui.QPainterPath()
        tail_path.moveTo(tail_x - 5.5, tail_y - 1)
        tail_path.lineTo(tail_x, tail_y + 6.5)
        tail_path.lineTo(tail_x + 5.5, tail_y - 1)

        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(255, 253, 249, 248))
        painter.drawPath(bubble_path)
        painter.drawPath(tail_path)

        painter.setPen(QtGui.QPen(OUTLINE_COLOR, 2.0, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 13, 13)

        painter.setPen(QtGui.QPen(QtGui.QColor(255, 253, 249), 2.8))
        painter.drawLine(QtCore.QPointF(tail_x - 4.0, tail_y), QtCore.QPointF(tail_x + 4.0, tail_y))
        painter.setPen(QtGui.QPen(OUTLINE_COLOR, 2.0, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
        painter.drawLine(QtCore.QPointF(tail_x - 5.0, tail_y), QtCore.QPointF(tail_x, tail_y + 6.5))
        painter.drawLine(QtCore.QPointF(tail_x + 5.0, tail_y), QtCore.QPointF(tail_x, tail_y + 6.5))

        font = QtGui.QFont(UI_FONT_FAMILY, 8)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(OUTLINE_COLOR)
        painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, self.bubble_text)
        painter.restore()
