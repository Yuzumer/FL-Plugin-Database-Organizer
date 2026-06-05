import os
import sys
import traceback
from pathlib import Path

# Insert workspace path to imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fl_plugin_manager import FLPluginManager, find_triplet_files, parse_nfo, determine_type_and_format, calculate_file_hash, PluginTriplet

class VerbosePluginManager(FLPluginManager):
    def _find_fst_files_safely(self, dir_path: Path, visited_dirs = None) -> list:
        if visited_dirs is None:
            visited_dirs = set()

        files_found = []
        if not dir_path.exists() or not dir_path.is_dir():
            return files_found

        try:
            resolved_path = dir_path.resolve()
        except OSError as e:
            print(f"  [ERROR Resolving Path] {dir_path}: {e}")
            return files_found

        if resolved_path in visited_dirs:
            print(f"  [ALREADY VISITED / LOOP DETECTED] Skip: {resolved_path}")
            return files_found
        
        visited_dirs.add(resolved_path)
        print(f"  [STMT] Entering directory: {resolved_path}")

        try:
            for item in dir_path.iterdir():
                if item.is_dir():
                    files_found.extend(self._find_fst_files_safely(item, visited_dirs))
                elif item.is_file() and item.suffix.lower() == '.fst':
                    files_found.append(item)
        except OSError as e:
            print(f"  [ERROR Reading Dir] {dir_path}: {e}")

        return files_found

    def _scan_installed_folder(self, total_fst: int, progress_callback = None) -> None:
        installed_dir = self.db_path / "Installed"
        if not installed_dir.exists() or not installed_dir.is_dir():
            print(f"  [Installed Dir Missing] {installed_dir}")
            return

        print(f"Starting Scan of Installed Folder: {installed_dir}")
        current_index = 0
        last_emitted_pct = -1
        fst_files = self._find_fst_files_safely(installed_dir)
        print(f"Total .fst files found in safely resolved traversal: {len(fst_files)}")
        
        for fst_path in fst_files:
            current_index += 1
            stem = fst_path.stem

            # Apply ignore patterns
            if self._is_ignored(stem):
                print(f"  [IGNORE] Skipping {stem}")
                continue

            print(f"Processing fst [{current_index}/{total_fst}]: {fst_path}")
            nfo_path, png_path = find_triplet_files(fst_path)

            vendor = None
            if nfo_path:
                print(f"    [NFO File Access] Attempting to open .nfo: {nfo_path}")
                # We will call the standard parse_nfo
                metadata = parse_nfo(nfo_path)
                print(f"    [NFO File Access] Successfully parsed metadata: {list(metadata.keys())}")
                for k, v in metadata.items():
                    if k.lower() == 'ps_file_vendorname_0':
                        vendor = v
                        break

            plugin_type, plugin_format = determine_type_and_format(fst_path, self.db_path)
            print(f"    Type/Format determined: {plugin_type} / {plugin_format}")
            
            print(f"    Calculating hash for: {fst_path}")
            fst_hash = calculate_file_hash(fst_path)
            print(f"    Hash: {fst_hash}")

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

            pct = int(current_index / total_fst * 100) if total_fst > 0 else 0
            if progress_callback:
                progress_callback(pct, stem)

def main():
    target_path = Path(r"C:\Users\Petrichor\Documents\Image-Line\FL Studio\Presets\Plugin database")
    print(f"Instantiating VerbosePluginManager with path: {target_path}")
    
    # Verify path exists
    print(f"Path exists: {target_path.exists()}")
    print(f"Path is directory: {target_path.is_dir()}")
    
    manager = VerbosePluginManager(db_path=target_path)
    
    def dummy_progress(pct, label):
        print(f"  [PROGRESS CALLBACK] {pct}% - {label}")

    try:
        print("Beginning Verbose Scan...")
        manager.scan(progress_callback=dummy_progress)
        print("Scan completed successfully!")
        print(f"Total installed triplets: {len(manager.installed_triplets)}")
        print(f"Total active triplets: {len(manager.active_installed_triplets)}")
    except Exception as e:
        print("\n\n!!! CRITICAL ERROR DURING SCAN !!!")
        traceback.print_exc()

if __name__ == "__main__":
    main()
