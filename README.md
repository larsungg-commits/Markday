<div align="center">
  <img src="assets/app_icon.svg" width="84" height="84" alt="Markday Icon" />
  <h1>Markday</h1>
  <p><strong>Local-First Markdown Personal Hub (Life OS) — Focus Timer, Day-by-Day Tasks, Workload Calendar & Media Tracker</strong></p>
  <p>
    <img src="https://img.shields.io/badge/OS-Windows%2010%2F11%20(x64)-0078D6?style=flat-square" alt="Windows 10/11" />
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

**Markday** is a fast, lightweight **local-first desktop productivity hub (Life OS) for Windows** that brings together daily focus execution, day-by-day task planning, workload heatmaps, and a personal media tracker (games, movies, TV series, anime, manga, and books) in one native window.

**Zero subscriptions. Zero accounts. Zero vendor lock-in.** All your tasks, completion history, and media backlog live in clean, human-readable Markdown (`.md`) files right inside your app folder — easy to read, back up, edit with AI assistants (Claude, Cursor, Antigravity), or pair with Obsidian.

### Why Markday?
- **Own your data forever:** plain Markdown storage (`Personal/Tasks/*.md`, `Personal/Media/*.md`) backed by atomic writes and per-file locking.
- **Full EN / RU localization:** auto-detects your Windows OS language on first run, seeds interactive sample data in English or Russian, and lets you toggle `English / Русский` live in Settings.
- **AI-friendly by design:** because every task and media record lives in clean `.md` files, any AI agent or editor can read and update your lists directly without proprietary APIs.
- **Built-in interactive onboarding:** on first launch, Markday generates dated sample tasks, archive wins, and a `28%` in-progress book so you can explore every workflow in minutes.
- **Tiny native footprint:** powered by Windows **Edge WebView2** (~18.6 MB installer instead of a heavy Electron bundle).

### Key Features
- **Today (Action & Tempo Hub):** adaptive Focus Cockpit with built-in Pomodoro timer, Today Plan with collapsible overdue triage, Completed Today feed (4-second `Undo`), and **Tempo Pulse** (7-day workload forecast + 12-week completion heatmap).
- **Tasks & Archive:** strict day-by-day chronological grouping (`Overdue` → `Today` → `Tomorrow` → specific dates → `No Date`), 6 life spheres, bilingual smart quick input (`tomorrow 18:00 #study !2` or `завтра 18:00 #учёба !2`), **smooth custom pointer Drag-and-Drop** (cursor inertia, mouse-wheel scrolling, edge auto-scroll), subtasks, recurring schedules, and an Archive with on-time vs. late metrics.
- **Calendar:** weighted daily workload heatmap (`Month` / `Week`), Unscheduled & Overdue rail, and drag-and-drop rescheduling.
- **Media Library & Sidebar «Now» Widget:** track games, movies, series, anime, manga, and books with `0–10` ratings, Tier List grouping, `🎲 Roulette` randomizer, and a persistent sidebar «Now» widget with 1-click progress editing and Drag-and-Drop.
- **Cloud / Obsidian Sync & 1-Click Backup:** move your active data folder to **Google Drive**, **OneDrive**, **Yandex.Disk**, or an **Obsidian Vault** directly from Settings (safe auto-migration or linking existing files), and export a clean `.zip` snapshot of all `.md`/`.json` files in one click.
- **Settings & Ergonomics:** Dark & Light themes, automatic fullscreen UI scaling (`Ctrl +` / `Ctrl -` / `Ctrl 0`), instant `Ctrl+K` global search, Windows System Tray with pre-deadline notifications, and optional **Todoist** two-way sync (token stored securely in Windows Credential Manager).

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

### Keyboard Shortcuts
- `Ctrl + K` — global quick search across tasks, archive, and media
- `Alt + 1..5` — switch tabs (`Today`, `Calendar`, `Tasks`, `Media`, `Settings`)
- `N` — focus the quick-add input on the active tab
- `Ctrl +` / `Ctrl -` / `Ctrl 0` — zoom in / zoom out / reset UI scale to `Auto`

### AI & MCP Integration (Claude Desktop / Cursor / Antigravity)
Markday ships with a built-in zero-dependency stdio **Model Context Protocol (MCP)** server (`mcp_server.py` / `MarkdayMCP.exe`) so your AI assistant can safely read and manage your Markdown tasks, archive, and media using file locks:

- **Tools (`13`):** `get_today_summary`, `list_tasks`, `add_task`, `edit_task`, `add_subtask`, `toggle_subtask`, `complete_task`, `reschedule_task`, `list_media`, `add_media`, `update_media_progress`, `search_markday`, `get_storage_info`.
- **Resources (`4`):** `markday://tasks`, `markday://archive`, `markday://media`, `markday://media_archive` (`text/markdown`).

Open **Settings → AI & MCP Integration** inside Markday and click **Copy Config** to grab the exact ready-to-paste `mcpServers` JSON for your environment, for example:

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
