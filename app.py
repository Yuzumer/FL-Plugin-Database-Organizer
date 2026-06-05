"""
FL Studio Plugin Database Organizer - PySide6 GUI Application.
Integrates with fl_plugin_manager.py backend.

Architecture overview:
  - QStackedWidget:
      Page 0 = WelcomePage  (shown on launch)
      Page 1 = WorkspacePage (shown after first successful scan)
  - All heavy I/O (scan, copy, move, delete) runs in a ScanWorker / GenericWorker
    on a dedicated QThread. The main thread is NEVER blocked.
  - Signals/Slots are the only bridge between worker and GUI.
"""

import sys
import os
import re
import shutil
import zipfile
import logging
import datetime
import subprocess
import traceback
from pathlib import Path
from typing import Optional, List

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QTableWidget,
    QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QTabWidget,
    QStyle, QFileDialog, QInputDialog, QMessageBox, QMenu,
    QAbstractItemView, QHeaderView, QFrame, QSplitter, QStatusBar,
    QProgressBar, QSplashScreen, QStackedWidget, QDialog,
    QListWidget, QListWidgetItem, QCheckBox, QDialogButtonBox,
    QGridLayout, QTextEdit, QSizePolicy, QScrollArea
)
from PySide6.QtCore import Qt, QMimeData, QPoint, QObject, Signal, Slot, QThread
from PySide6.QtGui import QDrag, QPixmap, QPainter, QColor, QFont

from fl_plugin_manager import (
    FLPluginManager, PluginTriplet, CustomFolderNode, find_triplet_files,
    DEFAULT_FORMAT_PRIORITY,
)

# ==============================================================================
# QSS Stylesheets
# ==============================================================================

DARK_THEME_QSS = """
QMainWindow, QDialog {
    background-color: #121212;
}
QWidget {
    background-color: #121212;
    color: #e0e0e0;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 10pt;
}
QFrame#panel {
    background-color: #1e1e1e;
    border: 1px solid #2d2d2d;
    border-radius: 8px;
}
QFrame#welcomeCard {
    background-color: #1e1e1e;
    border: 1px solid #2d2d2d;
    border-radius: 12px;
}
QLabel {
    color: #e0e0e0;
    font-weight: 500;
}
QLabel#heroTitle {
    color: #ffffff;
    font-size: 22pt;
    font-weight: bold;
}
QLabel#heroSubtitle {
    color: #aaaaaa;
    font-size: 10pt;
}
QLabel#sectionLabel {
    color: #ff8c00;
    font-size: 9pt;
    font-weight: bold;
}
QLineEdit, QComboBox, QTextEdit {
    background-color: #252525;
    border: 1px solid #2d2d2d;
    border-radius: 4px;
    padding: 4px 8px;
    color: #ffffff;
}
QLineEdit:focus, QComboBox:focus, QTextEdit:focus {
    border: 1px solid #ff8c00;
}
QPushButton {
    background-color: #2d2d2d;
    border: 1px solid #3d3d3d;
    border-radius: 4px;
    padding: 8px 16px;
    color: #ffffff;
    font-weight: bold;
}
QPushButton:hover {
    background-color: #3d3d3d;
    border-color: #ff8c00;
}
QPushButton:pressed {
    background-color: #1a1a1a;
}
QPushButton:disabled {
    background-color: #1e1e1e;
    color: #555555;
    border-color: #2d2d2d;
}
QPushButton#actionBtn {
    background-color: #ff8c00;
    color: #121212;
    border: none;
}
QPushButton#actionBtn:hover {
    background-color: #ffa500;
}
QPushButton#actionBtn:disabled {
    background-color: #5a3a00;
    color: #888888;
}
QPushButton#scanBtn {
    background-color: #ff8c00;
    color: #121212;
    border: none;
    font-size: 13pt;
    font-weight: bold;
    border-radius: 8px;
    padding: 14px 40px;
}
QPushButton#scanBtn:hover {
    background-color: #ffa500;
}
QPushButton#dangerBtn {
    background-color: #c0392b;
    color: #ffffff;
    border: none;
}
QPushButton#dangerBtn:hover {
    background-color: #e74c3c;
}
QTableWidget, QTreeWidget {
    background-color: #1e1e1e;
    border: 1px solid #2d2d2d;
    border-radius: 4px;
    gridline-color: #2d2d2d;
    selection-background-color: #ff8c00;
    selection-color: #121212;
    color: #e0e0e0;
}
QTableWidget::item {
    padding: 6px;
    padding-left: 10px;
}
QTableCornerButton::section {
    background-color: #121212;
    border: none;
}
QHeaderView::section {
    background-color: #2a2a2a;
    color: #ffffff;
    padding: 6px;
    border: 1px solid #2d2d2d;
    font-weight: bold;
}
QTreeView::branch:has-children:!has-siblings:closed,
QTreeView::branch:closed:has-children:has-siblings {
    border-image: none;
    image: url(branch_closed.svg);
}
QTreeView::branch:open:has-children:!has-siblings,
QTreeView::branch:open:has-children:has-siblings {
    border-image: none;
    image: url(branch_open.svg);
}
QTreeView::item {
    padding-top: 3px;
    padding-bottom: 3px;
}
QTabWidget::pane {
    border: 1px solid #2d2d2d;
    background-color: #1e1e1e;
    border-radius: 4px;
}
QTabBar::tab {
    background-color: #2d2d2d;
    color: #888888;
    padding: 8px 16px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    border: 1px solid #2d2d2d;
    border-bottom: none;
}
QTabBar::tab:selected {
    background-color: #1e1e1e;
    color: #ffffff;
    border-bottom: 2px solid #ff8c00;
}
QScrollBar:vertical {
    background-color: #1e1e1e;
    width: 12px;
    margin: 0px;
}
QScrollBar::handle:vertical {
    background-color: #2d2d2d;
    min-height: 20px;
    border-radius: 6px;
}
QScrollBar::handle:vertical:hover {
    background-color: #ff8c00;
}
QScrollBar:horizontal {
    background-color: #1e1e1e;
    height: 12px;
    margin: 0px;
}
QScrollBar::handle:horizontal {
    background-color: #2d2d2d;
    min-width: 20px;
    border-radius: 6px;
}
QScrollBar::handle:horizontal:hover {
    background-color: #ff8c00;
}
QStatusBar {
    background-color: #1a1a1a;
    color: #888888;
    border-top: 1px solid #2d2d2d;
}
QProgressBar {
    border: 1px solid #2d2d2d;
    border-radius: 3px;
    text-align: center;
    background-color: #252525;
    color: #ffffff;
}
QProgressBar::chunk {
    background-color: #ff8c00;
}
QListWidget {
    background-color: #252525;
    border: 1px solid #2d2d2d;
    border-radius: 4px;
    color: #e0e0e0;
}
QListWidget::item:selected {
    background-color: #ff8c00;
    color: #121212;
}
QCheckBox {
    color: #e0e0e0;
    spacing: 8px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #3d3d3d;
    border-radius: 3px;
    background-color: #252525;
}
QCheckBox::indicator:checked {
    background-color: #ff8c00;
    border-color: #ff8c00;
}
"""

