// MV3 后台负责与用户配对的求职工作台通信。
const DEFAULT_BASE_URL = 'http://127.0.0.1:8765';

function ignoreAsyncError(result) {
  if (result && typeof result.catch === 'function') result.catch(() => {});
}

try {
  ignoreAsyncError(chrome.storage.local.setAccessLevel?.({ accessLevel: 'TRUSTED_CONTEXTS' }));
  ignoreAsyncError(chrome.storage.local.remove('accessToken'));
} catch (_) {}

async function callWorkbench(action, data, sender) {
  const cfg = await chrome.storage.local.get(['baseUrl', 'integrationToken', 'resumeId']);
  const token = String(cfg.integrationToken || '').trim();
  if (!token) return { ok: false, error: '请在工作台生成扩展授权，并填入浏览器扩展设置' };

  let path;
  const init = { credentials: 'omit', redirect: 'error', headers: { 'X-Integration-Token': token } };
  if (action === 'LIST_RESUMES' && !sender.tab) {
    path = '/api/extension/resumes';
  } else if (action === 'AUTOFILL_FIELDS' && !sender.tab && Array.isArray(data?.fields)) {
    const params = new URLSearchParams({ fields: data.fields.join(',') });
    if (cfg.resumeId) params.set('resume_id', cfg.resumeId);
    path = `/api/extension/autofill-profile?${params}`;
  } else if (action === 'MATCH_JOB' || action === 'SAVE_JOB') {
    path = '/api/extension/match-preview';
    init.method = 'POST';
    init.headers['Content-Type'] = 'application/json';
    const body = {};
    for (const key of ['company', 'title', 'city', 'salary', 'url', 'raw_text']) {
      if (typeof data?.[key] === 'string') body[key] = data[key].slice(0, 8000);
    }
    if (cfg.resumeId) body.resume_id = Number(cfg.resumeId);
    if (action === 'SAVE_JOB') {
      body.save_job = true;
      body.create_todo = true;
    }
    init.body = JSON.stringify(body);
  } else {
    return { ok: false, error: '未知的浏览器操作' };
  }

  const baseUrl = String(cfg.baseUrl || DEFAULT_BASE_URL).replace(/\/+$/, '');
  try {
    const resp = await fetch(`${baseUrl}${path}`, init);
    const json = await resp.json().catch(() => null);
    return json || { ok: false, error: `HTTP ${resp.status}` };
  } catch (_) {
    return { ok: false, error: `无法连接工作台 (${baseUrl})，请检查服务地址和运行状态` };
  }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (sender.id !== chrome.runtime.id || msg?.type !== 'WORKBENCH_ACTION') return false;
  callWorkbench(msg.action, msg.data, sender).then(sendResponse).catch(() => {
    sendResponse({ ok: false, error: '扩展后台无法读取设置' });
  });
  return true;
});
