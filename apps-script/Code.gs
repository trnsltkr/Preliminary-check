/**
 * Preliminary-check — веб-приложение Google Apps Script.
 *
 * Принимает документы со страницы на GitHub Pages, кладёт их в папку на Google Диске
 * и отдаёт результаты проверки. Саму проверку выполняет запланированная задача Claude:
 * она берёт новые файлы из папки и отправляет письмо «Вопросы к автору: <имя файла>».
 * Скрипт находит это письмо в «Отправленных», показывает его на странице и пересылает
 * отчёт на адрес, который загрузивший указал на странице.
 *
 * Свойства скрипта (Настройки проекта → Свойства скрипта):
 *   ACCESS_PASSWORD — пароль доступа к странице (обязательно);
 *   FOLDER_ID       — ID папки на Google Диске (обязательно);
 *   SUBJECT_PREFIX  — начало темы письма (необязательно, по умолчанию «Вопросы к автору: »).
 *
 * Один раз после установки выполните функцию installTrigger: она будет каждые 15 минут
 * пересылать готовые отчёты, даже если страница закрыта.
 */

const MAX_BYTES = 20 * 1024 * 1024;   // ограничение на размер файла
const MAX_FILES = 50;                 // сколько последних файлов показывать
const MAX_FAILS = 20;                 // неверных паролей до временной блокировки
const LOCK_SECONDS = 600;
const FORWARD_PREFIX = 'fwd_';        // свойства скрипта: кому переслать отчёт
const EMAIL_RE = /^[^\s@<>"',;]+@[^\s@<>"',;]+\.[^\s@<>"',;]+$/;

function doGet() {
  return json_({ ok: true, service: 'Preliminary-check' });
}

function doPost(e) {
  let req;
  try {
    req = JSON.parse(e.postData.contents);
  } catch (err) {
    return json_({ ok: false, error: 'Некорректный запрос' });
  }
  const props = PropertiesService.getScriptProperties();
  try {
    if (!checkPassword_(String(req.password || ''), props.getProperty('ACCESS_PASSWORD'))) {
      return json_({ ok: false, error: 'unauthorized' });
    }
    switch (req.action) {
      case 'list': {
        const files = listFiles_(props);
        try { forwardPending(); } catch (err) { console.warn('forward: ' + err); }
        return json_({ ok: true, files: files });
      }
      case 'upload':
        return json_({ ok: true, file: upload_(props, req) });
      default:
        return json_({ ok: false, error: 'Неизвестное действие' });
    }
  } catch (err) {
    return json_({ ok: false, error: String((err && err.message) || err) });
  }
}

// ---------- Доступ ----------

function checkPassword_(given, password) {
  if (!password) throw new Error('В свойствах скрипта не задан ACCESS_PASSWORD');
  const cache = CacheService.getScriptCache();
  const fails = Number(cache.get('fails') || 0);
  if (fails >= MAX_FAILS) throw new Error('Слишком много неверных попыток. Попробуйте через 10 минут.');
  if (!safeEqual_(given, password)) {
    cache.put('fails', String(fails + 1), LOCK_SECONDS);
    return false;
  }
  return true;
}

