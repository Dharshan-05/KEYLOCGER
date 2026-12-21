"""Black/charcoal QSS theme with restrained crimson accents."""

DARK_CRIMSON_QSS = """
QMainWindow, QWidget {
    background-color: #0F1115;
    color: #E2E8F0;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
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
    background-color: #171A21;
    border: 1px solid #262C38;
    border-radius: 8px;
}
QPushButton {
    background-color: #222733;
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
QPushButton#CrimsonBtn {
    background-color: #991B1B;
    border: 1px solid #B91C1C;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton#CrimsonBtn:hover {
    background-color: #B91C1C;
}
QTableWidget {
    background-color: #14171D;
    alternate-background-color: #181C24;
    gridline-color: #232834;
    border: 1px solid #262C38;
    border-radius: 6px;
}
QHeaderView::section {
    background-color: #1C2029;
    color: #CBD5E1;
    padding: 6px;
    border: none;
    border-bottom: 1px solid #B91C1C;
    font-weight: 600;
}
QLineEdit, QComboBox, QTextEdit, QSpinBox {
    background-color: #14171D;
    border: 1px solid #2E3545;
    border-radius: 5px;
    padding: 6px;
    color: #F8FAFC;
}
QLabel#SectionTitle {
    font-size: 18px;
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
