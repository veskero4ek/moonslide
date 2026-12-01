# 🌙 MoonSlide Monitor

**Monitor smarter. Play smoother. Stay in control.**

MoonSlide Monitor is a modern Windows system monitoring and performance management application designed for gamers, enthusiasts, and everyday users.

Monitor your hardware, track gaming performance, customize your in-game overlay, analyze storage, manage running processes, and better understand what is happening inside your computer, all from a single application.

---

## ✨ Features

### 📊 System Monitoring

- Real-time CPU and GPU utilization
- CPU and GPU temperature monitoring
- CPU and GPU clock speeds
- Power consumption monitoring
- RAM and VRAM usage
- GPU fan speed
- GPU hotspot and memory temperature, where supported
- Storage activity monitoring
- Real-time performance graphs
- Automatic hardware detection

### 🎮 Gaming

- Real-time FPS monitoring powered by Intel PresentMon
- Frame time monitoring
- Average and peak FPS
- Gaming session tracking
- FPS history graphs
- Running game and process selection
- Support for compatible AMD, NVIDIA, and Intel graphics hardware

### 🖥️ Custom Performance Overlay

Create your own personalized in-game performance overlay.

- Select which performance metrics to display
- Adjustable font size
- Transparent background
- Adjustable opacity
- Vertical and compact layouts
- Draggable overlay
- Position locking
- Always-on-top mode
- Click-through mode
- Optional MoonSlide branding
- Automatic configuration saving

### 🎨 Smart Colors

MoonSlide uses dynamic color indicators to help you understand performance metrics at a glance.

| Color | Meaning |
|---|---|
| 🟢 Green | Good performance |
| ⚪ White | Normal conditions |
| 🟡 Yellow | Elevated values or reduced performance |
| 🔴 Red | Low performance or potentially concerning values |
| ⚫ Gray | Data unavailable |

Temperature thresholds are informational and may vary depending on your hardware.

### ⚙️ Process Manager

- View running processes
- Monitor CPU and RAM consumption
- Search and filter processes
- Sort processes by resource usage
- Terminate selected processes with confirmation

### 💾 Storage Management

Understand how your storage space is being used.

- Automatic drive detection
- Available and used storage space
- Disk read and write speeds
- Live disk activity graphs
- Physical drive information
- SSD temperature monitoring
- Estimated remaining drive endurance, where supported

#### Storage Analyzer

- Analyze drives and folders
- Visualize storage distribution
- Discover the largest directories
- Explore nested folders
- Open directories directly in Windows Explorer
- Cancel active scans

#### Large Files Finder

- Discover files consuming large amounts of storage
- Custom minimum file size
- File name, extension, and category filters
- Sorting by size, name, and modification date
- Full file paths
- CSV export

#### Duplicate Finder

- Discover identical files
- Content-based duplicate detection
- Group duplicate files
- Estimate potentially recoverable storage space
- Review file locations before taking action

#### Smart Cleaner

A storage cleanup tool designed to prioritize user control and safety.

- Temporary file analysis
- Cache analysis
- Cleanup preview
- Selective cleanup
- User confirmation before deletion

### 🎨 Personalization

Make MoonSlide your own with customizable color themes.

Available themes include:

- 🌙 Lunar
- ⚫ AMOLED
- 🌊 Ocean
- 💚 Emerald
- 🔴 Crimson
- 🟣 Cyberpunk

Custom background colors and overlay settings are also supported.

### 🌍 Multilingual Interface

MoonSlide is designed to support multiple languages:

- 🇬🇧 English
- 🇫🇷 Français
- 🇷🇺 Русский

Language coverage may vary depending on the release.

---

## 📥 Installation

1. Open the **Releases** section of this repository.
2. Download the latest available `MoonSlide_Setup.exe`.
3. Run the installer.
4. Follow the installation instructions.
5. Launch MoonSlide using the desktop shortcut.

The packaged application is designed to run without requiring a separate installation of Python or Visual Studio Code.

Some hardware monitoring features may require administrator privileges and the official PawnIO driver.

Only download MoonSlide and its required components from trusted sources.

---

## 💻 System Requirements

| Component | Requirement |
|---|---|
| Operating system | Windows 11 recommended |
| Architecture | 64-bit |
| Processor | Compatible AMD or Intel processor |
| Graphics | Compatible AMD, NVIDIA, or Intel GPU |
| Permissions | Administrator privileges may be required for certain monitoring features |
| Additional components | PawnIO and applicable system dependencies |

Hardware sensor availability depends on your components, drivers, operating system, and permissions.

---

## 🚀 Getting Started

After launching MoonSlide:

1. Open **Overview** to monitor your system.
2. Open **Processes** to inspect resource usage.
3. Open **Gaming** and select a running game.
4. Start a gaming session to capture FPS.
5. Enable and customize the performance overlay.
6. Open **Storage** to analyze your drives.
7. Visit **Settings** to personalize your experience.

---

