// Content Script：智能提取招聘网页 JD + 侧边实时匹配度 + 北森/Moka/Workday 等网申表单半自动一键填充。
(function () {
  if (window.__AI_RESUME_EXT_LOADED__) return;
  window.__AI_RESUME_EXT_LOADED__ = true;

  function esc(str) {
    return String(str == null ? '' : str).replace(/[&<>"']/g, (ch) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;',
    }[ch]));
  }

  function pickText(selectors) {
    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (el && el.innerText && el.innerText.trim()) {
        return el.innerText.replace(/\s+/g, ' ').trim();
      }
    }
    return '';
  }

  function extractPageJob() {
    const h = window.location.hostname.toLowerCase();
    const selText = window.getSelection ? window.getSelection().toString().trim() : '';
    let title = '';
    let company = '';
    let salary = '';
    let city = '';
    let raw_text = '';

    if (h.includes('zhipin.com')) {
      title = pickText(['.name h1', '.job-name', '.info-primary .name']);
      company = pickText(['.company-info a[ka*="company"]', '.sider-company .company-info a', '.company-name']);
      salary = pickText(['.info-primary .salary', '.salary']);
      city = pickText(['.text-desc.text-city', '.job-city']);
      raw_text = pickText(['.job-sec-text', '.job-detail-section']);
    } else if (h.includes('liepin.com')) {
      title = pickText(['.name-box .name', '.job-title']);
      company = pickText(['.company-info-box .name', '.company-name']);
      salary = pickText(['.name-box .salary', '.salary']);
      city = pickText(['.job-properties span', '.city']);
      raw_text = pickText(['.job-intro-container', '.paragraph']);
    } else if (h.includes('zhaopin.com')) {
      title = pickText(['.summary-plane__title', 'h1']);
      company = pickText(['.company__title', '.company-name']);
      salary = pickText(['.summary-plane__salary']);
      city = pickText(['.summary-plane__city']);
      raw_text = pickText(['.describtion__detail-content']);
    } else if (h.includes('lagou.com')) {
      title = pickText(['.job-name .name', 'h1']);
      company = pickText(['.company-name', '.b-company']);
      salary = pickText(['.salary']);
      city = pickText(['.job-address']);
      raw_text = pickText(['.job-detail']);
    } else if (h.includes('mokahr.com')) {
      title = pickText(['[class*="jobTitle"]', 'h1']);
      company = document.title.split(/[-_|]/).pop() || '';
      raw_text = pickText(['[class*="jobDescription"]', 'main']);
    } else if (h.includes('linkedin.com')) {
      title = pickText(['.job-details-jobs-unified-top-card__job-title', 'h1']);
      company = pickText(['.job-details-jobs-unified-top-card__company-name']);
      raw_text = pickText(['#job-details', '.jobs-description__content']);
    }

    if (!title) {
      title = pickText(['h1']) || (document.title.split(/[-_|]/)[0] || '').trim();
    }
    if (selText && selText.length >= 20) {
      raw_text = selText;
    } else if (!raw_text) {
      const mainEl = document.querySelector('article, main, [role="main"]') || document.body;
      raw_text = mainEl ? mainEl.innerText.replace(/\s+/g, ' ').trim().slice(0, 5000) : '';
    }

    return {
      title: title.slice(0, 100),
      company: company.slice(0, 100),
      salary: salary.slice(0, 50),
      city: city.slice(0, 50),
      url: window.location.href,
      raw_text: raw_text.slice(0, 6000),
    };
  }

  function setNativeValue(el, value) {
    const proto = el.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
    const desc = Object.getOwnPropertyDescriptor(proto, 'value');
    if (desc && desc.set) {
      desc.set.call(el, value);
    } else {
      el.value = value;
    }
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
    el.dispatchEvent(new Event('blur', { bubbles: true }));
    el.classList.add('are-autofilled');
  }

  function fieldSignal(el) {
    const parts = [
      el.name,
      el.id,
      el.placeholder,
      el.getAttribute('aria-label'),
      el.getAttribute('data-automation-id'),
    ];
    if (el.id) {
      try {
        const lbl = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (lbl) parts.push(lbl.innerText);
      } catch (_) {}
    }
    const wrap = el.closest('label, .el-form-item, .ant-form-item, [class*="form-item"], [class*="field"]');
    if (wrap) {
      const lblEl = wrap.querySelector('label, [class*="label"], [class*="title"]');
      if (lblEl) parts.push(lblEl.innerText);
    }
    return parts.filter(Boolean).join(' ').toLowerCase();
  }

  const FIELD_RULES = [
    { key: 'email', re: /(邮箱|邮件|e-?mail)/i },
    { key: 'phone', re: /(手机|电话|联系方式|mobile|phone|tel)/i },
    { key: 'github', re: /(github|代码仓库|开源主页)/i },
    { key: 'linkedin', re: /(linkedin|领英)/i },
    { key: 'website', re: /(个人网站|个人主页|作品集|博客|portfolio|website|blog)/i },
    { key: 'gpa', re: /(gpa|绩点|平均学分)/i },
    { key: 'school', re: /(学校|院校|毕业院校|高校|university|college|school)/i },
    { key: 'major', re: /(专业|major|field of study)/i },
    { key: 'degree', re: /(学历|学位|degree|education level)/i },
    { key: 'company', re: /(公司名称|就职公司|工作单位|现公司|employer|company name|organization)/i },
    { key: 'job_title', re: /(职位名称|担任职务|岗位名称|job title|current title|position)/i },
    { key: 'city', re: /(所在城市|现居地|意向城市|居住地|city|location)/i },
    { key: 'skills_text', re: /(专业技能|技能特长|掌握技能|skills)/i },
    { key: 'work_description', re: /(工作内容|工作描述|职责描述|work description|responsibilities)/i },
    { key: 'project_name', re: /(项目名称|project name)/i },
    { key: 'project_role', re: /(项目角色|担任角色|project role)/i },
    { key: 'project_description', re: /(项目描述|项目职责|项目介绍|project description)/i },
    { key: 'summary', re: /(个人简介|自我评价|个人优势|求职说明|summary|about me|bio)/i },
    { key: 'name', re: /(^|\s|_|-)(\bfull\s*name\b|\bname\b|姓名|真实姓名|候选人姓名)/i },
  ];

  function autofillForms(fields, overwrite = false) {
    if (!fields || typeof fields !== 'object') return { filled: 0, matchedLabels: [] };
    const controls = Array.from(document.querySelectorAll('input, textarea'));
    let filled = 0;
    const matchedLabels = [];

    for (const el of controls) {
      if (el.disabled || el.readOnly) continue;
      if (el.closest('#ai-resume-ext-root')) continue;
      const type = (el.type || 'text').toLowerCase();
      if (['hidden', 'password', 'file', 'checkbox', 'radio', 'submit', 'button', 'reset', 'image'].includes(type)) {
        continue;
      }
      const rect = el.getBoundingClientRect();
      if (rect.width < 20 || rect.height < 12) continue;
      if (!overwrite && el.value && el.value.trim()) continue;

      const sig = fieldSignal(el);
      if (!sig) continue;
      for (const rule of FIELD_RULES) {
        const val = String(fields[rule.key] || '').trim();
        if (!val) continue;
        if (rule.re.test(sig)) {
          setNativeValue(el, val);
          filled += 1;
          matchedLabels.push(rule.key);
          break;
        }
      }
    }
    return { filled, matchedLabels };
  }

  function callBg(path, method = 'GET', body = null) {
    return new Promise((resolve) => {
      chrome.runtime.sendMessage({ type: 'WORKBENCH_API', path, method, body }, (resp) => {
        resolve(resp || { ok: false, error: '扩展后台未响应' });
      });
    });
  }

  // 挂载右下角悬浮胶囊与折叠面板
  function mountWidget() {
    if (document.getElementById('ai-resume-ext-root')) return;
    const root = document.createElement('div');
    root.id = 'ai-resume-ext-root';
    root.innerHTML = `
      <div class="are-panel" id="are-panel" style="display:none;">
        <div class="are-head">
          <span>AI 求职工作台助手</span>
          <button class="are-close" id="are-close" title="收起">×</button>
        </div>
        <div class="are-body">
          <div class="are-actions">
            <button class="are-btn is-primary" id="are-btn-match">测算当前岗位匹配度</button>
            <button class="are-btn" id="are-btn-clip">收入岗位库</button>
            <button class="are-btn" id="are-btn-fill">网申一键填表</button>
          </div>
          <div class="are-status" id="are-status">
            点击上方按钮实时对比本地简历，或在北森/Moka/Workday 网申页自动填充简历字段（人工核对后提交）。
          </div>
        </div>
      </div>
      <button class="are-pill" id="are-pill">AI 求职助手</button>
    `;
    document.body.appendChild(root);

    const panel = root.querySelector('#are-panel');
    const statusBox = root.querySelector('#are-status');
    root.querySelector('#are-pill').addEventListener('click', () => {
      panel.style.display = panel.style.display === 'none' ? 'block' : 'none';
    });
    root.querySelector('#are-close').addEventListener('click', () => {
      panel.style.display = 'none';
    });

    root.querySelector('#are-btn-match').addEventListener('click', async () => {
      statusBox.textContent = '正在提取页面 JD 并与本地简历比对…';
      const settings = await new Promise((r) => chrome.runtime.sendMessage({ type: 'GET_SETTINGS' }, r));
      const job = extractPageJob();
      if (settings && settings.resumeId) job.resume_id = settings.resumeId;
      const res = await callBg('/api/extension/match-preview', 'POST', job);
      if (!res.ok) {
        statusBox.innerHTML = `<span style="color:#dc2626;">${esc(res.error || '匹配失败')}</span>`;
        return;
      }
      const d = res.data || {};
      const hits = (d.hit_keywords || []).slice(0, 6).map((k) => `<span class="are-tag ok">${esc(k)}</span>`).join('');
      const miss = (d.missing_keywords || []).slice(0, 6).map((k) => `<span class="are-tag miss">缺 ${esc(k)}</span>`).join('');
      statusBox.innerHTML = `
        <div><span class="are-score">${esc(d.score)} 分</span> · ${esc(d.verdict || '')}</div>
        <div style="font-size:11.5px;color:#64748b;margin-top:2px;">对比简历：${esc(d.resume_title || '默认简历')}</div>
        <div class="are-tags">${hits}${miss}</div>
      `;
    });

    root.querySelector('#are-btn-clip').addEventListener('click', async () => {
      statusBox.textContent = '正在保存岗位并创建待投记录…';
      const settings = await new Promise((r) => chrome.runtime.sendMessage({ type: 'GET_SETTINGS' }, r));
      const job = extractPageJob();
      job.save_job = true;
      job.create_todo = true;
      if (settings && settings.resumeId) job.resume_id = settings.resumeId;
      const res = await callBg('/api/extension/match-preview', 'POST', job);
      if (!res.ok) {
        statusBox.innerHTML = `<span style="color:#dc2626;">${esc(res.error || '保存失败')}</span>`;
        return;
      }
      const d = res.data || {};
      statusBox.innerHTML = `<div style="color:#16a34a;font-weight:700;">已收入岗位库并加入待投看板！</div>
        <div style="margin-top:4px;">匹配度：<strong>${esc(d.score)} 分</strong>（岗位 #${esc(d.existing_job_id || '-')}）</div>`;
    });

    root.querySelector('#are-btn-fill').addEventListener('click', async () => {
      statusBox.textContent = '正在拉取本地简历字段并识别页面输入框…';
      const settings = await new Promise((r) => chrome.runtime.sendMessage({ type: 'GET_SETTINGS' }, r));
      const qs = settings && settings.resumeId ? `?resume_id=${encodeURIComponent(settings.resumeId)}` : '';
      const res = await callBg(`/api/extension/autofill-profile${qs}`, 'GET');
      if (!res.ok) {
        statusBox.innerHTML = `<span style="color:#dc2626;">${esc(res.error || '获取简历失败')}</span>`;
        return;
      }
      const out = autofillForms((res.data && res.data.fields) || {}, false);
      if (out.filled > 0) {
        statusBox.innerHTML = `<div style="color:#16a34a;font-weight:700;">已自动填充 ${out.filled} 个空白表单项（绿框高亮）</div>
          <div style="font-size:11.5px;color:#64748b;margin-top:3px;">请逐项人工检查无误后再点击页面提交按钮。</div>`;
      } else {
        statusBox.innerHTML = `<div style="color:#b45309;">未发现可填充的空白网申输入框（已有内容的输入框默认不覆盖）。</div>`;
      }
    });
  }

  // 同时响应 Popup 面板发来的直接指令（支持任意未内置域名的网申页）
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (!msg || typeof msg !== 'object') return false;
    if (msg.type === 'EXTRACT_PAGE_JOB') {
      sendResponse(extractPageJob());
      return false;
    }
    if (msg.type === 'AUTOFILL_PAGE') {
      sendResponse(autofillForms(msg.fields || {}, !!msg.overwrite));
      return false;
    }
    return false;
  });

  if (document.body) mountWidget();
})();