LIGHT_THEME_QSS = """
QMainWindow, QDialog {
    background-color: #f5f5f5;
}
QWidget {
    background-color: #f5f5f5;
    color: #2c3e50;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 10pt;
}
QFrame#panel {
    background-color: #ffffff;
    border: 1px solid #dcdcdc;
    border-radius: 8px;
}
QFrame#welcomeCard {
    background-color: #ffffff;
    border: 1px solid #dcdcdc;
    border-radius: 12px;
}
QLabel {
    color: #2c3e50;
    font-weight: 500;
}
QLabel#heroTitle {
    color: #1a252f;
    font-size: 22pt;
    font-weight: bold;
}
QLabel#heroSubtitle {
    color: #7f8c8d;
    font-size: 10pt;
}
QLabel#sectionLabel {
    color: #2c3e50;
    font-size: 9pt;
    font-weight: bold;
}
QLineEdit, QComboBox, QTextEdit {
    background-color: #ffffff;
    border: 1px solid #dcdcdc;
    border-radius: 4px;
    padding: 4px 8px;
    color: #2c3e50;
}
QLineEdit:focus, QComboBox:focus, QTextEdit:focus {
    border: 1px solid #2c3e50;
}
QPushButton {
    background-color: #ffffff;
    border: 1px solid #dcdcdc;
    border-radius: 4px;
    padding: 8px 16px;
    color: #2c3e50;
    font-weight: bold;
}
QPushButton:hover {
    background-color: #f0f0f0;
    border-color: #2c3e50;
}
QPushButton:pressed {
    background-color: #e5e5e5;
}
QPushButton:disabled {
    background-color: #f5f5f5;
    color: #aaaaaa;
    border-color: #dcdcdc;
}
QPushButton#actionBtn {
    background-color: #2c3e50;
    color: #ffffff;
    border: none;
}
QPushButton#actionBtn:hover {
    background-color: #34495e;
}
QPushButton#actionBtn:disabled {
    background-color: #7f8c8d;
    color: #dcdcdc;
}
QPushButton#scanBtn {
    background-color: #2c3e50;
    color: #ffffff;
    border: none;
    font-size: 13pt;
    font-weight: bold;
    border-radius: 8px;
    padding: 14px 40px;
}
QPushButton#scanBtn:hover {
    background-color: #34495e;
}
QPushButton#dangerBtn {
    background-color: #c0392b;
    color: #ffffff;
    border: none;
}
QPushButton#dangerBtn:hover {
    background-color: #e74c3c;
}
QTableWidget, QTreeWidget {
    background-color: #ffffff;
    border: 1px solid #dcdcdc;
    border-radius: 4px;
    gridline-color: #f0f0f0;
    selection-background-color: #2c3e50;
    selection-color: #ffffff;
    color: #2c3e50;
}
QTableWidget::item {
    padding: 6px;
    padding-left: 10px;
}
QHeaderView::section {
    background-color: #eaeaea;
    color: #2c3e50;
    padding: 6px;
    border: 1px solid #dcdcdc;
    font-weight: bold;
}
QTreeView::branch:has-children:!has-siblings:closed,
QTreeView::branch:closed:has-children:has-siblings {
    border-image: none;
    image: url(branch_closed_light.svg);
}
QTreeView::branch:open:has-children:!has-siblings,
QTreeView::branch:open:has-children:has-siblings {
    border-image: none;
    image: url(branch_open_light.svg);
}
QTreeView::item {
    padding-top: 3px;
    padding-bottom: 3px;
}
QTabWidget::pane {
    border: 1px solid #dcdcdc;
    background-color: #ffffff;
    border-radius: 4px;
}
QTabBar::tab {
    background-color: #eaeaea;
    color: #7f8c8d;
    padding: 8px 16px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    border: 1px solid #dcdcdc;
    border-bottom: none;
}
QTabBar::tab:selected {
    background-color: #ffffff;
    color: #2c3e50;
    border-bottom: 2px solid #2c3e50;
}
QScrollBar:vertical {
    background-color: #f5f5f5;
    width: 12px;
    margin: 0px;
}
QScrollBar::handle:vertical {
    background-color: #dcdcdc;
    min-height: 20px;
    border-radius: 6px;
}
QScrollBar::handle:vertical:hover {
    background-color: #2c3e50;
}
QScrollBar:horizontal {
    background-color: #f5f5f5;
    height: 12px;
    margin: 0px;
}
QScrollBar::handle:horizontal {
    background-color: #dcdcdc;
    min-width: 20px;
    border-radius: 6px;
}
QScrollBar::handle:horizontal:hover {
    background-color: #2c3e50;
}
QStatusBar {
    background-color: #eaeaea;
    color: #7f8c8d;
    border-top: 1px solid #dcdcdc;
}
QProgressBar {
    border: 1px solid #dcdcdc;
    border-radius: 3px;
    text-align: center;
    background-color: #ffffff;
    color: #2c3e50;
}
QProgressBar::chunk {
    background-color: #2c3e50;
}
QListWidget {
    background-color: #ffffff;
    border: 1px solid #dcdcdc;
    border-radius: 4px;
    color: #2c3e50;
}
QListWidget::item:selected {
    background-color: #2c3e50;
    color: #ffffff;
}
QCheckBox {
    color: #2c3e50;
    spacing: 8px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #dcdcdc;
    border-radius: 3px;
    background-color: #ffffff;
}
QCheckBox::indicator:checked {
    background-color: #2c3e50;
    border-color: #2c3e50;
}
"""

# ==============================================================================
# Helper functions
# ==============================================================================

def rename_triplet(fst_path: Path, new_name: str) -> None:
    """Renames a preset and its companion files (.nfo, .png) case-insensitively."""
    if not fst_path.exists():
        return
    parent = fst_path.parent
    nfo_path, png_path = find_triplet_files(fst_path)
    shutil.move(str(fst_path), str(parent / (new_name + fst_path.suffix)))
    if nfo_path and nfo_path.exists():
        shutil.move(str(nfo_path), str(parent / (new_name + nfo_path.suffix)))
    if png_path and png_path.exists():
        shutil.move(str(png_path), str(parent / (new_name + png_path.suffix)))


def sanitize_folder_name(name: str) -> str:
    """Strips characters illegal in Windows folder names."""
    return re.sub(r'[\\/:*?"<>|]', "_", name).strip() or "Unknown"


# ==============================================================================
# Background Threading Workers
# ==============================================================================

class ScanWorker(QObject):
    """
    Worker that runs FLPluginManager.scan() in a background thread,
    emitting per-file progress signals.
    """
    progress = Signal(int, str)   # (percentage 0-100, current plugin name)
    status_message = Signal(str)
    finished = Signal()
    error = Signal(str)           # full traceback string

    def __init__(self, manager: FLPluginManager):
        super().__init__()
        self.manager = manager

    @Slot()
    def run(self) -> None:
        try:
            self.manager.scan(progress_callback=self._on_progress)
            self.finished.emit()
        except Exception:
            tb = traceback.format_exc()
            logging.error("ScanWorker exception:\n%s", tb)
            self.error.emit(tb)

    def _on_progress(self, pct: int, label: str) -> None:
        self.progress.emit(pct, label)
        self.status_message.emit(f"Scanning ({pct}%): {label}")


class GenericWorker(QObject):
    """
    Runs any callable in a background thread, then emits finished/error.
    After the callable completes, a fresh scan is automatically triggered
    so the GUI stays in sync with the file system.
    progress signal: (pct: int, label: str)
    """
    progress = Signal(int, str)
    status_message = Signal(str)
    finished = Signal(object)
    error = Signal(str)

    def __init__(self, manager: FLPluginManager, func, status_prefix="Working", *args, **kwargs):
        super().__init__()
        self.manager = manager
        self.func = func
        self.status_prefix = status_prefix
        self.args = args
        self.kwargs = kwargs

    @Slot()
    def run(self) -> None:
        try:
            self.status_message.emit(f"{self.status_prefix}…")
            result = self.func(*self.args, **self.kwargs)
            # After every file operation, run a fresh scan (no progress callback
            # needed here — this is a quick background refresh)
            self.progress.emit(50, "Refreshing index…")
            self.status_message.emit(f"{self.status_prefix} (50%): Refreshing index…")
            self.manager.scan()
            self.progress.emit(100, "Done")
            self.status_message.emit(f"{self.status_prefix} (100%): Done")
            self.finished.emit(result)
        except Exception:
            tb = traceback.format_exc()
            logging.error("GenericWorker exception:\n%s", tb)
            self.error.emit(tb)


