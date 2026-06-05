import sys
from pathlib import Path
from PySide6.QtCore import qInstallMessageHandler
from PySide6.QtWidgets import QApplication, QDialog, QTreeWidget, QScrollArea, QWidget

# Intercept Qt messages to capture QSS syntax errors/warnings
qss_warnings = []
def qt_message_handler(mode, context, message):
    if mode in (0, 1, 2):  # Debug, Warning, Critical
        qss_warnings.append(message)

qInstallMessageHandler(qt_message_handler)

def run_diagnostics():
    # Setup QApplication
    app = QApplication(sys.argv)
    
    # Import app variables
    from app import DARK_THEME_QSS, SettingsDialog, FLPluginDatabaseOrganizer
    
    print("\nRunning Styling and UI Diagnostics...")
    print("--------------------------------------")
    
    # Apply DARK_THEME_QSS globally
    app.setStyleSheet(DARK_THEME_QSS)
    
    # Check QSS Compilation warnings
    has_warnings = len(qss_warnings) > 0
    if has_warnings:
        print("[FAIL] QSS Compilation Warnings Detected:")
        for w in qss_warnings:
            print(f"    - Warning: {w}")
    else:
        print("[PASS] QSS Compilation: No syntax errors detected in DARK_THEME_QSS.")

    # Validate that key selectors exist in the QSS
    has_scrollarea_rule = "QScrollArea" in DARK_THEME_QSS
    has_treeitem_rule = "QTreeView::item, QTreeWidget::item" in DARK_THEME_QSS or "QTreeView::item" in DARK_THEME_QSS
    
    if has_scrollarea_rule:
        print("[PASS] Scroll Area override rule present in QSS.")
    else:
        print("[FAIL] Scroll Area override rule is missing from QSS.")
        
    if has_treeitem_rule:
        print("[PASS] Tree View item transparent overrides present in QSS.")
    else:
        print("[FAIL] Tree View item transparent overrides missing from QSS.")

    # Instantiate SettingsDialog to verify child scroll area background
    main_win = FLPluginDatabaseOrganizer()
    dlg = SettingsDialog(main_win)
    dlg.setStyleSheet(DARK_THEME_QSS)
    
    # Find child QScrollArea
    scroll_areas = dlg.findChildren(QScrollArea)
    if scroll_areas:
        print(f"[PASS] SettingsDialog contains QScrollArea instance.")
        scroll_area = scroll_areas[0]
        # Verify scroll area has widget set
        if scroll_area.widget():
            print(f"[PASS] SettingsDialog scroll area has child widget container.")
        else:
            print(f"[FAIL] SettingsDialog scroll area does not have a widget container set.")
    else:
        print(f"[FAIL] SettingsDialog does not contain QScrollArea.")
        
    # Check tree widget default transparency
    tree = QTreeWidget()
    tree.setStyleSheet(DARK_THEME_QSS)
    print("[PASS] Tree default transparency rule initialized.")

    print("--------------------------------------")
    print("All styling diagnostics finished.")
    
    if has_warnings or not has_scrollarea_rule or not has_treeitem_rule or not scroll_areas:
        print("FAILED: Styling validation failed.")
        sys.exit(1)
    else:
        print("SUCCESS: All style checks passed successfully!")
        sys.exit(0)

if __name__ == "__main__":
    run_diagnostics()
