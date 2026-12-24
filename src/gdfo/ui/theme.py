"""Black/charcoal QSS theme with restrained crimson accents."""

DARK_CRIMSON_QSS = """
QMainWindow, QWidget {
    background-color: #0F1115;
    color: #E2E8F0;
    font-family: "Segoe UI", sans-serif;
    font-size: 9.75pt;
}
QListWidget#SidebarNav {
    background-color: #14171D;
    border-right: 1px solid #232834;
    padding: 8px 4px;
    outline: none;
}
QListWidget#SidebarNav::item {
    padding: 10px 14px;
    margin: 2px 4px;
    border-radius: 6px;
    color: #94A3B8;
}
QListWidget#SidebarNav::item:selected {
    background-color: #1F242E;
    color: #FFFFFF;
    border-left: 3px solid #B91C1C;
    font-weight: 600;
}
QListWidget#SidebarNav::item:hover {
    background-color: #1A1E26;
    color: #F1F5F9;
}
QFrame#TopBar, QFrame.Card {
    background-color: #14171D;
    border: 1px solid #262C38;
    border-radius: 8px;
}
QPushButton {
    background-color: #1E2430;
    color: #F1F5F9;
    border: 1px solid #333B4D;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #2B3242;
    border-color: #475569;
}
QPushButton:pressed {
    background-color: #171B24;
}
QPushButton:disabled {
    background-color: #334155;
    color: #94A3B8;
    border: 1px solid #475569;
}
QPushButton#CrimsonBtn, QPushButton#PrimaryBtn {
    background-color: #991B1B;
    border: 1px solid #DC2626;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton#CrimsonBtn:hover, QPushButton#PrimaryBtn:hover {
    background-color: #B91C1C;
    border-color: #EF4444;
}
QPushButton#CrimsonBtn:disabled, QPushButton#PrimaryBtn:disabled {
    background-color: #334155;
    color: #94A3B8;
    border: 1px solid #475569;
}
QTableWidget {
    background-color: #12151B;
    alternate-background-color: #161A22;
    gridline-color: #202531;
    border: 1px solid #262C38;
    border-radius: 6px;
    selection-background-color: #450A0A;
    selection-color: #FFFFFF;
}
QTableWidget::item {
    padding: 5px 8px;
}
QTableWidget::item:selected {
    background-color: #7F1D1D;
    color: #FFFFFF;
}
QHeaderView::section {
    background-color: #1A1F29;
    color: #E2E8F0;
    padding: 7px 8px;
    border: none;
    border-bottom: 2px solid #B91C1C;
    font-weight: 600;
}
QLineEdit, QComboBox, QTextEdit, QPlainTextEdit, QSpinBox {
    background-color: #12151B;
    border: 1px solid #2E3545;
    border-radius: 6px;
    padding: 6px 8px;
    color: #F8FAFC;
}
QLineEdit:focus, QComboBox:focus, QTextEdit:focus, QSpinBox:focus {
    border-color: #B91C1C;
}
QCheckBox {
    spacing: 8px;
    color: #E2E8F0;
    font-weight: 500;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #475569;
    background-color: #12151B;
}
QCheckBox::indicator:checked {
    background-color: #B91C1C;
    border-color: #EF4444;
}
QSplitter::handle {
    background-color: #232834;
    border-radius: 2px;
}
QSplitter::handle:hover {
    background-color: #B91C1C;
}
QScrollBar:vertical {
    background: #0F1115;
    width: 10px;
    margin: 0px;
}
QScrollBar::handle:vertical {
    background: #2E3545;
    min-height: 24px;
    border-radius: 5px;
}
QScrollBar::handle:vertical:hover {
    background: #475569;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar:horizontal {
    background: #0F1115;
    height: 10px;
    margin: 0px;
}
QScrollBar::handle:horizontal {
    background: #2E3545;
    min-width: 24px;
    border-radius: 5px;
}
QScrollBar::handle:horizontal:hover {
    background: #475569;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
QLabel#SectionTitle {
    font-size: 13.5pt;
    font-weight: 700;
    color: #F8FAFC;
}
QLabel#BadgeCrimson {
    background-color: #450A0A;
    color: #FCA5A5;
    border: 1px solid #991B1B;
    border-radius: 4px;
    padding: 2px 8px;
    font-weight: 600;
}
"""
