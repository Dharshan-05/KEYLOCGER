# Windows Packaging, Installation & Uninstallation Guide

## 1. Build Artifacts
- **Standalone Executable**: `dist/GDFO.exe` (PyInstaller 6.22.3, `console=False`, Windows 10/11 64-bit)
- **Windows Installer**: `installer/GDFO_Setup.exe` (embeds `dist/GDFO.exe`, supports interactive GUI & `--silent`)
- **Inno Setup Script (optional CI)**: `installer/gdfo_installer.iss`
- **Build Configuration**: `gdfo.spec`, `gdfo_setup.spec`
- **Version Metadata**: `build/version_info.txt` (`0.1.0.0`, `Game Development Forensics OS`)
- **Application Icon**: `assets/gdfo.ico` (16px–256px multi-resolution ICO)
- **Dependency Manifest**: `build/dependency_manifest.txt`
- **Build Logs**: `build/build_log.txt`, `build/installer_build_log.txt`

## 2. Data Persistence (Outside Temporary `_MEIPASS`)
When running as `GDFO.exe`, all mutable state is stored in `%LOCALAPPDATA%\GDFO\`:
- SQLite database: `%LOCALAPPDATA%\GDFO\data\forensics.db`
- Application logs: `%LOCALAPPDATA%\GDFO\logs\gdfo.jsonl`
- User configuration: `%LOCALAPPDATA%\GDFO\config\user_config.json`

Existing databases and historical reports are **never** deleted or overwritten on upgrades or uninstallation.

## 3. Installation Instructions
1. Run `installer\GDFO_Setup.exe` (double-click for the setup wizard, or pass `--silent`).
2. Choose the installation directory (default: `%LOCALAPPDATA%\Programs\GDFO`).
3. Optionally check **Create Desktop shortcut** and **Start GDFO automatically with Windows (System Tray)**.
4. Click **Install GDFO**.

Silent install example:
```powershell
.\installer\GDFO_Setup.exe --silent
```

## 4. Uninstallation Instructions
- Open **Windows Settings -> Apps -> Installed apps**, select **Game Development Forensics OS**, and click **Uninstall**.
- Or run:
  ```powershell
  .\installer\GDFO_Setup.exe --silent --uninstall
  ```
- Note: Forensic evidence in `%LOCALAPPDATA%\GDFO\` and project `.gdfo\reports\` folders is preserved.
