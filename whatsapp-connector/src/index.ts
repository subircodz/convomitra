import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { createHash, randomBytes } from 'node:crypto';
import { chmod, mkdir, readFile, writeFile, stat, rm } from 'node:fs/promises';
import { createReadStream } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import Database from 'better-sqlite3';
import makeWASocket, { Browsers, DisconnectReason, downloadMediaMessage, fetchLatestWaWebVersion, useMultiFileAuthState, type Contact, type LIDMapping, type WAMessage } from '@periskope/baileys';
import qrcode from 'qrcode-terminal';

const here = path.dirname(fileURLToPath(import.meta.url));
// The supervisor supplies a distinct directory and port for every account.
// Keep the historical path as the single-user development default.
const defaultDataDir = path.resolve(here, '../.data');
const dataDir = path.resolve(process.env.CONVOMITRA_CONNECTOR_DATA_DIR ?? defaultDataDir);
const authDir = path.join(dataDir, 'auth');
const mediaDir = path.join(dataDir, 'media');
const tokenPath = path.join(dataDir, 'api-token');
const configuredPort = Number(process.env.CONVOMITRA_CONNECTOR_PORT ?? 8765);
if (!Number.isInteger(configuredPort) || configuredPort < 1 || configuredPort > 65535) {
  throw new Error('CONVOMITRA_CONNECTOR_PORT must be an integer between 1 and 65535.');
}
const port = configuredPort;
const host = '127.0.0.1';
const dashboardUrl = (process.env.CONVOMITRA_DASHBOARD_URL ?? 'http://127.0.0.1:8780').replace(/\/$/, '');
let timezone = process.env.CONVOMITRA_TIMEZONE ?? 'Asia/Kolkata';
let activeStart = process.env.CONVOMITRA_ACTIVE_START ?? '02:30';
let activeEnd = process.env.CONVOMITRA_ACTIVE_END ?? '07:30';
let scheduleEnabled = true;
let operatingMode: 'manual' | 'automatic' = 'manual';
// Global sending remains opt-in. Each contact also needs its own database permission.
const outboundDispatchEnabled = process.env.CONVOMITRA_ENABLE_OUTBOUND_DISPATCH === 'true';
const configuredContactLimit = Number(process.env.CONVOMITRA_MAX_NIGHTLY_CONTACTS ?? 5);
const maxNightlyContacts = Number.isFinite(configuredContactLimit) ? Math.min(5, Math.max(1, Math.floor(configuredContactLimit))) : 5;
const mediaRetentionDays = Math.max(1, Number(process.env.CONVOMITRA_MEDIA_RETENTION_DAYS ?? 7));
const maxMediaBytes = Math.max(1024, Number(process.env.CONVOMITRA_MAX_MEDIA_BYTES ?? 20 * 1024 * 1024));

function localDateKey(date = new Date()): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit'
  }).formatToParts(date);
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return values.year + '-' + values.month + '-' + values.day;
}
function localMinuteOfDay(date = new Date()): number {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: timezone, hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
  }).formatToParts(date);
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return Number(values.hour) * 60 + Number(values.minute);
}
function parseClock(value: string): number {
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(value)) throw new Error('Schedule times must use HH:MM.');
  const [hour, minute] = value.split(':').map(Number);
  return hour * 60 + minute;
}
function isInsideActiveWindow(date = new Date()): boolean {
  if (!scheduleEnabled) return false;
  const now = localMinuteOfDay(date);
  const start = parseClock(activeStart);
  const end = parseClock(activeEnd);
  return start < end ? now >= start && now < end : now >= start || now < end;
}


await mkdir(authDir, { recursive: true, mode: 0o700 });
await mkdir(mediaDir, { recursive: true, mode: 0o700 });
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
db.pragma('foreign_keys = ON');
db.exec([
  'CREATE TABLE IF NOT EXISTS contacts (jid TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT "", notify TEXT NOT NULL DEFAULT "", verified_name TEXT NOT NULL DEFAULT "", updated_at TEXT NOT NULL)',
  'CREATE TABLE IF NOT EXISTS lid_pn_mappings (lid TEXT PRIMARY KEY, pn TEXT NOT NULL, updated_at TEXT NOT NULL)',
  'CREATE INDEX IF NOT EXISTS idx_lid_pn_mappings_pn ON lid_pn_mappings(pn)',
  'CREATE TABLE IF NOT EXISTS chats (jid TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT "", is_group INTEGER NOT NULL, last_message_at INTEGER, updated_at TEXT NOT NULL)',
  'CREATE TABLE IF NOT EXISTS messages (message_key TEXT PRIMARY KEY, chat_jid TEXT NOT NULL, sender_jid TEXT NOT NULL, from_me INTEGER NOT NULL, timestamp INTEGER NOT NULL, message_type TEXT NOT NULL, text TEXT NOT NULL, source TEXT NOT NULL)',
  'CREATE INDEX IF NOT EXISTS idx_messages_chat_time ON messages(chat_jid, timestamp DESC)',
  'CREATE TABLE IF NOT EXISTS candidates (jid TEXT PRIMARY KEY, enabled INTEGER NOT NULL, selected_at TEXT NOT NULL)',
  'CREATE TABLE IF NOT EXISTS media (message_key TEXT PRIMARY KEY, media_path TEXT NOT NULL, mime_type TEXT NOT NULL, file_name TEXT NOT NULL, size_bytes INTEGER NOT NULL, downloaded_at TEXT NOT NULL, FOREIGN KEY (message_key) REFERENCES messages(message_key) ON DELETE CASCADE)',
  'CREATE TABLE IF NOT EXISTS nightly_contact_usage (local_date TEXT NOT NULL, contact_jid TEXT NOT NULL, reserved_at TEXT NOT NULL, PRIMARY KEY (local_date, contact_jid))',
  'CREATE TABLE IF NOT EXISTS connector_settings (setting_key TEXT PRIMARY KEY, setting_value TEXT NOT NULL)',
  'CREATE TABLE IF NOT EXISTS group_rules (group_jid TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 0, keywords_json TEXT NOT NULL DEFAULT \'[]\', match_mode TEXT NOT NULL DEFAULT \'all\', days_json TEXT NOT NULL DEFAULT \'[1,2,3,4,5]\', start_time TEXT NOT NULL DEFAULT \'09:00\', end_time TEXT NOT NULL DEFAULT \'17:00\', timezone TEXT NOT NULL DEFAULT \'Asia/Kolkata\', updated_at TEXT NOT NULL)',
  'CREATE TABLE IF NOT EXISTS group_match_events (message_key TEXT PRIMARY KEY, group_jid TEXT NOT NULL, sender_jid TEXT NOT NULL, matched_keywords_json TEXT NOT NULL, matched_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT \'matched_dry_run\')'
].join(';'));
// Remove obsolete per-contact timed takeover state from earlier connector versions.
db.exec('DROP TABLE IF EXISTS manual_takeovers');