## 🛠️ Technologies

MoonSlide is built using:

| Technology | Purpose |
|---|---|
| Python | Application core |
| CustomTkinter | Modern graphical interface |
| psutil | System and process monitoring |
| LibreHardwareMonitor | Hardware sensor monitoring |
| Python.NET | .NET library integration |
| Intel PresentMon | FPS and frame time capture |
| PawnIO | Low-level hardware access |
| PyInstaller | Windows application packaging |
| Inno Setup | Windows installer |

---

## 👨‍💻 Development

MoonSlide is developed as a modular Python application.

Main project components:

- `app.py` — Main application entry point
- `core/` — Monitoring and processing logic
- `pages/` — Application pages and tools
- `ui/` — Interface components and themes
- `assets/` — Icons and graphical resources
- `libs/` — Third-party monitoring components
- `locales/` — Translation resources
- `config/` — Application configuration
- `tests/` — Automated tests
- `build.ps1` — Application build script
- `MoonSlide.spec` — PyInstaller configuration
- `MoonSlide.iss` — Installer configuration

For development, open the repository in your preferred Python development environment, install the required dependencies, and run `py app.py` from the project directory.

The build configuration is intended for Windows.

---

## 🔒 Privacy & Security

MoonSlide is designed around local system monitoring and user-controlled operations.

The project prioritizes:

- Local processing of hardware statistics
- Transparent system information
- User confirmation for destructive operations
- Responsible hardware access
- No misleading FPS boost promises
- No unnecessary modifications to Windows security settings

MoonSlide does not attempt to bypass game anti-cheat systems.

---

## ⚠️ Known Limitations

- Some hardware sensors may be unavailable on certain devices.
- FPS capture depends on PresentMon compatibility and Windows permissions.
- The performance overlay may not appear in exclusive fullscreen mode.
- Temperature and power readings may require PawnIO.
- Estimated SSD endurance is not a guarantee of drive reliability.
- Storage scan results may differ from actual allocated disk space.
- Administrator privileges may be required for certain features.
- Hardware compatibility may vary between system configurations.

Unavailable metrics should be displayed as unavailable rather than replaced with estimated or fabricated readings.

---

## 🔧 Troubleshooting

### FPS is not displayed

- Make sure the game is running.
- Select the correct game process.
- Start a gaming session.
- Try running MoonSlide as administrator.
- Verify that PresentMon was installed correctly.
- Try borderless fullscreen or windowed mode.

### CPU temperature is unavailable

- Verify that the required hardware monitoring components are installed.
- Check whether PawnIO is available.
- Try running MoonSlide as administrator.
- Verify that your hardware is supported.

### The overlay is not visible

- Enable the performance overlay in Gaming.
- Enable Always on Top.
- Try borderless fullscreen mode.
- Reset the overlay position if necessary.

### Unable to move the overlay

Disable Lock Position to move the overlay. Click-through settings can also affect mouse interaction.

---

## 🗺️ Roadmap

Planned improvements and experimental ideas:

- [ ] Advanced network monitoring
- [ ] Smart Bottleneck Detector
- [ ] Gaming benchmarks
- [ ] Automatic game profiles
- [ ] Performance history and Time Machine
- [ ] Gaming Black Box
- [ ] Advanced hardware diagnostics
- [ ] Hardware Lab
- [ ] Dynamic Island desktop widget
- [ ] PC Passport
- [ ] Mobile performance dashboard
- [ ] Expanded hardware compatibility
- [ ] Additional languages
- [ ] Performance and interface improvements

---

## 🐛 Bug Reports & Feedback

Found a bug or have an idea for MoonSlide?

Open an issue in this repository.

When reporting a problem, please include:

- MoonSlide version
- Windows version
- CPU and GPU models
- A description of the problem
- Steps to reproduce the issue
- Screenshots or relevant diagnostic logs

Please remove personal information from screenshots and logs before publishing them.

Community feedback helps improve MoonSlide.

---

## 🤝 Third-Party Credits

MoonSlide uses and integrates technologies developed by the open-source community and third-party developers.

Special thanks to:

- LibreHardwareMonitor contributors
- Intel PresentMon developers
- PawnIO developers
- CustomTkinter contributors
- psutil contributors
- Python.NET contributors
- PyInstaller contributors
- Inno Setup developers

All third-party components remain subject to their respective licenses.

See `THIRD-PARTY-NOTICES.md` for additional information.

---

## 📜 License

Third-party components are governed by their respective licenses. The distribution and usage terms of MoonSlide itself are subject to the license provided by its developer.

---

## 🌙 About MoonSlide

MoonSlide was created with a simple goal: bring useful computer monitoring and performance tools together in one modern, customizable application.

Built for gamers. Designed for everyone.

**Your system. Your performance. Your control.**

---

⭐ If you enjoy MoonSlide Monitor, consider starring this repository and sharing it with your friends.

**MoonSlide Monitor — Beyond ordinary monitoring.**
