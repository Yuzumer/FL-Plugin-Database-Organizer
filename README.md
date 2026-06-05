# FL Studio Plugin Database Organizer

An elegant, high-fidelity Python and PySide6 desktop utility designed to organize and customize your FL Studio plugin database presets. With a dual-panel layout inspired by modern hardware synthesizer instrument panels, this tool lets you easily customize your categories, resolve format priority conflicts, and maintain backups securely.

---

## Key Features

*   **Dual-Panel PySide6 Dashboard**: A visual command interface featuring an installed raw plugin list on the left and your custom categories/index tree on the right.
*   **Format Prioritization & De-duplication**: When a plugin is available in multiple formats (e.g., VST3, CLAP, VST, or Fruity), the tool automatically picks the format corresponding to your defined priority list.
*   **Drag-and-Drop Categorization**: Drag plugins from the raw list and drop them into custom subfolders. Glow highlights show drop targets in real time.
*   **Additive Directory Operations**: Safe pointwise folder creation and renaming paths using `os.makedirs(..., exist_ok=True)` to ensure your existing database directories are never wiped.
*   **Secure Backup & Relocated Settings**: Automatically generates backup ZIPs before scanning, and safely stores all app preferences in standard user configuration directories (`AppConfigLocation`).
*   **Offline Responsive User Guide**: An embedded dark-synth themed user manual accessible offline directly via the help button.

---

## Security, Privacy & Local-First Design

This application has been built from the ground up to ensure complete user privacy and transparent execution. You can confidently run this tool knowing your data remains on your machine:

1.  **100% Local Processing**: The application executes entirely on your local system. It does not import or use any networking libraries (such as `socket`, `requests`, `urllib`, `aiohttp`, or external web APIs). There is zero data collection, analytics tracking, telemetries, or remote updating.
2.  **Independent Code Auditing**: We invite developers and users to inspect the codebase directly. The entire application logic is contained in simple, readable Python scripts (`app.py`, `fl_plugin_manager.py`). You can easily audit them to verify that no network hooks or telemetry functions exist.
3.  **Sandbox & Firewall Validation**: Because the tool operates entirely offline, you can run it while completely disconnected from the internet or block its outbound connections in Windows Defender Firewall with zero loss of application functionality.
4.  **Reproducible Execution**: Power users can compile the executable directly from the raw source code (see build guide below) to ensure that the binary matches the published code.

---

## Installation & Setup

### Prerequisites

*   Python 3.10 or higher
*   PySide6 library

### Installation Steps

1.  Clone this repository to your local machine:
    ```bash
    git clone https://github.com/Yuzumer/FL-Plugin-Database-Organizer.git
    cd FL-Plugin-Database-Organizer
    ```
2.  Install the required dependencies:
    ```bash
    pip install PySide6
    ```
3.  Run the application:
    ```bash
    python app.py
    ```

---

## Developer Build Guide (Compiling Standalone Binary)

You can package this application into a single executable binary using PyInstaller.

1.  Install PyInstaller in your python environment:
    ```bash
    pip install pyinstaller
    ```
2.  Compile the Qt resources file:
    ```bash
    pyside6-rcc resources.qrc -o resources_rc.py
    ```
3.  Compile the application into a standalone windowed executable:
    ```bash
    pyinstaller --noconsole --onefile --add-data "help.html;." app.py
    ```
    *(On Windows, use semicolon `;` as path separator. On macOS/Linux, replace the semicolon with a colon `:`).*

The compiled standalone executable will be generated inside the `dist/` directory.

---

## License

This project is licensed under the terms of the [MIT License](LICENSE).
