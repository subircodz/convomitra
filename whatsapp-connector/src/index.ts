import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { randomBytes } from 'node:crypto';
import { chmod, mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import Database from 'better-sqlite3';
import makeWASocket, { Browsers, DisconnectReason, useMultiFileAuthState, type Contact, type WAMessage } from '@periskope/baileys';
import qrcode from 'qrcode-terminal';

const here = path.dirname(fileURLToPath(import.meta.url));
const dataDir = path.resolve(here, '../.data');
const authDir = path.join(dataDir, 'auth');
const tokenPath = path.join(dataDir, 'api-token');
const port = Number(process.env.CONVOMITRA_CONNECTOR_PORT ?? 8765);
const host = '127.0.0.1';

await mkdir(authDir, { recursive: true, mode: 0o700 });
let token: string;
try {
  token = (await readFile(tokenPath, 'utf8')).trim();
} catch {
  token = randomBytes(32).toString('hex');
  await writeFile(tokenPath, token, { mode: 0o600 });
  await chmod(tokenPath, 0o600);
  console.log('Created private local API token at ' + tokenPath);
}

const db = new Database(path.join(dataDir, 'whatsapp.sqlite3'));
db.pragma('journal_mode = WAL');
db.exec([
  'CREATE TABLE IF NOT EXISTS contacts (jid TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT "", notify TEXT NOT NULL DEFAULT "", verified_name TEXT NOT NULL DEFAULT "", updated_at TEXT NOT NULL)',
  'CREATE TABLE IF NOT EXISTS chats (jid TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT "", is_group INTEGER NOT NULL, last_message_at INTEGER, updated_at TEXT NOT NULL)',
  'CREATE TABLE IF NOT EXISTS messages (message_key TEXT PRIMARY KEY, chat_jid TEXT NOT NULL, sender_jid TEXT NOT NULL, from_me INTEGER NOT NULL, timestamp INTEGER NOT NULL, message_type TEXT NOT NULL, text TEXT NOT NULL, source TEXT NOT NULL)',
  'CREATE INDEX IF NOT EXISTS idx_messages_chat_time ON messages(chat_jid, timestamp DESC)',
  'CREATE TABLE IF NOT EXISTS candidates (jid TEXT PRIMARY KEY, enabled INTEGER NOT NULL, selected_at TEXT NOT NULL)'
].join(';'));

const contactUpsert = db.prepare('INSERT INTO contacts (jid,name,notify,verified_name,updated_at) VALUES (@jid,@name,@notify,@verified_name,@updated_at) ON CONFLICT(jid) DO UPDATE SET name=CASE WHEN excluded.name<>"" THEN excluded.name ELSE contacts.name END, notify=CASE WHEN excluded.notify<>"" THEN excluded.notify ELSE contacts.notify END, verified_name=CASE WHEN excluded.verified_name<>"" THEN excluded.verified_name ELSE contacts.verified_name END, updated_at=excluded.updated_at');
const chatUpsert = db.prepare('INSERT INTO chats (jid,name,is_group,last_message_at,updated_at) VALUES (@jid,@name,@is_group,@last_message_at,@updated_at) ON CONFLICT(jid) DO UPDATE SET name=CASE WHEN excluded.name<>"" THEN excluded.name ELSE chats.name END, is_group=excluded.is_group, last_message_at=COALESCE(excluded.last_message_at,chats.last_message_at), updated_at=excluded.updated_at');
const messageInsert = db.prepare('INSERT OR IGNORE INTO messages (message_key,chat_jid,sender_jid,from_me,timestamp,message_type,text,source) VALUES (@message_key,@chat_jid,@sender_jid,@from_me,@timestamp,@message_type,@text,@source)');

function saveContact(c: Partial<Contact>) {
  if (!c.id) return;
  contactUpsert.run({ jid: c.id, name: c.name ?? '', notify: c.notify ?? '', verified_name: c.verifiedName ?? '', updated_at: new Date().toISOString() });
}
function saveMessage(m: WAMessage, source: string) {
  const jid = m.key.remoteJid;
  const id = m.key.id;
  if (!jid || !id || !m.message) return;
  const node = m.message as Record<string, any>;
  let kind = 'text';
  let body = typeof node.conversation === 'string' ? node.conversation : (node.extendedTextMessage?.text ?? '');
  if (!body) {
    for (const k of ['imageMessage', 'videoMessage', 'documentMessage']) {
      if (node[k]?.caption) { kind = k.replace('Message', ''); body = node[k].caption; break; }
    }
  }
  if (!body && node.audioMessage) kind = 'audio';
  if (!body && node.stickerMessage) kind = 'sticker';
  if (!body && kind === 'text') return;
  const fromMe = m.key.fromMe === true;
  const ts = Number(m.messageTimestamp ?? Math.floor(Date.now() / 1000));
  const now = new Date().toISOString();
  chatUpsert.run({ jid, name: '', is_group: jid.endsWith('@g.us') ? 1 : 0, last_message_at: ts, updated_at: now });
  messageInsert.run({
    message_key: jid + ':' + id + ':' + (fromMe ? '1' : '0'),
    chat_jid: jid, sender_jid: fromMe ? 'owner' : (m.key.participant ?? jid),
    from_me: fromMe ? 1 : 0, timestamp: ts, message_type: kind, text: body, source
  });
}
function saveContacts(items: Partial<Contact>[]) {
  const tx = db.transaction((rows: Partial<Contact>[]) => rows.forEach(saveContact));
  tx(items);
}
function saveMessages(items: WAMessage[], source: string) {
  const tx = db.transaction((rows: WAMessage[]) => rows.forEach(m => saveMessage(m, source)));
  tx(items);
}
function sendJson(res: ServerResponse, status: number, value: unknown) {
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(value));
}
async function body(req: IncomingMessage): Promise<Record<string, unknown>> {
  const chunks: Buffer[] = [];
  let total = 0;
  for await (const part of req) {
    const b = Buffer.isBuffer(part) ? part : Buffer.from(part);
    total += b.length;
    if (total > 16384) throw new Error('Request body too large.');
    chunks.push(b);
  }
  return JSON.parse(Buffer.concat(chunks).toString('utf8')) as Record<string, unknown>;
}
function authorized(req: IncomingMessage) {
  return req.headers.authorization === 'Bearer ' + token;
}

