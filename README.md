# WA Backup Decrypter (`.crypt14` / `.crypt15`)

![Latest Release](https://img.shields.io/github/v/release/gamerskeleton15/wa-decrypt-gui?style=flat-square&color=f97316)
![Downloads](https://img.shields.io/github/downloads/gamerskeleton15/wa-decrypt-gui/total?style=flat-square&color=22c55e)
![Platform](https://img.shields.io/badge/platform-Windows-0ea5e9?style=flat-square)

Lightweight, offline dark-mode GUI tool for decrypting WhatsApp Android backups (`.crypt14` and `.crypt15`) and exporting decrypted SQLite databases (`msgstore.db`) into a **searchable, browser-ready dark-mode HTML file**.

---

## Download (Windows)

**Latest version:** <!-- VERSION_START -->v1.0.2<!-- VERSION_END -->

[Download latest `WA_Decrypt_GUI.exe`](https://github.com/gamerskeleton15/wa-decrypt-gui/releases/latest/download/WA_Decrypt_GUI.exe) — standalone executable, no Python installation required.

> **Updating:** The app automatically checks GitHub Releases on launch and prompts you if a newer version is available. You can also check the [Releases page](https://github.com/gamerskeleton15/wa-decrypt-gui/releases) directly.

---

## Features

- **Zero-dependency Protobuf header parser** — automatically extracts the IV and header offset
- **Auto-detects `.crypt14` & `.crypt15`** — supports both the 158-byte binary `key` file and the 64-character hex key
- **Dark-mode GUI with Drag & Drop** — powered by Tkinter + `tkinterdnd2`
- **Built-in SQLite-to-HTML exporter** — supports both newer (`message` / `chat` / `jid`) and legacy (`messages`) WhatsApp schemas
- **Live search bar** inside the exported `whatsapp_chats.html` to filter chats and messages instantly
- **Built-in update checker** — notifies users when a new GitHub Release is published
- **100% offline** — your keys and chat databases never leave your machine

---

## How to Use

1. Open **`WA_Decrypt_GUI.exe`** (or run from source).
2. Drag & drop (or click **Browse**) to select:
   - Your encrypted backup (`msgstore.db.crypt14` or `msgstore.db.crypt15`)
   - Your matching decryption key (`key` file for `.crypt14`, or 64-char hex key for `.crypt15`)
3. Click **Decrypt Backup** to generate `msgstore.db`.
4. Click **Export Chats to HTML** to generate a searchable `whatsapp_chats.html` and open it directly in your browser.

---

## Run from Source

```bash
git clone [https://github.com/gamerskeleton15/wa-decrypt-gui.git](https://github.com/gamerskeleton15/wa-decrypt-gui.git)
cd wa-decrypt-gui

python -m venv venv
venv\Scripts\activate

pip install -r requirements.txt
python wa_decrypt_gui.py
