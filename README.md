# JARVIS for Windows

JARVIS is a desktop assistant with local notes, search, email and calendar drafts, optional AI chat and desktop automation. It accepts English and Arabic input. The desktop app can move your mouse, type, read screen content and change files. Run it under a standard user account and supervise desktop actions.

## First run from source

Use a writable folder and 64-bit Python 3.12 with Tk on Windows 10 or 11. Open Command Prompt in the folder that contains this README.

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python tests\run_all_tests.py
python ui_app.py
```

The desktop app creates `config.json` from `config.example.json` on first launch. If setup fails, check folder permissions and the settings file. Back up a damaged file before replacing it. Settings changes made outside the app require a restart.

Local notes and drafts work without a provider key. To try local notes in the activated environment, run these commands from the same folder.

```bat
python jarvis_local.py remember "Library books due Friday"
python jarvis_local.py recall "Library"
python jarvis_local.py status
```

## Optional features

- For AI chat, copy `.env.example` to `.env` beside the application. Set `MISTRAL_API_KEY` for the default provider and restart. For OpenRouter, change the provider, base URL, API key variable and model names together in `config.json`.
- Install Tesseract separately for local OCR. Put it on PATH and install the language data you need. Browser automation uses an installed Chrome browser and a separate local profile.
- Local memory uses SQLite. Optional encrypted memory exchange uses a shared folder and a separate pairing key. Keep the key outside the repository and the shared folder. Use `python -m modules.phase5 --help` for commands. The sync message size limit is 8 MiB.
- The optional repeater utility has no default network targets. Personal device settings belong in an untracked `repeater_config.json`.

## Safety and privacy

- Keep `autonomy.require_approval` and `autonomy.kill_switch_enabled` enabled. A high-risk plan stops with a message asking you to complete the step yourself. There is no pending approval button. Sign in and complete account verification in your browser. Never put passwords or verification codes into chat.
- On Windows, **Ctrl+Alt+K** requests an emergency stop. A stop flag persists across launches. The default file is `%USERPROFILE%\.jarvis\KILL`. The pause flag is `PAUSE` in the same directory. Stopping is cooperative. It cannot undo completed actions and may need to wait for an operation to return.
- From source, use `python jarvis_local.py pause`, `stop`, `status` or `resume`. Resume clears both flags. For a packaged build, close JARVIS, inspect the flags and remove only the active stop or pause marker when you are ready to restart.
- Automatic elevation, cloud OCR, live navigation and telephony start disabled. The AI provider can receive prompts, relevant memory and visible screen content for requested visual tasks. Enabling cloud OCR can send screenshots. Web search and communication services receive data for those features. Avoid sensitive screens and personal data.
- Local chat, notes, browser data, terminal output and settings may contain private information. The rotating audit log stores action categories, risk and outcome metadata. Keep old logs, backups and recovered fragments private. Review staged files before committing.

## Build and review a Windows package

Run `build-windows.bat` from the repository root with the Python launcher installed. The script uses a dedicated build environment, runs the regression suite and builds a windowed executable. It tests the packaged app twice in a temporary directory to check startup and retention of settings.

The portable archive `dist\JARVIS-Windows.zip` contains exactly `JARVIS.exe`, `config.example.json` and `.env.example`. Extract all three into a writable folder before launching. The executable is unsigned. Verify its origin and follow Windows security guidance.

Keep `.github/workflows/build-exe.yml`, `.gitignore` and `.env.example` at the repository root in their original locations. **Windows build** runs on pull requests, pushes to `main` or `master`, version tags starting with `v`, and manual runs. It downloads and checks its own artifact. A successful version tag build creates a draft release for maintainer review. Test the real Windows hotkey, stop and resume, and any integrations you intend to support before distributing an executable.

## Credits and license

This project includes modules reconstructed and tested with AI assistance. The author reserves all rights. No open-source license has been selected.
