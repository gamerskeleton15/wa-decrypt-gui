# WA Backup Decrypter (`.crypt14` / `.crypt15`)

Lightweight, offline dark-mode GUI tool for decrypting WhatsApp Android backups (`.crypt14` and `.crypt15`) and exporting decrypted SQLite databases (`msgstore.db`) into a browsable dark-mode HTML file.

## Features
- **Zero-dependency Protobuf header parser** (auto-extracts IV & header offset)
- **Auto-detects `.crypt14` (158-byte `key` file) and `.crypt15` (64-char hex key)**
- **Drag & drop** support via `tkinterdnd2`
- **Built-in SQLite-to-HTML exporter** (supports both newer and legacy WhatsApp schemas)
- **100% offline** — your keys and databases never leave your machine

## Download (Windows)
Grab the latest `WA_Decrypt_GUI.exe` from the **Releases** tab—no Python installation required.

## Run from Source
```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python wa_decrypt_gui.py