let sock: ReturnType<typeof makeWASocket> | undefined;
let connected = false;
let reconnecting = false;
let ownerJid = '';

async function connect() {
  const auth = await useMultiFileAuthState(authDir);
  sock = makeWASocket({
    auth: auth.state,
    browser: Browsers.macOS('CONVOMITRA'),
    syncFullHistory: true,
    markOnlineOnConnect: false,
    printQRInTerminal: false
  });
  sock.ev.on('creds.update', auth.saveCreds);
  sock.ev.on('connection.update', update => {
    if (update.qr) {
      console.log('Scan this QR using WhatsApp > Linked Devices > Link a Device:');
      qrcode.generate(update.qr, { small: true });
    }
    if (update.connection === 'open') {
      connected = true;
      reconnecting = false;
      ownerJid = sock?.user?.id ?? '';
      console.log('WhatsApp linked-device session connected.');
    }
    if (update.connection === 'close') {
      connected = false;
      const status = (update.lastDisconnect?.error as any)?.output?.statusCode;
      if (status === DisconnectReason.loggedOut) {
        console.error('Session logged out. Remove .data/auth and pair again.');
        return;
      }
      if (!reconnecting) {
        reconnecting = true;
        console.error('Connection closed; reconnecting in 3 seconds.');
        setTimeout(() => void connect(), 3000);
      }
    }
  });
  sock.ev.on('messaging-history.set', ({ chats, contacts, messages }) => {
    const now = new Date().toISOString();
    const tx = db.transaction(() => {
      for (const chat of chats) {
        if (!chat.id) continue;
        chatUpsert.run({ jid: chat.id, name: chat.name ?? '', is_group: chat.id.endsWith('@g.us') ? 1 : 0, last_message_at: null, updated_at: now });
      }
      saveContacts(contacts);
      saveMessages(messages, 'history');
    });
    tx();
    console.log('History batch stored: ' + chats.length + ' chats, ' + contacts.length + ' contacts, ' + messages.length + ' messages.');
  });
  sock.ev.on('contacts.upsert', saveContacts);
  sock.ev.on('contacts.update', items => saveContacts(items));
  sock.ev.on('chats.upsert', items => {
    const now = new Date().toISOString();
    const tx = db.transaction(() => items.forEach(chat => {
      if (!chat.id) return;
      chatUpsert.run({ jid: chat.id, name: chat.name ?? '', is_group: chat.id.endsWith('@g.us') ? 1 : 0, last_message_at: null, updated_at: now });
    }));
    tx();
  });
  sock.ev.on('messages.upsert', event => saveMessages(event.messages, event.type === 'notify' ? 'live' : 'history'));
}

