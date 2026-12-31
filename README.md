<div align="center">
  <img src="assets/app_icon.svg" width="84" height="84" alt="Markday Icon" />
  <h1>Markday</h1>
  <p><strong>Local-First Markdown Personal Hub (Life OS) - Focus Timer, Day-by-Day Tasks, Workload Calendar, Visual Tier Lists & Voice AI</strong></p>
  <p>
    <img src="https://img.shields.io/badge/OS-Windows%2010%2F11%20%7C%20macOS%2012%2B-0078D6?style=flat-square" alt="Windows & macOS" />
    <img src="https://img.shields.io/badge/Data-100%25%20Markdown%20(Local--First)-6366F1?style=flat-square" alt="Markdown" />
    <img src="https://img.shields.io/badge/UI-English%20%2F%20%D0%A0%D1%83%D1%81%D1%81%D0%BA%D0%B8%D0%B9-8B5CF6?style=flat-square" alt="EN / RU" />
    <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square" alt="Python 3.12+" />
    <img src="https://img.shields.io/badge/License-MIT-10B981?style=flat-square" alt="MIT License" />
  </p>
  <p>
    <strong>🇬🇧 English</strong> &nbsp;·&nbsp; <a href="README.ru.md">🇷🇺 Русская версия</a>
  </p>
</div>

---

**Markday** is a fast, lightweight **local-first desktop productivity hub for Windows and macOS** that brings together daily focus execution, day-by-day task planning, workload heatmaps, visual **Tier Lists** (games, movies, TV series, anime, manga, books, and custom lists), and an optional **Voice AI Assistant** in one native window.

**Zero subscriptions. Zero accounts. Zero vendor lock-in.** All your tasks, completion history, and tier lists live in clean, human-readable Markdown (`.md`) files right inside your app folder - easy to read, back up, edit with AI assistants (Claude, Cursor, Antigravity), or pair with Obsidian.

### Why Markday?
- **Own your data forever:** plain Markdown storage (`Personal/Tasks/*.md`, `Personal/TierLists/*.md`) backed by atomic writes, per-file locking, and local `.assets/*.webp` poster caching.
- **Full EN / RU localization:** auto-detects your Windows or macOS language on first run, seeds interactive sample data in English or Russian, and lets you toggle `English / Русский` live in Settings.
- **AI-friendly by design:** use either the built-in **Voice AI Assistant (`F9` or `Cmd+Shift+M`)** with your own Gemini / OpenAI-compatible key or connect external agents directly to the Markdown files / built-in MCP server.
- **Built-in interactive onboarding:** on first launch, Markday generates dated sample tasks, archive wins, and a sample in-progress item so you can explore every workflow in minutes.
- **Tiny native footprint:** powered by native **Edge WebView2** on Windows and **WKWebView** on macOS (instead of a heavy Electron bundle).

### Key Features
- **Today (Action & Tempo Hub):** adaptive Focus Cockpit with built-in Pomodoro timer, Today Plan with collapsible overdue triage, Completed Today feed (4-second `Undo`), and **Tempo Pulse** (7-day workload forecast + 12-week completion heatmap).
- **Tasks & Archive:** strict day-by-day chronological grouping (`Overdue` -> `Today` -> `Tomorrow` -> specific dates -> `No Date`), 6 life spheres, bilingual smart quick input (`tomorrow 18:00 #study !2` or `завтра 18:00 #учёба !2`), **smooth custom pointer Drag-and-Drop** (cursor inertia, mouse-wheel scrolling, edge auto-scroll), subtasks, recurring schedules, and an Archive with on-time vs. late metrics.
- **Calendar:** weighted daily workload heatmap (`Month` / `Week`), Unscheduled & Overdue rail, and drag-and-drop rescheduling.
- **Visual Tier Lists & Sidebar «Now» Widget:** track games, movies, series, anime, manga, books, or create custom tier lists with `0-10` decimal ratings across a 5-tier board (`S: 9-10`, `A: 7-8.9`, `B: 5-6.9`, `C: 3-4.9`, `D: 0-2.9`, `Drop`), `Tiers` / `Grid` / `Active` views, date/alphabetical sorting, watch/read dates on rated items, built-in cover search (IMDb, Steam, Shikimori, MAL, TVMaze, iTunes, FantLab, Wikipedia) plus **`Ctrl+V` clipboard paste** and drag-and-drop posters, `🎲 Roulette`, and friend `.md` tier-list comparison with match scoring and alias linking.
- **Voice AI Assistant (`F9`, optional):** dictate natural multi-step commands in Russian or English (*"Move vitamins checkup to tomorrow at 19:00 and add Dune 2 to Movies"*). Captures audio via Web Audio API with silence/noise normalization, shows a preview dialog with per-action confirmation before touching any files, and supports 1-click transactional `Undo`. Completely optional: works with a Gemini API key or any OpenAI-compatible endpoint; without a key, the rest of the app stays 100% offline.
- **Cloud / Obsidian Sync & 1-Click Backup:** move your active data folder to **Google Drive**, **OneDrive**, **Yandex.Disk**, or an **Obsidian Vault** directly from Settings (safe auto-migration or linking existing files), and export a clean `.zip` snapshot of all `.md`/`.json` files in one click.
- **Settings & Ergonomics:** Dark & Light themes, native WebView scaling (`Ctrl/Cmd +` / `Ctrl/Cmd -` / `Ctrl/Cmd 0`), instant `Ctrl/Cmd+K` global search, Windows System Tray & macOS Dock integration with pre-deadline notifications, and optional **Todoist** two-way sync (secrets stored securely in Windows Credential Manager or macOS Keychain).

