const DEFAULT_BASE_URL = 'http://127.0.0.1:8765';

const baseUrlInput = document.getElementById('baseUrl');
const tokenInput = document.getElementById('integrationToken');
const resumeSelect = document.getElementById('resumeId');
const msgBox = document.getElementById('msg');

function setMsg(text, isErr = false) {
  msgBox.style.color = isErr ? '#dc2626' : '#1e293b';
  msgBox.textContent = text;
}

function callBg(action, data = null) {
  return new Promise((resolve) => {
    chrome.runtime.sendMessage({ type: 'WORKBENCH_ACTION', action, data }, (res) => {
      resolve(res || { ok: false, error: '后台未响应' });
    });
  });
}

async function ensureContentScript(tabId) {
  try {
    await chrome.scripting.insertCSS({ target: { tabId }, files: ['content.css'] });
    await chrome.scripting.executeScript({ target: { tabId }, files: ['content.js'] });
  } catch (_) {}
}

async function refreshResumes(selectedId) {
  const res = await callBg('LIST_RESUMES');
  if (!res.ok) {
    setMsg(res.error || '无法连接工作台', true);
    return;
  }
  const list = (res.data && res.data.resumes) || [];
  resumeSelect.innerHTML = '<option value="">默认简历</option>';
  for (const r of list) {
    const opt = document.createElement('option');
    opt.value = String(r.id);
    opt.textContent = `#${r.id} ${r.title}`;
    if (String(selectedId || '') === String(r.id)) opt.selected = true;
    resumeSelect.appendChild(opt);
  }
  setMsg(`已连接工作台（共 ${list.length} 份可用简历）`);
}

chrome.storage.local.get(['baseUrl', 'integrationToken', 'resumeId'], (cfg) => {
  baseUrlInput.value = cfg.baseUrl || DEFAULT_BASE_URL;
  tokenInput.value = cfg.integrationToken || '';
  refreshResumes(cfg.resumeId);
});

document.getElementById('saveCfg').addEventListener('click', async () => {
  const rawUrl = (baseUrlInput.value || DEFAULT_BASE_URL).trim().replace(/\/+$/, '');
  let parsedUrl;
  try {
    parsedUrl = new URL(rawUrl);
  } catch (_) {
    setMsg('服务地址格式无效，请填写完整的 http(s):// 地址', true);
    return;
  }
  if (parsedUrl.protocol !== 'http:' && parsedUrl.protocol !== 'https:') {
    setMsg('服务地址仅支持 http:// 或 https:// 协议', true);
    return;
  }
  const isLoopback =
    parsedUrl.protocol === 'http:' &&
    (parsedUrl.hostname === '127.0.0.1' || parsedUrl.hostname === 'localhost');
  if (!isLoopback && chrome.permissions && chrome.permissions.request) {
    const originPattern = `${parsedUrl.protocol}//${parsedUrl.hostname}/*`;
    let granted = false;
    try {
      granted = await new Promise((resolve) => {
        chrome.permissions.request({ origins: [originPattern] }, (ok) => resolve(Boolean(ok)));
      });
    } catch (_) {}
    if (!granted) {
      setMsg(`未授予访问 ${parsedUrl.origin} 的主机权限`, true);
      return;
    }
  }
  const baseUrl = `${parsedUrl.origin}${parsedUrl.pathname.replace(/\/+$/, '')}`;
  baseUrlInput.value = baseUrl;
  const integrationToken = tokenInput.value.trim();
  const resumeId = resumeSelect.value ? Number(resumeSelect.value) : null;
  chrome.storage.local.set({ baseUrl, integrationToken, resumeId }, () => {
    refreshResumes(resumeId);
  });
});

resumeSelect.addEventListener('change', () => {
  const resumeId = resumeSelect.value ? Number(resumeSelect.value) : null;
  chrome.storage.local.set({ resumeId });
});

async function getActiveTab() {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  return tabs && tabs[0];
}

document.getElementById('btnMatch').addEventListener('click', async () => {
  const tab = await getActiveTab();
  if (!tab || !tab.id) return;
  await ensureContentScript(tab.id);
  chrome.tabs.sendMessage(tab.id, { type: 'EXTRACT_PAGE_JOB' }, async (job) => {
    if (!job || (!job.raw_text && !job.title)) {
      setMsg('未能从当前网页提取到职位信息', true);
      return;
    }
    setMsg('正在测算匹配度…');
    const res = await callBg('MATCH_JOB', job);
    if (!res.ok) {
      setMsg(res.error || '匹配失败', true);
      return;
    }
    const d = res.data || {};
    setMsg(
      `匹配得分：${d.score} 分（${d.verdict}）\n命中：${(d.hit_keywords || []).slice(0, 5).join('、') || '无'}\n缺失：${(d.missing_keywords || []).slice(0, 5).join('、') || '无'}`,
    );
  });
});

document.getElementById('btnClip').addEventListener('click', async () => {
  const tab = await getActiveTab();
  if (!tab || !tab.id) return;
  await ensureContentScript(tab.id);
  chrome.tabs.sendMessage(tab.id, { type: 'EXTRACT_PAGE_JOB' }, async (job) => {
    if (!job) {
      setMsg('无法读取当前标签页内容', true);
      return;
    }
    const res = await callBg('SAVE_JOB', job);
    if (!res.ok) {
      setMsg(res.error || '抓取入库失败', true);
      return;
    }
    const score = res.data.score;
    setMsg(`已收入岗位库并创建待投卡片${score == null ? '' : `，匹配度 ${score} 分`}`);
  });
});

document.getElementById('btnAutofill').addEventListener('click', async () => {
  const tab = await getActiveTab();
  if (!tab || !tab.id) return;
  await ensureContentScript(tab.id);
  const requested = await chrome.tabs.sendMessage(tab.id, { type: 'GET_AUTOFILL_FIELDS' }).catch(() => null);
  if (!requested?.fields?.length) {
    setMsg('未检测到可填充的空白输入框');
    return;
  }
  const res = await callBg('AUTOFILL_FIELDS', { fields: requested.fields });
  if (!res.ok) {
    setMsg(res.error || '获取本地简历失败', true);
    return;
  }
  chrome.tabs.sendMessage(tab.id, { type: 'AUTOFILL_PAGE', fields: res.data.fields || {} }, (out) => {
    if (out && out.filled > 0) {
      setMsg(`成功填充 ${out.filled} 个表单项（已绿框标记，请人工检查后提交）`);
    } else {
      setMsg('未检测到可填充的空白输入框', true);
    }
  });
});