const server = createServer(async (req, res) => {
  if (!authorized(req)) return sendJson(res, 401, { error: 'Unauthorized' });
  const url = new URL(req.url ?? '/', 'http://' + host + ':' + port);
  const parts = url.pathname.split('/').filter(Boolean).map(decodeURIComponent);
  try {
    if (req.method === 'GET' && url.pathname === '/health') return sendJson(res, 200, { connected, ownerJid: ownerJid || null });
    if (req.method === 'GET' && url.pathname === '/contacts') {
      const rows = db.prepare('SELECT c.jid,c.name,c.notify,c.verified_name,CASE WHEN a.enabled=1 THEN 1 ELSE 0 END AS auto_reply_candidate FROM contacts c LEFT JOIN candidates a ON a.jid=c.jid ORDER BY COALESCE(NULLIF(c.name,""),NULLIF(c.notify,""),c.jid)').all();
      return sendJson(res, 200, rows);
    }
    if (req.method === 'GET' && url.pathname === '/chats') {
      const rows = db.prepare('SELECT c.jid,c.name,c.is_group,c.last_message_at,COUNT(m.message_key) AS stored_message_count FROM chats c LEFT JOIN messages m ON m.chat_jid=c.jid GROUP BY c.jid ORDER BY c.last_message_at DESC').all();
      return sendJson(res, 200, rows);
    }
    if (parts.length === 3 && parts[0] === 'contacts' && parts[2] === 'candidate' && req.method === 'POST') {
      const jid = parts[1];
      if (!db.prepare('SELECT jid FROM contacts WHERE jid=?').get(jid)) return sendJson(res, 404, { error: 'Contact not found in synced contacts.' });
      db.prepare('INSERT INTO candidates (jid,enabled,selected_at) VALUES (?,1,?) ON CONFLICT(jid) DO UPDATE SET enabled=1,selected_at=excluded.selected_at').run(jid, new Date().toISOString());
      return sendJson(res, 200, { jid, candidate: true });
    }
    if (parts.length === 3 && parts[0] === 'contacts' && parts[2] === 'candidate' && req.method === 'DELETE') {
      const result = db.prepare('UPDATE candidates SET enabled=0 WHERE jid=?').run(parts[1]);
      return sendJson(res, 200, { jid: parts[1], candidate: false, changed: result.changes > 0 });
    }
    if (parts.length === 2 && parts[0] === 'chats' && req.method === 'GET') {
      const limit = Math.min(Math.max(Number(url.searchParams.get('limit') ?? 100), 1), 500);
      const rows = db.prepare('SELECT message_key,chat_jid,sender_jid,from_me,timestamp,message_type,text,source FROM messages WHERE chat_jid=? ORDER BY timestamp DESC LIMIT ?').all(parts[1], limit);
      return sendJson(res, 200, rows.reverse());
    }
    if (req.method === 'POST' && url.pathname === '/messages') {
      if (!connected || !sock) return sendJson(res, 503, { error: 'WhatsApp is not connected.' });
      const data = await body(req);
      const jid = typeof data.chatJid === 'string' ? data.chatJid : '';
      const text = typeof data.text === 'string' ? data.text.trim() : '';
      if (!jid || !text || text.length > 4096) return sendJson(res, 400, { error: 'chatJid and text (1-4096 characters) are required.' });
      if (jid.endsWith('@g.us')) return sendJson(res, 403, { error: 'Group sending is disabled in this connector slice.' });
      const candidate = db.prepare('SELECT enabled FROM candidates WHERE jid=?').get(jid) as { enabled: number } | undefined;
      if (!candidate || candidate.enabled !== 1) return sendJson(res, 403, { error: 'Recipient is not an enabled auto-reply candidate.' });
      const result = await sock.sendMessage(jid, { text });
      return sendJson(res, 200, { accepted: true, messageId: result?.key?.id ?? null });
    }
    return sendJson(res, 404, { error: 'Not found.' });
  } catch (error) {
    return sendJson(res, 400, { error: error instanceof Error ? error.message : 'Unknown error' });
  }
});

server.listen(port, host, () => {
  console.log('CONVOMITRA connector API listening on http://' + host + ':' + port);
  console.log('API token file: ' + tokenPath);
  console.log('Unofficial linked-device integration. Use at your own risk.');
  void connect().catch(error => { console.error('Connector startup failed:', error); process.exitCode = 1; });
});
async function shutdown() {
  server.close();
  sock?.end(undefined);
  db.close();
  process.exit(0);
}
process.on('SIGINT', () => void shutdown());
process.on('SIGTERM', () => void shutdown());
