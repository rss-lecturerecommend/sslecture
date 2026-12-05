/**
 * SSLecture 사용자 평가 수집용 Apps Script (구글 시트에 붙여 넣어 웹앱으로 배포)
 *
 * docs/eval.html이 GET + JSONP로 한 행씩 보냅니다.
 *   sheet=응답      → '응답' 시트에 응답 1행 (전체 평가 5문항 + 의견 3개 + 평균 별점)
 *   sheet=강좌평가  → '강좌평가' 시트에 추천 강좌 1개당 1행 (별점, 아쉬운 이유, 한 줄 의견)
 * 시트와 머리글은 처음 들어올 때 자동으로 만들어지고, 새 항목이 생기면 열이 뒤에 추가됩니다.
 * 두 시트는 response_id로 연결됩니다.
 */
const ALLOWED_SHEETS = ["응답", "강좌평가"];
const MAX_CELL = 2000;

function doGet(e) {
  const p = (e && e.parameter) || {};
  const cb = p.callback;
  let result;
  try {
    result = appendRow_(p);
  } catch (err) {
    result = { ok: false, error: String(err && err.message || err) };
  }
  return reply_(result, cb);
}

function appendRow_(p) {
  const name = p.sheet;
  if (ALLOWED_SHEETS.indexOf(name) < 0) return { ok: false, error: "unknown sheet" };
  const data = {};
  Object.keys(p).forEach(function (k) {
    if (k === "sheet" || k === "callback") return;
    data[k] = clean_(p[k]);
  });
  data.received_at = new Date();

  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const sh = ss.getSheetByName(name) || ss.insertSheet(name);
    let header = sh.getLastColumn() ? sh.getRange(1, 1, 1, sh.getLastColumn()).getValues()[0] : [];
    const missing = Object.keys(data).filter(function (k) { return header.indexOf(k) < 0; });
    if (missing.length) {
      header = header.concat(missing);
      sh.getRange(1, 1, 1, header.length).setValues([header]).setFontWeight("bold");
      sh.setFrozenRows(1);
    }
    sh.appendRow(header.map(function (h) { return h in data ? data[h] : ""; }));
  } finally {
    lock.releaseLock();
  }
  return { ok: true };
}

/* 길이 제한 + 수식으로 해석되지 않게(=, +, -, @로 시작하면 앞에 ' 붙임). 숫자는 숫자로 저장 */
function clean_(v) {
  v = String(v == null ? "" : v).slice(0, MAX_CELL);
  if (/^-?\d+(\.\d+)?$/.test(v)) return Number(v);
  if (/^[=+\-@]/.test(v)) return "'" + v;
  return v;
}

function reply_(obj, cb) {
  const json = JSON.stringify(obj);
  if (cb && /^[A-Za-z_$][\w$]*$/.test(cb)) {
    return ContentService.createTextOutput(cb + "(" + json + ")").setMimeType(ContentService.MimeType.JAVASCRIPT);
  }
  return ContentService.createTextOutput(json).setMimeType(ContentService.MimeType.JSON);
}
