"""Interactive full-size 104/105-key Windows keyboard heatmap widget."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from gdfo.monitoring.keyboard_layout import KeySpec, build_windows_keyboard_layout


def heat_color_for_count(count: int, max_count: int) -> tuple[str, str, str]:
    """Return (bg_hex, border_hex, text_hex) for a key's recorded frequency."""
    if count <= 0 or max_count <= 0:
        return "#1D222C", "#2D3545", "#CBD5E1"
    ratio = count / max_count
    if ratio < 0.25:
        return "#3B191E", "#7F1D1D", "#FECACA"
    if ratio < 0.55:
        return "#7F1D1D", "#B91C1C", "#FEE2E2"
    if ratio < 0.85:
        return "#B91C1C", "#DC2626", "#FFFFFF"
    return "#EF4444", "#FCA5A5", "#FFFFFF"


class FullKeyboardWidget(QWidget):
    """Realistic 104/105-key Windows keyboard heatmap with click-to-inspect key selection."""

    keySelected = Signal(str)

    UNIT_PX = 46
    MIN_UNIT_PX = 28
    MAX_UNIT_PX = 56
    PAD_PX = 10

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._iso_105 = False
        self._show_percentage = False
        self._fn_detectable = False
        self._selected_key_id: str | None = None
        self._buttons: dict[str, QPushButton] = {}
        self._specs: list[KeySpec] = []
        self._counts: dict[str, int] = {}
        self._unit_px: int = self.UNIT_PX

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(False)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background-color: #11141A; border: 1px solid #262C38; border-radius: 6px; }")

        self.canvas = QFrame()
        self.canvas.setStyleSheet("background-color: #11141A;")
        self.scroll.setWidget(self.canvas)
        outer.addWidget(self.scroll)

        # Visible heatmap intensity legend
        legend = QHBoxLayout()
        legend.addWidget(QLabel("Heatmap Intensity:"))
        for lbl_txt, bg, fg in [
            ("Zero (0)", "#1D222C", "#CBD5E1"),
            ("Low", "#3B191E", "#FECACA"),
            ("Medium", "#7F1D1D", "#FEE2E2"),
            ("High", "#B91C1C", "#FFFFFF"),
            ("Highest", "#EF4444", "#FFFFFF"),
        ]:
            chip = QLabel(lbl_txt)
            chip.setStyleSheet(f"padding: 2px 8px; border-radius: 3px; background-color: {bg}; color: {fg}; font-size: 11px;")
            legend.addWidget(chip)
        legend.addStretch()
        outer.addLayout(legend)

        self._rebuild_keys()

    def set_iso_105(self, iso_105: bool) -> None:
        if self._iso_105 != iso_105:
            self._iso_105 = iso_105
            self._rebuild_keys()
            self.update_counts(self._counts)

    def set_show_percentage(self, show_pct: bool) -> None:
        if self._show_percentage != show_pct:
            self._show_percentage = show_pct
            self.update_counts(self._counts)

    def set_fn_detectable(self, detectable: bool) -> None:
        if self._fn_detectable != detectable:
            self._fn_detectable = detectable
            self.update_counts(self._counts)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        avail_w = max(self.scroll.viewport().width(), self.width() - 4)
        usable = avail_w - (self.PAD_PX * 2) - 4
        if usable <= 0:
            return
        computed = int(usable / 23.0)
        clamped = max(self.MIN_UNIT_PX, min(self.MAX_UNIT_PX, computed))
        if abs(clamped - self._unit_px) >= 2:
            self._unit_px = clamped
            self._rebuild_keys()

    def _rebuild_keys(self) -> None:
        for btn in self._buttons.values():
            btn.deleteLater()
        self._buttons.clear()
        self._specs = build_windows_keyboard_layout(iso_105=self._iso_105)

        u = self._unit_px
        pad = self.PAD_PX
        total_w = int(23.0 * u + pad * 2)
        total_h = int(6.35 * u + pad * 2)
        self.canvas.setFixedSize(total_w, total_h)
        self.scroll.setMinimumHeight(total_h + 18)

        for spec in self._specs:
            btn = QPushButton(f"{spec.label}\n0", self.canvas)
            bx = int(pad + spec.x * u)
            by = int(pad + spec.y * u)
            bw = int(spec.w * u - 3)
            bh = int(spec.h * u - 3)
            btn.setGeometry(bx, by, bw, bh)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, kid=spec.key_id: self._on_key_clicked(kid))
            self._buttons[spec.key_id] = btn

        self.update_counts(self._counts)

    def _on_key_clicked(self, key_id: str) -> None:
        self._selected_key_id = key_id
        self.update_counts(self._counts)
        self.keySelected.emit(key_id)

    def update_counts(self, counts: dict[str, int]) -> None:
        self._counts = dict(counts)
        total = sum(self._counts.values())
        max_c = max(self._counts.values(), default=0)
        for spec in self._specs:
            btn = self._buttons.get(spec.key_id)
            if btn is None:
                continue
            cnt = int(self._counts.get(spec.key_id, 0))
            if spec.key_id == "FN" and not self._fn_detectable and cnt == 0:
                btn.setText("Fn\nN/D")
                btn.setToolTip("PRESENT — NOT DETECTABLE (Handled by keyboard firmware / Embedded Controller)")
                bg, border, fg = "#181C24", "#475569", "#94A3B8"
            else:
                if self._show_percentage and total > 0:
                    pct = (cnt / total) * 100.0
                    btn.setText(f"{spec.label}\n{cnt} ({pct:.1f}%)")
                else:
                    btn.setText(f"{spec.label}\n{cnt}")
                bg, border, fg = heat_color_for_count(cnt, max_c)
            if spec.key_id == self._selected_key_id:
                border = "#FBBF24"
            font_px = max(7, min(11, int(self._unit_px * 0.2)))
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {bg}; border: 1.5px solid {border}; border-radius: 4px; color: {fg}; font-size: {font_px}px; font-weight: 600; padding: 1px; }}"
            )
