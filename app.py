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
import resources_rc

# ==============================================================================
# QSS Stylesheets
# ==============================================================================

DARK_THEME_QSS = """
QMainWindow {
    background-color: #111112;
}
QDialog, SettingsDialog {
    background-color: #121214;
}
QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {
    background-color: #121214;
    border: none;
}
QWidget {
    color: #ffffff;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 10pt;
}
QFrame#panel {
    background-color: #18181c;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 0px;
}
QFrame#welcomeCard {
    background-color: #18181c;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 0px;
}
QLabel {
    color: #ffffff;
    font-weight: 500;
    background-color: transparent;
}
QLabel#heroTitle {
    color: #ffffff;
    font-size: 22pt;
    font-weight: bold;
    background-color: transparent;
}
QLabel#heroSubtitle {
    color: #a0a0a5;
    font-size: 10pt;
    background-color: transparent;
}
QLabel#sectionLabel {
    color: #ff6b00;
    font-size: 9pt;
    font-weight: bold;
    background-color: transparent;
}
QLineEdit, QComboBox, QTextEdit {
    background-color: #18181c;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 0px;
    padding: 4px 8px;
    color: #ffffff;
}
QLineEdit:focus, QComboBox:focus, QTextEdit:focus {
    border: 1px solid #ff6b00;
}
QPushButton {
    background-color: #222228;
    border: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: 0px;
    padding: 8px 16px;
    color: #ffffff;
    font-weight: normal;
}
QPushButton:hover {
    background-color: #2e2e36;
    border-color: rgba(255, 255, 255, 0.25);
}
QPushButton:pressed {
    background-color: #111112;
}
QPushButton:disabled {
    background-color: #18181c;
    color: #8e8e93;
    border-color: rgba(255, 255, 255, 0.04);
}
QPushButton#settingsBtn {
    background-color: #ff6b00;
    color: #111112;
    font-weight: bold;
    border: none;
    border-radius: 0px;
    padding: 8px 16px;
}
QPushButton#settingsBtn:hover {
    background-color: #ff8533;
}
QPushButton#settingsBtn:pressed {
    background-color: #cc5600;
}
QPushButton#secondaryBtn {
    background-color: #222228;
    border: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: 0px;
    padding: 8px 16px;
    color: #ffffff;
    font-weight: normal;
}
QPushButton#secondaryBtn:hover {
    background-color: #2e2e36;
    border-color: rgba(255, 255, 255, 0.25);
}
QPushButton#secondaryBtn:pressed {
    background-color: #111112;
}
QPushButton#scanBtn {
    background-color: #ff6b00;
    color: #111112;
    border: none;
    font-size: 13pt;
    font-weight: bold;
    border-radius: 0px;
    padding: 14px 40px;
}
QPushButton#scanBtn:hover {
    background-color: #ff8533;
}
QPushButton#dangerBtn {
    background-color: #c0392b;
    color: #ffffff;
    border: none;
    border-radius: 0px;
}
QPushButton#dangerBtn:hover {
    background-color: #e74c3c;
}
QTableWidget, QTreeWidget, QTreeView {
    background-color: #18181c;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 0px;
    gridline-color: rgba(255, 255, 255, 0.04);
    color: #ffffff;
    alternate-background-color: transparent;
}
QTableWidget::item {
    background-color: transparent;
    padding: 6px;
    padding-left: 10px;
}
QTableCornerButton::section {
    background-color: #111112;
    border: none;
}
QHeaderView {
    background-color: #1a1a20;
    border: none;
}
QHeaderView::section {
    background-color: #1a1a20;
    color: #ffffff;
    padding: 6px;
    border: none;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    font-weight: bold;
}
QHeaderView::up-arrow {
    image: url(:/icons/sort_up.svg);
    width: 12px;
    height: 12px;
}
QHeaderView::down-arrow {
    image: url(:/icons/sort_down.svg);
    width: 12px;
    height: 12px;
}
QTreeView::branch:has-children:!has-siblings:closed,
QTreeView::branch:closed:has-children:has-siblings {
    border-image: none;
    image: url(:/icons/branch_closed.svg);
}
QTreeView::branch:open:has-children:!has-siblings,
QTreeView::branch:open:has-children:has-siblings {
    border-image: none;
    image: url(:/icons/branch_open.svg);
}
QTreeView::branch {
    background: transparent;
    background-color: transparent;
    border: none;
}
QTreeView::branch:selected, QTreeView::branch:selected:!active {
    background-color: transparent;
}
QTreeView {
    outline: none;
    show-decoration-selected: 0;
}
QTreeView::item, QTreeWidget::item {
    background: transparent;
    background-color: transparent;
    border: none;
    color: #ffffff;
    padding-top: 3px;
    padding-bottom: 3px;
    outline: none;
}
QTreeView::item:hover, QTreeWidget::item:hover {
    background-color: rgba(255, 255, 255, 0.04);
    color: #ffffff;
}
QTreeView[dragActive="true"]::item:drop-active, QTreeWidget[dragActive="true"]::item:drop-active {
    background-color: rgba(255, 107, 0, 0.15);
    color: #ffffff;
    border: 1px solid #ff6b00;
}
QTreeView::item:selected, QTreeView::item:selected:active, QTreeView::item:selected:!active,
QTreeWidget::item:selected, QTreeWidget::item:selected:active, QTreeWidget::item:selected:!active {
    background-color: #2a2a30;
    color: #ffffff;
    border-left: 3px solid #ff6b00;
}
QTreeView::drop-indicator {
    background: #ff6b00;
    height: 2px;
}
QTabWidget::pane {
    border: 1px solid rgba(255, 255, 255, 0.08);
    background-color: #18181c;
    border-radius: 0px;
}
QTabBar::tab {
    background-color: #25252a;
    color: #8e8e93;
    padding: 8px 16px;
    border-top-left-radius: 0px;
    border-top-right-radius: 0px;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-bottom: none;
}
QTabBar::tab:selected {
    background-color: #18181c;
    color: #ffffff;
    border-bottom: 2px solid #ff6b00;
}
QScrollBar:vertical {
    background: #111112;
    width: 8px;
    margin: 0px;
}
QScrollBar::handle:vertical {
    background: #4a4a52;
    min-height: 20px;
    border-radius: 0px;
}
QScrollBar::handle:vertical:hover {
    background: #ff6b00;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    background: none;
    border: none;
    height: 0px;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
}
QScrollBar:horizontal {
    background: #111112;
    height: 8px;
    margin: 0px;
}
QScrollBar::handle:horizontal {
    background: #4a4a52;
    min-width: 20px;
    border-radius: 0px;
}
QScrollBar::handle:horizontal:hover {
    background: #ff6b00;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    background: none;
    border: none;
    width: 0px;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: none;
}
QStatusBar {
    background-color: #111112;
    color: #8e8e93;
    border-top: 1px solid rgba(255, 255, 255, 0.08);
}
QProgressBar {
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 0px;
    text-align: center;
    background-color: #18181c;
    color: #ffffff;
}
QProgressBar::chunk {
    background-color: #ff6b00;
}
QListWidget {
    background-color: #18181c;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 0px;
    color: #ffffff;
}
QListWidget::item:selected {
    background-color: #ff6b00;
    color: #111112;
}
QCheckBox {
    color: #ffffff;
    spacing: 8px;
    background-color: transparent;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: 0px;
    background-color: #18181c;
}
QCheckBox::indicator:checked {
    background-color: #ff6b00;
    border-color: #ff6b00;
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
    image: url(:/icons/branch_closed_light.svg);
}
QTreeView::branch:open:has-children:!has-siblings,
QTreeView::branch:open:has-children:has-siblings {
    border-image: none;
    image: url(:/icons/branch_open_light.svg);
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

    def __init__(self, manager: FLPluginManager, force_installed_scan: bool = False):
        super().__init__()
        self.manager = manager
        self.force_installed_scan = force_installed_scan

    @Slot()
    def run(self) -> None:
        try:
            self.manager.scan(force_installed_scan=self.force_installed_scan, progress_callback=self._on_progress)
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
            
            import inspect
            try:
                sig = inspect.signature(self.func)
                if "progress_signal" in sig.parameters:
                    self.kwargs["progress_signal"] = self.progress
                if "status_message" in sig.parameters:
                    self.kwargs["status_message"] = self.status_message
            except Exception:
                pass

            result = self.func(*self.args, **self.kwargs)
            self.progress.emit(50, "Refreshing index…")
            self.status_message.emit(f"{self.status_prefix} (50%): Refreshing index…")
            self.manager.scan(force_installed_scan=False)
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


class RestoreWorker(QObject):
    progress = Signal(int, str)
    status_message = Signal(str)
    finished = Signal()
    error = Signal(str)

    def __init__(self, manager: FLPluginManager, backup_zip_path: str):
        super().__init__()
        self.manager = manager
        self.backup_zip_path = Path(backup_zip_path)

    @Slot()
    def run(self) -> None:
        try:
            import stat
            import zipfile
            import shutil
            import os
            
            db_path = self.manager.db_path
            
            self.progress.emit(10, "Deleting existing custom folders…")
            self.status_message.emit("Deleting existing custom folders…")
            
            # Delete existing custom folders
            for base in ["Effects", "Generators"]:
                base_dir = db_path / base
                if base_dir.exists() and base_dir.is_dir():
                    for root, dirs, files in os.walk(base_dir, topdown=False):
                        for f in files:
                            f_path = Path(root) / f
                            try:
                                os.chmod(f_path, stat.S_IWRITE)
                                f_path.unlink()
                            except Exception:
                                pass
                        for d in dirs:
                            d_path = Path(root) / d
                            try:
                                os.chmod(d_path, stat.S_IWRITE)
                                d_path.rmdir()
                            except Exception:
                                pass
                    try:
                        shutil.rmtree(base_dir, ignore_errors=True)
                    except Exception as e:
                        logging.warning("Failed to remove base_dir %s: %s", base_dir, e)
            
            self.progress.emit(40, "Extracting backup files…")
            self.status_message.emit("Extracting backup files…")
            
            permission_warning_needed = False
            with zipfile.ZipFile(self.backup_zip_path, 'r') as zf:
                members = zf.infolist()
                total = len(members)
                for idx, member in enumerate(members):
                    dest_file = db_path / member.filename
                    
                    try:
                        dest_file.relative_to(db_path)
                    except ValueError:
                        continue
                        
                    dest_file.parent.mkdir(parents=True, exist_ok=True)
                    
                    if dest_file.exists() and dest_file.is_file():
                        try:
                            os.chmod(dest_file, stat.S_IWRITE)
                        except Exception:
                            pass
                            
                    try:
                        zf.extract(member, db_path)
                    except PermissionError as pe:
                        permission_warning_needed = True
                        logging.warning("Permission denied while extracting %s: %s", member.filename, pe)
                    except Exception as e:
                        logging.error("Failed to extract %s: %s", member.filename, e)
                    
                    if total > 0:
                        pct = 40 + int(50 * (idx + 1) / total)
                        self.progress.emit(pct, f"Extracting: {member.filename}")
                        self.status_message.emit(f"Extracting ({pct}%): {member.filename}")
            
            self.progress.emit(95, "Extraction completed…")
            self.status_message.emit("Extraction complete, preparing database rescan…")
            self.finished.emit()
        except Exception:
            tb = traceback.format_exc()
            logging.error("RestoreWorker exception:\n%s", tb)
            self.error.emit(tb)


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

        self.accept()

        def batch_delete(triplets, status_message=None, progress_signal=None):
            total = len(triplets)
            for idx, t in enumerate(triplets):
                msg = f"Deleting preset {t.name} ({idx+1}/{total})…"
                if status_message:
                    status_message.emit(msg)
                if progress_signal:
                    pct = int((idx / total) * 50)
                    progress_signal.emit(pct, msg)
                try:
                    self.manager.delete_plugin(t.fst_path)
                except Exception:
                    pass

        self.main_win.run_async(
            batch_delete,
            callback=lambda _: self.main_win.show_status(f"Deleted {len(to_delete)} redundant presets."),
            status_prefix="Deleting Redundant Presets",
            triplets=to_delete
        )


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
        self.theme_btn = QPushButton("Switch to Light Mode" if self.main_win.is_dark_mode else "Switch to Dark Mode", self)
        self.theme_btn.clicked.connect(self._toggle_theme)
        layout.addWidget(self.theme_btn)

        # ── Preset Export & Import ─────────────────────────────────────────────
        self._section(layout, "Preset Export & Import")
        preset_desc = QLabel(
            "Export the folder structure (Effects & Generators) to JSON,\n"
            "or import folders from a JSON preset file."
        )
        preset_desc.setObjectName("heroSubtitle")
        preset_desc.setWordWrap(True)
        layout.addWidget(preset_desc)

        preset_row = QHBoxLayout()
        export_btn = QPushButton("📤 Export Preset", self)
        export_btn.clicked.connect(self._export_preset)
        import_btn = QPushButton("📥 Import Preset", self)
        import_btn.clicked.connect(self._import_preset)
        preset_row.addWidget(export_btn)
        preset_row.addWidget(import_btn)
        layout.addLayout(preset_row)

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

        # ── Restore Backup ─────────────────────────────────────────────────────
        self._section(layout, "Restore Backup")
        restore_desc = QLabel("Restore your folder structures from a previously saved ZIP backup.")
        restore_desc.setObjectName("heroSubtitle")
        layout.addWidget(restore_desc)

        restore_btn = QPushButton("⏪ Restore Backup", self)
        restore_btn.clicked.connect(self._restore_backup)
        layout.addWidget(restore_btn)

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
            export_btn.setEnabled(False)
            export_btn.setToolTip("Please run an initial scan to unlock this feature.")
            import_btn.setEnabled(False)
            import_btn.setToolTip("Please run an initial scan to unlock this feature.")
            restore_btn.setEnabled(False)
            restore_btn.setToolTip("Please run an initial scan to unlock this feature.")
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

    def _toggle_theme(self) -> None:
        if self.main_win.is_dark_mode:
            self.main_win.apply_light_theme()
            self.theme_btn.setText("Switch to Dark Mode")
        else:
            self.main_win.apply_dark_theme()
            self.theme_btn.setText("Switch to Light Mode")
        self.main_win.save_settings()

    def _export_preset(self) -> None:
        path, ok = QFileDialog.getSaveFileName(
            self, "Export Folder Structure Preset", "", "JSON Files (*.json)"
        )
        if not ok or not path:
            return

        try:
            db_path = self.main_win.manager.db_path
            rel_paths = []

            for base in ["Effects", "Generators"]:
                base_dir = db_path / base
                if base_dir.exists() and base_dir.is_dir():
                    for root, dirs, _ in os.walk(base_dir):
                        for d in dirs:
                            full_path = Path(root) / d
                            try:
                                rel_path = full_path.relative_to(db_path)
                                rel_paths.append(rel_path.as_posix())
                            except ValueError:
                                continue

            import json
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"folders": rel_paths}, f, indent=4)

            QMessageBox.information(self, "Export Success", "Folder structure preset exported successfully!")
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to export preset:\n{e}")

    def _import_preset(self) -> None:
        path, ok = QFileDialog.getOpenFileName(
            self, "Import Folder Structure Preset", "", "JSON Files (*.json)"
        )
        if not ok or not path:
            return

        confirm = QMessageBox.warning(
            self, "Confirm Import",
            "This will completely wipe your current custom folders (Effects and Generators) and recreate the folder structures from the preset.\n\n"
            "This cannot be undone. Are you sure you want to continue?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm != QMessageBox.Yes:
            return

        try:
            import json
            import stat
            import shutil
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            folders = data.get("folders", [])
            db_path = self.main_win.manager.db_path

            # Wiping the custom Effects and Generators folders completely
            for base in ["Effects", "Generators"]:
                base_dir = db_path / base
                if base_dir.exists() and base_dir.is_dir():
                    for root, dirs, files in os.walk(base_dir, topdown=False):
                        for file_name in files:
                            file_path = Path(root) / file_name
                            try:
                                os.chmod(file_path, stat.S_IWRITE)
                                file_path.unlink()
                            except Exception:
                                pass
                        for dir_name in dirs:
                            dir_path = Path(root) / dir_name
                            try:
                                os.chmod(dir_path, stat.S_IWRITE)
                                dir_path.rmdir()
                            except Exception:
                                pass
                    try:
                        shutil.rmtree(base_dir, ignore_errors=True)
                    except Exception:
                        pass

            created_count = 0
            for f_rel in folders:
                # Ensure it only recreates folders inside Effects or Generators
                f_rel_clean = f_rel.replace("\\", "/").strip("/")
                parts = f_rel_clean.split("/")
                if not parts or parts[0] not in ["Effects", "Generators"]:
                    continue
                f_path = db_path / f_rel_clean
                f_path.mkdir(parents=True, exist_ok=True)
                created_count += 1

            QMessageBox.information(
                self, "Import Success",
                f"Successfully imported preset!\nCreated {created_count} directories."
            )
            self.accept()
            self.main_win._run_scan(force_installed_scan=False)
        except Exception as e:
            QMessageBox.critical(self, "Import Error", f"Failed to import preset:\n{e}")

    def _restore_backup(self) -> None:
        confirm = QMessageBox.warning(
            self, "Confirm Restore",
            "WARNING: Restoring a backup will completely replace your current custom folders (Effects and Generators).\n\n"
            "This cannot be undone. Are you sure you want to continue?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm != QMessageBox.Yes:
            return

        backup_dir = self.main_win.manager.db_path.parent / "Backup"
        if not backup_dir.exists():
            backup_dir = self.main_win.manager.db_path

        path, ok = QFileDialog.getOpenFileName(
            self, "Select Backup file to Restore", str(backup_dir), "ZIP Files (*.zip)"
        )
        if not ok or not path:
            return

        try:
            self.accept()
            self.main_win._run_restore(path)
        except Exception as e:
            QMessageBox.critical(self, "Restore Error", f"Failed to restore backup:\n{e}")

    def _apply(self) -> None:
        # Theme toggle is applied dynamically immediately, no action required here.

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
        self.main_win.save_settings()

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
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)

    def startDrag(self, supported_actions: Qt.DropActions) -> None:
        selected_rows = sorted(list(set(index.row() for index in self.selectedIndexes())))
        if not selected_rows:
            return

        items_data = []
        names = []
        for row in selected_rows:
            name_item = self.item(row, 0)
            type_item = self.item(row, 2)
            if name_item and type_item:
                items_data.append(f"{name_item.text()}|{type_item.text()}")
                names.append(name_item.text())

        if not items_data:
            return

        mime = QMimeData()
        mime.setData(
            "application/x-fl-plugin-triplet-batch",
            "\n".join(items_data).encode("utf-8"),
        )
        mime.setData(
            "application/x-fl-plugin-triplet",
            items_data[0].encode("utf-8"),
        )

        drag = QDrag(self)
        drag.setMimeData(mime)

        is_dark = getattr(self.window(), "is_dark_mode", True)
        drag_label = names[0] if len(names) == 1 else f"Copy {len(names)} Plugins"
        px = QPixmap(150, 36)
        px.fill(QColor("#ff8c00" if is_dark else "#2c3e50"))
        p = QPainter(px)
        p.setPen(QColor("#121212" if is_dark else "#ffffff"))
        p.drawText(px.rect(), Qt.AlignCenter, drag_label)
        p.end()

        drag.setPixmap(px)
        drag.setHotSpot(QPoint(75, 18))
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
        self.setProperty("dragActive", "false")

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

    # ---- Qt drag event overrides ----

    def mousePressEvent(self, event) -> None:
        item = self.itemAt(event.position().toPoint())
        if not item:
            self.clearSelection()
        super().mousePressEvent(event)

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        accepted = False
        if mime.hasFormat("application/x-fl-plugin-triplet-batch") or mime.hasFormat("application/x-fl-plugin-triplet"):
            event.acceptProposedAction()
            accepted = True
        elif mime.hasFormat("application/x-qabstractitemmodeldatalist"):
            selected = self.selectedItems()
            if selected:
                meta = selected[0].data(0, Qt.UserRole) or {}
                if not meta.get("is_folder", False):
                    event.acceptProposedAction()
                    accepted = True
        
        if accepted:
            self.setProperty("dragActive", "true")
            self.style().unpolish(self)
            self.style().polish(self)
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        self._highlight_target(event.position().toPoint())
        event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self.setProperty("dragActive", "false")
        self.setCurrentItem(None)
        self.style().unpolish(self)
        self.style().polish(self)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        """
        Fully file-system-driven drop handler.
        External drop  → copy_plugin()  then trigger scan
        Internal drop  → move_plugin()  then trigger scan
        Qt's default model behaviour is NOT used.
        """
        self.setProperty("dragActive", "false")
        self.style().unpolish(self)
        self.style().polish(self)
        mime = event.mimeData()
        target_path = self._resolve_target_path(event.position().toPoint())

        if mime.hasFormat("application/x-fl-plugin-triplet-batch") or mime.hasFormat("application/x-fl-plugin-triplet"):
            data_format = "application/x-fl-plugin-triplet-batch" if mime.hasFormat("application/x-fl-plugin-triplet-batch") else "application/x-fl-plugin-triplet"
            data_str = mime.data(data_format).data().decode("utf-8")
            
            triplets_to_copy = []
            for line in data_str.splitlines():
                if "|" in line:
                    plugin_name, p_type = line.split("|", 1)
                    triplet = self.manager.active_installed_triplets.get((plugin_name, p_type))
                    if triplet:
                        triplets_to_copy.append(triplet)

            if triplets_to_copy:
                def batch_copy(triplets, target_custom_path, progress_signal=None, status_message=None):
                    total = len(triplets)
                    for idx, triplet in enumerate(triplets):
                        msg = f"Writing preset {triplet.name} ({idx+1}/{total})…"
                        if status_message:
                            status_message.emit(msg)
                        if progress_signal:
                            pct = int((idx / total) * 50)
                            progress_signal.emit(pct, msg)
                        self.manager.copy_plugin(triplet, target_custom_path)
                    if status_message:
                        status_message.emit("Cleaning up references…")

                self.main_window.run_async(
                    batch_copy,
                    callback=lambda _: self.main_window.show_status(
                        f"Copied {len(triplets_to_copy)} plugins → {target_path.name}/"
                    ),
                    status_prefix="Copying Plugins",
                    triplets=triplets_to_copy,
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
                        def single_move(source_fst_path, target_dir_path, status_message=None, progress_signal=None):
                            if status_message:
                                status_message.emit(f"Moving {source_fst_path.stem}…")
                            if progress_signal:
                                progress_signal.emit(25, f"Moving {source_fst_path.stem}…")
                            self.manager.move_plugin(source_fst_path, target_dir_path)

                        self.main_window.run_async(
                            single_move,
                            callback=lambda _: self.main_window.show_status(
                                f"Moved '{src_path.stem}' → {target_path.name}/"
                            ),
                            status_prefix="Moving Preset",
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
        self._load_app_settings()
        self._active_threads: List[QThread] = []
        self._initial_resize_done = False   # track first-scan column sizing

        self._build_ui()
        if self.is_dark_mode:
            self.apply_dark_theme()
        else:
            self.apply_light_theme()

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

        welcome_browse_btn = QPushButton("Browse…")
        welcome_browse_btn.setObjectName("secondaryBtn")
        welcome_browse_btn.clicked.connect(self._browse_path)

        settings_btn = QPushButton("Settings")
        settings_btn.setObjectName("settingsBtn")
        settings_btn.setToolTip("Settings")
        settings_btn.clicked.connect(self._open_settings)

        help_btn = QPushButton("Help")
        help_btn.setObjectName("secondaryBtn")
        help_btn.setToolTip("User Guide")
        help_btn.clicked.connect(self._open_help)

        path_row.addWidget(self.welcome_path_edit)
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

        ws_browse_btn = QPushButton("Browse…")
        ws_browse_btn.setObjectName("secondaryBtn")
        ws_browse_btn.clicked.connect(self._browse_path)

        self.backup_btn = QPushButton("Backup plugin database", self)
        self.backup_btn.setObjectName("secondaryBtn")
        self.backup_btn.clicked.connect(self._backup_database)

        self.refresh_btn = QPushButton("Reread structure", self)
        self.refresh_btn.setObjectName("secondaryBtn")
        self.refresh_btn.clicked.connect(self._run_scan)

        self.settings_btn = QPushButton("Settings", self)
        self.settings_btn.setObjectName("settingsBtn")
        self.settings_btn.setToolTip("Settings")
        self.settings_btn.clicked.connect(self._open_settings)

        self.ws_help_btn = QPushButton("Help", self)
        self.ws_help_btn.setObjectName("secondaryBtn")
        self.ws_help_btn.setToolTip("User Guide")
        self.ws_help_btn.clicked.connect(self._open_help)

        hbox.addWidget(QLabel("Path:"))
        hbox.addWidget(self.ws_path_edit)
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
        app = QApplication.instance()
        if app:
            app.setStyleSheet(DARK_THEME_QSS)
        self.setStyleSheet(DARK_THEME_QSS)

    def apply_light_theme(self) -> None:
        self.is_dark_mode = False
        app = QApplication.instance()
        if app:
            app.setStyleSheet(LIGHT_THEME_QSS)
        self.setStyleSheet(LIGHT_THEME_QSS)

    def _load_app_settings(self) -> None:
        path = self.manager.get_settings_file_path()
        if not path.exists():
            return
        try:
            import json
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.is_dark_mode = data.get("is_dark_mode", True)
            self.auto_backup_enabled = data.get("auto_backup_enabled", False)
        except Exception as e:
            logging.error(f"Failed to load app settings: {e}")

    def save_settings(self) -> None:
        self.manager.save_settings(
            is_dark_mode=self.is_dark_mode,
            auto_backup_enabled=self.auto_backup_enabled
        )

    def _open_settings(self) -> None:
        is_active = (self.stack.currentIndex() == 1)
        dlg = SettingsDialog(self, is_workspace_active=is_active)
        dlg.exec()
        if is_active:
            self._populate_table()

    def _open_help(self) -> None:
        app_dir = Path(__file__).parent.resolve()
        pdf_path = app_dir / "help.pdf"
        if pdf_path.exists():
            os.startfile(str(pdf_path))
        else:
            md_path = app_dir / "help.md"
            if not md_path.exists():
                try:
                    with open(md_path, "w", encoding="utf-8") as f:
                        f.write(
                            "# FL Studio Plugin Database Organizer Help Guide\n\n"
                            "### Quick Instructions\n"
                            "1. Select your FL Studio Plugin database directory.\n"
                            "2. Click **Start Scan**.\n"
                            "3. Drag and drop plugins from the left panel into the custom folders on the right panel.\n"
                            "4. Use the context menu (Right-click) on tree items to rename, create, or delete folders.\n"
                            "5. Auto-Sort and Redundancy checker are available in the Settings dialog.\n"
                        )
                except Exception:
                    pass
            try:
                os.startfile(str(md_path))
            except Exception:
                pass

    # =========================================================================
    # Async Threading
    # =========================================================================

    def _start_first_scan(self) -> None:
        """Called by the Welcome Page Start Scan button."""
        self.start_scan_btn.setEnabled(False)
        self.start_scan_btn.setText("Scanning…")
        self._run_scan(on_success=self._transition_to_workspace)

    def _run_scan(self, on_success=None, force_installed_scan: bool = True) -> None:
        """Launches a background ScanWorker."""
        if self.auto_backup_enabled and self.manager.db_path.exists():
            self._do_backup_zip(silent=True)

        self._set_ui_enabled(False)
        self._show_loading(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.show_status("Scanning plugin database…")

        thread = QThread(self)
        worker = ScanWorker(self.manager, force_installed_scan=force_installed_scan)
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

    def _run_restore(self, backup_zip_path: str) -> None:
        self._set_ui_enabled(False)
        self._show_loading(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.show_status("Restoring backup…")

        thread = QThread(self)
        worker = RestoreWorker(self.manager, backup_zip_path)
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.progress.connect(self._on_scan_progress)
        worker.status_message.connect(self._update_status_bar)
        worker.finished.connect(self._on_restore_success)
        worker.error.connect(self._on_restore_error)

        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.error.connect(thread.quit)
        worker.error.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)

        self._current_restore_thread = thread
        self._current_restore_worker = worker   # Keep alive!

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
            thread.wait()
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
            thread.wait()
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
            thread.wait()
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

    @Slot()
    def _on_restore_success(self) -> None:
        thread = getattr(self, "_current_restore_thread", None)
        if thread:
            thread.quit()
            thread.wait()
            if thread in self._active_threads:
                self._active_threads.remove(thread)
            self._current_restore_thread = None
        self._current_restore_worker = None

        self.show_status("Refreshing database structure…")
        self._run_scan(on_success=self._on_restore_fully_done, force_installed_scan=True)

    def _on_restore_fully_done(self) -> None:
        QMessageBox.information(
            self, "Restore Success",
            "Backup restoration completed successfully."
        )

    @Slot(str)
    def _on_restore_error(self, err_msg: str) -> None:
        thread = getattr(self, "_current_restore_thread", None)
        if thread:
            thread.quit()
            thread.wait()
            if thread in self._active_threads:
                self._active_threads.remove(thread)
            self._current_restore_thread = None
        self._current_restore_worker = None

        logging.error("Background restore error:\n%s", err_msg)

        self._set_ui_enabled(True)
        self._show_loading(False)
        self.progress_bar.setRange(0, 100)
        self.show_status("Restore failed")
        QMessageBox.critical(
            self, "Restore Failed",
            f"An error occurred during backup restoration:\n\n{err_msg}",
        )

    @Slot(object)
    def _on_generic_success(self, result) -> None:
        thread = getattr(self, "_current_generic_thread", None)
        if thread:
            thread.quit()
            thread.wait()
            if thread in self._active_threads:
                self._active_threads.remove(thread)
            self._current_generic_thread = None
        self._current_generic_worker = None

        self._set_ui_enabled(True)
        self._show_loading(False)
        self.progress_bar.setRange(0, 100)

        callback = getattr(self, "_current_generic_callback", None)
        self._current_generic_callback = None

        def on_scan_success():
            if callback:
                callback(result)
            self.show_status("Ready")

        self._run_scan(on_success=on_scan_success, force_installed_scan=False)

    @Slot(str)
    def _on_generic_error(self, err_msg: str) -> None:
        thread = getattr(self, "_current_generic_thread", None)
        if thread:
            thread.quit()
            thread.wait()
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
            self.manager.db_path = Path(os.path.normpath(chosen)).resolve()
            self.manager.clear_installed_cache()
            self.welcome_path_edit.setText(str(self.manager.db_path))
            self.ws_path_edit.setText(str(self.manager.db_path))
            self.show_status(f"Path updated: {self.manager.db_path}")
            self.save_settings()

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
            new_dir = Path(os.path.normpath(parent_dir / name.strip())).resolve()
            if new_dir.exists():
                QMessageBox.warning(self, "Create Folder", "A folder with that name already exists.")
                return
            try:
                import os
                os.makedirs(new_dir, exist_ok=True)
                self.show_status(f"Created folder: {name.strip()}")
                self._run_scan(force_installed_scan=False)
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
                    target = Path(os.path.normpath(curr.parent / new_name.strip())).resolve()
                    if target.exists():
                        raise FileExistsError(f"'{new_name}' already exists.")
                    curr.rename(target)
                else:
                    rename_triplet(curr, new_name.strip())
                self.show_status(f"Renamed to '{new_name.strip()}'")
                self._run_scan(force_installed_scan=False)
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
                    self._run_scan(force_installed_scan=False)
                except Exception as e:
                    QMessageBox.critical(self, "Delete Error", str(e))
        else:
            confirm = QMessageBox.question(
                self, "Delete Preset",
                f"Delete '{target.name}' from the Plugin Index?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if confirm == QMessageBox.Yes:
                def single_delete(fst_path, status_message=None, progress_signal=None):
                    if status_message:
                        status_message.emit(f"Deleting preset {fst_path.stem}…")
                    if progress_signal:
                        progress_signal.emit(25, f"Deleting preset {fst_path.stem}…")
                    self.manager.delete_plugin(fst_path)
                    if progress_signal:
                        progress_signal.emit(45, "Cleaning up references…")

                self.run_async(
                    single_delete,
                    callback=lambda _: self.show_status(f"Deleted: {target.name}"),
                    status_prefix="Deleting Preset",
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
