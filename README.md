# WA Backup Decrypter (`.crypt14` / `.crypt15`)

![release](https://img.shields.io/badge/release-v1.2.4-f97316)
![downloads](https://img.shields.io/github/downloads/gamerskeleton15/wa-decrypt-gui/total?color=10b981)
![platform](https://img.shields.io/badge/platform-Windows%20%7C%20Web-3b82f6)
![web app](https://img.shields.io/badge/web%20app-live-10b981)

Lightweight, offline dark-mode tool for decrypting WhatsApp Android backups (`.crypt14` and `.crypt15`) and viewing/exporting decrypted SQLite databases (`msgstore.db`) — available as both a **zero-install Web App** and a **standalone Windows `.exe`**.

---

## Web App (Zero-Install)

Decrypt `.crypt14` and `.crypt15` backups **100% locally in your browser** using Web Crypto (`AES-256-GCM`) and `sql.js` (WASM) — nothing is uploaded anywhere.

**[Launch Web App](https://gamerskeleton15.github.io/wa-decrypt-gui/)**

* Zero install, zero backend, works on desktop & mobile browsers
* Runs completely client-side (`sql-wasm.wasm` is bundled locally)
* Supports drag-and-drop for `.crypt14`, `.crypt15`, and unencrypted `msgstore.db`
* Accepts either a 158-byte `key` file or a 64-character hex key
* Built-in searchable dark-mode chat viewer + one-click `msgstore.db` download

---

## Download (Windows Desktop)

**Latest version:** `v1.2.4`

[Download latest `WA_Decrypt_GUI.exe`](https://github.com/gamerskeleton15/wa-decrypt-gui/releases/latest) — standalone executable, no Python installation required.

> **Updating:** The app automatically checks GitHub Releases on launch and prompts you if a newer version is available. You can also check the [Releases page](https://github.com/gamerskeleton15/wa-decrypt-gui/releases) directly.

---

## Features

* **Zero-dependency Protobuf header parser** — automatically extracts the IV and header offset
* **Auto-detects `crypt14` & `crypt15`** — supports both the 158-byte binary `key` file and the 64-character hex key
* **Offline & private** — decryption and SQLite parsing happen 100% locally on your device
* **Searchable chat viewer** — browse threads and search messages in dark mode
* **HTML export (Desktop)** — exports decrypted `msgstore.db` into a standalone browser-ready HTML file
* **In-app auto-updater (Desktop)** — rate-limit-free GitHub Releases redirect check with self-updating `.exe` swap

---

## Running Locally (Web App)

```bash
cd web
npm install
npm run dev
