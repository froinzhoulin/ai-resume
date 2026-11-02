/* 诊断与匹配页：2.3 / 2.4 / 2.5 / 2.6 / 2.7 / 2.8 / 2.9 + 4.3。 */
(function () {
  "use strict";

  const presetProfile = window.__PRESET_PROFILE__;
  const resumeSel = document.getElementById("resumeSel");
  const versionSel = document.getElementById("versionSel");
  let lastResult = null;

  function payloadBase() {
    const body = { jd_text: document.getElementById("jd").value.trim() };
    const vid = versionSel.value;
    const rid = resumeSel.value;
    if (vid) body.version_id = Number(vid);
    else if (rid) body.resume_id = Number(rid);
    else if (presetProfile) body.profile = presetProfile;
    return body;
  }

  async function loadVersions() {
    versionSel.innerHTML = "<option value=''>默认版本</option>";
    if (!resumeSel.value) return;
    const res = await APP.api("/api/resumes/" + resumeSel.value + "/versions");
    if (!res.ok) { APP.toast(res.error || "版本列表加载失败", "err"); return; }
    res.data.forEach(function (v) {
      const opt = document.createElement("option");
      opt.value = v.id;
      opt.textContent = v.name + (v.is_default ? "（默认）" : "");
      versionSel.appendChild(opt);
    });
  }
  resumeSel.addEventListener("change", loadVersions);
  if (resumeSel.value) loadVersions();

  function scoreHtml(d) {
    const s = d.score;
    const b = d.breakdown || {};
    function bar(label, value) {
      const cls = value >= 75 ? "ok" : (value >= 45 ? "warn" : "danger");
      return "<div style='margin-bottom:6px'><div class='spread small'><span>" + label + "</span><span>" + value + "</span></div>" +
        "<div class='bar " + cls + "'><span style='width:" + Math.max(2, Math.min(100, value)) + "%'></span></div></div>";
    }
    return "<div class='score-ring'><div class='score-num " + APP.scoreClass(s) + "'>" + s + "</div>" +
      "<div><div><strong>" + APP.esc(d.verdict) + "</strong></div>" +
      "<div class='small muted'>加权：关键词 42% · 技能 18% · 语义 25% · 量化 15%</div></div></div>" +
      "<div style='margin-top:12px'>" +
      bar("关键词覆盖率", b.keyword_coverage || 0) +
      bar("核心技能覆盖率", b.skill_coverage || 0) +
      bar("语义相似度", b.semantic_similarity || 0) +
      bar("量化程度", b.quantification || 0) +
      "</div>" +
      (d.advice && d.advice.length ? "<ul class='small' style='margin:8px 0 0 16px'>" + d.advice.map(function (a) { return "<li>" + APP.esc(a) + "</li>"; }).join("") + "</ul>" : "");
  }

  function coverageHtml(cov) {
    if (!cov) return "<div class='small muted'>-</div>";
    let html = "<div class='row'><span class='badge " + (cov.coverage >= 70 ? "ok" : "warn") + "'>覆盖率 " + cov.coverage + "%</span>" +
      "<span class='badge ghost'>命中 " + cov.hit_count + "/" + cov.total_count + "</span>" +
      "<span class='badge ghost'>技能覆盖 " + cov.skill_coverage + "%</span></div>";
    html += "<div class='small muted' style='margin-top:6px'>" + APP.esc(cov.suggestion) + "</div>";
    if (cov.missing && cov.missing.length) {
      html += "<h3>缺失关键词（按权重）</h3><div>" + cov.missing.slice(0, 18).map(function (k) {
        return "<span class='chip miss'>" + APP.esc(k.term) + " <small>" + k.weight + "</small></span>";
      }).join("") + "</div>";
    }
    if (cov.hit && cov.hit.length) {
      html += "<h3>已命中</h3><div>" + cov.hit.slice(0, 24).map(function (k) {
        return "<span class='chip hit'>" + APP.esc(k.term) + (k.matched_as && k.matched_as !== k.term ? " <small>←" + APP.esc(k.matched_as) + "</small>" : "") + "</span>";
      }).join("") + "</div>";
    }
    return html;
  }

  function bulletHtml(d) {
    const bullets = d.bullets || [];
    if (!bullets.length) return "<div class='small muted'>没有要点，先在编辑器里补充 bullet。</div>";
    const summary = d.summary || {};
    let html = "<div class='row'><span class='badge'>量化率 " + (summary.quant_rate || 0) + "%</span>" +
      "<span class='badge " + ((summary.cliche_count || 0) > 0 ? "warn" : "ghost") + "'>空泛词 " + (summary.cliche_count || 0) + " 处</span>" +
      "<span class='badge ghost'>弱动词开头 " + (summary.weak_bullet_count || 0) + " 条</span></div>";
    if (d.cliches && d.cliches.top && d.cliches.top.length) {
      html += "<div style='margin-top:6px'>" + d.cliches.top.map(function (c) {
        return "<span class='chip miss'>" + APP.esc(c.word) + " ×" + c.count + "</span>";
      }).join("") + "</div>";
    }
    const issues = bullets.filter(function (b) { return b.issues && b.issues.length; });
    html += "<details open style='margin-top:8px'><summary>查看逐条诊断（" + issues.length + " 条有问题）</summary>";
    html += issues.slice(0, 25).map(function (b) {
      return "<div class='bullet-item " + (b.severity === "ok" ? "" : b.severity) + "'>" +
        "<div>" + APP.esc(b.text) + "</div>" +
        "<ul class='small' style='margin:4px 0 0 16px'>" + b.issues.map(function (i) { return "<li class='issue " + b.severity + "'>" + APP.esc(i) + "</li>"; }).join("") + "</ul>" +
        "<div class='row' style='margin-top:6px'><button class='btn small' data-rewrite-path='" + APP.esc(b.path) + "'>改写这条</button>" +
        "<span class='small muted mono'>" + APP.esc(b.path) + "</span></div>" +
        "</div>";
    }).join("") || "<div class='small muted'>所有要点都合格。</div>";
    html += "</details>";
    return html;
  }

  function atsHtml(ats) {
    if (!ats) return "<div class='small muted'>-</div>";
    let html = "<div class='row'><span class='badge " + (ats.score >= 80 ? "ok" : "warn") + "'>" + ats.score + " 分</span>" +
      "<span class='badge ghost'>来源：" + (ats.source === "pdf" ? "PDF 结构分析" : "文本启发式") + "</span></div>";
    if (ats.risks && ats.risks.length) {
      html += "<ul class='small' style='margin:8px 0 0 16px'>" + ats.risks.map(function (r) {
        return "<li class='issue " + (r.level === "low" ? "medium" : "") + "'>" + APP.esc(r.message) + "</li>";
      }).join("") + "</ul>";
    } else {
      html += "<div class='small muted' style='margin-top:6px'>未发现明显 ATS 风险。</div>";
    }
    html += "<p class='hint' style='margin-top:8px'>说明：上传 PDF 后重新导入可获得基于版面结构（分栏、表格、字体、页眉页脚）的更准确判断。</p>";
    return html;
  }

  async function run() {
    const body = payloadBase();
    if (!body.jd_text) { APP.toast("请先粘贴 JD", "err"); return; }
    const box = document.getElementById("scoreBox");
    box.innerHTML = "<div class='small muted'>分析中…</div>";
    if (document.getElementById("saveJob").checked) {
      body.save_job = true;
      body.company = document.getElementById("company").value;
      body.title = document.getElementById("jobTitle").value;
    }
    const res = await APP.api("/api/match", { method: "POST", body: body });
    if (!APP.ok(res)) { box.innerHTML = ""; return; }
    lastResult = res.data;
    box.innerHTML = scoreHtml(res.data);
    document.getElementById("coverageBox").innerHTML = coverageHtml(res.data.coverage);
    APP.toast("分析完成：匹配分 " + res.data.score, "ok");

    const analyzeRes = await APP.api("/api/analyze", { method: "POST", body: body });
    if (analyzeRes.ok) {
      document.getElementById("bulletBox").innerHTML = bulletHtml(analyzeRes.data);
      document.getElementById("atsBox").innerHTML = atsHtml(analyzeRes.data.ats);
    } else {
      APP.toast(analyzeRes.error || "要点诊断失败", "err");
    }
    const rid = resumeSel.value;
    document.getElementById("actions").innerHTML =
      "<div class='row'>" +
      (rid ? "<button class='btn small' id='saveVersionBtn'>保存为裁剪版本</button>" : "") +
      "<button class='btn small' id='toBoardBtn'>生成投递记录</button>" +
      "<span class='small muted'>匹配分 " + res.data.score + "，建议：优先投递 75 分以上岗位</span></div>";
    bindActions();
  }

  function bindActions() {
    const sv = document.getElementById("saveVersionBtn");
    if (sv) sv.addEventListener("click", async function () {
      const res = await APP.api("/api/resumes/" + resumeSel.value + "/versions", {
        method: "POST",
        body: { name: "JD 定制版 " + new Date().toLocaleString(), profile: null, note: "来自诊断页，匹配分 " + (lastResult ? lastResult.score : "") }
      });
      if (APP.ok(res)) APP.toast("已保存版本", "ok");
    });
    const tb = document.getElementById("toBoardBtn");
    if (tb) tb.addEventListener("click", function () {
      const params = {
        company: document.getElementById("company").value || "（未填公司）",
        role: document.getElementById("jobTitle").value || "（未填岗位）",
        resume_id: resumeSel.value || "",
        score: lastResult ? lastResult.score : ""
      };
      // 已存入岗位库时带上 jd_id，投递记录会自动快照当时的 JD 原文
      if (lastResult && lastResult.job && lastResult.job.id) params.jd_id = lastResult.job.id;
      location.href = "/board?" + new URLSearchParams(params).toString();
    });
  }

  async function rewrite(paths) {
    const body = payloadBase();
    body.mode = "bullets";
    body.paths = paths || null;
    body.use_llm = document.getElementById("useLlm").checked;
    const box = document.getElementById("rewriteBox");
    box.innerHTML = "<div class='small muted'>生成中…（未配置 LLM 时会用规则引擎）</div>";
    const res = await APP.api("/api/rewrite", { method: "POST", body: body });
    if (!APP.ok(res)) { box.innerHTML = ""; return; }
    const d = res.data;
    let html = "<div class='row'><span class='badge " + (d.source === "llm" ? "ok" : "warn") + "'>" +
      (d.source === "llm" ? "LLM 生成" : "规则引擎") + "</span>" +
      "<span class='badge ghost'>" + (d.suggestions || []).length + " 条建议</span></div>";
    if (d.warnings && d.warnings.length) {
      html += "<ul class='small' style='margin:6px 0 0 16px;color:#a8620a'>" + d.warnings.map(function (w) { return "<li>" + APP.esc(w) + "</li>"; }).join("") + "</ul>";
    }
    html += (d.suggestions || []).map(function (s) {
      return "<div class='bullet-item' style='margin-top:8px'>" +
        "<div class='small muted'>原句</div><div>" + APP.esc(s.original) + "</div>" +
        "<div class='small muted' style='margin-top:6px'>建议改写</div>" +
        "<textarea rows='2' data-imp='" + APP.esc(s.path) + "'>" + APP.esc(s.improved) + "</textarea>" +
        (s.reason && s.reason.length ? "<ul class='small' style='margin:6px 0 0 16px'>" + s.reason.map(function (r) { return "<li>" + APP.esc(r) + "</li>"; }).join("") + "</ul>" : "") +
        (s.hints && s.hints.length ? "<ul class='small' style='margin:4px 0 0 16px;color:#1f4e79'>" + s.hints.map(function (r) { return "<li>" + APP.esc(r) + "</li>"; }).join("") + "</ul>" : "") +
        (s.hr_followups && s.hr_followups.length ? "<details style='margin-top:6px'><summary>HR 可能追问</summary><ul class='small' style='margin:4px 0 0 16px'>" +
          s.hr_followups.map(function (q) { return "<li>" + APP.esc(q) + "</li>"; }).join("") + "</ul></details>" : "") +
        "<div class='row' style='margin-top:6px'>" +
        (resumeSel.value ? "<button class='btn small primary' data-apply='" + APP.esc(s.path) + "'>一键替换到简历</button>" : "<span class='small muted'>选择具体简历后可一键替换</span>") +
        "</div></div>";
    }).join("");
    box.innerHTML = html;
  }

  document.getElementById("rewriteBox").addEventListener("click", async function (ev) {
    const btn = ev.target.closest("[data-apply]");
    if (!btn) return;
    const path = btn.dataset.apply;
    const ta = document.querySelector("[data-imp='" + path.replace(/'/g, "\\'") + "']");
    if (!ta) return;
    const res = await APP.api("/api/resumes/" + resumeSel.value + "/apply-rewrite", {
      method: "POST", body: { path: path, text: ta.value }
    });
    if (APP.ok(res)) APP.toast("已替换并保存", "ok");
  });

  document.getElementById("bulletBox").addEventListener("click", function (ev) {
    const btn = ev.target.closest("[data-rewrite-path]");
    if (btn) rewrite([btn.dataset.rewritePath]);
  });

  document.getElementById("runBtn").addEventListener("click", run);
  document.getElementById("runBtn2").addEventListener("click", run);
  document.getElementById("rewriteBtn").addEventListener("click", function () { rewrite(null); });

  document.getElementById("followupBtn").addEventListener("click", async function () {
    const body = payloadBase();
    body.mode = "followups";
    body.use_llm = document.getElementById("useLlm").checked;
    const box = document.getElementById("rewriteBox");
    box.innerHTML = "<div class='small muted'>生成中…</div>";
    const res = await APP.api("/api/rewrite", { method: "POST", body: body });
    if (!APP.ok(res)) { box.innerHTML = ""; return; }
    const d = res.data;
    box.innerHTML = "<div class='row'><span class='badge " + (d.source === "llm" ? "ok" : "warn") + "'>" +
      (d.source === "llm" ? "LLM 生成" : "规则清单") + "</span>" +
      "<span class='badge ghost'>" + (d.questions || []).length + " 个问题</span></div>" +
      (d.warnings && d.warnings.length ? "<ul class='small' style='margin:6px 0 0 16px;color:#a8620a'>" + d.warnings.map(function (w) { return "<li>" + APP.esc(w) + "</li>"; }).join("") + "</ul>" : "") +
      "<ol class='small' style='margin:8px 0 0 18px'>" + (d.questions || []).map(function (q) {
        return "<li style='margin-bottom:6px'>" + APP.esc(q.question) +
          "<div class='muted' style='font-size:11.5px'>" + APP.esc(q.why || "") +
          (q.path ? " · <span class='mono'>" + APP.esc(q.path) + "</span>" : "") + "</div></li>";
      }).join("") + "</ol>";
  });

  document.getElementById("tailorBtn").addEventListener("click", async function () {
    const jd = document.getElementById("jd").value.trim();
    if (!jd) { APP.toast("请先粘贴 JD", "err"); return; }
    if (!resumeSel.value) { APP.toast("裁剪需要先选择一份具体简历", "err"); return; }
    const box = document.getElementById("actions");
    box.innerHTML = "<div class='small muted'>裁剪中…</div>";
    const res = await APP.api("/api/resumes/" + resumeSel.value + "/tailor", {
      method: "POST", body: { jd_text: jd, save_version: true, version_name: "裁剪版 " + new Date().toLocaleString() }
    });
    if (!APP.ok(res)) { box.innerHTML = ""; return; }
    const d = res.data;
    box.innerHTML = "<div class='row'><span class='badge ok'>匹配分 " + d.match_before + " → " + d.match_after + "</span>" +
      "<span class='badge ghost'>要点 " + d.before.bullet_count + " → " + d.after.bullet_count + "</span>" +
      (d.version ? "<a class='btn small' href='/resumes/" + resumeSel.value + "?version=" + d.version.id + "'>查看新版本</a>" : "") + "</div>" +
      "<div class='small muted' style='margin-top:6px'>" + APP.esc(d.note) + "</div>";
    APP.toast("裁剪完成，已存为新版本", "ok");
  });

  const pending = sessionStorage.getItem("pendingJd");
  if (pending) { document.getElementById("jd").value = pending; sessionStorage.removeItem("pendingJd"); }
})();
</script>
{% endblock %}