function safeEqual_(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

// ---------- Файлы ----------

function folder_(props) {
  const id = props.getProperty('FOLDER_ID');
  if (!id) throw new Error('В свойствах скрипта не задан FOLDER_ID');
  return DriveApp.getFolderById(id);
}

function prefix_(props) {
  return props.getProperty('SUBJECT_PREFIX') || 'Вопросы к автору: ';
}

function listFiles_(props) {
  const prefix = prefix_(props);
  const files = [];
  const it = folder_(props).getFiles();   // только файлы, вложенные папки не попадают
  while (it.hasNext()) {
    const f = it.next();
    if (!f.isTrashed()) files.push(f);
  }
  files.sort((a, b) => b.getDateCreated() - a.getDateCreated());

  return files.slice(0, MAX_FILES).map((f) => {
    const report = findReport_(prefix + f.getName());
    return {
      id: f.getId(),
      name: f.getName(),
      mimeType: f.getMimeType(),
      size: f.getSize(),
      created: f.getDateCreated().toISOString(),
      url: f.getUrl(),
      status: report ? 'done' : 'queue',
      reportHtml: report ? report.html : '',
      reportDate: report ? report.date : '',
    };
  });
}

function upload_(props, req) {
  const name = sanitizeName_(req.name);
  const email = String(req.email || '').trim();
  if (email && !EMAIL_RE.test(email)) throw new Error('Некорректный email для результатов');
  const bytes = Utilities.base64Decode(String(req.data || ''));
  if (!bytes.length) throw new Error('Пустой файл');
  if (bytes.length > MAX_BYTES) throw new Error('Файл больше 20 МБ');

  const folder = folder_(props);
  const finalName = uniqueName_(folder, name, prefix_(props));
  const blob = Utilities.newBlob(bytes, String(req.mimeType || 'application/octet-stream'), finalName);
  const file = folder.createFile(blob);
  if (email) {
    props.setProperty(FORWARD_PREFIX + file.getId(), JSON.stringify({ email: email, name: finalName }));
  }
  return { id: file.getId(), name: file.getName(), url: file.getUrl() };
}

function sanitizeName_(name) {
  const clean = String(name || '')
    .replace(/[\\/:*?"<>|\u0000-\u001f]/g, '_')
    .trim()
    .slice(0, 200);
  if (!clean) throw new Error('Не указано имя файла');
  return clean;
}

// Имя занято, если такой файл уже есть в папке или по нему уже отправлялось письмо:
// иначе задача пропустит новый файл как обработанный.
function uniqueName_(folder, name, prefix) {
  const taken = (n) => folder.getFilesByName(n).hasNext() || findReport_(prefix + n) !== null;
  if (!taken(name)) return name;
  const dot = name.lastIndexOf('.');
  const base = dot > 0 ? name.slice(0, dot) : name;
  const ext = dot > 0 ? name.slice(dot) : '';
  for (let i = 2; i < 100; i++) {
    const candidate = base + ' (' + i + ')' + ext;
    if (!taken(candidate)) return candidate;
  }
  throw new Error('Слишком много файлов с таким именем');
}

// ---------- Пересылка отчётов загрузившим ----------

// Пересылает готовые отчёты на адреса, указанные при загрузке. Вызывается при каждом
// обновлении страницы и по триггеру из installTrigger.
function forwardPending() {
  const props = PropertiesService.getScriptProperties();
  const prefix = prefix_(props);
  const all = props.getProperties();
  Object.keys(all).filter((k) => k.indexOf(FORWARD_PREFIX) === 0).forEach((key) => {
    let item;
    try { item = JSON.parse(all[key]); } catch (err) { props.deleteProperty(key); return; }
    if (!item || !EMAIL_RE.test(item.email || '')) { props.deleteProperty(key); return; }
    try {
      if (DriveApp.getFileById(key.slice(FORWARD_PREFIX.length)).isTrashed()) { props.deleteProperty(key); return; }
    } catch (err) { props.deleteProperty(key); return; }
    const report = findReport_(prefix + item.name);
    if (!report) return;   // ещё не проверен
    MailApp.sendEmail({
      to: item.email,
      subject: prefix + item.name,
      htmlBody: report.html,
      name: 'Preliminary-check',
    });
    props.deleteProperty(key);
  });
}

function installTrigger() {
  ScriptApp.getProjectTriggers()
    .filter((t) => t.getHandlerFunction() === 'forwardPending')
    .forEach((t) => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('forwardPending').timeBased().everyMinutes(15).create();
}

// ---------- Отчёты из Gmail ----------

function findReport_(subject) {
  const q = 'in:sent subject:"' + subject.replace(/"/g, ' ') + '"';
  const res = Gmail.Users.Messages.list('me', { q: q, maxResults: 10 });
  const messages = (res && res.messages) || [];
  for (let i = 0; i < messages.length; i++) {
    const msg = Gmail.Users.Messages.get('me', messages[i].id, { format: 'full' });
    const headers = (msg.payload && msg.payload.headers) || [];
    const subj = headers.filter((h) => h.name.toLowerCase() === 'subject').map((h) => h.value)[0] || '';
    if (subj.trim() !== subject.trim()) continue;
    const html = findPart_(msg.payload, 'text/html');
    const text = html ? '' : findPart_(msg.payload, 'text/plain');
    return {
      html: html || '<pre style="white-space:pre-wrap">' + escapeHtml_(text) + '</pre>',
      date: new Date(Number(msg.internalDate)).toISOString(),
    };
  }
  return null;
}

function findPart_(part, mimeType) {
  if (!part) return '';
  if (part.mimeType === mimeType && part.body && part.body.data) return decode_(part.body.data);
  const parts = part.parts || [];
  for (let i = 0; i < parts.length; i++) {
    const found = findPart_(parts[i], mimeType);
    if (found) return found;
  }
  return '';
}

// Расширенный сервис Gmail отдаёт тело письма либо массивом байтов, либо строкой base64url.
function decode_(data) {
  const bytes = Array.isArray(data) ? data : Utilities.base64DecodeWebSafe(String(data));
  return Utilities.newBlob(bytes).getDataAsString('UTF-8');
}

function escapeHtml_(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