class AutoSortWorker(QObject):
    """
    Worker that copies every uncategorized plugin into vendor-named subfolders,
    then rescans. Emits (pct, label) progress signals.
    """
    progress = Signal(int, str)
    status_message = Signal(str)
    finished = Signal(int)   # count of plugins sorted
    error = Signal(str)

    def __init__(self, manager: FLPluginManager):
        super().__init__()
        self.manager = manager

    @Slot()
    def run(self) -> None:
        try:
            uncategorized = [
                t for t in self.manager.active_installed_triplets.values()
                if t.status == "Uncategorized"
            ]
            total = len(uncategorized)
            if total == 0:
                self.finished.emit(0)
                return

            for idx, triplet in enumerate(uncategorized):
                vendor_raw = triplet.vendor or "Unknown Vendor"
                vendor = sanitize_folder_name(vendor_raw)
                folder_base = "Effects" if triplet.type == "Effect" else "Generators"
                dest = self.manager.db_path / folder_base / vendor
                dest.mkdir(parents=True, exist_ok=True)
                self.manager.copy_plugin(triplet, dest)

                pct = int((idx + 1) / total * 90)
                msg = f"{triplet.name} → {vendor}/"
                self.progress.emit(pct, msg)
                self.status_message.emit(f"Auto-sorting ({pct}%): {msg}")

            self.progress.emit(95, "Refreshing index…")
            self.status_message.emit("Auto-sorting (95%): Refreshing index…")
            self.manager.scan()
            self.progress.emit(100, "Done")
            self.status_message.emit("Auto-sorting (100%): Done")
            self.finished.emit(total)
        except Exception:
            tb = traceback.format_exc()
            logging.error("AutoSortWorker exception:\n%s", tb)
            self.error.emit(tb)


# ==============================================================================
# Help Dialog
# ==============================================================================

class HelpDialog(QDialog):
    """Simple scrollable modal User Guide dialog."""
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("User Guide")
        self.setMinimumSize(550, 450)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        text = QTextEdit(self)
        text.setReadOnly(True)
        text.setMarkdown(
            "# FL Studio Plugin Database Organizer User Guide\n\n"
            "This utility scans and helps you organize your FL Studio plugin presets "
            "into a clean custom folder structure.\n\n"
            "### 1. Welcome Screen\n"
            "- Check or select your FL Studio **Plugin database** folder.\n"
            "- Use **Settings ⚙** to set format priority, configure theme, and manage skip filters.\n"
            "- Press **Start Scan** to begin.\n\n"
            "### 2. Organizing Plugins\n"
            "- **Installed Plugins** (Left Table): Shows scanned plugins from the FL Studio 'Installed' folder. "
            "Uncategorized plugins are highlighted in red.\n"
            "- **Plugin Index** (Right Tree): Shows your custom categories. Select the Generators or Effects tab.\n"
            "- **Drag & Drop**: Drag a plugin from the Left Table and drop it into a folder in the Right Tree.\n"
            "- **Manage Folders**: Click **Create Folder** to build custom categories.\n"
            "- **Rename & Delete**: Select any custom plugin preset or folder and click **Rename** or **Remove**.\n\n"
            "### 3. Settings Tools\n"
            "- **Auto-Sort by Vendor**: Automatically copies all uncategorized plugins into vendor-named folders.\n"
            "- **Redundancy Checker**: Finds plugins that exist in multiple formats inside your custom folders "
            "and lets you delete the lower-priority duplicates.\n\n"
            "### 4. Safety Features\n"
            "- **Loop Protection**: Built-in protection against Windows symlink and directory junction loops.\n"
            "- **Auto-Backup**: Keep backups enabled in Settings to automatically zip your database before scan changes.\n"
            "- **Crash Log**: All background errors are written to `crash.log` in the application folder."
        )
        layout.addWidget(text)

        btn_box = QDialogButtonBox(QDialogButtonBox.Ok, self)
        btn_box.accepted.connect(self.accept)
        layout.addWidget(btn_box)


# ==============================================================================
# Redundancy Checker Dialog
# ==============================================================================

