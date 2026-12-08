"""全局配色与字体。"""

TEXT = "#ECEDEF"
MUTED = "#9A9CA3"
ACCENT = "#32D583"
WINDOW_BG = "#101114"
SURFACE = "#1B1C20"
SURFACE_ALT = "#22242A"
BORDER = "rgba(255,255,255,0.10)"
DANGER = "#FF5A5A"

APP_STYLESHEET = """
QWidget {
    color: #ECEDEF;
    font-family: "Microsoft YaHei UI", "Noto Sans CJK SC", "PingFang SC", sans-serif;
    font-size: 13px;
}
QWidget#HubRoot { background: #101114; }
QDialog { background: #16171A; }
QPushButton {
    background: #26282E;
    border: 1px solid rgba(255,255,255,0.10);
    border-radius: 8px;
    padding: 7px 14px;
    color: #ECEDEF;
}
QPushButton:hover { background: #2E3138; }
QPushButton:pressed { background: #22242A; }
QPushButton[accent="true"] {
    background: #32D583;
    color: #062016;
    border: none;
    font-weight: 600;
}
QPushButton[accent="true"]:hover { background: #45E394; }
QLineEdit, QSpinBox {
    background: #16171A;
    border: 1px solid rgba(255,255,255,0.12);
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: #32D583;
    selection-color: #062016;
}
QLineEdit:focus, QSpinBox:focus { border-color: #32D583; }
QListWidget {
    background: transparent;
    border: none;
    outline: none;
}
QListWidget::item {
    background: #1B1C20;
    border: 1px solid rgba(255,255,255,0.08);
    border-radius: 10px;
    padding: 10px;
    margin-bottom: 8px;
}
QListWidget::item:selected {
    border-color: rgba(50,213,131,0.65);
    background: #1E2622;
}
QLabel[role="muted"] { color: #9A9CA3; }
QLabel[role="title"] { font-size: 17px; font-weight: 600; }
QCheckBox { color: #ECEDEF; spacing: 8px; }
QCheckBox::indicator {
    width: 15px; height: 15px;
    border-radius: 4px;
    border: 1px solid rgba(255,255,255,0.25);
    background: #16171A;
}
QCheckBox::indicator:checked {
    background: #32D583;
    border-color: #32D583;
}
QScrollBar:vertical {
    background: transparent; width: 8px; margin: 2px;
}
QScrollBar::handle:vertical {
    background: rgba(255,255,255,0.16); border-radius: 4px; min-height: 30px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""