### Screenshots

| Today & Focus Cockpit | Day-by-Day Tasks |
| :---: | :---: |
| ![Today Hub](Docs/screenshots/hub.png) | ![Tasks](Docs/screenshots/tasks.png) |
| **Workload Calendar** | **Media & Tier List** |
| ![Calendar](Docs/screenshots/calendar.png) | ![Media](Docs/screenshots/media.png) |

### Download & Installation (Windows 10 / 11 x64)
1. Download **`Markday_Setup.exe`** (or **`Markday_Portable.zip`**) from **[GitHub Releases](https://github.com/larsungg-commits/Markday/releases)**.
2. Run the installer: by default it installs per-user into `%LocalAppData%\Programs\Markday` (no admin rights required) and creates your `Personal/` Markdown folder directly inside the app folder (falling back to `%LocalAppData%\Markday` if installed into a read-only system directory).
3. Release binaries are built transparently via **GitHub Actions** from this repository, with checksums published in `SHA256SUMS.txt`.

> **Windows SmartScreen note:** Because this project is unsigned open-source software without a commercial code-signing certificate, Windows SmartScreen may show *"Windows protected your PC"* on first launch. Click **More info → Run anyway**, or build from source in two commands below.

### Download & Installation (macOS / iMac - Apple Silicon & Intel)
1. Download the `.dmg` matching your Mac from **[GitHub Releases](https://github.com/larsungg-commits/Markday/releases)**:
   - **`Markday_macOS_arm64.dmg`** for Apple Silicon (`M1` / `M2` / `M3` / `M4`)
   - **`Markday_macOS_x64.dmg`** for Intel Macs (macOS 12+)
2. Open the `.dmg` and drag **`Markday.app`** into your **Applications** folder.
3. On macOS, your Markdown files are stored inside `~/Library/Application Support/Markday` (or any cloud/Obsidian folder you pick in Settings). Closing the red window button keeps Markday ready in the Dock; use **`Cmd + Q`** to quit completely.

> **macOS Gatekeeper first-launch note:** Markday `.dmg` builds use free ad-hoc signing (`codesign`) without a commercial Apple Developer certificate. On first launch, macOS may show *"Markday cannot be opened / damaged / Apple could not verify"*:
> - Open **System Settings -> Privacy & Security** and click **Open Anyway** next to the Markday notice, OR
> - Remove the quarantine attribute in Terminal:
>   `xattr -cr /Applications/Markday.app`

### Keyboard Shortcuts
- `F9` / `Cmd + Shift + M` - toggle Voice AI Assistant recording
- `Ctrl / Cmd + K` - global quick search across tasks, archive, and tier lists
- `Ctrl / Cmd + V` - paste a cover image from clipboard onto a hovered tier-list card or inside the Edit modal
- `Alt + 1..5` - switch tabs (`Today`, `Calendar`, `Tasks`, `Tier Lists`, `Settings`)
- `N` - focus the quick-add input on the active tab
- `Ctrl / Cmd +` / `Ctrl / Cmd -` / `Ctrl / Cmd 0` - zoom in / zoom out / reset UI scale to `Auto`

### AI & MCP Integration (Claude Desktop / Cursor / Antigravity)
Markday ships with a built-in zero-dependency stdio **Model Context Protocol (MCP)** server (`mcp_server.py` / `MarkdayMCP`) so your AI assistant can safely read and manage your Markdown tasks, archive, and tier lists using file locks:

- **Tools (`17`):** `get_today_summary`, `list_tasks`, `add_task`, `complete_task`, `edit_task`, `add_subtask`, `toggle_subtask`, `reschedule_task`, `list_media`, `add_media`, `update_media_progress`, `list_tierlists`, `create_tierlist`, `compare_shared_tierlist`, `match_tierlist_aliases`, `search_markday`, `get_storage_info`.
- **Resources (`5`):** `markday://tasks`, `markday://archive`, `markday://tierlists`, `markday://media`, `markday://media_archive` (`text/markdown`).

Open **Settings → AI & MCP Integration** inside Markday and click **Copy Config** to grab the exact ready-to-paste `mcpServers` JSON for your OS (`MarkdayMCP.exe` on Windows, `/Applications/Markday.app/Contents/MacOS/MarkdayMCP` on macOS):

```json
{
  "mcpServers": {
    "markday": {
      "command": "C:\\Users\\<You>\\AppData\\Local\\Programs\\Markday\\MarkdayMCP.exe",
      "args": []
    }
  }
}
```

### Run from Source & Tests
Requires Python `3.12+` and [`uv`](https://docs.astral.sh/uv/):

```powershell
git clone https://github.com/larsungg-commits/Markday.git
cd Markday
uv sync
uv run python desktop_app.py
```

Build the web bundle & run unit tests:

```powershell
uv run python core/web_builder.py
uv run python -m unittest discover -s tests -v
```

### License
Distributed under the **MIT License**. See [`LICENSE`](LICENSE) for more information.