const candidateColumns = db.prepare('PRAGMA table_info(candidates)').all() as { name: string }[];
if (!candidateColumns.some(column => column.name === 'auto_reply_enabled')) {
  db.exec('ALTER TABLE candidates ADD COLUMN auto_reply_enabled INTEGER NOT NULL DEFAULT 0 CHECK (auto_reply_enabled IN (0, 1))');
}

const settingInsert = db.prepare('INSERT OR IGNORE INTO connector_settings (setting_key,setting_value) VALUES (?,?)');
settingInsert.run('timezone', timezone);
settingInsert.run('active_start', activeStart);
settingInsert.run('active_end', activeEnd);
settingInsert.run('schedule_enabled', 'true');
settingInsert.run('operating_mode', 'manual');
const savedSettings = new Map((db.prepare('SELECT setting_key,setting_value FROM connector_settings').all() as {setting_key:string;setting_value:string}[]).map(row => [row.setting_key,row.setting_value]));
timezone = savedSettings.get('timezone') ?? timezone;
activeStart = savedSettings.get('active_start') ?? activeStart;
activeEnd = savedSettings.get('active_end') ?? activeEnd;
scheduleEnabled = savedSettings.get('schedule_enabled') !== 'false';
const savedMode = savedSettings.get('operating_mode');
operatingMode = savedMode === 'automatic' ? 'automatic' : 'manual';

const mediaRows = db.prepare('SELECT message_key,media_path,downloaded_at FROM media').all() as { message_key: string; media_path: string; downloaded_at: string }[];
const mediaCutoff = Date.now() - mediaRetentionDays * 24 * 60 * 60 * 1000;
for (const item of mediaRows) {
  if (Date.parse(item.downloaded_at) < mediaCutoff) {
    await rm(item.media_path, { force: true });
    db.prepare('DELETE FROM media WHERE message_key=?').run(item.message_key);
  }
}

const contactUpsert = db.prepare(`INSERT INTO contacts (jid,name,notify,verified_name,updated_at) VALUES (@jid,@name,@notify,@verified_name,@updated_at) ON CONFLICT(jid) DO UPDATE SET name=CASE WHEN excluded.name<>'' THEN excluded.name ELSE contacts.name END, notify=CASE WHEN excluded.notify<>'' THEN excluded.notify ELSE contacts.notify END, verified_name=CASE WHEN excluded.verified_name<>'' THEN excluded.verified_name ELSE contacts.verified_name END, updated_at=excluded.updated_at`);
const chatUpsert = db.prepare(`INSERT INTO chats (jid,name,is_group,last_message_at,updated_at) VALUES (@jid,@name,@is_group,@last_message_at,@updated_at) ON CONFLICT(jid) DO UPDATE SET name=CASE WHEN excluded.name<>'' THEN excluded.name ELSE chats.name END, is_group=excluded.is_group, last_message_at=COALESCE(excluded.last_message_at,chats.last_message_at), updated_at=excluded.updated_at`);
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
  const mediaType = ['imageMessage', 'videoMessage', 'audioMessage', 'documentMessage', 'stickerMessage'].find(key => node[key]);
  let kind = mediaType ? mediaType.replace('Message', '') : 'text';
  let body = typeof node.conversation === 'string' ? node.conversation : (node.extendedTextMessage?.text ?? '');
  if (!body && mediaType) body = node[mediaType]?.caption ?? '';
  const reactionText = typeof node.reactionMessage?.text === 'string'
    ? node.reactionMessage.text : '';
  if (!body && reactionText) {
    body = '[WhatsApp reaction: ' + reactionText + ']';
    kind = 'reaction';
  }
  if (!body && !mediaType) return;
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
const lidPnMappingUpsert = db.prepare('INSERT INTO lid_pn_mappings (lid,pn,updated_at) VALUES (@lid,@pn,@updated_at) ON CONFLICT(lid) DO UPDATE SET pn=excluded.pn, updated_at=excluded.updated_at');
function saveLidPnMappings(items: LIDMapping[]) {
  const now = new Date().toISOString();
  for (const item of items) {
    if (!item.lid || !item.pn) continue;
    lidPnMappingUpsert.run({ lid: item.lid, pn: item.pn, updated_at: now });
  }
}