class RedundancyCheckerDialog(QDialog):
    """
    Scans custom_triplets for plugins with the same name+type in multiple formats,
    shows checkboxes for lower-priority copies, and deletes on confirm.
    """
    def __init__(self, parent: "FLPluginDatabaseOrganizer"):
        super().__init__(parent)
        self.main_win = parent
        self.manager = parent.manager
        self.setWindowTitle("Redundancy Checker")
        self.setMinimumSize(560, 420)
        self.setModal(True)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        info = QLabel(
            "The following plugin copies exist in multiple formats inside your Plugin Index.\n"
            "Lower-priority formats are pre-checked. Review and press Delete Selected to clean up."
        )
        info.setWordWrap(True)
        info.setObjectName("heroSubtitle")
        layout.addWidget(info)

        self.list_widget = QListWidget(self)
        self.list_widget.setSelectionMode(QAbstractItemView.NoSelection)
        layout.addWidget(self.list_widget)

        self._redundant: List[PluginTriplet] = []
        self._populate()

        count_lbl = QLabel(f"{len(self._redundant)} redundant preset(s) found.")
        count_lbl.setObjectName("sectionLabel")
        layout.addWidget(count_lbl)

        btn_row = QHBoxLayout()
        check_all_btn = QPushButton("Check All")
        check_all_btn.clicked.connect(self._check_all)
        uncheck_all_btn = QPushButton("Uncheck All")
        uncheck_all_btn.clicked.connect(self._uncheck_all)
        btn_row.addWidget(check_all_btn)
        btn_row.addWidget(uncheck_all_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        btns = QDialogButtonBox(self)
        self.delete_btn = btns.addButton("Delete Selected", QDialogButtonBox.DestructiveRole)
        self.delete_btn.setObjectName("dangerBtn")
        close_btn = btns.addButton("Close", QDialogButtonBox.RejectRole)
        self.delete_btn.clicked.connect(self._delete_selected)
        close_btn.clicked.connect(self.reject)
        layout.addWidget(btns)

        if not self._redundant:
            self.delete_btn.setEnabled(False)
            info.setText("✅ No redundant copies found in your Plugin Index. Everything looks clean!")

    def _populate(self) -> None:
        # Group custom_triplets by (name_lower, type)
        groups: dict = {}
        for t in self.manager.custom_triplets:
            key = (t.name.lower(), t.type or "")
            groups.setdefault(key, []).append(t)

        priority_map = {
            fmt.lower(): idx
            for idx, fmt in enumerate(self.manager.format_priority)
        }

        for _, group in groups.items():
            if len(group) < 2:
                continue
            sorted_group = sorted(group, key=lambda t: priority_map.get((t.format or "").lower(), 999))
            # Best copy = index 0, redundant = rest
            for t in sorted_group[1:]:
                self._redundant.append(t)
                label = (
                    f"{t.name}  [{t.format or '?'}]  "
                    f"— {t.fst_path.parent.relative_to(self.manager.db_path).as_posix()}"
                )
                item = QListWidgetItem(label)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked)
                item.setData(Qt.UserRole, t)
                self.list_widget.addItem(item)

    def _check_all(self) -> None:
        for i in range(self.list_widget.count()):
            self.list_widget.item(i).setCheckState(Qt.Checked)

    def _uncheck_all(self) -> None:
        for i in range(self.list_widget.count()):
            self.list_widget.item(i).setCheckState(Qt.Unchecked)

    def _delete_selected(self) -> None:
        to_delete: List[PluginTriplet] = []
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item.checkState() == Qt.Checked:
                to_delete.append(item.data(Qt.UserRole))

        if not to_delete:
            QMessageBox.information(self, "Nothing Selected", "Check at least one item to delete.")
            return

        confirm = QMessageBox.warning(
            self, "Confirm Delete",
            f"Permanently delete {len(to_delete)} preset(s) from the Plugin Index?\nThis cannot be undone.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        errors = []
        for t in to_delete:
            try:
                self.manager.delete_plugin(t.fst_path)
            except Exception as e:
                errors.append(str(e))

        if errors:
            QMessageBox.warning(self, "Some Errors", "\n".join(errors))

        self.accept()
        self.main_win._run_scan()


# ==============================================================================
# Settings Dialog
# ==============================================================================

class SettingsDialog(QDialog):
    """
    Modal dialog for application preferences:
      - Theme selection
      - Format priority ordering
      - Auto-backup toggle
      - Ignore-pattern list
      - Auto-Sort by Vendor
      - Redundancy Checker
    """
    def __init__(self, parent: "FLPluginDatabaseOrganizer", is_workspace_active: bool = False):
        super().__init__(parent)
        self.main_win = parent
        self.is_workspace_active = is_workspace_active
        self.setWindowTitle("Settings")
        self.setMinimumWidth(460)
        self.setMinimumHeight(580)
        self.setModal(True)
        self._build_ui()

    def _build_ui(self) -> None:
        # Use a scroll area so the dialog works at any DPI
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll)

        container = QWidget()
        scroll.setWidget(container)
        layout = QVBoxLayout(container)
        layout.setSpacing(14)
        layout.setContentsMargins(20, 20, 20, 20)

        # ── Theme ──────────────────────────────────────────────────────────────
        self._section(layout, "Theme")
        self.theme_combo = QComboBox(self)
        self.theme_combo.addItems(["Dark Mode", "Light Mode"])
        self.theme_combo.setCurrentIndex(0 if self.main_win.is_dark_mode else 1)
        layout.addWidget(self.theme_combo)

        # ── Format Priority ────────────────────────────────────────────────────
        self._section(layout, "Format Priority  (drag to reorder — top = highest)")
        self.format_list = QListWidget(self)
        self.format_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.format_list.setFixedHeight(110)
        for fmt in self.main_win.manager.format_priority:
            self.format_list.addItem(QListWidgetItem(fmt))
        layout.addWidget(self.format_list)

        # ── Scan Options ───────────────────────────────────────────────────────
        self._section(layout, "Scan Options")
        self.auto_backup_chk = QCheckBox("Automatically backup database before each scan", self)
        self.auto_backup_chk.setChecked(self.main_win.auto_backup_enabled)
        layout.addWidget(self.auto_backup_chk)

        # ── Ignore Patterns ────────────────────────────────────────────────────
        self._section(layout, "Ignore Patterns  (one glob per line, e.g. Demo*, *Trial*)")
        self.ignore_edit = QTextEdit(self)
        self.ignore_edit.setPlaceholderText("Demo*\n*Trial*")
        self.ignore_edit.setFixedHeight(70)
        self.ignore_edit.setPlainText("\n".join(self.main_win.manager.ignore_patterns))
        layout.addWidget(self.ignore_edit)

        # ── Auto-Sort by Vendor ────────────────────────────────────────────────
        self._section(layout, "Auto-Sort by Vendor")
        desc1 = QLabel(
            "Reads vendor metadata from all uncategorized plugins and copies each one\n"
            "into a vendor-named folder inside Effects/ or Generators/."
        )
        desc1.setObjectName("heroSubtitle")
        desc1.setWordWrap(True)
        layout.addWidget(desc1)

        autosort_btn = QPushButton("▶  Run Auto-Sort", self)
        autosort_btn.setObjectName("actionBtn")
        autosort_btn.clicked.connect(self._run_auto_sort)
        if not self.is_workspace_active:
            autosort_btn.setEnabled(False)
            autosort_btn.setToolTip("Please run an initial scan to unlock this feature.")
        layout.addWidget(autosort_btn)

        # ── Redundancy Checker ─────────────────────────────────────────────────
        self._section(layout, "Redundancy Checker")
        desc2 = QLabel(
            "Finds plugins that exist in your custom folders in multiple formats\n"
            "(e.g. Serum as both VST and VST3) and lets you delete the lower-priority copies."
        )
        desc2.setObjectName("heroSubtitle")
        desc2.setWordWrap(True)
        layout.addWidget(desc2)

        redundancy_btn = QPushButton("🔍  Check for Duplicates", self)
        redundancy_btn.clicked.connect(self._open_redundancy_checker)
        if not self.is_workspace_active:
            redundancy_btn.setEnabled(False)
            redundancy_btn.setToolTip("Please run an initial scan to unlock this feature.")
        layout.addWidget(redundancy_btn)

        layout.addStretch()

        # ── OK / Cancel ────────────────────────────────────────────────────────
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        btns.accepted.connect(self._apply)
        btns.rejected.connect(self.reject)
        outer.addWidget(btns)
        outer.setContentsMargins(12, 0, 12, 12)

    def _section(self, layout: QVBoxLayout, text: str) -> None:
        lbl = QLabel(text, self)
        lbl.setObjectName("sectionLabel")
        layout.addWidget(lbl)

    def _apply(self) -> None:
        # Theme
        if self.theme_combo.currentIndex() == 0:
            self.main_win.apply_dark_theme()
        else:
            self.main_win.apply_light_theme()

        # Format priority
        self.main_win.manager.format_priority = [
            self.format_list.item(i).text()
            for i in range(self.format_list.count())
        ]

        # Auto-backup
        self.main_win.auto_backup_enabled = self.auto_backup_chk.isChecked()

        # Ignore patterns
        raw = self.ignore_edit.toPlainText()
        self.main_win.manager.ignore_patterns = [
            p.strip() for p in raw.splitlines() if p.strip()
        ]

        self.accept()

    def _run_auto_sort(self) -> None:
        uncategorized_count = sum(
            1 for t in self.main_win.manager.active_installed_triplets.values()
            if t.status == "Uncategorized"
        )
        if uncategorized_count == 0:
            QMessageBox.information(
                self, "Auto-Sort",
                "All plugins are already categorized — nothing to sort!"
            )
            return

        confirm = QMessageBox.question(
            self, "Auto-Sort by Vendor",
            f"This will copy {uncategorized_count} uncategorized plugin(s) into "
            f"vendor-named folders.\n\nContinue?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
        )
        if confirm != QMessageBox.Yes:
            return

        self.accept()  # Close settings before starting the background job
        self.main_win._run_auto_sort_async()

    def _open_redundancy_checker(self) -> None:
        dlg = RedundancyCheckerDialog(self.main_win)
        dlg.exec()


# ==============================================================================
# Custom Table & Tree widgets
# ==============================================================================

