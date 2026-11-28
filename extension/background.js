// MV3 Background Service Worker：代理本地工作台请求，天然绕过目标招聘网页的 CSP (connect-src) 限制。

const DEFAULT_BASE_URL = 'http://127.0.0.1:8765';

async function getSettings() {
  return new Promise((resolve) => {
    chrome.storage.local.get(['baseUrl', 'accessToken', 'resumeId'], (items) => {
      resolve({
        baseUrl: String(items.baseUrl || DEFAULT_BASE_URL).replace(/\/+$/, ''),
        accessToken: String(items.accessToken || '').trim(),
        resumeId: items.resumeId ? Number(items.resumeId) : null,
      });
    });
  });
}

async function callWorkbench(path, { method = 'GET', body = null } = {}) {
  const cfg = await getSettings();
  const headers = { 'Content-Type': 'application/json' };
  if (cfg.accessToken) {
    headers['X-Access-Token'] = cfg.accessToken;
  }
  const init = { method, headers };
  if (body !== null && method !== 'GET') {
    init.body = JSON.stringify(body);
  }
  try {
    const resp = await fetch(`${cfg.baseUrl}${path}`, init);
    const json = await resp.json().catch(() => null);
    if (!json) {
      return { ok: false, error: `HTTP ${resp.status}` };
    }
    return json;
  } catch (err) {
    return {
      ok: false,
      error: `无法连接本地工作台 (${cfg.baseUrl})，请确认 python run.py 正在运行：${err && err.message ? err.message : err}`,
    };
  }
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || typeof msg !== 'object') return false;

  if (msg.type === 'WORKBENCH_API') {
    callWorkbench(msg.path, { method: msg.method || 'GET', body: msg.body ?? null }).then(sendResponse);
    return true;
  }

  if (msg.type === 'GET_SETTINGS') {
    getSettings().then(sendResponse);
    return true;
  }

  return false;
});