async function syncLidPnMappingsFromSession() {
  if (!sock) return;

  const lidMapping = sock.signalRepository.lidMapping;
  const lidRows = db.prepare("SELECT jid FROM chats WHERE jid LIKE '%@lid' OR jid LIKE '%@hosted.lid'").all() as { jid: string }[];
  const candidateRows = db.prepare("SELECT jid FROM candidates WHERE enabled=1").all() as { jid: string }[];

  let recoveredFromLids: LIDMapping[] = [];
  let resolvedFromCandidates: LIDMapping[] = [];

  if (lidRows.length > 0) {
    recoveredFromLids = (await lidMapping.getPNsForLIDs(lidRows.map(row => row.jid))) ?? [];
  }
  if (candidateRows.length > 0) {
    resolvedFromCandidates = (await lidMapping.getLIDsForPNs(candidateRows.map(row => row.jid))) ?? [];
  }

  const uniqueMappings = new Map<string, LIDMapping>();
  for (const mapping of [...recoveredFromLids, ...resolvedFromCandidates]) {
    if (mapping.lid && mapping.pn) uniqueMappings.set(mapping.lid, mapping);
  }

  const mappings = [...uniqueMappings.values()];
  if (mappings.length > 0) saveLidPnMappings(mappings);

  console.log(
    'LID mapping recovery complete: ' +
    recoveredFromLids.length + ' recovered from existing chats, ' +
    resolvedFromCandidates.length + ' resolved from enabled candidates, ' +
    mappings.length + ' unique mappings stored.'
  );
}
async function downloadIncomingMedia(message: WAMessage) {
  if (!sock || message.key.fromMe || !message.key.remoteJid || message.key.remoteJid.endsWith('@g.us')) return;
  const jid = message.key.remoteJid;
  const id = message.key.id;
  if (!id) return;
  const messageKey = jid + ':' + id + ':0';
  const candidate = db.prepare('SELECT enabled FROM candidates WHERE jid=?').get(jid) as { enabled: number } | undefined;
  if (!candidate || candidate.enabled !== 1) return;
  const node = message.message as Record<string, any> | undefined;
  if (!node) return;
  const mediaKeys = ['imageMessage', 'videoMessage', 'audioMessage', 'documentMessage', 'stickerMessage'];
  const mediaType = mediaKeys.find(key => node[key]);
  if (!mediaType) return;
  const metadata = node[mediaType] as { mimetype?: string; fileName?: string } | undefined;
  const existing = db.prepare('SELECT message_key FROM media WHERE message_key=?').get(messageKey);
  if (existing) return;
  try {
    const downloaded = await downloadMediaMessage(message, 'buffer', {});
    if (!Buffer.isBuffer(downloaded) || downloaded.length === 0) throw new Error('Media download returned no bytes.');
    if (downloaded.length > maxMediaBytes) throw new Error('Media exceeds the configured local download limit.');
    const safeId = createHash('sha256').update(messageKey).digest('hex');
    const filePath = path.join(mediaDir, safeId);
    await writeFile(filePath, downloaded, { mode: 0o600 });
    const fileName = (metadata?.fileName ?? (safeId + '.bin')).replace(/[^a-zA-Z0-9._-]/g, '_').slice(0, 120);
    db.prepare('INSERT OR REPLACE INTO media (message_key,media_path,mime_type,file_name,size_bytes,downloaded_at) VALUES (?,?,?,?,?,?)')
      .run(messageKey, filePath, metadata?.mimetype ?? 'application/octet-stream', fileName, downloaded.length, new Date().toISOString());
    console.log('Downloaded incoming ' + mediaType + ' for ' + jid + ' (' + downloaded.length + ' bytes).');
  } catch (error) {
    console.error('Could not download incoming media for ' + messageKey + ':', error);
  }
}
function saveMessages(items: WAMessage[], source: string) {
  const tx = db.transaction((rows: WAMessage[]) => {
    for (const message of rows) {
      saveMessage(message, source);
    }
  });
  tx(items);
}

