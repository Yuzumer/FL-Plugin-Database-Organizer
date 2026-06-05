"""
FL Studio Plugin Database Organizer Backend Engine.
This module provides classes and functions to manage, scan, parse,
and organize FL Studio's plugin database.
"""

import os
import shutil
import hashlib
import winreg
import fnmatch
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Tuple, Callable

# Default format priority for de-duplication
DEFAULT_FORMAT_PRIORITY = ["VST3", "CLAP", "VST", "Fruity"]


@dataclass
class PluginTriplet:
    """
    Represents a group of files associated with a single plugin representation
    (preset, metadata, and thumbnail).
    """
    name: str                           # Stem of the .fst file (e.g., "Serum")
    fst_path: Path                      # Absolute path to the .fst file
    nfo_path: Optional[Path] = None     # Absolute path to the .nfo file (if exists)
    png_path: Optional[Path] = None     # Absolute path to the .png file (if exists)

    # Metadata extracted from .nfo and path
    vendor: Optional[str] = None        # Extracted from ps_file_vendorname_0
    type: Optional[str] = None          # "Effect" or "Generator"
    format: Optional[str] = None        # "VST", "VST3", "CLAP", "Fruity"

    # File hash of the .fst file for exact categorization mapping
    fst_hash: Optional[str] = None

    # De-duplication and resolution fields
    resolved_png_path: Optional[Path] = None  # Fallback thumbnail from another format
    status: str = "Uncategorized"             # "Uncategorized" or "Categorized"
    custom_paths: List[Path] = field(default_factory=list)  # Custom folder paths


@dataclass
class CustomFolderNode:
    """
    Represents a folder node in the treemap index of custom database subdirectories.
    """
    name: str
    path: Path                          # Absolute directory path
    relative_path: Path                 # Path relative to the database root
    subfolders: List['CustomFolderNode'] = field(default_factory=list)
    plugins: List[PluginTriplet] = field(default_factory=list)


def get_default_plugin_database_path() -> Path:
    """
    Detects the default FL Studio Plugin Database path on Windows.
    Attempts to read the Documents folder from the Windows registry first,
    then falls back to standard profile locations.
    """
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders"
        ) as key:
            personal_dir = winreg.QueryValueEx(key, "Personal")[0]
            path = Path(personal_dir) / "Image-Line" / "FL Studio" / "Presets" / "Plugin database"
            if path.exists():
                return path.resolve()
    except Exception:
        pass

    home = Path(os.path.expanduser("~"))
    paths_to_try = [
        home / "Documents" / "Image-Line" / "FL Studio" / "Presets" / "Plugin database",
        home / "OneDrive" / "Documents" / "Image-Line" / "FL Studio" / "Presets" / "Plugin database"
    ]
    for p in paths_to_try:
        if p.exists():
            return p.resolve()

    return paths_to_try[0].resolve()


def find_triplet_files(fst_path: Path) -> Tuple[Optional[Path], Optional[Path]]:
    """
    Scans the directory of the given .fst path and finds matching .nfo and .png
    files case-insensitively by base name.
    """
    nfo_path = None
    png_path = None

    parent = fst_path.parent
    if not parent.exists():
        return None, None

    stem_lower = fst_path.stem.lower()

    try:
        for item in parent.iterdir():
            if item.is_file() and item.stem.lower() == stem_lower:
                ext_lower = item.suffix.lower()
                if ext_lower == '.nfo':
                    nfo_path = item.resolve()
                elif ext_lower == '.png':
                    png_path = item.resolve()
    except OSError:
        pass

    return nfo_path, png_path


