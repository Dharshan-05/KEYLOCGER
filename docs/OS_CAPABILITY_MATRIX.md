# Supported OS Capability Matrix

| Capability | Windows 10/11 | macOS | Linux (X11 / Wayland) |
| :--- | :--- | :--- | :--- |
| Automatic Project Discovery | Supported | Supported | Supported |
| Multi-Repo Git Inspection & Publishing | Supported | Supported | Supported |
| Watchdog File Monitoring | Supported | Supported | Supported |
| Foreground Window Tracking | Supported (`user32.dll` + `psutil`) | Unsupported (reported via `MacOSAdapter`) | Unsupported (reported via `LinuxAdapter`) |
| OS Idle Time Detection | Supported (`GetLastInputInfo`) | Unsupported | Unsupported |
| Consented Aggregate Keyboard Hook | Supported (allowlisted dev apps) | Unsupported | Unsupported (Wayland restricts global hooks) |
| Consolidated 25-Section PDF Reports | Supported | Supported | Supported |
| PySide6 Desktop UI | Supported | Supported | Supported |
