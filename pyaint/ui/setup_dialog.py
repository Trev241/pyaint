"""Setup dialog: teach Pyaint where the target app's tools are.

Reuses the shared :class:`~pyaint.profile.Profile` so there is nothing to merge
back. Click capture is handled by :mod:`pyaint.ui.capture`.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pyaint.i18n import tr
from pyaint.log import log
from pyaint.palette import Palette
from pyaint.ui.capture import pick_points
from pyaint.ui.previews import (
    delete_preview,
    load_palette_raw,
    load_preview_pixmap,
    save_palette_raw,
    store_box_preview,
)
from pyaint.ui.widgets import CheckBox, ImagePreview, pil_to_qpixmap

_FRIENDLY = {
    "Palette": "Palette",
    "Canvas": "Canvas",
    "Paint Bucket": "Paint bucket",
    "Pencil": "Pencil",
    "New Layer": "New layer",
    "Color Button": "Color button",
    "Color Button Okay": "Color button OK",
}

_DESCRIPTIONS = {
    "Palette": "A grid of swatches. Click its top-left and bottom-right corners, then set the rows and columns.",
    "Canvas": "The drawing surface. Click its top-left and bottom-right corners.",
    "Paint Bucket": "The fill/bucket tool button. Used by Edge tracing with fill.",
    "Pencil": "The pencil tool button. Used to draw the contours before the fills.",
    "New Layer": "The button that creates a new layer (optional).",
    "Color Button": "A button clicked before palette selection (optional).",
    "Color Button Okay": "A button clicked after palette selection (optional).",
}

_BOX_TOOLS = {"Palette", "Canvas"}
_COORD_TOOLS = {
    "Paint Bucket",
    "Pencil",
    "New Layer",
    "Color Button",
    "Color Button Okay",
}
_MODIFIER_TOOLS = {"New Layer", "Color Button", "Color Button Okay"}
_ENABLE_TOOLS = _MODIFIER_TOOLS | {"Paint Bucket", "Pencil"}
_DELAY_TOOLS = {"Paint Bucket", "Pencil", "Color Button", "Color Button Okay"}


class SetupDialog(QDialog):
    def __init__(self, parent, bot, profile, required_tools=()):
        super().__init__(parent)
        self.setWindowTitle(tr("Pyaint — Setup"))
        self.resize(920, 600)
        self.bot = bot
        self.profile = profile
        self._current = None
        self._palette_crop = None

        self._tools = [t for t in required_tools if t in _FRIENDLY]

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Left: tool list
        self._list = QListWidget()
        self._list.setFixedWidth(240)
        for name in self._tools:
            self._list.addItem(QListWidgetItem())
        self._list.currentRowChanged.connect(self._select_tool)
        root.addWidget(self._list)

        # Right: details + buttons
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(20, 20, 20, 16)
        right_layout.setSpacing(10)

        self._name_label = QLabel()
        self._name_label.setObjectName("DialogTitle")
        right_layout.addWidget(self._name_label)

        self._desc_label = QLabel()
        self._desc_label.setObjectName("DialogHint")
        self._desc_label.setWordWrap(True)
        right_layout.addWidget(self._desc_label)

        self._status_label = QLabel()
        self._status_label.setObjectName("DialogStatus")
        right_layout.addWidget(self._status_label)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        self._teach_btn = QPushButton(tr("Pick…"))
        self._teach_btn.setToolTip(
            tr("Drag a box on the target app to capture this region")
        )
        self._teach_btn.clicked.connect(self._teach)
        action_row.addWidget(self._teach_btn)
        self._clear_btn = QPushButton(tr("Clear"))
        self._clear_btn.setObjectName("Danger")
        self._clear_btn.setToolTip(tr("Forget this tool's taught position"))
        self._clear_btn.clicked.connect(self._clear_current)
        action_row.addWidget(self._clear_btn)
        action_row.addStretch(1)
        right_layout.addLayout(action_row)

        # Palette geometry
        self._palette_box = QWidget()
        palette_layout = QHBoxLayout(self._palette_box)
        palette_layout.setContentsMargins(0, 0, 0, 0)
        palette_layout.addWidget(QLabel(tr("Rows")))
        self._rows = QSpinBox()
        self._rows.setRange(1, 50)
        self._rows.setValue(int(self.profile["Palette"].get("rows", 6) or 6))
        palette_layout.addWidget(self._rows)
        palette_layout.addWidget(QLabel(tr("Columns")))
        self._cols = QSpinBox()
        self._cols.setRange(1, 50)
        self._cols.setValue(int(self.profile["Palette"].get("cols", 8) or 8))
        palette_layout.addWidget(self._cols)
        palette_layout.addStretch(1)
        right_layout.addWidget(self._palette_box)

        # Re-sample the palette shortly after the grid size settles, so the
        # preview follows the spinboxes without a fresh Pick….
        self._resample_timer = QTimer(self)
        self._resample_timer.setSingleShot(True)
        self._resample_timer.setInterval(150)
        self._resample_timer.timeout.connect(self._resample)
        self._rows.valueChanged.connect(self._schedule_resample)
        self._cols.valueChanged.connect(self._schedule_resample)

        self._preview_label = QLabel(tr("Preview"))
        self._preview_label.setObjectName("FieldLabel")
        self._preview_label.setVisible(False)
        right_layout.addWidget(self._preview_label)

        self._palette_preview = ImagePreview()
        self._palette_preview.setMinimumHeight(120)
        self._palette_preview.setMargin(10)
        self._palette_preview.setVisible(False)
        right_layout.addWidget(self._palette_preview)

        self._palette_feedback = QLabel()
        self._palette_feedback.setObjectName("DialogHint")
        self._palette_feedback.setWordWrap(True)
        self._palette_feedback.setVisible(False)
        right_layout.addWidget(self._palette_feedback)

        # Enabling (optional tools)
        self._enable_box = QWidget()
        enable_layout = QVBoxLayout(self._enable_box)
        enable_layout.setContentsMargins(0, 0, 0, 0)
        self._enable = CheckBox(tr("Enable this tool"))
        self._enable.toggled.connect(self._on_enable_toggled)
        enable_layout.addWidget(self._enable)

        modifier_row = QHBoxLayout()
        self._modifier_box = QWidget()
        self._modifier_box.setLayout(modifier_row)
        modifier_row.addWidget(QLabel(tr("Modifiers:")))
        self._modifiers = {}
        for key in ("ctrl", "alt", "shift"):
            box = CheckBox(tr(key.capitalize()))
            box.toggled.connect(self._on_modifiers_toggled)
            self._modifiers[key] = box
            modifier_row.addWidget(box)
        modifier_row.addStretch(1)
        enable_layout.addWidget(self._modifier_box)

        delay_row = QHBoxLayout()
        delay_row.addWidget(QLabel(tr("Delay (ms)")))
        self._delay = QSpinBox()
        self._delay.setRange(0, 5000)
        self._delay.setSingleStep(50)
        self._delay.setValue(100)
        self._delay.valueChanged.connect(self._on_delay_changed)
        delay_row.addWidget(self._delay)
        delay_row.addStretch(1)
        enable_layout.addLayout(delay_row)
        right_layout.addWidget(self._enable_box)

        right_layout.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        save = QPushButton(tr("Save"))
        save.setObjectName("Primary")
        save.clicked.connect(self._save)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        right_layout.addLayout(buttons)

        root.addWidget(right, 1)

        self._refresh_list()
        if self._list.count():
            self._list.setCurrentRow(0)

    # ------------------------------------------------------------------
    def _refresh_list(self) -> None:
        current = self._current
        self._list.blockSignals(True)
        for row, name in enumerate(self._tools):
            entry = self.profile.get(name, {})
            mark = "✓" if entry.get("status") else "○"
            self._list.item(row).setText(
                tr("  {mark}   {name}", mark=mark, name=tr(_FRIENDLY[name]))
            )
        self._list.blockSignals(False)
        if current in self._tools:
            self._list.setCurrentRow(self._tools.index(current))

    def _select_tool(self, row: int) -> None:
        if row < 0 or row >= len(self._tools):
            self._current = None
            return
        name = self._tools[row]
        self._current = name
        entry = self.profile.get(name, {})
        self._name_label.setText(tr(_FRIENDLY[name]))
        self._desc_label.setText(tr(_DESCRIPTIONS.get(name, "")))
        status = tr("Configured") if entry.get("status") else tr("Not set")
        self._status_label.setText(tr("Status: {status}", status=status))
        is_palette = name == "Palette"
        is_box = name in _BOX_TOOLS
        self._palette_box.setVisible(is_palette)
        self._preview_label.setVisible(is_box)
        self._palette_preview.setVisible(is_box)
        self._palette_feedback.setVisible(is_box)
        if is_box:
            self._show_box_preview(name, entry)
        self._enable_box.setVisible(name in _ENABLE_TOOLS)
        self._modifier_box.setVisible(name in _MODIFIER_TOOLS)
        self._clear_btn.setEnabled(
            bool(entry.get("status") or entry.get("box") or entry.get("coords"))
        )
        self._enable.setChecked(bool(entry.get("enabled")))
        modifiers = entry.get("modifiers", {}) or {}
        for key, box in self._modifiers.items():
            box.setChecked(bool(modifiers.get(key, False)))
        self._delay.setValue(int(float(entry.get("delay", 0.1)) * 1000))

    def _show_box_preview(self, name: str, entry) -> None:
        """Refresh the captured-region preview and feedback for a box tool.

        The image area carries the picture (or a single short placeholder);
        the label underneath carries the status, so the two never repeat the
        same sentence.
        """
        is_palette = name == "Palette"
        self._preview_label.setText(
            tr("Palette preview") if is_palette else tr("Canvas preview")
        )

        pixmap = load_preview_pixmap(entry.get("preview"))
        if pixmap is not None:
            self._palette_preview.set_pixmap(pixmap)
        else:
            self._palette_preview.set_placeholder(
                tr("No preview yet — click Pick…")
            )

        if is_palette:
            coords = entry.get("color_coords") or {}
            rows = entry.get("rows")
            cols = entry.get("cols")
            if entry.get("status") and coords:
                grid = f" ({rows} × {cols})" if rows and cols else ""
                feedback = tr(
                    "✓ {count} colours sampled{grid}.",
                    count=len(coords),
                    grid=grid,
                )
            elif entry.get("status"):
                feedback = tr(
                    "Configured, but no colour preview is saved. Pick it again "
                    "to check the swatches."
                )
            elif pixmap is not None:
                feedback = tr(
                    "Detected region shown — click Pick… to sample and confirm."
                )
            else:
                feedback = tr("Not set yet.")
        else:
            box = entry.get("box")
            if entry.get("status") and box and len(box) == 4:
                width = abs(int(box[2]) - int(box[0]))
                height = abs(int(box[3]) - int(box[1]))
                feedback = tr(
                    "✓ Canvas region captured ({width} × {height} px).",
                    width=width,
                    height=height,
                )
            elif pixmap is not None:
                feedback = tr("Detected region shown — click Pick… to confirm.")
            else:
                feedback = tr("Not set yet.")
        self._palette_feedback.setText(feedback)

    def _teach(self) -> None:
        name = self._current
        if name is None:
            return
        friendly = tr(_FRIENDLY[name])
        if name in _BOX_TOOLS:
            result = pick_points(
                self,
                2,
                tr(
                    "Drag a box around the {tool} in the target app.",
                    tool=friendly,
                ),
            )
            if not result:
                return
            (x1, y1), (x2, y2) = result.points
            box = [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)]
            self._apply_box(name, box, image=result.image)
        else:
            result = pick_points(
                self,
                1,
                tr("Click the {tool} in the target app.", tool=friendly),
            )
            if not result:
                return
            x, y = result.points[0]
            entry = self.profile[name]
            entry["coords"] = [x, y]
            entry["status"] = True
        self._refresh_list()
        self._select_tool(self._list.currentRow())

    def _apply_box(self, name: str, box, image=None) -> None:
        entry = self.profile[name]
        entry["box"] = list(box)
        try:
            if name == "Canvas":
                self.bot.init_canvas(box)
                preview = store_box_preview(
                    entry, name, box, image, self.profile.target
                )
                if preview is not None:
                    self._palette_preview.set_pixmap(pil_to_qpixmap(preview))
            elif name == "Palette":
                if not self._setup_palette(box, image=image):
                    # Sampling failed; do not leave a half-configured palette
                    # showing as ready. The warning was already shown.
                    entry["status"] = False
                # ``_resample`` owns the palette status.
                return
        except Exception as exc:  # noqa: BLE001
            entry["status"] = False
            log.info(f"[Setup] applying {name} failed: {exc}")
            self.raise_()
            self.activateWindow()
            QMessageBox.warning(
                self,
                tr("Setup"),
                tr(
                    "Could not apply the {tool} setting: {error}",
                    tool=tr(_FRIENDLY.get(name, name)),
                    error=exc,
                ),
            )
            return
        entry["status"] = True

    def _schedule_resample(self, *_args) -> None:
        self._resample_timer.start()

    def _resample(self) -> bool:
        """Re-sample the palette grid from the stored raw crop."""
        entry = self.profile["Palette"]
        box = entry.get("box")
        if not box or len(box) != 4:
            return False
        crop = self._palette_crop
        if crop is None:
            crop = load_palette_raw(entry.get("raw"))
            if crop is None:
                return False
            self._palette_crop = crop
        rows = int(self._rows.value())
        cols = int(self._cols.value())
        try:
            palette = Palette(
                box=(0, 0, crop.width, crop.height),
                rows=rows,
                columns=cols,
                image=crop,
            )
            # The crop starts at the box origin; move the samples back there.
            positions = {
                colour: (x + box[0], y + box[1])
                for colour, (x, y) in palette.colors_pos.items()
            }
            self.bot.init_palette(colors_pos=positions)
        except Exception as exc:  # noqa: BLE001
            log.info(f"[Setup] palette re-sample failed: {exc}")
            return False

        entry["rows"] = rows
        entry["cols"] = cols
        # Tuple keys are not JSON-serializable; config saving would fail forever.
        entry["color_coords"] = {
            str(key): list(value) for key, value in positions.items()
        }
        entry["status"] = len(positions) > 1
        store_box_preview(
            entry,
            "Palette",
            (0, 0, crop.width, crop.height),
            crop,
            self.profile.target,
            rows,
            cols,
        )
        self._show_box_preview("Palette", entry)
        if len(positions) <= 1:
            self._palette_feedback.setText(
                tr("Only one distinct colour sampled — check the rows and columns.")
            )
        return True

    def _setup_palette(self, box, image=None) -> bool:
        """Sample a taught palette box. Returns ``False`` if it could not run."""
        entry = self.profile["Palette"]
        if image is None:
            # Without the screenshot from teaching time, the only fallback is a
            # fresh grab -- which shows this dialog, not the target palette. Do
            # not silently sample the wrong thing.
            entry["status"] = False
            self.raise_()
            self.activateWindow()
            QMessageBox.warning(
                self,
                tr("Palette"),
                tr(
                    "Could not capture the screen while teaching, so the palette "
                    "cannot be sampled. Close other windows and try again."
                ),
            )
            return False
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            entry["status"] = False
            self.raise_()
            self.activateWindow()
            QMessageBox.warning(
                self,
                tr("Palette"),
                tr(
                    "The two corners are on top of each other, so there is no "
                    "palette to sample. Pick the top-left and bottom-right corners "
                    "of the swatch grid."
                ),
            )
            return False
        entry["rows"] = int(self._rows.value())
        entry["cols"] = int(self._cols.value())
        self._palette_crop = image.crop((box[0], box[1], box[2], box[3]))
        entry["raw"] = save_palette_raw(image, box, self.profile.target)
        return self._resample()

    # ------------------------------------------------------------------
    def _clear_current(self) -> None:
        """Forget the selected tool's taught position."""
        name = self._current
        if name is None:
            return
        entry = self.profile.get(name)
        if not entry:
            return
        if not (entry.get("status") or entry.get("box") or entry.get("coords")):
            return
        answer = QMessageBox.question(
            self,
            tr("Clear setting"),
            tr(
                "Forget the learned {tool} position? You can pick it again at any time.",
                tool=tr(_FRIENDLY[name]),
            ),
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._clear_tool(name)
        self._refresh_list()
        self._select_tool(self._list.currentRow())

    def _clear_tool(self, name: str) -> None:
        entry = self.profile[name]
        entry["status"] = False
        if name in _BOX_TOOLS:
            entry["box"] = None
            delete_preview(entry.get("preview"))
            entry["preview"] = None
            if name == "Palette":
                entry["color_coords"] = None
                delete_preview(entry.get("raw"))
                entry["raw"] = None
                self._palette_crop = None
                self.bot._palette = None
            # ``bot._canvas`` derives from ``profile["Canvas"]["box"]`` above.
        else:
            entry["coords"] = None

    # ------------------------------------------------------------------
    def _on_enable_toggled(self, checked: bool) -> None:
        if self._current:
            self.profile[self._current]["enabled"] = bool(checked)

    def _on_modifiers_toggled(self) -> None:
        if not self._current:
            return
        self.profile[self._current]["modifiers"] = {
            key: box.isChecked() for key, box in self._modifiers.items()
        }

    def _on_delay_changed(self, milliseconds: int) -> None:
        if self._current:
            self.profile[self._current]["delay"] = milliseconds / 1000.0

    def _save(self) -> None:
        # Normalise tuple boxes for JSON serialization.
        for name in _BOX_TOOLS:
            box = self.profile.get(name, {}).get("box")
            if isinstance(box, tuple):
                self.profile[name]["box"] = list(box)
        self.accept()