def parse_nfo(nfo_path: Path) -> Dict[str, str]:
    """
    Parses an FL Studio .nfo file to extract metadata key-value pairs.
    Handles multiple encodings and corrupted/empty file reads safely.
    """
    metadata = {}
    if not nfo_path.exists():
        return metadata

    encodings = ['utf-8', 'utf-16', 'cp1252', 'latin-1']
    content = None

    for encoding in encodings:
        try:
            with open(nfo_path, 'r', encoding=encoding) as f:
                content = f.read()
            break
        except (UnicodeDecodeError, OSError, ValueError):
            continue

    if content is None:
        return metadata

    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith(';'):
            continue
        if '=' in line:
            parts = line.split('=', 1)
            key = parts[0].strip()
            val = parts[1].strip()
            metadata[key] = val

    return metadata


def calculate_file_hash(path: Path) -> Optional[str]:
    """
    Calculates MD5 hash of a file for exact relationship matching.
    Returns None if file cannot be read.
    """
    if not path.exists():
        return None
    hasher = hashlib.md5()
    try:
        with open(path, 'rb') as f:
            buf = f.read(8192)
            while len(buf) > 0:
                hasher.update(buf)
                buf = f.read(8192)
        return hasher.hexdigest()
    except OSError:
        return None


def determine_type_and_format(path: Path, db_path: Path) -> Tuple[Optional[str], Optional[str]]:
    """
    Extracts plugin Type (Effect/Generator) and Format (VST/VST3/CLAP/Fruity)
    from its path relative to the plugin database root.
    """
    try:
        rel_path = path.resolve().relative_to(db_path.resolve())
    except ValueError:
        rel_path = path

    parts = [p.lower() for p in rel_path.parts]

    plugin_type = None
    if 'effects' in parts:
        plugin_type = "Effect"
    elif 'generators' in parts:
        plugin_type = "Generator"

    plugin_format = None
    if 'vst3' in parts:
        plugin_format = "VST3"
    elif 'clap' in parts:
        plugin_format = "CLAP"
    elif 'vst' in parts:
        plugin_format = "VST"
    elif 'fruity' in parts:
        plugin_format = "Fruity"

    return plugin_type, plugin_format


