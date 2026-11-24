// Paste into the spreadsheet's Extensions > Apps Script editor.
const SPREADSHEET_ID = '1sAVMryxUMg0o2_k11IwYlEjhiuEA_8n_FIvZIRYz5kA';
const SHEET_NAME = '施測紀錄';
const TESTERS = {
  T01: '蔡佳蓁', T02: '江映柔', T03: '程湘妘', T04: '王芹婷',
  T05: '李湘芸', T06: '黃湘岑', T07: '林冠呈',
};
const HEADERS = ['session_id', 'tester_id', 'tester_name', 'completed_at',
  'child_id', 'age_month', 'round', 'condition', 'received_at'];

function getSheet_() {
  const book = SpreadsheetApp.openById(SPREADSHEET_ID);
  const sheet = book.getSheetByName(SHEET_NAME) || book.insertSheet(SHEET_NAME);
  if (sheet.getLastRow() === 0) {
    sheet.appendRow(HEADERS);
    sheet.setFrozenRows(1);
    sheet.getRange(1, 1, 1, HEADERS.length).setFontWeight('bold');
    sheet.autoResizeColumns(1, HEADERS.length);
  }
  const actual = sheet.getRange(1, 1, 1, HEADERS.length).getValues()[0];
  if (actual.some((value, index) => value !== HEADERS[index])) {
    throw new Error('施測紀錄表頭不符，請勿覆寫既有資料');
  }
  return sheet;
}

// Run once in the editor to authorize and create headers; writes no sample records.
function setup() {
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try { getSheet_(); SpreadsheetApp.flush(); } finally { lock.releaseLock(); }
}

function validateRecord_(record) {
  if (!record || !/^[a-f0-9]{32}$/.test(record.session_id)
      || !Object.prototype.hasOwnProperty.call(TESTERS, record.tester_id)
      || TESTERS[record.tester_id] !== record.tester_name
      || !/^[A-Z2-9]{6}$/.test(record.child_id)
      || !Number.isInteger(record.age_month) || record.age_month < 24 || record.age_month > 96
      || !Number.isSafeInteger(record.completed_at) || record.completed_at <= 0
      || record.completed_at > Date.now() + 86400000
      || ![1, 2].includes(record.round)
      || (record.round === 1 ? record.condition !== 'R1' : !['A', 'B'].includes(record.condition))) {
    throw new Error('登記格式不正確');
  }
}

function appendRecord_(record) {
  validateRecord_(record);
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const sheet = getSheet_();
    const count = sheet.getLastRow() - 1;
    const found = count ? sheet.getRange(2, 1, count, 1).createTextFinder(record.session_id)
      .matchEntireCell(true).useRegularExpression(false).findNext() : null;
    if (found) {
      // An acknowledged write can time out in the browser. Only identical retries succeed.
      const old = sheet.getRange(found.getRow(), 1, 1, HEADERS.length).getValues()[0];
      if (old[1] !== record.tester_id || old[2] !== record.tester_name
          || old[3] !== taiwanTime_(record.completed_at) || old[4] !== record.child_id
          || old[5] !== record.age_month || old[6] !== record.round || old[7] !== record.condition) {
        throw new Error('場次 ID 已存在且資料不同');
      }
      return;
    }
    const row = sheet.getLastRow() + 1;
    // Keep IDs and formatted timestamps as plain text (including IDs beginning with digits).
    sheet.getRange(row, 1, 1, 5).setNumberFormat('@');
    sheet.getRange(row, 8, 1, 2).setNumberFormat('@');
    sheet.getRange(row, 1, 1, HEADERS.length).setValues([[
      record.session_id, record.tester_id, TESTERS[record.tester_id], taiwanTime_(record.completed_at),
      record.child_id, record.age_month, record.round, record.condition, taiwanTime_(Date.now()),
    ]]);
    SpreadsheetApp.flush();
  } finally { lock.releaseLock(); }
}

function taiwanTime_(timestamp) {
  return Utilities.formatDate(new Date(timestamp), 'Asia/Taipei', "yyyy-MM-dd'T'HH:mm:ss.SSSXXX");
}

function doPost(e) {
  const parameters = e && e.parameter || {};
  const origin = parameters.origin || '';
  const allowed = (PropertiesService.getScriptProperties().getProperty('ALLOWED_ORIGINS') || '')
    .split(',').map((entry) => entry.trim()).filter(Boolean);
  if (!allowed.includes(origin)) return HtmlService.createHtmlOutput('來源未允許');
  const reply = { type: 'shape-hunt:tester-log', requestId: parameters.request_id, sessionId: '', ok: false };
  try {
    if (!/^[a-f0-9-]{36}$/.test(parameters.request_id || '')
        || typeof parameters.payload !== 'string' || parameters.payload.length > 2048) throw new Error('Invalid request');
    const record = JSON.parse(parameters.payload);
    reply.sessionId = record.session_id;
    appendRecord_(record);
    reply.ok = true;
  } catch (error) {
    // Do not return the record or server details to the caller.
    console.error('Tester log write failed: ' + error.message);
  }
  // Escape '<' to prevent user input from ending the script element.
  const json = JSON.stringify(reply).replace(/</g, '\\u003c');
  const target = JSON.stringify(origin).replace(/</g, '\\u003c');
  return HtmlService.createHtmlOutput('<!doctype html><html><body><script>window.top.postMessage('
    + json + ',' + target + ');</script></body></html>')
    .setXFrameOptionsMode(HtmlService.XFrameOptionsMode.ALLOWALL);
}

function doGet() {
  return HtmlService.createHtmlOutput('圖形尋寶施測登記接收器。請由遊戲完成畫面送出紀錄。');
}
