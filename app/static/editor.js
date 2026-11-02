/* 简历编辑器：结构化录入（1.1）+ 版本 / 导出 / JD 裁剪。 */
(function () {
  "use strict";

  const resume = window.__RESUME__;
  const profile = window.__PROFILE__ || {};
  let currentId = resume ? resume.id : null;

  function el(tag, cls, html) {
    const d = document.createElement(tag);
    if (cls) d.className = cls;
    if (html !== undefined) d.innerHTML = html;
    return d;
  }
  function input(label, value, cls) {
    const wrap = el("div", cls || "");
    wrap.innerHTML = "<label>" + APP.esc(label) + "</label>";
    const i = document.createElement("input");
    i.type = "text";
    i.value = value || "";
    wrap.appendChild(i);
    return { wrap: wrap, input: i };
  }
  function area(label, value, rows, cls) {
    const wrap = el("div", cls || "");
    wrap.innerHTML = "<label>" + APP.esc(label) + "</label>";
    const t = document.createElement("textarea");
    t.rows = rows || 3;
    t.value = value || "";
    wrap.appendChild(t);
    return { wrap: wrap, input: t };
  }
  function setPath(obj, path, value) {
    const parts = path.split(".");
    let cur = obj;
    for (let i = 0; i < parts.length - 1; i++) {
      const key = parts[i];
      if (cur[key] === undefined || cur[key] === null) cur[key] = {};
      cur = cur[key];
    }
    cur[parts[parts.length - 1]] = value;
  }

  /* ---------------- 基本信息 ---------------- */
  function fillBasics() {
    document.querySelectorAll("[data-f]").forEach(function (node) {
      const parts = node.dataset.f.split(".");
      let v = profile;
      parts.forEach(function (p) { v = v === undefined || v === null ? undefined : v[p]; });
      node.value = v === undefined || v === null ? "" : v;
    });
    document.getElementById("basicsExtra").value = ((profile.basics && profile.basics.extra) || []).join("，");
  }
  function collectBasics() {
    document.querySelectorAll("[data-f]").forEach(function (node) {
      setPath(profile, node.dataset.f, node.value.trim());
    });
    profile.basics.extra = document.getElementById("basicsExtra").value.split(/[，,]/).map(function (s) { return s.trim(); }).filter(Boolean);
  }

  function renderLinks() {
    const box = document.getElementById("linksBox");
    box.innerHTML = "";
    const links = (profile.basics && profile.basics.links) || [];
    if (!links.length) box.innerHTML = "<div class='small muted'>暂无链接</div>";
    links.forEach(function (l, i) {
      const row = el("div", "bullet-row");
      const label = document.createElement("input");
      label.placeholder = "名称（GitHub / 博客）"; label.value = l.label || ""; label.style.maxWidth = "150px";
      const url = document.createElement("input");
      url.placeholder = "链接"; url.value = l.url || "";
      const del = el("button", "btn small danger", "删除");
      del.addEventListener("click", function () { links.splice(i, 1); renderLinks(); });
      row.append(label, url, del);
      row.addEventListener("input", function () { links[i] = { label: label.value, url: url.value }; });
      box.appendChild(row);
    });
  }

  /* ---------------- 照片（可选） ----------------
   * 上传后裁成方形并压缩成 JPEG data URL 存进 basics.photo：
   * 简历 JSON 自包含，导出时不必再去找文件；约 40KB，对库体积无压力。
   * 也支持外部图片 URL（直接在「JSON 源码」里填 basics.photo 即可）。
   */
  const PHOTO_MAX = 400;
  const PHOTO_QUALITY = 0.92;

  function renderPhoto() {
    const box = document.getElementById("photoPreview");
    if (!box) return;
    const src = (profile.basics && profile.basics.photo) || "";
    if (src) {
      box.classList.add("has-photo");
      box.style.backgroundImage = "url(\"" + src.replace(/\\/g, "%5C").replace(/"/g, "%22") + "\")";
    } else {
      box.classList.remove("has-photo");
      box.style.backgroundImage = "";
    }
  }

  function cropToSquareDataUrl(img) {
    // 方形裁剪：横向居中、纵向从顶部 12% 处起（证件照的头通常在上方）
    const side = Math.min(img.naturalWidth, img.naturalHeight);
    const sx = Math.round((img.naturalWidth - side) / 2);
    const sy = Math.round((img.naturalHeight - side) * 0.12);
    const out = Math.min(PHOTO_MAX, side);
    const canvas = document.createElement("canvas");
    canvas.width = out;
    canvas.height = out;
    const ctx = canvas.getContext("2d");
    // JPEG 无透明通道，先铺白底，避免 PNG 透明区变黑
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, out, out);
    ctx.drawImage(img, sx, sy, side, side, 0, 0, out, out);
    return canvas.toDataURL("image/jpeg", PHOTO_QUALITY);
  }

  function bindPhotoControls() {
    const preview = document.getElementById("photoPreview");
    const fileInput = document.getElementById("photoFile");
    if (!preview || !fileInput) return;

    preview.addEventListener("click", function () { fileInput.click(); });
    document.getElementById("photoUpload").addEventListener("click", function (ev) {
      ev.stopPropagation();
      fileInput.click();
    });
    document.getElementById("photoRemove").addEventListener("click", function () {
      if (!profile.basics.photo) return;
      profile.basics.photo = "";
      renderPhoto();
      APP.toast("已移除照片（记得保存）", "ok");
    });

    fileInput.addEventListener("change", function () {
      const file = fileInput.files && fileInput.files[0];
      if (!file) return;
      if (!/^image\//.test(file.type)) { APP.toast("请选择图片文件", "err"); return; }
      if (file.size > 12 * 1024 * 1024) { APP.toast("图片过大（上限 12MB）", "err"); return; }
      const reader = new FileReader();
      reader.onload = function () {
        const img = new Image();
        img.onload = function () {
          try {
            profile.basics.photo = cropToSquareDataUrl(img);
            renderPhoto();
            APP.toast("照片已就绪，保存后生效（约 " + Math.round(profile.basics.photo.length / 1024) + "KB）", "ok");
          } catch (e) {
            APP.toast("处理图片失败：" + e.message, "err");
          }
        };
        img.onerror = function () { APP.toast("无法读取该图片", "err"); };
        img.src = reader.result;
      };
      reader.onerror = function () { APP.toast("读取文件失败", "err"); };
      reader.readAsDataURL(file);
      fileInput.value = "";  // 允许重复选择同一个文件
    });
  }

  /* ---------------- 可重复经历块 ---------------- */
  const EXP_FIELDS = [
    { k: "company", l: "公司 / 组织", w: "2" },
    { k: "title", l: "职位", w: "1" },
    { k: "location", l: "城市", w: "1" },
    { k: "start", l: "开始（2022.03）", w: "1" },
    { k: "end", l: "结束（空 = 至今）", w: "1" }
  ];
  const PROJ_FIELDS = [
    { k: "company", l: "项目名称", w: "2" },
    { k: "role", l: "担任角色", w: "1" },
    { k: "link", l: "项目链接", w: "1" },
    { k: "start", l: "开始", w: "1" },
    { k: "end", l: "结束", w: "1" }
  ];
  const EDU_FIELDS = [
    { k: "company", l: "学校", w: "2" },
    { k: "title", l: "专业", w: "1" },
    { k: "degree", l: "学历", w: "1" },
    { k: "start", l: "开始", w: "1" },
    { k: "end", l: "结束", w: "1" },
    { k: "gpa", l: "GPA", w: "1" }
  ];

  function renderEntries(kind, boxId, fields) {
    const box = document.getElementById(boxId);
    box.innerHTML = "";
    const items = profile[kind] || [];
    if (!items.length) box.innerHTML = "<div class='small muted'>暂无记录</div>";
    items.forEach(function (item, idx) {
      const card = el("div", "repeat-item");
      const head = el("div", "head");
      head.innerHTML = "<span class='idx'>#" + (idx + 1) + " " + APP.esc(item.company || "") + "</span>";
      const actions = el("div", "row");
      const up = el("button", "btn small", "↑");
      const down = el("button", "btn small", "↓");
      const del = el("button", "btn small danger", "删除");
      up.addEventListener("click", function () { if (idx > 0) { items.splice(idx - 1, 0, items.splice(idx, 1)[0]); renderAll(); } });
      down.addEventListener("click", function () { if (idx < items.length - 1) { items.splice(idx + 1, 0, items.splice(idx, 1)[0]); renderAll(); } });
      del.addEventListener("click", function () { if (confirm("删除这条记录？")) { items.splice(idx, 1); renderAll(); } });
      actions.append(up, down, del);
      head.appendChild(actions);
      card.appendChild(head);

      const grid = el("div", "grid c3");
      fields.forEach(function (f) {
        const cell = input(f.l, item[f.k] || "", f.w === "2" ? "" : "");
        cell.input.addEventListener("input", function () { item[f.k] = cell.input.value; });
        grid.appendChild(cell.wrap);
      });
      card.appendChild(grid);

      const sum = area("概述（可选）", item.summary || "", 2);
      sum.input.addEventListener("input", function () { item.summary = sum.input.value; });
      card.appendChild(sum.wrap);

      const bulk = area("要点 bullet（每行一条，建议含数字）", (item.bullets || []).join("\n"), 5);
      bulk.input.addEventListener("input", function () {
        item.bullets = bulk.input.value.split("\n").map(function (s) { return s.trim(); }).filter(Boolean);
      });
      card.appendChild(bulk.wrap);

      const tags = input("技术栈 / 标签（顿号或逗号分隔）", (item.tags || []).join("、"));
      tags.input.addEventListener("input", function () {
        item.tags = tags.input.value.split(/[，,、/]+/).map(function (s) { return s.trim(); }).filter(Boolean);
      });
      card.appendChild(tags.wrap);

      if (kind === "education") {
        const courses = input("主修课程（逗号分隔）", (item.courses || []).join("，"));
        courses.input.addEventListener("input", function () {
          item.courses = courses.input.value.split(/[，,、/]+/).map(function (s) { return s.trim(); }).filter(Boolean);
        });
        card.appendChild(courses.wrap);
      }
      box.appendChild(card);
    });
  }

  /* ---------------- 技能 / 语言 / 自定义 ---------------- */
  function renderSkills() {
    const box = document.getElementById("skillBox");
    box.innerHTML = "";
    const groups = profile.skills || [];
    if (!groups.length) box.innerHTML = "<div class='small muted'>暂无技能分组</div>";
    groups.forEach(function (g, i) {
      const card = el("div", "repeat-item");
      const head = el("div", "head");
      head.innerHTML = "<span class='idx'>#" + (i + 1) + "</span>";
      const del = el("button", "btn small danger", "删除");
      del.addEventListener("click", function () { groups.splice(i, 1); renderAll(); });
      head.appendChild(del);
      card.appendChild(head);
      const name = input("分组名称（如 编程语言）", g.group || "");
      name.input.addEventListener("input", function () { g.group = name.input.value; });
      const items = input("技能项（顿号 / 逗号分隔）", (g.items || []).join("、"));
      items.input.addEventListener("input", function () {
        g.items = items.input.value.split(/[，,、/]+/).map(function (s) { return s.trim(); }).filter(Boolean);
      });
      card.append(name.wrap, items.wrap);
      box.appendChild(card);
    });
  }

  function renderCustom() {
    const box = document.getElementById("customBox");
    box.innerHTML = "";
    const blocks = profile.custom || [];
    blocks.forEach(function (b, i) {
      const card = el("div", "repeat-item");
      const head = el("div", "head");
      head.innerHTML = "<span class='idx'>#" + (i + 1) + "</span>";
      const del = el("button", "btn small danger", "删除");
      del.addEventListener("click", function () { blocks.splice(i, 1); renderAll(); });
      head.appendChild(del);
      card.appendChild(head);
      const name = input("板块标题", b.heading || "");
      name.input.addEventListener("input", function () { b.heading = name.input.value; });
      const items = area("条目（每行一条）", (b.items || []).join("\n"), 3);
      items.input.addEventListener("input", function () { b.items = items.input.value.split("\n").filter(Boolean); });
      card.append(name.wrap, items.wrap);
      box.appendChild(card);
    });
  }

  function renderAll() {
    if (!profile.basics) profile.basics = {};
    renderLinks();
    renderPhoto();
    renderEntries("experiences", "expBox", EXP_FIELDS);
    renderEntries("projects", "projBox", PROJ_FIELDS);
    renderEntries("education", "eduBox", EDU_FIELDS);
    renderSkills();
    renderCustom();
  }

  function collectAll() {
    collectBasics();
    profile.certificates = document.getElementById("certs").value.split("\n").map(function (s) { return s.trim(); }).filter(Boolean);
    profile.awards = document.getElementById("awards").value.split("\n").map(function (s) { return s.trim(); }).filter(Boolean);
    profile.languages = document.getElementById("languages").value.split("\n").map(function (s) { return s.trim(); }).filter(Boolean)
      .map(function (line) {
        const m = line.match(/^(.+?)[（(](.+?)[)）]$/);
        return m ? { name: m[1].trim(), level: m[2].trim() } : { name: line, level: "" };
      });
    return profile;
  }

  function fillTextAreas() {
    document.getElementById("certs").value = (profile.certificates || []).join("\n");
    document.getElementById("awards").value = (profile.awards || []).join("\n");
    document.getElementById("languages").value = (profile.languages || []).map(function (l) {
      return l.level ? l.name + "（" + l.level + "）" : l.name;
    }).join("\n");
    document.getElementById("jsonBox").value = JSON.stringify(profile, null, 2);
  }

  /* ---------------- 保存 ---------------- */
  async function save(silent) {
    const body = {
      title: document.getElementById("title").value.trim() || "未命名简历",
      lang: document.getElementById("lang").value,
      tags: document.getElementById("tags").value.split(/[，,]/).map(function (s) { return s.trim(); }).filter(Boolean),
      profile: collectAll()
    };
    const res = currentId
      ? await APP.api("/api/resumes/" + currentId, { method: "PUT", body: body })
      : await APP.api("/api/resumes", { method: "POST", body: body });
    if (!APP.ok(res)) return null;
    if (!silent) APP.toast("已保存", "ok");
    document.getElementById("saveHint").textContent = "已保存 " + new Date().toLocaleTimeString();
    document.getElementById("statsBox").innerHTML = statsHtml(res.data.stats);
    if (!currentId) {
      currentId = res.data.id;
      history.replaceState(null, "", "/resumes/" + currentId);
      location.reload();
    } else {
      renderVersions();
    }
    return res.data;
  }

  function statsHtml(s) {
    if (!s) return "<span class='small muted'>-</span>";
    return "<div class='kv'>" +
      "<div class='k'>完整度</div><div><div class='bar " + (s.completeness >= 75 ? "ok" : (s.completeness >= 45 ? "warn" : "danger")) +
      "'><span style='width:" + s.completeness + "%'></span></div><span class='small muted'>" + s.completeness + "%</span></div>" +
      "<div class='k'>经历</div><div>" + s.experience_count + " 段工作 · " + s.project_count + " 个项目</div>" +
      "<div class='k'>要点</div><div>" + s.bullet_count + " 条</div>" +
      "<div class='k'>技能</div><div>" + s.skill_count + " 项</div>" +
      "<div class='k'>字数</div><div>" + s.char_count + "</div>" +
      "</div>";
  }

  /* ---------------- 版本 ---------------- */
  async function renderVersions() {
    if (!currentId) return;
    const res = await APP.api("/api/resumes/" + currentId + "/versions");
    if (!res.ok) { APP.toast(res.error || "版本列表加载失败", "err"); return; }
    const box = document.getElementById("versionList");
    box.innerHTML = "<table><thead><tr><th>版本</th><th>模板</th><th>操作</th></tr></thead><tbody>" +
      res.data.map(function (v) {
        return "<tr><td>" + APP.esc(v.name) + (v.is_default ? " <span class='badge ok'>默认</span>" : "") +
          "<div class='small muted'>" + APP.esc((v.created_at || "").replace("T", " ").slice(0, 16)) + " · " + APP.esc(v.note || "") + "</div></td>" +
          "<td class='small'>" + APP.esc(v.template) + " / " + APP.esc(v.lang) + "</td>" +
          "<td class='row'>" +
          "<button class='btn small' data-load='" + v.id + "'>载入</button>" +
          "<button class='btn small' data-pdf='" + v.id + "'>PDF</button>" +
          "<button class='btn small' data-docx='" + v.id + "'>Word</button>" +
          "<button class='btn small' data-def='" + v.id + "'>设默认</button>" +
          "<button class='btn small danger' data-delv='" + v.id + "'>删除</button>" +
          "</td></tr>";
      }).join("") + "</tbody></table>";
  }

  document.getElementById("versionList").addEventListener("click", async function (ev) {
    const load = ev.target.closest("[data-load]");
    const pdf = ev.target.closest("[data-pdf]");
    const docx = ev.target.closest("[data-docx]");
    const def = ev.target.closest("[data-def]");
    const delv = ev.target.closest("[data-delv]");
    if (load) { location.href = "/resumes/" + currentId + "?version=" + load.dataset.load; return; }
    if (pdf || docx) {
      const id = (pdf || docx).dataset[pdf ? "pdf" : "docx"];
      const fmt = pdf ? "pdf" : "docx";
      APP.toast("正在生成 " + fmt.toUpperCase() + "…");
      window.open("/api/versions/" + id + "/export?fmt=" + fmt, "_blank");
      return;
    }
    if (def) {
      const res = await APP.api("/api/versions/" + def.dataset.def, { method: "PUT", body: { is_default: true } });
      if (APP.ok(res)) { APP.toast("已设为默认版本", "ok"); renderVersions(); }
      return;
    }
    if (delv) {
      if (!confirm("删除该版本？")) return;
      const res = await APP.api("/api/versions/" + delv.dataset.delv, { method: "DELETE" });
      if (APP.ok(res)) { APP.toast("已删除", "ok"); renderVersions(); }
    }
  });

  /* ---------------- 事件绑定 ---------------- */
  document.querySelectorAll("#saveBtn, #saveBtn2").forEach(function (b) {
    b.addEventListener("click", function () { save(false); });
  });
  document.getElementById("applyJson").addEventListener("click", function () {
    try {
      const data = JSON.parse(document.getElementById("jsonBox").value);
      if (!data || typeof data !== "object" || Array.isArray(data)) { APP.toast("JSON 根节点必须是对象", "err"); return; }
      Object.keys(profile).forEach(function (k) { delete profile[k]; });
      Object.assign(profile, data);
      fillAll();
      APP.toast("JSON 已应用（记得保存）", "ok");
    } catch (e) { APP.toast("JSON 解析失败：" + e.message, "err"); }
  });
  document.getElementById("fillJson").addEventListener("click", function () {
    document.getElementById("jsonBox").value = JSON.stringify(collectAll(), null, 2);
  });
  document.getElementById("addLink").addEventListener("click", function () {
    profile.basics.links = profile.basics.links || [];
    profile.basics.links.push({ label: "", url: "" });
    renderLinks();
  });
  document.getElementById("addExp").addEventListener("click", function () {
    profile.experiences = profile.experiences || [];
    profile.experiences.push({ company: "", title: "", start: "", end: "", bullets: [], tags: [] });
    renderEntries("experiences", "expBox", EXP_FIELDS);
  });
  document.getElementById("addProj").addEventListener("click", function () {
    profile.projects = profile.projects || [];
    profile.projects.push({ company: "", role: "", start: "", end: "", bullets: [], tags: [] });
    renderEntries("projects", "projBox", PROJ_FIELDS);
  });
  document.getElementById("addEdu").addEventListener("click", function () {
    profile.education = profile.education || [];
    profile.education.push({ company: "", title: "", degree: "", start: "", end: "", courses: [] });
    renderEntries("education", "eduBox", EDU_FIELDS);
  });
  document.getElementById("addSkill").addEventListener("click", function () {
    profile.skills = profile.skills || [];
    profile.skills.push({ group: "", items: [] });
    renderSkills();
  });
  document.getElementById("addCustom").addEventListener("click", function () {
    profile.custom = profile.custom || [];
    profile.custom.push({ heading: "", items: [] });
    renderCustom();
  });
  document.getElementById("analyzeBtn").addEventListener("click", async function () {
    const saved = await save(true);
    const id = currentId || (saved && saved.id);
    if (!id) { APP.toast("请先保存简历", "err"); return; }
    const jd = document.getElementById("jdBox") ? document.getElementById("jdBox").value : "";
    if (jd.trim()) sessionStorage.setItem("pendingJd", jd);
    location.href = "/analyze?resume_id=" + id;
  });

  document.getElementById("saveVersion").addEventListener("click", async function () {
    const saved = await save(true);
    const id = currentId || (saved && saved.id);
    if (!id) return;
    const body = {
      name: document.getElementById("versionName").value.trim() || ("版本 " + new Date().toLocaleString()),
      template: document.getElementById("versionTemplate").value,
      lang: document.getElementById("versionLang").value,
      profile: collectAll()
    };
    const res = await APP.api("/api/resumes/" + id + "/versions", { method: "POST", body: body });
    if (APP.ok(res)) { APP.toast("版本已保存", "ok"); renderVersions(); }
  });

  async function doExport(kind) {
    const body = {
      resume_id: currentId,
      profile: collectAll(),
      template: document.getElementById("expTemplate").value,
      lang: document.getElementById("expLang").value
    };
    if (document.getElementById("saveOnExport").checked) {
      body.save_version = true;
      body.version_name = document.getElementById("versionName").value.trim() || ("导出 " + new Date().toLocaleString());
    }
    const box = document.getElementById("expResult");
    box.innerHTML = "<div class='small muted'>正在渲染…</div>";
    const res = await APP.api("/api/export/" + kind, { method: "POST", body: body });
    if (!APP.ok(res)) { box.innerHTML = ""; return; }
    const r = res.data;
    box.innerHTML = "<div class='row'><span class='badge ok'>" + kind.toUpperCase() + " 完成</span>" +
      "<a class='btn small primary' href='" + APP.esc(r.url) + "' target='_blank'>打开 / 下载</a>" +
      "<span class='small muted'>" + APP.esc(r.display_name || "") + (r.pages ? " · " + r.pages + " 页" : "") + "</span></div>";
    if (r.version) renderVersions();
  }
  document.getElementById("expPdf").addEventListener("click", function () { doExport("pdf"); });
  document.getElementById("expDocx").addEventListener("click", function () { doExport("docx"); });

  const tailorBtn = document.getElementById("tailorBtn");
  if (tailorBtn) {
    tailorBtn.addEventListener("click", async function () {
      const jd = document.getElementById("jdBox").value.trim();
      if (!jd) { APP.toast("请先粘贴 JD", "err"); return; }
      const saved = await save(true);
      const id = currentId || (saved && saved.id);
      if (!id) { APP.toast("请先保存简历", "err"); return; }
      const box = document.getElementById("tailorResult");
      box.innerHTML = "<span class='small muted'>计算中…</span>";
      const res = await APP.api("/api/resumes/" + id + "/tailor", {
        method: "POST",
        body: { jd_text: jd, keep_ratio: Number(document.getElementById("keepRatio").value), profile: collectAll() }
      });
      if (!APP.ok(res)) { box.innerHTML = ""; return; }
      const d = res.data;
      box.innerHTML = "<div class='row'><span class='badge ok'>匹配分 " + d.match_before + " → " + d.match_after + "</span>" +
        "<span class='small muted'>要点 " + d.before.bullet_count + " → " + d.after.bullet_count + " 条</span></div>" +
        "<div class='small muted' style='margin-top:6px'>" + APP.esc(d.note) + "</div>" +
        (d.changes.length ? "<details style='margin-top:6px'><summary>查看 " + d.changes.length + " 处调整</summary><pre class='raw'>" +
          APP.esc(JSON.stringify(d.changes, null, 1)) + "</pre></details>" : "");
      if (document.getElementById("tailorApply").checked) {
        Object.keys(profile).forEach(function (k) { delete profile[k]; });
        Object.assign(profile, d.profile);
        fillAll();
        APP.toast("裁剪结果已填入编辑器，保存后生效", "ok");
      }
    });
  }

  function fillAll() {
    fillBasics();
    renderAll();
    fillTextAreas();
  }

  /* ---------------- 初始化 ---------------- */
  bindPhotoControls();
  fillAll();
  if (resume) {
    document.getElementById("statsBox").innerHTML = statsHtml(resume.stats);
    renderVersions();
  }
  const pending = sessionStorage.getItem("pendingJd");
  if (pending && document.getElementById("jdBox")) {
    document.getElementById("jdBox").value = pending;
    sessionStorage.removeItem("pendingJd");
  }
})();