function isInsideGroupWindow(rule: { days_json: string; start_time: string; end_time: string; timezone: string }, date = new Date()): boolean {
  const parts = new Intl.DateTimeFormat('en-GB', { timeZone: rule.timezone, weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(date);
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  const dayMap: Record<string, number> = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
  const day = dayMap[values.weekday];
  const now = Number(values.hour) * 60 + Number(values.minute);
  const start = parseClock(rule.start_time), end = parseClock(rule.end_time);
  const days = JSON.parse(rule.days_json) as number[];
  if (start < end) return days.includes(day) && now >= start && now < end;
  const previousDay = (day + 6) % 7;
  return (days.includes(day) && now >= start) || (days.includes(previousDay) && now < end);
}
function evaluateGroupMessage(message: WAMessage) {
  const jid = message.key.remoteJid;
  const id = message.key.id;
  if (!jid?.endsWith('@g.us') || !id || message.key.fromMe || !message.message) return;
  const row = db.prepare('SELECT group_jid,enabled,keywords_json,match_mode,days_json,start_time,end_time,timezone FROM group_rules WHERE group_jid=? AND enabled=1').get(jid) as { group_jid: string; enabled: number; keywords_json: string; match_mode: string; days_json: string; start_time: string; end_time: string; timezone: string } | undefined;
  if (!row || !isInsideGroupWindow(row)) return;
  const node = message.message as Record<string, any>;
  const bodyText = typeof node.conversation === 'string' ? node.conversation : (node.extendedTextMessage?.text ?? '');
  if (!bodyText.trim()) return;
  const keywords = (JSON.parse(row.keywords_json) as string[]).map(value => value.trim()).filter(Boolean);
  if (!keywords.length) return;
  const matched = keywords.filter(keyword => {
    const escaped = keyword.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+');
    const pattern = new RegExp('(^|[^\\p{L}\\p{N}_])' + escaped + '(?=$|[^\\p{L}\\p{N}_])', 'iu');
    return pattern.test(bodyText);
  });
  const isMatch = row.match_mode === 'any' ? matched.length > 0 : matched.length === keywords.length;
  if (!isMatch) return;
  const messageKey = jid + ':' + id + ':0';
  db.prepare('INSERT OR IGNORE INTO group_match_events (message_key,group_jid,sender_jid,matched_keywords_json,matched_at,status) VALUES (?,?,?,?,?,?)')
    .run(messageKey, jid, message.key.participant ?? '', JSON.stringify(matched), new Date().toISOString(), 'matched_dry_run');
}
// Group names are taken from WhatsApp history/contact sync. Do not bulk-fetch
// metadata for every stored group: this can trigger provider rate limits.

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
let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
let ownerJid = '';
let pairingStatus: 'starting' | 'waiting_for_scan' | 'pairing' | 'connected' | 'disconnected' = 'starting';
let pairingQr: string | null = null;
let pairingUpdatedAt: string | null = null;

function scheduleReconnect() {
  if (reconnecting) return;
  reconnecting = true;
  console.error('Connection closed; reconnecting in 3 seconds.');
  reconnectTimer = setTimeout(() => {
    reconnectTimer = undefined;
    // The guard protects only a pending timer, not the whole connection attempt.
    // Clear it before connecting so another failed attempt can schedule its own retry.
    reconnecting = false;
    void connect().catch(error => {
      console.error('WhatsApp reconnect attempt failed:', error);
      scheduleReconnect();
    });
  }, 3000);
}


async function requestLiveDraft(message: WAMessage) {
  const remoteJid = message.key.remoteJid;
  const messageId = message.key.id;
  if (!remoteJid || !messageId || message.key.fromMe) return;
  if (remoteJid.endsWith('@g.us') || remoteJid.endsWith('@broadcast')) return;
  const node = message.message as Record<string, any> | undefined;
  if (!node) return;
  let textBody = typeof node.conversation === 'string'
    ? node.conversation
    : (node.extendedTextMessage?.text ?? '');
  const reactionText = typeof node.reactionMessage?.text === 'string'
    ? node.reactionMessage.text : '';
  const isReactionEvent = !textBody.trim() && Boolean(reactionText);
  if (isReactionEvent) textBody = '[The contact reacted to a message with ' + reactionText + ']';

  // Preserve the exact target of WhatsApp's Reply action separately from
  // chronological history, which may no longer contain an older quoted message.
  const messageNode = Object.values(node).find(value =>
    value && typeof value === 'object' && 'contextInfo' in (value as Record<string, unknown>)
  ) as Record<string, any> | undefined;
  const contextInfo = messageNode?.contextInfo as Record<string, any> | undefined;
  const quotedMessageId = typeof contextInfo?.stanzaId === 'string' ? contextInfo.stanzaId : '';
  const quotedNode = contextInfo?.quotedMessage as Record<string, any> | undefined;
  const quotedText = quotedNode
    ? (typeof quotedNode.conversation === 'string'
      ? quotedNode.conversation
      : (quotedNode.extendedTextMessage?.text ?? quotedNode.imageMessage?.caption
        ?? quotedNode.videoMessage?.caption ?? quotedNode.documentMessage?.caption ?? ''))
    : '';
  if (typeof textBody !== 'string' || !textBody.trim()) return;

  const mapping = (remoteJid.endsWith('@lid') || remoteJid.endsWith('@hosted.lid'))
    ? db.prepare('SELECT pn FROM lid_pn_mappings WHERE lid=?').get(remoteJid) as { pn: string } | undefined
    : undefined;
  const contactJid = mapping?.pn ?? remoteJid;
  const candidate = db.prepare(
    'SELECT enabled FROM candidates WHERE jid=?'
  ).get(contactJid) as { enabled: number } | undefined;
  if (!candidate || candidate.enabled !== 1) return;

  const storedQuote = quotedMessageId
    ? db.prepare('SELECT from_me,text FROM messages WHERE chat_jid=? AND message_key IN (?,?)').get(
      remoteJid, remoteJid + ':' + quotedMessageId + ':1', remoteJid + ':' + quotedMessageId + ':0'
    ) as { from_me: number; text: string } | undefined
    : undefined;
  const replyTo = quotedMessageId ? {
    messageId: quotedMessageId,
    sender: storedQuote ? (storedQuote.from_me === 1 ? 'owner' : 'contact') : 'unknown',
    text: storedQuote?.text || quotedText || '[Quoted message contains non-text content.]'
  } : undefined;
  console.log(
    'CONVOMITRA processing inbound ' + remoteJid + ':' + messageId +
    ' [' + textBody.trim() + ']' +
    (replyTo ? ' replying to ' + replyTo.messageId + ' [' + replyTo.text + ']' : '') +
    ' for ' + contactJid
  );
  try {
    const response = await fetch(dashboardUrl + '/api/inbound', {
      method: 'POST',
      headers: {
        'Authorization': 'Bearer ' + token,
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        contactId: contactJid,
        messageId: remoteJid + ':' + messageId + ':0',
        text: textBody.trim(),
        messageType: isReactionEvent ? 'reaction' : 'text',
        replyTo,
        timestamp: Number(message.messageTimestamp ?? Math.floor(Date.now() / 1000))
      })
    });
    const result = await response.json() as Record<string, unknown>;
    if (!response.ok) {
      console.warn('Live draft request rejected:', response.status, result.error ?? 'unknown error');
      return;
    }
    if (result.status === 'ready' && result.action === 'reply' && typeof result.text === 'string') {
      console.log(
        'CONVOMITRA draft for inbound ' + remoteJid + ':' + messageId +
        ' [' + textBody.trim() + ']' +
        (replyTo ? ' replying to ' + replyTo.messageId : '') +
        ' from ' + contactJid + ': ' + result.text
      );
      if (outboundDispatchEnabled && result.autoReplyEnabled === true) {
        const delivery = await fetch('http://' + host + ':' + port + '/messages', {
          method: 'POST',
          headers: { 'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json' },
          body: JSON.stringify({ chatJid: contactJid, text: result.text })
        });
        const deliveryResult = await delivery.json() as Record<string, unknown>;
        if (delivery.ok && deliveryResult.accepted === true) {
          console.log('CONVOMITRA sent one reply to a contact with automatic replies explicitly enabled.');
        } else {
          console.warn('CONVOMITRA kept the reply unsent:', deliveryResult.error ?? delivery.status);
        }
      } else {
        console.log('Draft only. Outbound delivery is not enabled for this contact.');
      }
    } else {
      console.log('CONVOMITRA did not prepare an automatic reply:', result.status, result.reason ?? result.action ?? '');
    }
  } catch (error) {
    console.error('Live draft pipeline unavailable; no message was sent:', error);
  }
}

const pendingLiveDrafts = new Map<string, {
  message: WAMessage;
  timer: ReturnType<typeof setTimeout>;
}>();
const liveDraftQueues = new Map<string, Promise<void>>();
const liveDraftDebounceMs = 1800;

function scheduleLiveDraft(message: WAMessage) {
  const remoteJid = message.key.remoteJid;
  if (
    !remoteJid || !message.key.id || message.key.fromMe ||
    remoteJid.endsWith('@g.us') || remoteJid.endsWith('@broadcast')
  ) return;
  const mapping = (remoteJid.endsWith('@lid') || remoteJid.endsWith('@hosted.lid'))
    ? db.prepare('SELECT pn FROM lid_pn_mappings WHERE lid=?').get(remoteJid) as { pn: string } | undefined
    : undefined;
  const contactJid = mapping?.pn ?? remoteJid;
  const previous = pendingLiveDrafts.get(contactJid);
  if (previous) clearTimeout(previous.timer);

  const timer = setTimeout(() => {
    pendingLiveDrafts.delete(contactJid);
    const prior = liveDraftQueues.get(contactJid) ?? Promise.resolve();
    const next = prior.catch(() => undefined).then(() => requestLiveDraft(message));
    liveDraftQueues.set(contactJid, next);
    void next.finally(() => {
      if (liveDraftQueues.get(contactJid) === next) liveDraftQueues.delete(contactJid);
    });
  }, liveDraftDebounceMs);
  pendingLiveDrafts.set(contactJid, { message, timer });
}

async function connect() {
  const auth = await useMultiFileAuthState(authDir);
  let version: [number, number, number];
  const configuredVersion = process.env.CONVOMITRA_WA_WEB_VERSION;
  if (configuredVersion) {
    const parsed = configuredVersion.split(',').map(value => Number(value.trim()));
    if (parsed.length !== 3 || parsed.some(value => !Number.isInteger(value) || value <= 0)) {
      throw new Error('CONVOMITRA_WA_WEB_VERSION must contain three comma-separated positive integers.');
    }
    version = parsed as [number, number, number];
    console.warn('Using WhatsApp Web version from CONVOMITRA_WA_WEB_VERSION:', version);
  } else {
    try {
      const waVersion = await fetchLatestWaWebVersion();
      if (waVersion.isLatest) {
        version = waVersion.version as [number, number, number];
        console.log('Using latest WhatsApp Web version:', version);
      } else {
        console.warn('Latest WhatsApp Web version lookup was unsuccessful:', waVersion.error ?? 'No additional error details.');
        version = [2, 3000, 1057098192];
        console.warn('Falling back to the last successfully retrieved WhatsApp Web version:', version);
      }
    } catch (error) {
      console.warn('Latest WhatsApp Web version lookup failed; using the last successfully retrieved version:', error);
      version = [2, 3000, 1057098192];
    }
  }

  sock = makeWASocket({
    auth: auth.state,
    version,
    browser: Browsers.macOS('Chrome'),
    syncFullHistory: true,
    markOnlineOnConnect: false,
    printQRInTerminal: false
  });
  sock.ev.on('creds.update', auth.saveCreds);
  sock.ev.on('connection.update', update => {
    if (update.qr) {
      pairingStatus = 'waiting_for_scan';
      pairingUpdatedAt = new Date().toISOString();
      console.log('Scan this QR using WhatsApp > Linked Devices > Link a Device:');
      qrcode.generate(update.qr, { small: true }, output => {
        pairingQr = output;
        if (process.env.CONVOMITRA_SUPPRESS_QR_LOG !== 'true') {
          console.log(output);
        }
      });
    }
    if (update.connection === 'connecting' && !pairingQr) {
      pairingStatus = 'pairing';
      pairingUpdatedAt = new Date().toISOString();
    }
    if (update.connection === 'open') {
      connected = true;
      pairingStatus = 'connected';
      pairingQr = null;
      pairingUpdatedAt = new Date().toISOString();
      reconnecting = false;
      ownerJid = sock?.user?.id ?? '';
      console.log('WhatsApp linked-device session connected.');
      void syncLidPnMappingsFromSession().catch(error => {
        console.error('Could not recover LID-PN mappings from the existing session:', error);
      });
    }
    if (update.connection === 'close') {
      connected = false;
      pairingStatus = 'disconnected';
      pairingQr = null;
      pairingUpdatedAt = new Date().toISOString();
      const disconnectError = update.lastDisconnect?.error as any;
      const status = disconnectError?.output?.statusCode;
      console.error('WhatsApp disconnect details:', {
        status,
        message: disconnectError?.message,
        reason: disconnectError?.data?.reason ?? disconnectError?.output?.payload?.message,
        location: disconnectError?.data?.location,
        isBoom: disconnectError?.isBoom,
        stack: disconnectError?.stack
      });
      if (status === DisconnectReason.loggedOut) {
        console.error('Session logged out. Remove .data/auth and pair again.');
        return;
      }
      scheduleReconnect();
    }
  });
  sock.ev.on('messaging-history.set', ({ chats, contacts, messages, lidPnMappings = [] }) => {
    const now = new Date().toISOString();
    const tx = db.transaction(() => {
      for (const chat of chats) {
        if (!chat.id) continue;
        chatUpsert.run({ jid: chat.id, name: chat.name ?? '', is_group: chat.id.endsWith('@g.us') ? 1 : 0, last_message_at: null, updated_at: now });
      }
      saveContacts(contacts);
      saveLidPnMappings(lidPnMappings);
      saveMessages(messages, 'history');
    });
    tx();
    console.log('History batch stored: ' + chats.length + ' chats, ' + contacts.length + ' contacts, ' + messages.length + ' messages, ' + lidPnMappings.length + ' LID-PN mappings.');
    void syncLidPnMappingsFromSession().catch(error => {
      console.error('Could not sync LID-PN mappings after history batch:', error);
    });
  });
  sock.ev.on('lid-mapping.update', mapping => saveLidPnMappings([mapping]));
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
  sock.ev.on('messages.upsert', event => {
    saveMessages(event.messages, event.type === 'notify' ? 'live' : 'history');
    if (event.type === 'notify') {
      for (const message of event.messages) {
        evaluateGroupMessage(message);
        void downloadIncomingMedia(message);
        scheduleLiveDraft(message);
      }
    }
  });
}

const server = createServer(async (req, res) => {
  if (!authorized(req)) return sendJson(res, 401, { error: 'Unauthorized' });
  const url = new URL(req.url ?? '/', 'http://' + host + ':' + port);
  const parts = url.pathname.split('/').filter(Boolean).map(decodeURIComponent);
  try {
    if (req.method === 'GET' && url.pathname === '/pairing') {
      return sendJson(res, 200, { status: pairingStatus, qr: pairingQr, updatedAt: pairingUpdatedAt });
    }
    if (req.method === 'GET' && url.pathname === '/settings') {
      return sendJson(res, 200, { schedule: { enabled: scheduleEnabled, start: activeStart, end: activeEnd, timezone }, operatingMode });
    }
    if (req.method === 'POST' && url.pathname === '/automation/mode') {
      const data = await body(req);
      const mode = data.mode;
      if (mode !== 'manual' && mode !== 'automatic') throw new Error('Mode must be manual or automatic.');
      db.prepare('INSERT INTO connector_settings (setting_key,setting_value) VALUES (\'operating_mode\',?) ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value').run(mode);
      operatingMode = mode;
      return sendJson(res, 200, { operatingMode, outboundAllowedByMode: operatingMode === 'automatic' });
    }
    if (req.method === 'GET' && url.pathname === '/automation') {
      return sendJson(res, 200, { operatingMode });
    }
    if (req.method === 'POST' && url.pathname === '/settings') {
      const data = await body(req);
      const enabled = data.enabled;
      const start = typeof data.start === 'string' ? data.start : activeStart;
      const end = typeof data.end === 'string' ? data.end : activeEnd;
      const zone = typeof data.timezone === 'string' ? data.timezone.trim() : timezone;
      if (typeof enabled !== 'boolean') throw new Error('Schedule enabled must be true or false.');
      parseClock(start); parseClock(end);
      if (start === end) throw new Error('Start and end times cannot be equal.');
      if (!zone || zone.length > 80) throw new Error('A valid IANA timezone is required.');
      try { new Intl.DateTimeFormat('en-US', { timeZone: zone }); } catch { throw new Error('Unknown timezone: ' + zone); }
      const save = db.prepare('INSERT INTO connector_settings (setting_key,setting_value) VALUES (?,?) ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value');
      const tx = db.transaction(() => {
        save.run('schedule_enabled', String(enabled)); save.run('active_start', start);
        save.run('active_end', end); save.run('timezone', zone);
      });
      tx(); scheduleEnabled = enabled; activeStart = start; activeEnd = end; timezone = zone;
      return sendJson(res, 200, { schedule: { enabled, start, end, timezone } });
    }
    if (req.method === 'GET' && url.pathname === '/health') {
      const used = (db.prepare('SELECT COUNT(*) AS count FROM nightly_contact_usage WHERE local_date=?').get(localDateKey()) as { count: number }).count;
      return sendJson(res, 200, {
        connected, ownerJid: ownerJid || null, operatingMode, outboundDispatchEnabled,
        overnight: { enabled: scheduleEnabled, timezone, start: activeStart, end: activeEnd, maxDistinctContacts: maxNightlyContacts, usedDistinctContacts: used }
      });
    }
    if (req.method === 'GET' && url.pathname === '/groups') {
      const rows = db.prepare(`SELECT c.jid,c.name,c.last_message_at,COALESCE(r.enabled,0) AS enabled,COALESCE(r.keywords_json,'[]') AS keywords_json,COALESCE(r.match_mode,'all') AS match_mode,COALESCE(r.days_json,'[1,2,3,4,5]') AS days_json,COALESCE(r.start_time,'09:00') AS start_time,COALESCE(r.end_time,'17:00') AS end_time,COALESCE(r.timezone,'Asia/Kolkata') AS timezone,(SELECT COUNT(*) FROM group_match_events e WHERE e.group_jid=c.jid) AS matched_messages FROM chats c LEFT JOIN group_rules r ON r.group_jid=c.jid WHERE c.is_group=1 ORDER BY COALESCE(c.name,c.jid)`).all();
      return sendJson(res, 200, rows);
    }
    if (req.method === 'GET' && url.pathname === '/groups/matches') {
      const rows = db.prepare('SELECT message_key,group_jid,sender_jid,matched_keywords_json,matched_at,status FROM group_match_events ORDER BY matched_at DESC LIMIT 100').all();
      return sendJson(res, 200, rows);
    }
    if (req.method === 'POST' && parts.length === 3 && parts[0] === 'groups' && parts[2] === 'rule') {
      const jid = parts[1];
      if (!jid.endsWith('@g.us') || !db.prepare('SELECT jid FROM chats WHERE jid=? AND is_group=1').get(jid)) return sendJson(res, 404, { error: 'WhatsApp group not found in synced chats.' });
      const data = await body(req);
      const enabled = data.enabled === true;
      const keywords = Array.isArray(data.keywords) ? data.keywords.map(value => String(value).trim()).filter(Boolean) : [];
      if (enabled && keywords.length === 0) throw new Error('Add at least one keyword before enabling this group.');
      if (keywords.some(value => value.length > 80) || keywords.length > 20) throw new Error('Use up to 20 keywords, each no longer than 80 characters.');
      const matchMode = data.matchMode === 'any' ? 'any' : 'all';
      const days = Array.isArray(data.days) ? [...new Set(data.days.map(Number))] : [1,2,3,4,5];
      if (days.some(day => !Number.isInteger(day) || day < 0 || day > 6) || days.length === 0) throw new Error('Select at least one valid weekday (0=Sunday through 6=Saturday).');
      const start = typeof data.start === 'string' ? data.start : '09:00';
      const end = typeof data.end === 'string' ? data.end : '17:00';
      parseClock(start); parseClock(end);
      if (start === end) throw new Error('Group monitoring start and end times cannot be equal.');
      const zone = typeof data.timezone === 'string' ? data.timezone.trim() : 'Asia/Kolkata';
      try { new Intl.DateTimeFormat('en-US', { timeZone: zone }); } catch { throw new Error('Unknown group monitoring timezone: ' + zone); }
      db.prepare('INSERT INTO group_rules (group_jid,enabled,keywords_json,match_mode,days_json,start_time,end_time,timezone,updated_at) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(group_jid) DO UPDATE SET enabled=excluded.enabled,keywords_json=excluded.keywords_json,match_mode=excluded.match_mode,days_json=excluded.days_json,start_time=excluded.start_time,end_time=excluded.end_time,timezone=excluded.timezone,updated_at=excluded.updated_at')
        .run(jid, enabled ? 1 : 0, JSON.stringify(keywords), matchMode, JSON.stringify(days), start, end, zone, new Date().toISOString());
      return sendJson(res, 200, { saved: true, groupJid: jid, enabled, keywords, matchMode, days, start, end, timezone: zone });
    }
    if (req.method === 'GET' && url.pathname === '/contacts') {
      const rows = db.prepare(`SELECT c.jid,c.name,c.notify,c.verified_name,CASE WHEN a.enabled=1 THEN 1 ELSE 0 END AS auto_reply_candidate,CASE WHEN a.auto_reply_enabled=1 THEN 1 ELSE 0 END AS auto_reply_enabled FROM contacts c LEFT JOIN candidates a ON a.jid=c.jid ORDER BY COALESCE(NULLIF(c.name,''),NULLIF(c.notify,''),c.jid)`).all();
      return sendJson(res, 200, rows);
    }
    if (req.method === 'GET' && url.pathname === '/media') {
      const rows = db.prepare('SELECT message_key,mime_type,file_name,size_bytes,downloaded_at FROM media ORDER BY downloaded_at DESC').all();
      return sendJson(res, 200, rows);
    }
    if (req.method === 'GET' && parts.length === 2 && parts[0] === 'media') {
      const row = db.prepare('SELECT media_path,mime_type,file_name FROM media WHERE message_key=?').get(decodeURIComponent(parts[1])) as { media_path: string; mime_type: string; file_name: string } | undefined;
      if (!row) return sendJson(res, 404, { error: 'Media not found or not downloaded.' });
      try { await stat(row.media_path); } catch { return sendJson(res, 404, { error: 'Media file is missing.' }); }
      res.writeHead(200, { 'content-type': row.mime_type, 'content-disposition': 'inline; filename="' + row.file_name.replace(/["\\\\]/g, '_') + '"', 'cache-control': 'no-store' });
      createReadStream(row.media_path).pipe(res);
      return;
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
      const result = db.prepare('UPDATE candidates SET enabled=0,auto_reply_enabled=0 WHERE jid=?').run(parts[1]);
      return sendJson(res, 200, { jid: parts[1], candidate: false, changed: result.changes > 0 });
    }
    if (parts.length === 3 && parts[0] === 'contacts' && parts[2] === 'auto-reply' && req.method === 'POST') {
      if (parts[1].endsWith('@g.us') || parts[1].endsWith('@broadcast')) return sendJson(res, 403, { error: 'Group and broadcast contacts cannot have automatic replies enabled.' });
      const candidate = db.prepare('SELECT enabled FROM candidates WHERE jid=?').get(parts[1]) as { enabled: number } | undefined;
      if (!candidate || candidate.enabled !== 1) return sendJson(res, 403, { error: 'Select this private contact before enabling automatic replies.' });
      db.prepare('UPDATE candidates SET auto_reply_enabled=1 WHERE jid=?').run(parts[1]);
      return sendJson(res, 200, { jid: parts[1], autoReplyEnabled: true });
    }
    if (parts.length === 3 && parts[0] === 'contacts' && parts[2] === 'auto-reply' && req.method === 'DELETE') {
      db.prepare('UPDATE candidates SET auto_reply_enabled=0 WHERE jid=?').run(parts[1]);
      return sendJson(res, 200, { jid: parts[1], autoReplyEnabled: false });
    }
    if (parts.length === 2 && parts[0] === 'chats' && req.method === 'GET') {
      const limit = Math.min(Math.max(Number(url.searchParams.get('limit') ?? 100), 1), 500);
      const rows = db.prepare('SELECT message_key,chat_jid,sender_jid,from_me,timestamp,message_type,text,source FROM messages WHERE chat_jid=? ORDER BY timestamp DESC LIMIT ?').all(parts[1], limit);
      return sendJson(res, 200, rows.reverse());
    }
    if (req.method === 'POST' && url.pathname === '/messages') {
      if (!connected || !sock) return sendJson(res, 503, { error: 'WhatsApp is not connected.' });
      if (!outboundDispatchEnabled) return sendJson(res, 503, { error: 'Outbound dispatch is disabled in this build. No WhatsApp message was sent.' });
      if (operatingMode !== 'automatic') return sendJson(res, 403, { error: 'Operating mode is not Automatic. Outbound sending is blocked.' });
      if (!isInsideActiveWindow()) return sendJson(res, 403, { error: 'Outside the configured reply window.' });
      const data = await body(req);
      const jid = typeof data.chatJid === 'string' ? data.chatJid : '';
      const text = typeof data.text === 'string' ? data.text.trim() : '';
      if (!jid || !text || text.length > 4096) return sendJson(res, 400, { error: 'chatJid and text (1-4096 characters) are required.' });
      if (jid.endsWith('@g.us') || jid.endsWith('@broadcast')) return sendJson(res, 403, { error: 'Group and broadcast sending is disabled in this connector slice.' });
      const candidate = db.prepare('SELECT enabled,auto_reply_enabled FROM candidates WHERE jid=?').get(jid) as { enabled: number; auto_reply_enabled: number } | undefined;
      if (!candidate || candidate.enabled !== 1) return sendJson(res, 403, { error: 'Recipient is not an enabled contact candidate.' });
      if (candidate.auto_reply_enabled !== 1) return sendJson(res, 403, { error: 'Automatic replies are not enabled for this contact.' });
      // Recheck mutable global gates immediately before the provider call.
      if (operatingMode !== 'automatic' || !isInsideActiveWindow()) {
        return sendJson(res, 409, { error: 'Outbound authorization changed before dispatch. No message was sent.' });
      }
      const day = localDateKey();
      const usage = db.transaction(() => {
        const alreadyReserved = db.prepare('SELECT 1 FROM nightly_contact_usage WHERE local_date=? AND contact_jid=?').get(day, jid);
        if (alreadyReserved) return { allowed: true, alreadyCounted: true };
        const count = (db.prepare('SELECT COUNT(*) AS count FROM nightly_contact_usage WHERE local_date=?').get(day) as { count: number }).count;
        if (count >= maxNightlyContacts) return { allowed: false, alreadyCounted: false };
        db.prepare('INSERT INTO nightly_contact_usage (local_date,contact_jid,reserved_at) VALUES (?,?,?)').run(day, jid, new Date().toISOString());
        return { allowed: true, alreadyCounted: false };
      })();
      if (!usage.allowed) return sendJson(res, 429, { error: 'Nightly distinct-contact limit reached.', maxDistinctContacts: maxNightlyContacts });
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
  console.log('Reply window: ' + (scheduleEnabled ? activeStart + '-' + activeEnd + ' ' + timezone : 'disabled') + '; operating mode: ' + operatingMode + '; maximum distinct contacts: ' + maxNightlyContacts + '.');
  console.log('Incoming live media is downloaded locally for downstream image/audio/video understanding.');
  void connect().catch(error => {
    console.error('Connector startup failed:', error);
    scheduleReconnect();
  });
});
async function shutdown() {
  server.close();
  if (reconnectTimer) clearTimeout(reconnectTimer);
  sock?.end(undefined);
  db.close();
  process.exit(0);
}
process.on('SIGINT', () => void shutdown());
process.on('SIGTERM', () => void shutdown());
