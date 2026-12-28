#!/usr/bin/env python3
import datetime
import html
import json
import os
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
import urllib.request
import webbrowser
import zlib
from typing import Dict, List, Optional, Tuple
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinterdnd2 import DND_FILES, TkinterDnD
from Crypto.Cipher import AES

# --- App & Update Config ---
APP_VERSION = "v1.2.2"
GITHUB_REPO = "gamerskeleton15/wa-decrypt-gui"
ASSET_NAME = "WA_Decrypt_GUI.exe"

# --- Emerald Dark Theme ---
BG = "#050b09"          # Deep obsidian green
SURFACE = "#0f1c18"     # Dark emerald surface
BORDER = "#1e3a30"
FG = "#ecfdf5"          # Crisp white-mint text
MUTED = "#6ee7b7"       # Bright mint subtitle
ACCENT = "#10b981"      # Emerald green button
ACCENT_HOVER = "#059669"
BTN_SEC = "#1e3a30"
BTN_SEC_HOVER = "#2a4f42"
SUCCESS = "#34d399"
ERROR = "#f87171"


def _parse_version(tag: str) -> tuple:
    """Turns 'v1.2.2' into (1, 2, 2) for clean version comparison."""
    cleaned = tag.strip().lstrip("vV")
    parts = []
    for p in cleaned.split("."):
        try:
            parts.append(int(p))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def check_for_updates(on_update_found, log_fn=None):
    """Checks GitHub Releases API in background with SSL fallback and error logging."""
    api_url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    req = urllib.request.Request(
        api_url,
        headers={
            "User-Agent": "WA-Decrypt-GUI",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        try:
            resp_ctx = urllib.request.urlopen(req, timeout=10)
        except Exception:
            # Fallback if PyInstaller bundle lacks system CA certs
            ctx = ssl._create_unverified_context()
            resp_ctx = urllib.request.urlopen(req, timeout=10, context=ctx)

        with resp_ctx as resp:
            data = json.loads(resp.read().decode("utf-8"))

        latest_tag = data.get("tag_name", "").strip()
        page_url = data.get(
            "html_url",
            f"https://github.com/{GITHUB_REPO}/releases/latest",
        )
        exe_url: Optional[str] = None
        for asset in data.get("assets", []):
            if asset.get("name", "").lower() == ASSET_NAME.lower():
                exe_url = asset.get("browser_download_url")
                break

        if latest_tag and _parse_version(latest_tag) > _parse_version(APP_VERSION):
            on_update_found(latest_tag, exe_url, page_url)
        elif log_fn:
            log_fn(f"[*] Up to date ({APP_VERSION}).")
    except Exception as e:
        if log_fn:
            log_fn(f"[-] Update check failed: {e}", ERROR)


def download_and_replace_exe(exe_url: str, log_fn, on_error):
    """Downloads the new EXE, writes a self-deleting .bat swapper, relaunches, and exits."""
    if not getattr(sys, "frozen", False):
        on_error("You are running from Python source (.py). Open the release page instead.")
        return

    current_exe = os.path.abspath(sys.executable)
    temp_dir = tempfile.gettempdir()
    new_exe = os.path.join(temp_dir, "WA_Decrypt_GUI_update.exe")
    bat_path = os.path.join(temp_dir, "wa_decrypt_updater.bat")

    try:
        log_fn("[*] Downloading update from GitHub...")
        req = urllib.request.Request(exe_url, headers={"User-Agent": "WA-Decrypt-GUI"})
        try:
            resp_ctx = urllib.request.urlopen(req, timeout=60)
        except Exception:
            ctx = ssl._create_unverified_context()
            resp_ctx = urllib.request.urlopen(req, timeout=60, context=ctx)

        with resp_ctx as resp, open(new_exe, "wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)

        log_fn("[*] Download complete! Restarting to apply update...")

        bat_script = f"""@echo off
timeout /t 2 /nobreak >nul
move /y "{new_exe}" "{current_exe}" >nul
start "" "{current_exe}"
del "%~f0"
"""
        with open(bat_path, "w", encoding="utf-8") as bat:
            bat.write(bat_script)

        creation_flags = 0x08000000  # CREATE_NO_WINDOW
        subprocess.Popen(
            ["cmd", "/c", bat_path],
            creationflags=creation_flags,
            close_fds=True,
        )
        os._exit(0)
    except Exception as e:
        on_error(str(e))


def read_varint(data: bytes, pos: int) -> Tuple[int, int]:
    result = 0
    shift = 0
    while pos < len(data):
        b = data[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, pos
        shift += 7
    raise ValueError("Truncated varint in protobuf header.")


def parse_proto_fields(data: bytes) -> dict:
    fields = {}
    pos = 0
    length = len(data)
    while pos < length:
        tag, pos = read_varint(data, pos)
        field_num = tag >> 3
        wire_type = tag & 0x07
        if wire_type == 0:
            val, pos = read_varint(data, pos)
        elif wire_type == 2:
            sub_len, pos = read_varint(data, pos)
            val = data[pos : pos + sub_len]
            pos += sub_len
        elif wire_type == 1:
            val = data[pos : pos + 8]
            pos += 8
        elif wire_type == 5:
            val = data[pos : pos + 4]
            pos += 4
        else:
            raise ValueError(f"Unsupported protobuf wire type: {wire_type}")
        fields.setdefault(field_num, []).append(val)
    return fields


def parse_backup_header(input_path: str) -> Tuple[bytes, int, str]:
    with open(input_path, "rb") as f:
        head = f.read(512)
    if len(head) < 4:
        raise ValueError("File is too small to be a valid WhatsApp backup.")

    proto_len = head[0]
    offset = 2 if head[1] == 0x01 else 1
    proto_bytes = head[offset : offset + proto_len]
    header_len = offset + proto_len
    top = parse_proto_fields(proto_bytes)

    if 3 in top:
        c15 = parse_proto_fields(top[3][0])
        if 1 in c15 and len(c15[1][0]) == 16:
            return c15[1][0], header_len, "crypt15"

    if 2 in top:
        c14 = parse_proto_fields(top[2][0])
        if 4 in c14 and len(c14[4][0]) == 16:
            return c14[4][0], header_len, "crypt14"

    raise ValueError("Could not locate a 16-byte IV in the protobuf header.")


def load_aes_key(key_input: str) -> bytes:
    cleaned = key_input.strip().strip('"').strip("'")
    if os.path.isfile(cleaned):
        with open(cleaned, "rb") as f:
            key_data = f.read()
        if len(key_data) != 158:
            raise ValueError(f"Expected 158-byte key file, got {len(key_data)} bytes.")
        return key_data[-32:]

    key_hex = cleaned.replace(" ", "")
    if len(key_hex) == 64:
        return bytes.fromhex(key_hex)

    raise ValueError("Provide a valid 158-byte key file path or a 64-char hex key.")


def decrypt_auto(key_input: str, input_path: str, output_path: str, log_fn):
    iv_bytes, header_len, fmt = parse_backup_header(input_path)
    aes_key = load_aes_key(key_input)
    log_fn(f"[*] Detected {fmt} | Header: {header_len} bytes | IV: {iv_bytes.hex()}")

    with open(input_path, "rb") as f:
        f.seek(header_len)
        payload = f.read()

    candidates = [
        (payload[:-16], payload[-16:]),
        (payload[:-32], payload[-32:-16]),
    ]

    compressed_db = None
    for ciphertext, tag in candidates:
        try:
            cipher = AES.new(aes_key, AES.MODE_GCM, nonce=iv_bytes)
            compressed_db = cipher.decrypt_and_verify(ciphertext, tag)
            break
        except ValueError:
            continue

    if compressed_db is None:
        raise ValueError("Decryption failed: wrong key, IV, or corrupted file.")

    log_fn("[*] Decompressing zlib stream...")
    raw_db = zlib.decompress(compressed_db)
    with open(output_path, "wb") as out:
        out.write(raw_db)
    log_fn(f"[+] Done! Saved to: {output_path}")


def _fmt_time(ts_ms) -> str:
    if not ts_ms:
        return ""
    try:
        dt = datetime.datetime.fromtimestamp(int(ts_ms) / 1000.0)
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def export_db_to_html(db_path: str, html_path: str, log_fn) -> int:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    tables = {row[0] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    chats: Dict[str, List[Tuple[int, str, int]]] = {}
    chat_titles: Dict[str, str] = {}

    if "message" in tables and "chat" in tables and "jid" in tables:
        log_fn("[*] Reading newer WhatsApp schema (message / chat / jid)...")
        rows = cur.execute(
            """
            SELECT c._id,
                   COALESCE(NULLIF(c.subject, ''), j.raw_string, 'Chat ' || c._id) AS title,
                   m.from_me,
                   m.text_data,
                   m.timestamp,
                   m.message_type
            FROM message m
            JOIN chat c ON m.chat_row_id = c._id
            LEFT JOIN jid j ON c.jid_row_id = j._id
            WHERE m.message_type != 7
            ORDER BY c._id ASC, m.timestamp ASC
            """
        ).fetchall()
        for chat_id, title, from_me, text_data, ts, msg_type in rows:
            cid = str(chat_id)
            chat_titles[cid] = title
            body = text_data if text_data else f"[Media / Message type {msg_type}]"
            chats.setdefault(cid, []).append((int(from_me or 0), body, ts))
    elif "messages" in tables:
        log_fn("[*] Reading legacy WhatsApp schema (messages)...")
        rows = cur.execute(
            """
            SELECT key_remote_jid, key_from_me, data, timestamp, media_wa_type
            FROM messages
            WHERE key_remote_jid IS NOT NULL AND key_remote_jid != '-1'
            ORDER BY key_remote_jid ASC, timestamp ASC
            """
        ).fetchall()
        for jid, from_me, data, ts, mtype in rows:
            chat_titles[jid] = jid
            body = data if data else f"[Media / Type {mtype}]"
            chats.setdefault(jid, []).append((int(from_me or 0), body, ts))
    else:
        conn.close()
        raise ValueError("Unsupported SQLite schema: could not find 'message' or 'messages' table.")

    conn.close()

    sidebar_items = []
    chat_panels = []
    total_msgs = 0

    for idx, (cid, msgs) in enumerate(chats.items()):
        total_msgs += len(msgs)
        title = html.escape(chat_titles.get(cid, cid))
        active_cls = "active" if idx == 0 else ""
        sidebar_items.append(
            f'<div class="chat-item {active_cls}" onclick="showChat(\'chat_{idx}\', this)">'
            f'<div class="chat-title">{title}</div>'
            f'<div class="chat-meta">{len(msgs)} messages</div>'
            f'</div>'
        )

        bubbles = []
        for from_me, body, ts in msgs:
            side = "me" if from_me == 1 else "them"
            safe_body = html.escape(str(body)).replace("\n", "<br>")
            t_str = _fmt_time(ts)
            bubbles.append(
                f'<div class="msg {side}">'
                f'<div class="text">{safe_body}</div>'
                f'<div class="time">{t_str}</div>'
                f'</div>'
            )

        display_style = "flex" if idx == 0 else "none"
        chat_panels.append(
            f'<div class="chat-panel" id="chat_{idx}" style="display:{display_style}">'
            f'<div class="panel-header">{title}</div>'
            f'<div class="messages">{"".join(bubbles)}</div>'
            f'</div>'
        )

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>WhatsApp Exported Chats</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: "Segoe UI", system-ui, sans-serif; background: #0b141a; color: #e9edef; height: 100vh; display: flex; overflow: hidden; }}
  .sidebar {{ width: 320px; background: #111b21; border-right: 1px solid #222e35; display: flex; flex-direction: column; }}
  .side-header {{ padding: 16px; font-weight: 700; font-size: 16px; background: #202c33; border-bottom: 1px solid #222e35; }}
  .search-wrap {{ padding: 10px; background: #111b21; border-bottom: 1px solid #222e35; }}
  .search-box {{ width: 100%; padding: 8px 10px; border: none; border-radius: 6px; background: #202c33; color: #e9edef; outline: none; font-size: 13px; }}
  .chat-list {{ overflow-y: auto; flex: 1; }}
  .chat-item {{ padding: 12px 16px; border-bottom: 1px solid #222e35; cursor: pointer; }}
  .chat-item:hover {{ background: #202c33; }}
  .chat-item.active {{ background: #2a3942; }}
  .chat-title {{ font-size: 14px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .chat-meta {{ font-size: 12px; color: #8696a0; margin-top: 2px; }}
  .main {{ flex: 1; display: flex; flex-direction: column; background: #0b141a; }}
  .chat-panel {{ display: flex; flex-direction: column; height: 100%; }}
  .panel-header {{ padding: 16px 20px; background: #202c33; font-weight: 600; border-bottom: 1px solid #222e35; }}
  .messages {{ flex: 1; overflow-y: auto; padding: 20px; display: flex; flex-direction: column; gap: 8px; }}
  .msg {{ max-width: 72%; padding: 8px 12px; border-radius: 8px; font-size: 14px; line-height: 1.4; word-wrap: break-word; }}
  .msg.me {{ align-self: flex-end; background: #005c4b; color: #e9edef; }}
  .msg.them {{ align-self: flex-start; background: #202c33; color: #e9edef; }}
  .time {{ font-size: 10px; color: #99aeb8; text-align: right; margin-top: 4px; }}
</style>
</head>
<body>
  <div class="sidebar">
    <div class="side-header">Chats ({len(chats)})</div>
    <div class="search-wrap">
      <input id="searchBox" class="search-box" type="text" placeholder="Search chats or messages..." oninput="filterChats()">
    </div>
    <div class="chat-list">{"".join(sidebar_items)}</div>
  </div>
  <div class="main">{"".join(chat_panels)}</div>
  <script>
    function showChat(id, el) {{
      document.querySelectorAll('.chat-panel').forEach(p => p.style.display = 'none');
      document.querySelectorAll('.chat-item').forEach(i => i.classList.remove('active'));
      document.getElementById(id).style.display = 'flex';
      el.classList.add('active');
    }}
    function filterChats() {{
      const q = document.getElementById('searchBox').value.toLowerCase().trim();
      const items = document.querySelectorAll('.chat-item');
      items.forEach((item, idx) => {{
        const title = item.querySelector('.chat-title').innerText.toLowerCase();
        const panel = document.getElementById('chat_' + idx);
        const text = panel ? panel.innerText.toLowerCase() : '';
        item.style.display = (!q || title.includes(q) || text.includes(q)) ? 'block' : 'none';
      }});
    }}
  </script>
</body>
</html>"""

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(page)

    log_fn(f"[+] Exported {len(chats)} chats ({total_msgs} messages) -> {html_path}")
    return total_msgs


class DecryptApp(TkinterDnD.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"WA Backup Decrypter & HTML Exporter [{APP_VERSION}]")
        self.geometry("640x485")
        self.minsize(600, 440)
        self.configure(bg=BG)

        self.backup_var = tk.StringVar()
        self.key_var = tk.StringVar()
        self.out_var = tk.StringVar()

        self._update_info: Optional[Tuple[str, Optional[str], str]] = None

        self._build_ui()
        threading.Thread(
            target=check_for_updates,
            args=(self._on_update_found, self._append_log),
            daemon=True,
        ).start()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG, padx=24, pady=20)
        container.pack(fill="both", expand=True)

        header_row = tk.Frame(container, bg=BG)
        header_row.pack(fill="x")

        tk.Label(
            header_row,
            text=f"WhatsApp Backup Decrypter [{APP_VERSION}]",
            font=("Segoe UI", 16, "bold"),
            fg=ACCENT,
            bg=BG,
        ).pack(side="left")

        self.btn_update = tk.Button(
            header_row,
            text="Update Available",
            font=("Segoe UI", 9, "bold"),
            fg="#050b09",
            bg=SUCCESS,
            activebackground=ACCENT,
            activeforeground="#050b09",
            relief="flat",
            cursor="hand2",
            padx=12,
            pady=4,
            command=self._start_self_update,
        )

        tk.Label(
            container,
            text=f"{APP_VERSION} • Drag & drop or browse — .crypt14 / .crypt15 + searchable HTML",
            font=("Segoe UI", 9),
            fg=MUTED,
            bg=BG,
        ).pack(anchor="w", pady=(2, 16))

        self._file_row(
            container,
            "1. Encrypted Backup (.crypt14 / .crypt15) — drag & drop supported",
            self.backup_var,
            self._browse_backup,
        )
        self._file_row(
            container,
            "2. Key File (158-byte 'key') OR Paste 64-char Hex Key",
            self.key_var,
            self._browse_key,
        )
        self._file_row(
            container,
            "3. SQLite File (msgstore.db output, or drop existing to export)",
            self.out_var,
            self._browse_output,
        )

        btn_row = tk.Frame(container, bg=BG)
        btn_row.pack(fill="x", pady=(14, 12))

        self.btn_decrypt = tk.Button(
            btn_row,
            text="Decrypt Backup",
            font=("Segoe UI", 10, "bold"),
            fg="#ffffff",
            bg=ACCENT,
            activebackground=ACCENT_HOVER,
            activeforeground="#ffffff",
            relief="flat",
            cursor="hand2",
            pady=9,
            command=self._start_decrypt,
        )
        self.btn_decrypt.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.btn_export = tk.Button(
            btn_row,
            text="Export Chats to HTML",
            font=("Segoe UI", 10, "bold"),
            fg=FG,
            bg=BTN_SEC,
            activebackground=BTN_SEC_HOVER,
            activeforeground=FG,
            relief="flat",
            cursor="hand2",
            pady=9,
            command=self._start_export,
        )
        self.btn_export.pack(side="right", fill="x", expand=True, padx=(6, 0))

        self.log = tk.Text(
            container,
            height=7,
            bg=SURFACE,
            fg=FG,
            insertbackground=FG,
            relief="flat",
            font=("Consolas", 9),
            state="disabled",
            padx=10,
            pady=8,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.log.pack(fill="both", expand=True)

    def _on_update_found(self, latest_tag: str, exe_url: Optional[str], page_url: str):
        self._update_info = (latest_tag, exe_url, page_url)

        def _show_btn():
            self.btn_update.configure(text=f"⬆ Update to {latest_tag}")
            self.btn_update.pack(side="right")
            self._append_log(f"[*] Update available: {latest_tag}. Click the green button at top-right to update.", SUCCESS)

        self.after(0, _show_btn)

    def _start_self_update(self):
        if not self._update_info:
            return
        latest_tag, exe_url, page_url = self._update_info

        if not exe_url:
            if messagebox.askyesno(
                "Open Download Page",
                f"No direct EXE asset found for {latest_tag}.\nOpen the GitHub Releases page instead?",
            ):
                webbrowser.open(page_url)
            return

        if not messagebox.askyesno(
            "Install Update",
            f"Download and install {latest_tag} now?\nThe app will close briefly and restart automatically.",
        ):
            return

        self.btn_update.configure(state="disabled", text="Updating...")
        self._set_busy(True)

        def _on_err(err_msg: str):
            def _handle():
                self._append_log(f"[-] Update failed: {err_msg}", ERROR)
                self.btn_update.configure(state="normal", text=f"⬆ Update to {latest_tag}")
                self._set_busy(False)
                if messagebox.askyesno("Update Failed", f"{err_msg}\n\nOpen the Releases page in your browser instead?"):
                    webbrowser.open(page_url)
            self.after(0, _handle)

        threading.Thread(
            target=download_and_replace_exe,
            args=(exe_url, self._append_log, _on_err),
            daemon=True,
        ).start()

    def _file_row(self, parent, label_text, var, browse_cmd):
        tk.Label(
            parent,
            text=label_text,
            font=("Segoe UI", 9, "bold"),
            fg=FG,
            bg=BG,
        ).pack(anchor="w", pady=(6, 3))

        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x")

        entry = tk.Entry(
            row,
            textvariable=var,
            bg=SURFACE,
            fg=FG,
            insertbackground=FG,
            relief="flat",
            font=("Segoe UI", 9),
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
        )
        entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))

        entry.drop_target_register(DND_FILES)
        entry.dnd_bind("<<Drop>>", lambda e, v=var: self._on_drop(e, v))

        tk.Button(
            row,
            text="Browse",
            font=("Segoe UI", 9),
            fg=FG,
            bg=SURFACE,
            activebackground=BORDER,
            activeforeground=FG,
            relief="flat",
            cursor="hand2",
            padx=14,
            pady=5,
            highlightthickness=1,
            highlightbackground=BORDER,
            command=browse_cmd,
        ).pack(side="right")

    def _on_drop(self, event, target_var):
        paths = self.tk.splitlist(event.data)
        if not paths:
            return
        dropped = paths[0]
        target_var.set(dropped)

        if target_var is self.backup_var and not self.out_var.get():
            default_out = os.path.join(os.path.dirname(dropped), "msgstore.db")
            self.out_var.set(default_out)

    def _browse_backup(self):
        path = filedialog.askopenfilename(
            title="Select WhatsApp Encrypted Backup",
            filetypes=[("WhatsApp Backup", "*.crypt14 *.crypt15"), ("All Files", "*.*")],
        )
        if path:
            self.backup_var.set(path)
            if not self.out_var.get():
                self.out_var.set(os.path.join(os.path.dirname(path), "msgstore.db"))

    def _browse_key(self):
        path = filedialog.askopenfilename(
            title="Select 158-byte WhatsApp Key File",
            filetypes=[("All Files", "*.*")],
        )
        if path:
            self.key_var.set(path)

    def _browse_output(self):
        path = filedialog.asksaveasfilename(
            title="Select or Save msgstore.db",
            defaultextension=".db",
            initialfile="msgstore.db",
            confirmoverwrite=False,
            filetypes=[("SQLite Database", "*.db"), ("All Files", "*.*")],
        )
        if path:
            self.out_var.set(path)

    def _append_log(self, msg: str, color: str = None):
        def _update():
            self.log.configure(state="normal")
            self.log.insert("end", msg + "\n")
            if color:
                tag = f"col_{color}"
                self.log.tag_configure(tag, foreground=color)
                self.log.tag_add(tag, "end-2l", "end-1l")
            self.log.see("end")
            self.log.configure(state="disabled")

        self.after(0, _update)

    def _set_busy(self, busy: bool):
        state = "disabled" if busy else "normal"
        self.after(0, lambda: self.btn_decrypt.configure(state=state))
        self.after(0, lambda: self.btn_export.configure(state=state))

    def _start_decrypt(self):
        in_path = self.backup_var.get().strip()
        key_val = self.key_var.get().strip()
        out_path = self.out_var.get().strip()

        if not in_path or not os.path.isfile(in_path):
            messagebox.showerror("Missing File", "Please select or drop a valid .crypt14 or .crypt15 backup file.")
            return
        if not key_val:
            messagebox.showerror("Missing Key", "Please select your 158-byte key file or paste a 64-char hex key.")
            return
        if not out_path:
            out_path = os.path.join(os.path.dirname(os.path.abspath(in_path)), "msgstore.db")
            self.out_var.set(out_path)

        self._set_busy(True)
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

        def worker():
            try:
                decrypt_auto(key_val, in_path, out_path, self._append_log)
                self._append_log("Success! Now click 'Export Chats to HTML' to view in browser.", SUCCESS)
            except Exception as e:
                self._append_log(f"[-] Error: {e}", ERROR)
            finally:
                self._set_busy(False)

        threading.Thread(target=worker, daemon=True).start()

    def _start_export(self):
        db_path = self.out_var.get().strip()
        if not db_path or not os.path.isfile(db_path):
            db_path = filedialog.askopenfilename(
                title="Select Decrypted msgstore.db",
                filetypes=[("SQLite Database", "*.db"), ("All Files", "*.*")],
            )
            if not db_path:
                return
            self.out_var.set(db_path)

        html_path = filedialog.asksaveasfilename(
            title="Save Exported Chats HTML As",
            defaultextension=".html",
            initialdir=os.path.dirname(os.path.abspath(db_path)),
            initialfile="whatsapp_chats.html",
            filetypes=[("HTML File", "*.html"), ("All Files", "*.*")],
        )
        if not html_path:
            return

        self._set_busy(True)

        def worker():
            try:
                export_db_to_html(db_path, html_path, self._append_log)
                self._append_log("Opening in your default web browser...", SUCCESS)
                webbrowser.open(f"file://{os.path.abspath(html_path)}")
            except Exception as e:
                self._append_log(f"[-] Export Error: {e}", ERROR)
            finally:
                self._set_busy(False)

        threading.Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    app = DecryptApp()
    app.mainloop()
