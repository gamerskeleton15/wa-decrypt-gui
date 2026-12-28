import React, { useMemo, useState } from "react";
import initSqlJs from "sql.js";
import { decryptBackup } from "./wa-decrypt-core";

interface ChatMessage {
  fromMe: boolean;
  body: string;
  timestamp: number;
}

interface ChatThread {
  id: string;
  title: string;
  messages: ChatMessage[];
}

function formatTime(tsMs: number): string {
  if (!tsMs) return "";
  try {
    return new Date(tsMs).toLocaleString([], {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

async function parseWhatsAppDb(dbBytes: Uint8Array): Promise<ChatThread[]> {
  const SQL = await initSqlJs({
    // Loads sql-wasm.wasm locally from web/public/ (works on localhost & GitHub Pages)
    locateFile: () => `${import.meta.env.BASE_URL}sql-wasm.wasm`,
  });

  const db = new SQL.Database(dbBytes);
  const tableRes = db.exec("SELECT name FROM sqlite_master WHERE type='table'");
  const tables = new Set<string>(
    tableRes.length ? tableRes[0].values.map((r) => String(r[0])) : []
  );

  const chatMap = new Map<string, ChatThread>();

  if (tables.has("message") && tables.has("chat") && tables.has("jid")) {
    const res = db.exec(`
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
    `);

    if (res.length) {
      for (const row of res[0].values) {
        const id = String(row[0]);
        const title = String(row[1] ?? `Chat ${id}`);
        const fromMe = Number(row[2] ?? 0) === 1;
        const textData = row[3];
        const ts = Number(row[4] ?? 0);
        const msgType = row[5];
        const body = textData ? String(textData) : `[Media / Message type ${msgType}]`;

        let thread = chatMap.get(id);
        if (!thread) {
          thread = { id, title, messages: [] };
          chatMap.set(id, thread);
        }
        thread.messages.push({ fromMe, body, timestamp: ts });
      }
    }
  } else if (tables.has("messages")) {
    const res = db.exec(`
      SELECT key_remote_jid, key_from_me, data, timestamp, media_wa_type
      FROM messages
      WHERE key_remote_jid IS NOT NULL AND key_remote_jid != '-1'
      ORDER BY key_remote_jid ASC, timestamp ASC
    `);

    if (res.length) {
      for (const row of res[0].values) {
        const jid = String(row[0]);
        const fromMe = Number(row[1] ?? 0) === 1;
        const data = row[2];
        const ts = Number(row[3] ?? 0);
        const mtype = row[4];
        const body = data ? String(data) : `[Media / Type ${mtype}]`;

        let thread = chatMap.get(jid);
        if (!thread) {
          thread = { id: jid, title: jid, messages: [] };
          chatMap.set(jid, thread);
        }
        thread.messages.push({ fromMe, body, timestamp: ts });
      }
    }
  } else {
    db.close();
    throw new Error("Unsupported SQLite schema: could not find 'message' or 'messages' table.");
  }

  db.close();
  return Array.from(chatMap.values());
}

export default function App() {
  const [backupFile, setBackupFile] = useState<File | null>(null);
  const [keyFile, setKeyFile] = useState<File | null>(null);
  const [hexKey, setHexKey] = useState("");
  const [logs, setLogs] = useState<string[]>([
    "[*] Ready. Everything runs 100% locally in your browser — nothing is uploaded.",
  ]);
  const [busy, setBusy] = useState(false);

  const [dbBytes, setDbBytes] = useState<Uint8Array | null>(null);
  const [chats, setChats] = useState<ChatThread[]>([]);
  const [selectedChatId, setSelectedChatId] = useState<string | null>(null);
  const [search, setSearch] = useState("");

  const addLog = (msg: string) => setLogs((prev) => [...prev, msg]);

  const handleDecrypt = async () => {
    if (!backupFile) {
      addLog("[-] Please select or drop a .crypt14 / .crypt15 (or .db) file.");
      return;
    }

    setBusy(true);
    setLogs([]);

    try {
      const fileBytes = new Uint8Array(await backupFile.arrayBuffer());
      let rawDb: Uint8Array;

      if (backupFile.name.toLowerCase().endsWith(".db")) {
        addLog(`[*] Loading unencrypted SQLite file: ${backupFile.name}`);
        rawDb = fileBytes;
      } else {
        const keyInput = keyFile
          ? new Uint8Array(await keyFile.arrayBuffer())
          : hexKey.trim();

        if (!keyInput || (typeof keyInput === "string" && !keyInput)) {
          throw new Error("Provide a 158-byte key file or paste a 64-char hex key.");
        }

        rawDb = await decryptBackup(fileBytes, keyInput, addLog);
      }

      setDbBytes(rawDb);
      addLog("[*] Parsing SQLite chats with sql.js...");
      const parsedChats = await parseWhatsAppDb(rawDb);
      setChats(parsedChats);
      setSelectedChatId(parsedChats[0]?.id ?? null);

      const totalMsgs = parsedChats.reduce((acc, c) => acc + c.messages.length, 0);
      addLog(`[+] Loaded ${parsedChats.length} chats (${totalMsgs} messages)!`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      addLog(`[-] Error: ${msg}`);
    } finally {
      setBusy(false);
    }
  };

  const downloadDb = () => {
    if (!dbBytes) return;
    const blob = new Blob([dbBytes], { type: "application/octet-stream" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "msgstore.db";
    a.click();
    URL.revokeObjectURL(url);
  };

  const filteredChats = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return chats;
    return chats.filter(
      (c) =>
        c.title.toLowerCase().includes(q) ||
        c.messages.some((m) => m.body.toLowerCase().includes(q))
    );
  }, [chats, search]);

  const activeChat = chats.find((c) => c.id === selectedChatId) ?? null;

  const onDropBackup = (e: React.DragEvent) => {
    e.preventDefault();
    const f = e.dataTransfer.files?.[0];
    if (f) setBackupFile(f);
  };

  return (
    <div style={styles.page}>
      <div style={styles.card}>
        <div style={styles.header}>
          <div>
            <h1 style={styles.title}>WhatsApp Backup Decrypter</h1>
            <p style={styles.subtitle}>
              Zero-install TypeScript web app • .crypt14 / .crypt15 • 100% local in-browser decryption
            </p>
          </div>
          {dbBytes && (
            <button style={styles.btnSec} onClick={downloadDb}>
              ⬇ Download msgstore.db
            </button>
          )}
        </div>

        <div style={styles.grid}>
          {/* 1. Backup Dropzone */}
          <div
            style={styles.dropzone}
            onDragOver={(e) => e.preventDefault()}
            onDrop={onDropBackup}
          >
            <label style={styles.label}>
              1. Encrypted Backup (.crypt14 / .crypt15) or msgstore.db
            </label>
            <input
              type="file"
              accept=".crypt14,.crypt15,.db"
              onChange={(e) => setBackupFile(e.target.files?.[0] ?? null)}
              style={styles.fileInput}
            />
            {backupFile && (
              <div style={styles.fileHint}>
                Selected: <strong>{backupFile.name}</strong> (
                {(backupFile.size / 1024).toFixed(1)} KB)
              </div>
            )}
          </div>

          {/* 2. Key Input */}
          <div style={styles.dropzone}>
            <label style={styles.label}>
              2. Key File (158-byte 'key') OR Paste 64-char Hex Key
            </label>
            <input
              type="text"
              placeholder="Paste 64-char hex key here..."
              value={hexKey}
              onChange={(e) => {
                setHexKey(e.target.value);
                if (e.target.value) setKeyFile(null);
              }}
              style={styles.textInput}
            />
            <div style={{ marginTop: 8 }}>
              <input
                type="file"
                onChange={(e) => {
                  const f = e.target.files?.[0] ?? null;
                  setKeyFile(f);
                  if (f) setHexKey("");
                }}
                style={styles.fileInput}
              />
            </div>
          </div>
        </div>

        <button
          style={{
            ...styles.btnPrimary,
            opacity: busy ? 0.6 : 1,
            cursor: busy ? "not-allowed" : "pointer",
          }}
          onClick={handleDecrypt}
          disabled={busy}
        >
          {busy ? "Decrypting..." : "Decrypt & View Chats"}
        </button>

        {/* Log Box */}
        <div style={styles.logBox}>
          {logs.map((line, i) => (
            <div
              key={i}
              style={{
                color: line.startsWith("[-]")
                  ? "#f87171"
                  : line.startsWith("[+]")
                  ? "#34d399"
                  : "#e2e8f0",
              }}
            >
              {line}
            </div>
          ))}
        </div>

        {/* Chat Viewer */}
        {chats.length > 0 && (
          <div style={styles.viewer}>
            <div style={styles.sidebar}>
              <div style={styles.sideHeader}>Chats ({filteredChats.length})</div>
              <input
                type="text"
                placeholder="Search chats or messages..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                style={styles.searchBox}
              />
              <div style={styles.chatList}>
                {filteredChats.map((c) => (
                  <div
                    key={c.id}
                    onClick={() => setSelectedChatId(c.id)}
                    style={{
                      ...styles.chatItem,
                      background: c.id === selectedChatId ? "#1e3a30" : "transparent",
                    }}
                  >
                    <div style={styles.chatTitle}>{c.title}</div>
                    <div style={styles.chatMeta}>{c.messages.length} messages</div>
                  </div>
                ))}
              </div>
            </div>

            <div style={styles.chatMain}>
              <div style={styles.chatHeader}>
                {activeChat ? activeChat.title : "Select a chat"}
              </div>
              <div style={styles.messages}>
                {activeChat?.messages.map((m, idx) => (
                  <div
                    key={idx}
                    style={{
                      ...styles.bubble,
                      alignSelf: m.fromMe ? "flex-end" : "flex-start",
                      background: m.fromMe ? "#005c4b" : "#0f1c18",
                      border: m.fromMe ? "none" : "1px solid #1e3a30",
                    }}
                  >
                    <div style={{ whiteSpace: "pre-wrap" }}>{m.body}</div>
                    <div style={styles.time}>{formatTime(m.timestamp)}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  page: {
    minHeight: "100vh",
    background: "#050b09",
    color: "#ecfdf5",
    fontFamily: '"Segoe UI", system-ui, sans-serif',
    padding: "24px 16px",
  },
  card: {
    maxWidth: 1000,
    margin: "0 auto",
  },
  header: {
    display: "flex",
    justifyContent: "space-between",
    alignItems: "center",
    flexWrap: "wrap",
    gap: 12,
    marginBottom: 20,
  },
  title: {
    margin: 0,
    fontSize: 24,
    color: "#10b981",
  },
  subtitle: {
    margin: "4px 0 0",
    fontSize: 13,
    color: "#6ee7b7",
  },
  grid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))",
    gap: 14,
    marginBottom: 14,
  },
  dropzone: {
    background: "#0f1c18",
    border: "1px solid #1e3a30",
    borderRadius: 10,
    padding: 14,
  },
  label: {
    display: "block",
    fontSize: 13,
    fontWeight: 600,
    marginBottom: 8,
  },
  textInput: {
    width: "100%",
    padding: "8px 10px",
    borderRadius: 6,
    border: "1px solid #1e3a30",
    background: "#050b09",
    color: "#ecfdf5",
    fontSize: 13,
    boxSizing: "border-box",
    outline: "none",
  },
  fileInput: {
    fontSize: 12,
    color: "#a7f3d0",
    width: "100%",
  },
  fileHint: {
    marginTop: 8,
    fontSize: 12,
    color: "#6ee7b7",
  },
  btnPrimary: {
    width: "100%",
    padding: "12px 16px",
    background: "#10b981",
    color: "#ffffff",
    border: "none",
    borderRadius: 8,
    fontSize: 15,
    fontWeight: 700,
    marginBottom: 12,
  },
  btnSec: {
    padding: "8px 14px",
    background: "#1e3a30",
    color: "#ecfdf5",
    border: "1px solid #2a4f42",
    borderRadius: 6,
    fontSize: 13,
    fontWeight: 600,
    cursor: "pointer",
  },
  logBox: {
    background: "#0f1c18",
    border: "1px solid #1e3a30",
    borderRadius: 8,
    padding: "10px 12px",
    fontFamily: "Consolas, monospace",
    fontSize: 12,
    lineHeight: 1.5,
    minHeight: 72,
    marginBottom: 18,
  },
  viewer: {
    display: "flex",
    height: 500,
    border: "1px solid #1e3a30",
    borderRadius: 10,
    overflow: "hidden",
    background: "#050b09",
  },
  sidebar: {
    width: 280,
    borderRight: "1px solid #1e3a30",
    display: "flex",
    flexDirection: "column",
    background: "#0a1310",
  },
  sideHeader: {
    padding: "12px 14px",
    fontWeight: 700,
    fontSize: 14,
    borderBottom: "1px solid #1e3a30",
  },
  searchBox: {
    margin: 8,
    padding: "7px 10px",
    borderRadius: 6,
    border: "1px solid #1e3a30",
    background: "#0f1c18",
    color: "#ecfdf5",
    fontSize: 12,
    outline: "none",
  },
  chatList: {
    flex: 1,
    overflowY: "auto",
  },
  chatItem: {
    padding: "10px 14px",
    borderBottom: "1px solid #12241d",
    cursor: "pointer",
  },
  chatTitle: {
    fontSize: 13,
    fontWeight: 600,
  },
  chatMeta: {
    fontSize: 11,
    color: "#6ee7b7",
    marginTop: 2,
  },
  chatMain: {
    flex: 1,
    display: "flex",
    flexDirection: "column",
  },
  chatHeader: {
    padding: "12px 16px",
    fontWeight: 600,
    borderBottom: "1px solid #1e3a30",
    background: "#0f1c18",
  },
  messages: {
    flex: 1,
    overflowY: "auto",
    padding: 16,
    display: "flex",
    flexDirection: "column",
    gap: 8,
  },
  bubble: {
    maxWidth: "72%",
    padding: "8px 12px",
    borderRadius: 8,
    fontSize: 13,
    lineHeight: 1.4,
  },
  time: {
    fontSize: 10,
    color: "#a7f3d0",
    textAlign: "right",
    marginTop: 4,
    opacity: 0.8,
  },
};
