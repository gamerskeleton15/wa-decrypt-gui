import * as pako from "pako";

export interface BackupHeader {
  iv: Uint8Array;
  headerLen: number;
  format: "crypt14" | "crypt15";
}

function readVarint(data: Uint8Array, pos: number): [number, number] {
  let result = 0;
  let shift = 0;
  while (pos < data.length) {
    const b = data[pos++];
    result |= (b & 0x7f) << shift;
    if ((b & 0x80) === 0) {
      return [result >>> 0, pos];
    }
    shift += 7;
  }
  throw new Error("Truncated varint in protobuf header.");
}

function parseProtoFields(data: Uint8Array): Map<number, Array<number | Uint8Array>> {
  const fields = new Map<number, Array<number | Uint8Array>>();
  let pos = 0;
  while (pos < data.length) {
    const [tag, nextPos] = readVarint(data, pos);
    pos = nextPos;
    const fieldNum = tag >>> 3;
    const wireType = tag & 0x07;

    let val: number | Uint8Array;
    if (wireType === 0) {
      const [v, p] = readVarint(data, pos);
      val = v;
      pos = p;
    } else if (wireType === 2) {
      const [subLen, p] = readVarint(data, pos);
      val = data.subarray(p, p + subLen);
      pos = p + subLen;
    } else if (wireType === 1) {
      val = data.subarray(pos, pos + 8);
      pos += 8;
    } else if (wireType === 5) {
      val = data.subarray(pos, pos + 4);
      pos += 4;
    } else {
      throw new Error(`Unsupported protobuf wire type: ${wireType}`);
    }

    const list = fields.get(fieldNum) ?? [];
    list.push(val);
    fields.set(fieldNum, list);
  }
  return fields;
}

export function parseBackupHeader(fileBytes: Uint8Array): BackupHeader {
  const head = fileBytes.subarray(0, 512);
  if (head.length < 4) {
    throw new Error("File is too small to be a valid WhatsApp backup.");
  }

  const protoLen = head[0];
  const offset = head[1] === 0x01 ? 2 : 1;
  const protoBytes = head.subarray(offset, offset + protoLen);
  const headerLen = offset + protoLen;
  const top = parseProtoFields(protoBytes);

  if (top.has(3)) {
    const c15 = parseProtoFields(top.get(3)![0] as Uint8Array);
    if (c15.has(1)) {
      const iv = c15.get(1)![0] as Uint8Array;
      if (iv.length === 16) return { iv, headerLen, format: "crypt15" };
    }
  }

  if (top.has(2)) {
    const c14 = parseProtoFields(top.get(2)![0] as Uint8Array);
    if (c14.has(4)) {
      const iv = c14.get(4)![0] as Uint8Array;
      if (iv.length === 16) return { iv, headerLen, format: "crypt14" };
    }
  }

  throw new Error("Could not locate a 16-byte IV in the protobuf header.");
}

export function parseKeyInput(input: Uint8Array | string): Uint8Array {
  if (input instanceof Uint8Array) {
    if (input.length !== 158) {
      throw new Error(`Expected 158-byte key file, got ${input.length} bytes.`);
    }
    return input.subarray(input.length - 32);
  }

  const hex = input.trim().replace(/\s+/g, "");
  if (hex.length !== 64 || !/^[0-9a-fA-F]+$/.test(hex)) {
    throw new Error("Provide a valid 158-byte key file or a 64-char hex key.");
  }

  const key = new Uint8Array(32);
  for (let i = 0; i < 32; i++) {
    key[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  }
  return key;
}

export function toHex(bytes: Uint8Array): string {
  return Array.from(bytes)
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export async function decryptBackup(
  fileBytes: Uint8Array,
  keyInput: Uint8Array | string,
  onLog?: (msg: string) => void
): Promise<Uint8Array> {
  const { iv, headerLen, format } = parseBackupHeader(fileBytes);
  const rawKey = parseKeyInput(keyInput);
  onLog?.(`[*] Detected ${format} | Header: ${headerLen} bytes | IV: ${toHex(iv)}`);

  const cryptoKey = await crypto.subtle.importKey(
    "raw",
    rawKey,
    { name: "AES-GCM" },
    false,
    ["decrypt"]
  );

  const payload = fileBytes.subarray(headerLen);
  // Web Crypto expects ciphertext + 16-byte auth tag concatenated together
  const candidates: Uint8Array[] = [
    payload,
    payload.subarray(0, payload.length - 16), // handles backups with 16-byte trailing checksum
  ];

  let compressedDb: ArrayBuffer | null = null;
  for (const candidate of candidates) {
    try {
      compressedDb = await crypto.subtle.decrypt(
        { name: "AES-GCM", iv, tagLength: 128 },
        cryptoKey,
        candidate
      );
      break;
    } catch {
      continue;
    }
  }

  if (!compressedDb) {
    throw new Error("Decryption failed: wrong key, IV, or corrupted file.");
  }

  onLog?.("[*] Decompressing zlib stream...");
  const rawDb = pako.inflate(new Uint8Array(compressedDb));
  onLog?.(`[+] Decrypted successfully (${(rawDb.length / 1024).toFixed(1)} KB SQLite DB).`);
  return rawDb;
}