class FLPluginManager:
    """
    Main manager engine for scanning, indexing, de-duplicating, mapping,
    and modifying the FL Studio Plugin Database.
    """
    def __init__(
        self,
        db_path: Optional[Path] = None,
        format_priority: Optional[List[str]] = None,
        ignore_patterns: Optional[List[str]] = None,
    ):
        path_val = db_path or get_default_plugin_database_path()
        self.db_path = Path(os.path.normpath(str(path_val))).resolve()
        self.format_priority = format_priority or list(DEFAULT_FORMAT_PRIORITY)
        # Glob-style patterns (e.g. "Demo*", "*Trial*") to skip during scan
        self.ignore_patterns: List[str] = ignore_patterns or []

        self.installed_triplets: List[PluginTriplet] = []
        self.custom_triplets: List[PluginTriplet] = []
        self.active_installed_triplets: Dict[Tuple[str, str], PluginTriplet] = {}

        self.effects_tree: Optional[CustomFolderNode] = None
        self.generators_tree: Optional[CustomFolderNode] = None

        self._cached_installed_triplets: Optional[List[PluginTriplet]] = None
        self.load_settings()

    def get_settings_file_path(self) -> Path:
        try:
            from PySide6.QtCore import QStandardPaths
            config_dir = QStandardPaths.writableLocation(QStandardPaths.AppConfigLocation)
            if not config_dir:
                return Path("settings.json").resolve()
            return Path(config_dir) / "settings.json"
        except Exception:
            return Path("settings.json").resolve()

    def load_settings(self) -> None:
        path = self.get_settings_file_path()
        if not path.exists():
            return
        try:
            import json
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            db_path_str = data.get("db_path", "")
            if db_path_str:
                self.db_path = Path(os.path.normpath(db_path_str)).resolve()
            
            format_priority = data.get("format_priority", None)
            if format_priority is not None:
                self.format_priority = format_priority
                
            ignore_patterns = data.get("ignore_patterns", None)
            if ignore_patterns is not None:
                self.ignore_patterns = ignore_patterns
        except Exception:
            pass

    def save_settings(self, is_dark_mode: bool = True, auto_backup_enabled: bool = False) -> None:
        path = self.get_settings_file_path()
        try:
            os.makedirs(path.parent, exist_ok=True)
            import json
            existing_data = {}
            if path.exists():
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        existing_data = json.load(f)
                except Exception:
                    pass
            
            data = {
                "is_dark_mode": existing_data.get("is_dark_mode", is_dark_mode),
                "auto_backup_enabled": existing_data.get("auto_backup_enabled", auto_backup_enabled),
                "db_path": str(self.db_path) if self.db_path else "",
                "format_priority": self.format_priority,
                "ignore_patterns": self.ignore_patterns,
            }
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
        except Exception:
            pass

    def clear_installed_cache(self) -> None:
        self._cached_installed_triplets = None

    # ------------------------------------------------------------------
    # Public: primary scan entry-point
    # ------------------------------------------------------------------

    def _find_fst_files_safely(self, dir_path: Path, visited_dirs: Optional[set] = None) -> List[Path]:
        """
        Recursively finds all .fst files under dir_path safely, protecting against
        symlink / junction loops.
        """
        if visited_dirs is None:
            visited_dirs = set()

        files_found = []
        if not dir_path.exists() or not dir_path.is_dir():
            return files_found

        try:
            resolved_path = dir_path.resolve()
        except OSError:
            return files_found

        if resolved_path in visited_dirs:
            return files_found
        visited_dirs.add(resolved_path)

        try:
            for item in dir_path.iterdir():
                if item.is_dir():
                    files_found.extend(self._find_fst_files_safely(item, visited_dirs))
                elif item.is_file() and item.suffix.lower() == '.fst':
                    files_found.append(item)
        except OSError:
            pass

        return files_found

    def scan(self, force_installed_scan: bool = False, progress_callback: Optional[Callable[[int, str], None]] = None) -> None:
        """
        Full two-pass scan:
          Pass 1 – count total .fst files in Installed/ to compute percentages.
          Pass 2 – parse each file, emit progress, build triplets.
        Afterward rebuilds custom trees, deduplicates, and maps relationships.

        progress_callback(pct: int, label: str) is called on each file processed.
        """
        self.installed_triplets.clear()
        self.custom_triplets.clear()
        self.active_installed_triplets.clear()

        installed_dir = self.db_path / "Installed"

        if not force_installed_scan and self._cached_installed_triplets is not None:
            # Load from cache
            self.installed_triplets = [
                PluginTriplet(
                    name=t.name,
                    fst_path=t.fst_path,
                    nfo_path=t.nfo_path,
                    png_path=t.png_path,
                    vendor=t.vendor,
                    type=t.type,
                    format=t.format,
                    fst_hash=t.fst_hash,
                    resolved_png_path=t.resolved_png_path,
                    status="Uncategorized",
                    custom_paths=[]
                ) for t in self._cached_installed_triplets
            ]
            if progress_callback:
                progress_callback(90, "Loading cached installed index…")
        else:
            # --- Pass 1: count total .fst files ---
            total_fst = 0
            if installed_dir.exists() and installed_dir.is_dir():
                total_fst = len(self._find_fst_files_safely(installed_dir))

            # --- Pass 2: scan with progress ---
            self._scan_installed_folder(total_fst, progress_callback)
            # Save cache
            self._cached_installed_triplets = [
                PluginTriplet(
                    name=t.name,
                    fst_path=t.fst_path,
                    nfo_path=t.nfo_path,
                    png_path=t.png_path,
                    vendor=t.vendor,
                    type=t.type,
                    format=t.format,
                    fst_hash=t.fst_hash,
                    resolved_png_path=t.resolved_png_path,
                    status=t.status,
                    custom_paths=list(t.custom_paths)
                ) for t in self.installed_triplets
            ]

        # Build custom trees (with loop protection)
        self.effects_tree = self._build_custom_tree(self.db_path / "Effects")
        self.generators_tree = self._build_custom_tree(self.db_path / "Generators")

        # Deduplicate and map
        self._deduplicate_installed()
        self.map_relationships()

        if progress_callback:
            progress_callback(100, "Done")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _is_ignored(self, name: str) -> bool:
        """Returns True if name matches any user-supplied ignore pattern."""
        for pattern in self.ignore_patterns:
            if fnmatch.fnmatch(name, pattern):
                return True
        return False

    def _scan_installed_folder(
        self,
        total_fst: int,
        progress_callback: Optional[Callable[[int, str], None]],
    ) -> None:
        installed_dir = self.db_path / "Installed"
        if not installed_dir.exists() or not installed_dir.is_dir():
            return

        current_index = 0
        last_emitted_pct = -1
        fst_files = self._find_fst_files_safely(installed_dir)
        for fst_path in fst_files:
            current_index += 1
            stem = fst_path.stem

            # Apply ignore patterns
            if self._is_ignored(stem):
                if progress_callback and total_fst > 0:
                    pct = int(current_index / total_fst * 100)
                    if pct != last_emitted_pct:
                        progress_callback(pct, f"Skipped: {stem}")
                        last_emitted_pct = pct
                continue

            nfo_path, png_path = find_triplet_files(fst_path)

            vendor = None
            if nfo_path:
                metadata = parse_nfo(nfo_path)
                for k, v in metadata.items():
                    if k.lower() == 'ps_file_vendorname_0':
                        vendor = v
                        break

            plugin_type, plugin_format = determine_type_and_format(fst_path, self.db_path)
            fst_hash = calculate_file_hash(fst_path)

            triplet = PluginTriplet(
                name=stem,
                fst_path=fst_path.resolve(),
                nfo_path=nfo_path,
                png_path=png_path,
                vendor=vendor,
                type=plugin_type,
                format=plugin_format,
                fst_hash=fst_hash,
            )
            self.installed_triplets.append(triplet)

            # Emit progress signal
            if progress_callback and total_fst > 0:
                pct = int(current_index / total_fst * 100)
                if pct != last_emitted_pct:
                    progress_callback(pct, stem)
                    last_emitted_pct = pct

    def _build_custom_tree(self, dir_path: Path, visited_dirs: Optional[set] = None) -> Optional[CustomFolderNode]:
        if not dir_path.exists() or not dir_path.is_dir():
            return None

        if visited_dirs is None:
            visited_dirs = set()

        try:
            resolved_path = dir_path.resolve()
        except OSError:
            return None

        if resolved_path in visited_dirs:
            return None
        visited_dirs.add(resolved_path)

        node = CustomFolderNode(
            name=dir_path.name,
            path=resolved_path,
            relative_path=resolved_path.relative_to(self.db_path.resolve()),
        )

        try:
            for item in sorted(dir_path.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
                if item.is_dir():
                    if item.name.lower() == 'installed':
                        continue
                    sub_node = self._build_custom_tree(item, visited_dirs)
                    if sub_node:
                        node.subfolders.append(sub_node)
                elif item.is_file() and item.suffix.lower() == '.fst':
                    if self._is_ignored(item.stem):
                        continue
                    nfo_path, png_path = find_triplet_files(item)

                    vendor = None
                    if nfo_path:
                        metadata = parse_nfo(nfo_path)
                        for k, v in metadata.items():
                            if k.lower() == 'ps_file_vendorname_0':
                                vendor = v
                                break

                    plugin_type, plugin_format = determine_type_and_format(item, self.db_path)
                    fst_hash = calculate_file_hash(item)

                    triplet = PluginTriplet(
                        name=item.stem,
                        fst_path=item.resolve(),
                        nfo_path=nfo_path,
                        png_path=png_path,
                        vendor=vendor,
                        type=plugin_type,
                        format=plugin_format,
                        fst_hash=fst_hash,
                    )
                    node.plugins.append(triplet)
                    self.custom_triplets.append(triplet)
        except OSError:
            pass

        return node

    def _deduplicate_installed(self) -> None:
        groups: Dict[Tuple[str, str], List[PluginTriplet]] = {}
        for triplet in self.installed_triplets:
            key = (triplet.name.lower(), (triplet.type or "").lower())
            groups.setdefault(key, []).append(triplet)

        priority_map = {fmt.lower(): idx for idx, fmt in enumerate(self.format_priority)}

        def get_priority(t: PluginTriplet) -> int:
            return priority_map.get((t.format or "").lower(), 999)

        for _, triplets in groups.items():
            sorted_triplets = sorted(triplets, key=get_priority)
            active = sorted_triplets[0]

            if active.png_path and active.png_path.exists():
                active.resolved_png_path = active.png_path
            else:
                for t in sorted_triplets:
                    if t.png_path and t.png_path.exists():
                        active.resolved_png_path = t.png_path
                        break

            self.active_installed_triplets[(active.name, active.type or "")] = active

    def map_relationships(self) -> None:
        """
        Maps relationships between installed triplets and custom folder triplets.
        Updates status and custom_paths on each installed triplet.
        """
        for inst in self.installed_triplets:
            inst.status = "Uncategorized"
            inst.custom_paths.clear()

            matched = []
            for cust in self.custom_triplets:
                if inst.fst_hash and cust.fst_hash and inst.fst_hash == cust.fst_hash:
                    matched.append(cust)
                elif inst.name.lower() == cust.name.lower() and inst.type == cust.type:
                    if inst.format and cust.format:
                        if inst.format.lower() == cust.format.lower():
                            matched.append(cust)
                    else:
                        matched.append(cust)

            if matched:
                inst.status = "Categorized"
                for cust in matched:
                    try:
                        rel_dir = cust.fst_path.parent.relative_to(self.db_path)
                    except ValueError:
                        rel_dir = cust.fst_path.parent
                    if rel_dir not in inst.custom_paths:
                        inst.custom_paths.append(rel_dir)

    # ------------------------------------------------------------------
    # NFO helper
    # ------------------------------------------------------------------

    def _write_or_update_nfo_bitmap(
        self,
        nfo_source_path: Optional[Path],
        nfo_dest_path: Path,
        plugin_name: str,
        fallback_png_used: bool,
    ) -> None:
        lines = []
        chosen_encoding = 'utf-8'

        if nfo_source_path and nfo_source_path.exists():
            content = None
            for encoding in ['utf-8', 'utf-16', 'cp1252', 'latin-1']:
                try:
                    with open(nfo_source_path, 'r', encoding=encoding) as f:
                        content = f.read()
                        chosen_encoding = encoding
                    break
                except (UnicodeDecodeError, OSError, ValueError):
                    continue

            if content is not None:
                bitmap_found = False
                for line in content.splitlines():
                    stripped = line.strip()
                    if stripped.lower().startswith('bitmap='):
                        if fallback_png_used:
                            key_part = line.split('=', 1)[0]
                            lines.append(f"{key_part}={plugin_name}.png")
                        else:
                            lines.append(line)
                        bitmap_found = True
                    else:
                        lines.append(line)

                if not bitmap_found and fallback_png_used:
                    lines.append(f"Bitmap={plugin_name}.png")

                try:
                    with open(nfo_dest_path, 'w', encoding=chosen_encoding) as f:
                        f.write('\n'.join(lines) + '\n')
                except OSError:
                    pass
                return

        if fallback_png_used:
            try:
                with open(nfo_dest_path, 'w', encoding='utf-8') as f:
                    f.write(f"Bitmap={plugin_name}.png\n")
            except OSError:
                pass

    # ------------------------------------------------------------------
    # File operations (do NOT call self.scan internally —
    # the GUI layer triggers a fresh scan after each op via the worker)
    # ------------------------------------------------------------------

    def copy_plugin(
        self,
        triplet: PluginTriplet,
        target_custom_path: Path,
    ) -> Tuple[Path, Optional[Path], Optional[Path]]:
        """
        Copies a plugin triplet from Installed/ into a custom folder.
        Does NOT trigger a rescan; caller is responsible for scheduling one.
        """
        dest_dir = (
            target_custom_path.resolve()
            if target_custom_path.is_absolute()
            else (self.db_path / target_custom_path).resolve()
        )
        dest_dir.mkdir(parents=True, exist_ok=True)

        dest_fst = dest_dir / triplet.fst_path.name
        dest_nfo = dest_dir / triplet.fst_path.with_suffix('.nfo').name
        dest_png = dest_dir / triplet.fst_path.with_suffix('.png').name

        shutil.copy2(triplet.fst_path, dest_fst)

        fallback_used = False
        source_png = None
        if triplet.png_path and triplet.png_path.exists():
            source_png = triplet.png_path
        elif triplet.resolved_png_path and triplet.resolved_png_path.exists():
            source_png = triplet.resolved_png_path
            fallback_used = True

        if source_png:
            shutil.copy2(source_png, dest_png)

        if triplet.nfo_path and triplet.nfo_path.exists():
            self._write_or_update_nfo_bitmap(triplet.nfo_path, dest_nfo, triplet.name, fallback_used)
        elif fallback_used:
            self._write_or_update_nfo_bitmap(None, dest_nfo, triplet.name, fallback_used)

        copied_nfo = dest_nfo if (triplet.nfo_path and triplet.nfo_path.exists()) or fallback_used else None
        copied_png = dest_png if source_png else None

        return dest_fst, copied_nfo, copied_png

    def move_plugin(
        self,
        source_fst_path: Path,
        target_dir_path: Path,
    ) -> Tuple[Path, Optional[Path], Optional[Path]]:
        """
        Moves a custom plugin triplet to a different folder.
        Does NOT trigger a rescan; caller is responsible for scheduling one.
        """
        src_fst = (
            source_fst_path.resolve()
            if source_fst_path.is_absolute()
            else (self.db_path / source_fst_path).resolve()
        )
        dest_dir = (
            target_dir_path.resolve()
            if target_dir_path.is_absolute()
            else (self.db_path / target_dir_path).resolve()
        )

        if not src_fst.exists():
            raise FileNotFoundError(f"Source preset file not found: {src_fst}")

        dest_dir.mkdir(parents=True, exist_ok=True)
        src_nfo, src_png = find_triplet_files(src_fst)

        dest_fst = dest_dir / src_fst.name
        shutil.move(str(src_fst), str(dest_fst))

        dest_nfo = None
        if src_nfo and src_nfo.exists():
            dest_nfo = dest_dir / src_nfo.name
            shutil.move(str(src_nfo), str(dest_nfo))

        dest_png = None
        if src_png and src_png.exists():
            dest_png = dest_dir / src_png.name
            shutil.move(str(src_png), str(dest_png))

        return dest_fst, dest_nfo, dest_png

    def delete_plugin(self, fst_path: Path) -> None:
        """
        Deletes a plugin preset triplet from a custom directory.
        Does NOT trigger a rescan; caller is responsible for scheduling one.
        """
        abs_fst = (
            fst_path.resolve()
            if fst_path.is_absolute()
            else (self.db_path / fst_path).resolve()
        )

        if not abs_fst.exists():
            raise FileNotFoundError(f"Preset file not found: {abs_fst}")

        nfo_path, png_path = find_triplet_files(abs_fst)

        abs_fst.unlink()
        if nfo_path and nfo_path.exists():
            nfo_path.unlink()
        if png_path and png_path.exists():
            png_path.unlink()
