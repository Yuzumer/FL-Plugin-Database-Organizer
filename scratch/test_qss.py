import sys
sys.path.append(".")
from PySide6.QtCore import qInstallMessageHandler
from PySide6.QtWidgets import QApplication

def handler(mode, context, message):
    print(f"Qt Warning/Message: {message}", file=sys.stderr)

qInstallMessageHandler(handler)

app = QApplication(sys.argv)
from app import DARK_THEME_QSS
print("Applying DARK_THEME_QSS...")
app.setStyleSheet(DARK_THEME_QSS)
print("DARK_THEME_QSS applied successfully.")