class InstalledPluginsTable(QTableWidget):
    """Left-pane table with custom MIME drag packing."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)

    def startDrag(self, supported_actions: Qt.DropActions) -> None:
        indexes = self.selectedIndexes()
        if not indexes:
            return
        row = indexes[0].row()
        name_item = self.item(row, 0)
        type_item = self.item(row, 2)
        if not name_item or not type_item:
            return

        plugin_name = name_item.text()
        plugin_type = type_item.text()

        mime = QMimeData()
        mime.setData(
            "application/x-fl-plugin-triplet",
            f"{plugin_name}|{plugin_type}".encode("utf-8"),
        )

        drag = QDrag(self)
        drag.setMimeData(mime)

        is_dark = getattr(self.window(), "is_dark_mode", True)
        px = QPixmap(130, 36)
        px.fill(QColor("#ff8c00" if is_dark else "#2c3e50"))
        p = QPainter(px)
        p.setPen(QColor("#121212" if is_dark else "#ffffff"))
        p.drawText(px.rect(), Qt.AlignCenter, plugin_name)
        p.end()

        drag.setPixmap(px)
        drag.setHotSpot(QPoint(65, 18))
        drag.exec(supported_actions)


class CustomPluginTreeWidget(QTreeWidget):
    """
    Right-pane tree with drop-target visual highlighting.
    Accepts both external MIME drops (copy) and internal drags (move).
    Qt's built-in internal-move model is fully overridden via dropEvent().
    """

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        manager: Optional[FLPluginManager] = None,
        plugin_type: str = "Effect",
        main_window: Optional[QMainWindow] = None,
    ):
        super().__init__(parent)
        self.manager = manager
        self.plugin_type = plugin_type
        self.main_window = main_window

        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDropIndicatorShown(False)
        self.header().setVisible(False)

    # ---- Helpers ----

    def _resolve_target_path(self, pos: QPoint) -> Path:
        """Returns the folder path that the drop position maps to."""
        item = self.itemAt(pos)
        folder_name = "Effects" if self.plugin_type == "Effect" else "Generators"
        root_path = self.manager.db_path / folder_name

        if item is None:
            return root_path.resolve()

        meta = item.data(0, Qt.UserRole) or {}
        if meta.get("is_folder"):
            return Path(meta["path"])
        parent = item.parent()
        if parent:
            pmeta = parent.data(0, Qt.UserRole) or {}
            return Path(pmeta.get("path", str(root_path)))
        return root_path.resolve()

    def _highlight_target(self, pos: QPoint) -> None:
        item = self.itemAt(pos)
        if item is None:
            self.setCurrentItem(None)
            return
        meta = item.data(0, Qt.UserRole) or {}
        if meta.get("is_folder"):
            self.setCurrentItem(item)
        else:
            self.setCurrentItem(item.parent())

    # ---- Qt drag event overrides ----

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        if mime.hasFormat("application/x-fl-plugin-triplet"):
            event.acceptProposedAction()
        elif mime.hasFormat("application/x-qabstractitemmodeldatalist"):
            selected = self.selectedItems()
            if selected:
                meta = selected[0].data(0, Qt.UserRole) or {}
                if not meta.get("is_folder", False):
                    event.acceptProposedAction()
                    return
            event.ignore()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        self._highlight_target(event.position().toPoint())
        event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        """
        Fully file-system-driven drop handler.
        External drop  → copy_plugin()  then trigger scan
        Internal drop  → move_plugin()  then trigger scan
        Qt's default model behaviour is NOT used.
        """
        mime = event.mimeData()
        target_path = self._resolve_target_path(event.position().toPoint())

        if mime.hasFormat("application/x-fl-plugin-triplet"):
            data_str = mime.data("application/x-fl-plugin-triplet").data().decode("utf-8")
            plugin_name, p_type = data_str.split("|", 1)
            triplet = self.manager.active_installed_triplets.get((plugin_name, p_type))
            if triplet:
                self.main_window.run_async(
                    self.manager.copy_plugin,
                    callback=lambda _: self.main_window.show_status(
                        f"Copied '{plugin_name}' → {target_path.name}/"
                    ),
                    triplet=triplet,
                    target_custom_path=target_path,
                )
            event.acceptProposedAction()

        elif mime.hasFormat("application/x-qabstractitemmodeldatalist"):
            selected = self.selectedItems()
            if selected:
                meta = selected[0].data(0, Qt.UserRole) or {}
                if not meta.get("is_folder", False):
                    src_path = Path(meta["path"])
                    if src_path.parent.resolve() != target_path.resolve():
                        self.main_window.run_async(
                            self.manager.move_plugin,
                            callback=lambda _: self.main_window.show_status(
                                f"Moved '{src_path.stem}' → {target_path.name}/"
                            ),
                            source_fst_path=src_path,
                            target_dir_path=target_path,
                        )
            event.acceptProposedAction()


# ==============================================================================
# Main Window
# ==============================================================================

class FLPluginDatabaseOrganizer(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("FL Studio Plugin Database Organizer")
        self.setMinimumSize(960, 660)

        # --- App state ---
        self.is_dark_mode = True
        self.auto_backup_enabled = False
        self.manager = FLPluginManager()
        self._active_threads: List[QThread] = []
        self._initial_resize_done = False   # track first-scan column sizing

        self._build_ui()
        self.apply_dark_theme()

    # =========================================================================
    # UI Construction
    # =========================================================================

    def _build_ui(self) -> None:
        self.stack = QStackedWidget(self)
        self.setCentralWidget(self.stack)

        self.stack.addWidget(self._build_welcome_page())   # index 0
        self.stack.addWidget(self._build_workspace_page()) # index 1

        self.status_bar = QStatusBar(self)
        self.setStatusBar(self.status_bar)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setFixedWidth(220)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.hide()
        self.status_bar.addPermanentWidget(self.progress_bar)

        self.show_status("Ready — select your Plugin Database path and press Start Scan")

    # ---- Page 0: Welcome ----

    def _build_welcome_page(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setAlignment(Qt.AlignCenter)
        outer.setContentsMargins(40, 40, 40, 40)
        outer.setSpacing(0)

        card = QFrame()
        card.setObjectName("welcomeCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(40, 36, 40, 36)
        card_layout.setSpacing(16)

        title = QLabel("FL Studio Plugin Database Organizer")
        title.setObjectName("heroTitle")
        title.setAlignment(Qt.AlignCenter)

        # Path row
        path_row = QHBoxLayout()
        self.welcome_path_edit = QLineEdit()
        self.welcome_path_edit.setReadOnly(True)
        self.welcome_path_edit.setText(str(self.manager.db_path))
        self.welcome_path_edit.setPlaceholderText("FL Studio Plugin Database path…")

        open_explorer_btn_w = QPushButton("📂")
        open_explorer_btn_w.setToolTip("Open database folder in Explorer")
        open_explorer_btn_w.setFixedWidth(36)
        open_explorer_btn_w.clicked.connect(self._open_in_explorer)

        welcome_browse_btn = QPushButton("Browse…")
        welcome_browse_btn.clicked.connect(self._browse_path)

        settings_btn = QPushButton("Settings ⚙")
        settings_btn.setToolTip("Settings")
        settings_btn.clicked.connect(self._open_settings)

        help_btn = QPushButton("Help")
        help_btn.setToolTip("User Guide")
        help_btn.clicked.connect(self._open_help)

        path_row.addWidget(self.welcome_path_edit)
        path_row.addWidget(open_explorer_btn_w)
        path_row.addWidget(welcome_browse_btn)
        path_row.addWidget(settings_btn)
        path_row.addWidget(help_btn)

        self.start_scan_btn = QPushButton("▶  Start Scan")
        self.start_scan_btn.setObjectName("scanBtn")
        self.start_scan_btn.clicked.connect(self._start_first_scan)
        self.start_scan_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        card_layout.addWidget(title)
        card_layout.addSpacing(8)
        card_layout.addLayout(path_row)
        card_layout.addSpacing(12)
        card_layout.addWidget(self.start_scan_btn, alignment=Qt.AlignCenter)

        outer.addWidget(card)
        return page

    # ---- Page 1: Workspace ----

    def _build_workspace_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # --- Workspace header ---
        header = QFrame()
        header.setObjectName("panel")
        header.setMaximumHeight(55)
        hbox = QHBoxLayout(header)
        hbox.setContentsMargins(12, 6, 12, 6)

        self.ws_path_edit = QLineEdit()
        self.ws_path_edit.setReadOnly(True)
        self.ws_path_edit.setText(str(self.manager.db_path))

        open_explorer_btn_ws = QPushButton("📂")
        open_explorer_btn_ws.setToolTip("Open database folder in Explorer")
        open_explorer_btn_ws.setFixedWidth(36)
        open_explorer_btn_ws.clicked.connect(self._open_in_explorer)

        ws_browse_btn = QPushButton("Browse…")
        ws_browse_btn.clicked.connect(self._browse_path)

        self.backup_btn = QPushButton("Backup", self)
        self.backup_btn.setObjectName("actionBtn")
        self.backup_btn.clicked.connect(self._backup_database)

        self.refresh_btn = QPushButton("Refresh", self)
        self.refresh_btn.setObjectName("actionBtn")
        self.refresh_btn.clicked.connect(self._run_scan)

        self.settings_btn = QPushButton("Settings ⚙", self)
        self.settings_btn.setToolTip("Settings")
        self.settings_btn.clicked.connect(self._open_settings)

        self.ws_help_btn = QPushButton("Help", self)
        self.ws_help_btn.setToolTip("User Guide")
        self.ws_help_btn.clicked.connect(self._open_help)

        hbox.addWidget(QLabel("Path:"))
        hbox.addWidget(self.ws_path_edit)
        hbox.addWidget(open_explorer_btn_ws)
        hbox.addWidget(ws_browse_btn)
        hbox.addWidget(self.backup_btn)
        hbox.addWidget(self.refresh_btn)
        hbox.addWidget(self.settings_btn)
        hbox.addWidget(self.ws_help_btn)
        layout.addWidget(header)

        # --- Filter bar ---
        filter_bar = QFrame()
        filter_bar.setObjectName("panel")
        filter_bar.setMaximumHeight(50)
        fbox = QHBoxLayout(filter_bar)
        fbox.setContentsMargins(12, 6, 12, 6)

        fbox.addWidget(QLabel("Search:"))
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter by name or vendor…")
        self.search_input.textChanged.connect(self._populate_table)
        fbox.addWidget(self.search_input)

        fbox.addWidget(QLabel("Filter:"))
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["All Plugins", "Uncategorized Only", "Categorized Only"])
        self.filter_combo.currentIndexChanged.connect(self._populate_table)
        fbox.addWidget(self.filter_combo)
        layout.addWidget(filter_bar)

        # --- Main splitter: Left table / Right trees ---
        splitter = QSplitter(Qt.Horizontal)

        # Left — Installed Plugins
        left_w = QWidget()
        lv = QVBoxLayout(left_w)
        lv.setContentsMargins(0, 0, 4, 0)
        lv.setSpacing(4)
        lv.addWidget(self._section_label("Installed Plugins  (drag to Plugin Index ▶)"))

        self.table = InstalledPluginsTable()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["Name", "Vendor", "Type", "Format", "Status"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setSortingEnabled(True)
        lv.addWidget(self.table)
        splitter.addWidget(left_w)

        # Right — Plugin Index
        right_w = QWidget()
        rv = QVBoxLayout(right_w)
        rv.setContentsMargins(4, 0, 0, 0)
        rv.setSpacing(4)
        rv.addWidget(self._section_label("Plugin Index  (drop target)"))

        self.tab_widget = QTabWidget()

        self.generators_tree = CustomPluginTreeWidget(
            None, self.manager, "Generator", self
        )
        self.generators_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.generators_tree.customContextMenuRequested.connect(
            lambda pos: self._show_context_menu(self.generators_tree, pos)
        )

        self.effects_tree = CustomPluginTreeWidget(
            None, self.manager, "Effect", self
        )
        self.effects_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.effects_tree.customContextMenuRequested.connect(
            lambda pos: self._show_context_menu(self.effects_tree, pos)
        )

        self.tab_widget.addTab(self.generators_tree, "Generators")
        self.tab_widget.addTab(self.effects_tree, "Effects")
        rv.addWidget(self.tab_widget)

        # Tree action buttons
        btn_row = QHBoxLayout()
        for label, slot in [
            ("Create Folder", self._create_folder),
            ("Rename", self._rename_selected),
            ("Remove", self._remove_selected),
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            btn_row.addWidget(btn)
        rv.addLayout(btn_row)

        splitter.addWidget(right_w)
        splitter.setSizes([430, 530])
        layout.addWidget(splitter, stretch=1)

        return page

    def _section_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("font-weight: bold; font-size: 10pt;")
        return lbl

    # =========================================================================
    # Theming
    # =========================================================================

    def apply_dark_theme(self) -> None:
        self.is_dark_mode = True
        self.setStyleSheet(DARK_THEME_QSS)

    def apply_light_theme(self) -> None:
        self.is_dark_mode = False
        self.setStyleSheet(LIGHT_THEME_QSS)

    def _open_settings(self) -> None:
        is_active = (self.stack.currentIndex() == 1)
        dlg = SettingsDialog(self, is_workspace_active=is_active)
        dlg.exec()
        if is_active:
            self._populate_table()

    def _open_help(self) -> None:
        dlg = HelpDialog(self)
        dlg.exec()

    def _open_in_explorer(self) -> None:
        subprocess.Popen(["explorer", str(self.manager.db_path)])

    # =========================================================================
    # Async Threading
    # =========================================================================

    def _start_first_scan(self) -> None:
        """Called by the Welcome Page Start Scan button."""
        self.start_scan_btn.setEnabled(False)
        self.start_scan_btn.setText("Scanning…")
        self._run_scan(on_success=self._transition_to_workspace)

    def _run_scan(self, on_success=None) -> None:
        """Launches a background ScanWorker."""
        if self.auto_backup_enabled and self.manager.db_path.exists():
            self._do_backup_zip(silent=True)

        self._set_ui_enabled(False)
        self._show_loading(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.show_status("Scanning plugin database…")

        thread = QThread(self)
        worker = ScanWorker(self.manager)
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.progress.connect(self._on_scan_progress)
        worker.status_message.connect(self._update_status_bar)
        worker.finished.connect(self._on_scan_success)
        worker.error.connect(self._on_scan_error)

        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.error.connect(thread.quit)
        worker.error.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)

        self._current_scan_thread = thread
        self._current_scan_worker = worker   # Keep alive!
        self._current_scan_callback = on_success

        self._active_threads.append(thread)
        thread.start()

    def run_async(self, func, callback=None, status_prefix="Working", **kwargs) -> None:
        """
        Launches a GenericWorker for file operations (copy / move / delete).
        After the worker finishes it automatically rescans.
        """
        self._set_ui_enabled(False)
        self._show_loading(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        thread = QThread(self)
        worker = GenericWorker(self.manager, func, status_prefix, **kwargs)
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.progress.connect(self._on_generic_progress)
        worker.status_message.connect(self._update_status_bar)
        worker.finished.connect(self._on_generic_success)
        worker.error.connect(self._on_generic_error)

        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.error.connect(thread.quit)
        worker.error.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)

        self._current_generic_thread = thread
        self._current_generic_worker = worker   # Keep alive!
        self._current_generic_callback = callback

        self._active_threads.append(thread)
        thread.start()

    def _run_auto_sort_async(self) -> None:
        """Launches the AutoSortWorker in a background thread."""
        self._set_ui_enabled(False)
        self._show_loading(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.show_status("Auto-sorting plugins by vendor…")

        thread = QThread(self)
        worker = AutoSortWorker(self.manager)
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.progress.connect(self._on_scan_progress)
        worker.status_message.connect(self._update_status_bar)
        worker.finished.connect(self._on_autosort_done)
        worker.error.connect(self._on_scan_error)

        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.error.connect(thread.quit)
        worker.error.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)

        self._current_scan_thread = thread
        self._current_scan_worker = worker
        self._current_scan_callback = None

        self._active_threads.append(thread)
        thread.start()

    # ---- Thread callbacks (always on the main thread via Qt queued connections) ----

    @Slot(str)
    def _update_status_bar(self, msg: str) -> None:
        self.show_status(msg)

    @Slot(int, str)
    def _on_scan_progress(self, pct: int, label: str) -> None:
        self.progress_bar.setValue(pct)

    @Slot(int, str)
    def _on_generic_progress(self, pct: int, label: str) -> None:
        self.progress_bar.setValue(pct)

    @Slot()
    def _on_scan_success(self) -> None:
        thread = getattr(self, "_current_scan_thread", None)
        if thread:
            thread.quit()
            if thread in self._active_threads:
                self._active_threads.remove(thread)
            self._current_scan_thread = None
        self._current_scan_worker = None

        self._set_ui_enabled(True)
        self._show_loading(False)
        self._refresh_views()
        self.show_status(f"Scan complete — {len(self.manager.active_installed_triplets)} plugins indexed")

        callback = getattr(self, "_current_scan_callback", None)
        if callback:
            self._current_scan_callback = None
            callback()

    @Slot(int)
    def _on_autosort_done(self, count: int) -> None:
        thread = getattr(self, "_current_scan_thread", None)
        if thread:
            thread.quit()
            if thread in self._active_threads:
                self._active_threads.remove(thread)
            self._current_scan_thread = None
        self._current_scan_worker = None

        self._set_ui_enabled(True)
        self._show_loading(False)
        self._refresh_views()
        self.show_status(f"Auto-sort complete — {count} plugin(s) sorted by vendor")

        if count > 0:
            QMessageBox.information(
                self, "Auto-Sort Complete",
                f"✅ {count} plugin(s) have been copied into vendor-named folders.\n"
                "The Plugin Index has been refreshed."
            )
        else:
            QMessageBox.information(
                self, "Auto-Sort",
                "All plugins are already categorized — nothing to sort!"
            )

    @Slot(str)
    def _on_scan_error(self, err_msg: str) -> None:
        thread = getattr(self, "_current_scan_thread", None)
        if thread:
            thread.quit()
            if thread in self._active_threads:
                self._active_threads.remove(thread)
            self._current_scan_thread = None
        self._current_scan_worker = None

        logging.error("Background scan/sort error:\n%s", err_msg)

        self._set_ui_enabled(True)
        self._show_loading(False)
        self.progress_bar.setRange(0, 100)
        self.start_scan_btn.setEnabled(True)
        self.start_scan_btn.setText("▶  Start Scan")
        self.show_status("An error occurred")
        QMessageBox.critical(
            self, "Operation Failed",
            f"An error occurred during the background operation:\n\n{err_msg}",
        )

    @Slot(object)
    def _on_generic_success(self, result) -> None:
        thread = getattr(self, "_current_generic_thread", None)
        if thread:
            thread.quit()
            if thread in self._active_threads:
                self._active_threads.remove(thread)
            self._current_generic_thread = None
        self._current_generic_worker = None

        self._set_ui_enabled(True)
        self._show_loading(False)
        self.progress_bar.setRange(0, 100)
        self._refresh_views()

        callback = getattr(self, "_current_generic_callback", None)
        if callback:
            self._current_generic_callback = None
            callback(result)
        self.show_status("Ready")

    @Slot(str)
    def _on_generic_error(self, err_msg: str) -> None:
        thread = getattr(self, "_current_generic_thread", None)
        if thread:
            thread.quit()
            if thread in self._active_threads:
                self._active_threads.remove(thread)
            self._current_generic_thread = None
        self._current_generic_worker = None

        logging.error("Background file-op error:\n%s", err_msg)

        self._set_ui_enabled(True)
        self._show_loading(False)
        self.progress_bar.setRange(0, 100)
        self.show_status("An error occurred")
        QMessageBox.critical(
            self, "Operation Failed",
            f"An error occurred during the background operation:\n\n{err_msg}",
        )

    def _transition_to_workspace(self) -> None:
        """Switch the stacked widget to the Workspace page after the first scan."""
        self._initial_resize_done = False  # will trigger resize once on next populate
        self.ws_path_edit.setText(str(self.manager.db_path))
        self.stack.setCurrentIndex(1)

    # ---- UI enable / disable helpers ----

    def _set_ui_enabled(self, enabled: bool) -> None:
        for w in [
            self.start_scan_btn, self.welcome_path_edit,
            self.backup_btn, self.refresh_btn, self.settings_btn,
            self.table, self.generators_tree, self.effects_tree,
            self.tab_widget, self.search_input, self.filter_combo,
        ]:
            w.setEnabled(enabled)

    def _show_loading(self, show: bool) -> None:
        self.setCursor(Qt.WaitCursor if show else Qt.ArrowCursor)
        self.progress_bar.setVisible(show)

    # =========================================================================
    # UI Refresh / Populate  (performance-optimised)
    # =========================================================================

    def _refresh_views(self) -> None:
        self._populate_table()
        self._populate_trees()

    def _populate_table(self) -> None:
        self.table.setUpdatesEnabled(False)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)

        search = self.search_input.text().lower()
        status_filter = self.filter_combo.currentText()

        rows = []
        for t in self.manager.active_installed_triplets.values():
            if search and search not in t.name.lower() and (
                not t.vendor or search not in t.vendor.lower()
            ):
                continue
            if status_filter == "Uncategorized Only" and t.status != "Uncategorized":
                continue
            if status_filter == "Categorized Only" and t.status != "Categorized":
                continue
            rows.append(t)

        self.table.setRowCount(len(rows))
        for row, t in enumerate(rows):
            self.table.setItem(row, 0, QTableWidgetItem(t.name))
            self.table.setItem(row, 1, QTableWidgetItem(t.vendor or "Unknown"))
            self.table.setItem(row, 2, QTableWidgetItem(t.type or "Unknown"))
            self.table.setItem(row, 3, QTableWidgetItem(t.format or "Unknown"))

            if t.status == "Categorized":
                paths_str = ", ".join(p.as_posix() for p in t.custom_paths)
                si = QTableWidgetItem(f"✔ {paths_str}")
                si.setForeground(QColor("#00e676" if self.is_dark_mode else "#1e824c"))
            else:
                si = QTableWidgetItem("Uncategorized")
                si.setForeground(QColor("#ff5252" if self.is_dark_mode else "#c0392b"))
            self.table.setItem(row, 4, si)

            for col in range(5):
                item = self.table.item(row, col)
                if item:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)

        self.table.setSortingEnabled(True)

        # Only do the expensive resizeColumnsToContents on the very first populate
        if not self._initial_resize_done:
            self.table.resizeColumnsToContents()
            self._initial_resize_done = True

        self.table.setUpdatesEnabled(True)

    def _get_expanded_paths(self, tree: QTreeWidget) -> set:
        expanded = set()
        def traverse(item: QTreeWidgetItem):
            if item.isExpanded():
                meta = item.data(0, Qt.UserRole)
                if meta and meta.get("is_folder") and "path" in meta:
                    expanded.add(meta["path"])
            for i in range(item.childCount()):
                traverse(item.child(i))

        root = tree.invisibleRootItem()
        for i in range(root.childCount()):
            traverse(root.child(i))
        return expanded

    def _restore_expanded_paths(self, tree: QTreeWidget, expanded: set) -> None:
        if not expanded:
            return
        def traverse(item: QTreeWidgetItem):
            meta = item.data(0, Qt.UserRole)
            if meta and meta.get("is_folder") and meta.get("path") in expanded:
                item.setExpanded(True)
            for i in range(item.childCount()):
                traverse(item.child(i))

        root = tree.invisibleRootItem()
        for i in range(root.childCount()):
            traverse(root.child(i))

    def _populate_trees(self) -> None:
        # Save expanded states before clearing
        gen_expanded = self._get_expanded_paths(self.generators_tree)
        eff_expanded = self._get_expanded_paths(self.effects_tree)

        for tree in (self.generators_tree, self.effects_tree):
            tree.setUpdatesEnabled(False)
            tree.clear()
            tree.setUpdatesEnabled(True)

        if self.manager.generators_tree:
            self.generators_tree.setUpdatesEnabled(False)
            self._fill_tree_node(
                self.generators_tree,
                self.generators_tree.invisibleRootItem(),
                self.manager.generators_tree,
            )
            self._restore_expanded_paths(self.generators_tree, gen_expanded)
            self.generators_tree.setUpdatesEnabled(True)

        if self.manager.effects_tree:
            self.effects_tree.setUpdatesEnabled(False)
            self._fill_tree_node(
                self.effects_tree,
                self.effects_tree.invisibleRootItem(),
                self.manager.effects_tree,
            )
            self._restore_expanded_paths(self.effects_tree, eff_expanded)
            self.effects_tree.setUpdatesEnabled(True)

    def _fill_tree_node(
        self,
        tree: CustomPluginTreeWidget,
        parent_item: QTreeWidgetItem,
        folder_node: CustomFolderNode,
    ) -> None:
        for subfolder in folder_node.subfolders:
            fi = QTreeWidgetItem(parent_item)
            fi.setText(0, f"📁  {subfolder.name}")
            fi.setData(0, Qt.UserRole, {"is_folder": True, "path": str(subfolder.path)})
            self._fill_tree_node(tree, fi, subfolder)

        for plugin in folder_node.plugins:
            pi = QTreeWidgetItem(parent_item)
            pi.setText(0, f"⚡  {plugin.name}")
            pi.setData(0, Qt.UserRole, {
                "is_folder": False,
                "path": str(plugin.fst_path),
                "name": plugin.name,
                "type": plugin.type,
            })

    # =========================================================================
    # Header / Path Actions
    # =========================================================================

    def _browse_path(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Select FL Studio Plugin Database Folder", str(self.manager.db_path)
        )
        if chosen:
            self.manager.db_path = Path(chosen).resolve()
            self.welcome_path_edit.setText(str(self.manager.db_path))
            self.ws_path_edit.setText(str(self.manager.db_path))
            self.show_status(f"Path updated: {self.manager.db_path}")

    def _backup_database(self) -> None:
        if not self.manager.db_path.exists():
            QMessageBox.critical(self, "Backup Error", "Database directory does not exist.")
            return
        zip_path = self._do_backup_zip(silent=False)
        if zip_path:
            msg = QMessageBox(self)
            msg.setWindowTitle("Backup Complete")
            msg.setIcon(QMessageBox.Information)
            msg.setText(f"Database backed up successfully.\n\nSaved to:\n{zip_path}")
            show_btn = msg.addButton("Show in Explorer", QMessageBox.ActionRole)
            msg.addButton(QMessageBox.Ok)
            msg.exec()
            if msg.clickedButton() == show_btn:
                subprocess.run(["explorer", "/select,", str(zip_path)])

    def _do_backup_zip(self, silent: bool = False) -> Optional[Path]:
        db = self.manager.db_path
        backup_dir = db.parent / "Backup"
        try:
            backup_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            zip_path = (backup_dir / f"plugin_database_backup_{ts}.zip").resolve()
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
                for root, _, files in os.walk(db):
                    for file in files:
                        fp = Path(root) / file
                        zf.write(fp, fp.relative_to(db))
            self.show_status(f"Backup saved: {zip_path.name}")
            return zip_path
        except Exception as e:
            if not silent:
                QMessageBox.critical(self, "Backup Error", f"Failed to create backup:\n{e}")
            self.show_status(f"Backup failed: {e}")
            return None

    # =========================================================================
    # Tree CRUD Actions
    # =========================================================================

    def _active_tree(self) -> CustomPluginTreeWidget:
        return self.generators_tree if self.tab_widget.currentIndex() == 0 else self.effects_tree

    def _create_folder(self) -> None:
        tree = self._active_tree()
        selected = tree.selectedItems()
        meta = selected[0].data(0, Qt.UserRole) if selected else {}
        if meta.get("is_folder"):
            parent_dir = Path(meta["path"])
        else:
            cat = "Effects" if tree.plugin_type == "Effect" else "Generators"
            parent_dir = self.manager.db_path / cat

        name, ok = QInputDialog.getText(
            self, "Create Folder", f"New folder name under '{parent_dir.name}':"
        )
        if ok and name.strip():
            new_dir = parent_dir / name.strip()
            if new_dir.exists():
                QMessageBox.warning(self, "Create Folder", "A folder with that name already exists.")
                return
            try:
                new_dir.mkdir(parents=True)
                self.show_status(f"Created folder: {name.strip()}")
                self._run_scan()
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))

    def _rename_selected(self) -> None:
        tree = self._active_tree()
        selected = tree.selectedItems()
        if not selected:
            QMessageBox.information(self, "Rename", "Select an item first.")
            return

        meta = selected[0].data(0, Qt.UserRole)
        curr = Path(meta["path"])
        is_folder = meta.get("is_folder", False)

        default_text = curr.name if is_folder else curr.stem
        new_name, ok = QInputDialog.getText(
            self, "Rename", f"New name for '{curr.name}':", text=default_text
        )
        if ok and new_name.strip():
            try:
                if is_folder:
                    target = curr.parent / new_name.strip()
                    if target.exists():
                        raise FileExistsError(f"'{new_name}' already exists.")
                    curr.rename(target)
                else:
                    rename_triplet(curr, new_name.strip())
                self.show_status(f"Renamed to '{new_name.strip()}'")
                self._run_scan()
            except Exception as e:
                QMessageBox.critical(self, "Rename Error", str(e))

    def _remove_selected(self) -> None:
        tree = self._active_tree()
        selected = tree.selectedItems()
        if not selected:
            QMessageBox.information(self, "Remove", "Select an item first.")
            return

        meta = selected[0].data(0, Qt.UserRole)
        target = Path(meta["path"])
        is_folder = meta.get("is_folder", False)

        if is_folder:
            confirm = QMessageBox.warning(
                self, "Delete Folder",
                f"Permanently delete folder '{target.name}' and ALL its contents?\n"
                "This cannot be undone.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if confirm == QMessageBox.Yes:
                try:
                    shutil.rmtree(target)
                    self.show_status(f"Deleted folder: {target.name}")
                    self._run_scan()
                except Exception as e:
                    QMessageBox.critical(self, "Delete Error", str(e))
        else:
            confirm = QMessageBox.question(
                self, "Delete Preset",
                f"Delete '{target.name}' from the Plugin Index?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if confirm == QMessageBox.Yes:
                self.run_async(
                    self.manager.delete_plugin,
                    callback=lambda _: self.show_status(f"Deleted: {target.name}"),
                    status_prefix="Deleting",
                    fst_path=target,
                )

    def _show_context_menu(self, tree: CustomPluginTreeWidget, pos: QPoint) -> None:
        item = tree.itemAt(pos)
        menu = QMenu(self)
        create_act = menu.addAction("📁  Create Folder Here")
        rename_act = menu.addAction("✏  Rename")
        remove_act = menu.addAction("🗑  Remove")
        if not item:
            rename_act.setEnabled(False)
            remove_act.setEnabled(False)
        action = menu.exec(tree.mapToGlobal(pos))
        if action == create_act:
            self._create_folder()
        elif action == rename_act:
            self._rename_selected()
        elif action == remove_act:
            self._remove_selected()

    # =========================================================================
    # Status bar
    # =========================================================================

    def show_status(self, message: str, timeout: int = 6000) -> None:
        self.status_bar.showMessage(message, timeout)


# ==============================================================================
# Entry point with Splash Screen + Logging
# ==============================================================================

def main() -> None:
    # ---- Configure crash logger ----
    log_path = Path(__file__).parent / "crash.log"
    logging.basicConfig(
        filename=str(log_path),
        level=logging.ERROR,
        format="%(asctime)s  %(levelname)s  %(message)s",
    )

    def _global_excepthook(exc_type, exc_value, exc_tb):
        logging.error(
            "Unhandled exception",
            exc_info=(exc_type, exc_value, exc_tb),
        )
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _global_excepthook

    # ---- Launch Qt app ----
    app = QApplication(sys.argv)

    # --- Splash screen ---
    px = QPixmap(500, 210)
    px.fill(QColor("#1e1e1e"))
    p = QPainter(px)
    p.setPen(QColor("#ff8c00"))
    p.drawRect(0, 0, 499, 209)
    p.setPen(QColor("#ffffff"))
    f = p.font()
    f.setFamily("Segoe UI")
    f.setPointSize(13)
    f.setBold(True)
    p.setFont(f)
    p.drawText(px.rect(), Qt.AlignCenter, "Loading FL Studio Plugin Database Organizer…")
    p.end()

    splash = QSplashScreen(px, Qt.WindowStaysOnTopHint)
    splash.show()
    app.processEvents()

    window = FLPluginDatabaseOrganizer()
    window.show()
    splash.finish(window)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
