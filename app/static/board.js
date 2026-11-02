/* 投递看板：拖拽改状态（3.3）+ 新建/编辑记录（3.2）。 */
(function () {
  "use strict";
  const board = document.getElementById("board");
  let dragged = null;

  board.addEventListener("dragstart", function (ev) {
    const item = ev.target.closest(".card-item");
    if (!item) return;
    dragged = item;
    item.classList.add("dragging");
    ev.dataTransfer.setData("text/plain", item.dataset.id);
  });
  board.addEventListener("dragend", function (ev) {
    if (dragged) dragged.classList.remove("dragging");
    dragged = null;
    document.querySelectorAll(".col.over").forEach(function (c) { c.classList.remove("over"); });
  });
  board.addEventListener("dragover", function (ev) {
    const col = ev.target.closest(".col");
    if (!col || !dragged) return;
    ev.preventDefault();
    document.querySelectorAll(".col.over").forEach(function (c) { if (c !== col) c.classList.remove("over"); });
    col.classList.add("over");
  });
  board.addEventListener("drop", async function (ev) {
    const col = ev.target.closest(".col");
    if (!col || !dragged) return;
    ev.preventDefault();
    col.classList.remove("over");
    const status = col.dataset.status;
    const id = dragged.dataset.id;
    const res = await APP.api("/api/applications/" + id, { method: "PUT", body: { status: status } });
    if (!APP.ok(res)) return;
    APP.toast("状态已更新", "ok");
    location.reload();
  });

  /* ---------------- 表单 ---------------- */
  const formCard = document.getElementById("formCard");
  const fResume = document.getElementById("f_resume");
  const fVersion = document.getElementById("f_version");

  async function loadVersions() {
    fVersion.innerHTML = "<option value=''>-</option>";
    if (!fResume.value) return;
    const res = await APP.api("/api/resumes/" + fResume.value + "/versions");
    if (!res.ok) { APP.toast(res.error || "版本列表加载失败", "err"); return; }
    res.data.forEach(function (v) {
      const o = document.createElement("option");
      o.value = v.id;
      o.textContent = v.name + (v.is_default ? "（默认）" : "");
      fVersion.appendChild(o);
    });
  }
  fResume.addEventListener("change", loadVersions);

  function showForm(data) {
    formCard.style.display = "";
    document.getElementById("formTitle").textContent = data && data.id ? "编辑投递记录 #" + data.id : "新建投递记录";
    document.getElementById("appId").value = data && data.id ? data.id : "";
    const set = function (key, val) { const n = document.getElementById("f_" + key); if (n) n.value = val === undefined || val === null ? "" : val; };
    ["company", "role", "status", "city", "salary", "channel", "contact", "note", "next_action"].forEach(function (k) {
      set(k, data ? data[k] : (k === "status" ? "todo" : ""));
    });
    if (data) {
      set("next_at", data.next_action_at || "");
      document.getElementById("f_jd").value = data.jd_id || "";
      if (data.resume_id) { fResume.value = data.resume_id; }
      loadVersions().then(function () { if (data.version_id) fVersion.value = data.version_id; });
    }
    formCard.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  document.getElementById("newAppBtn").addEventListener("click", function () { showForm(null); });
  document.getElementById("cancelForm").addEventListener("click", function () { formCard.style.display = "none"; });

  document.querySelectorAll("[data-edit]").forEach(function (link) {
    link.addEventListener("click", async function (ev) {
      ev.preventDefault();
      const res = await APP.api("/api/applications/" + link.dataset.edit);
      if (APP.ok(res)) showForm(res.data);
    });
  });

  document.getElementById("saveForm").addEventListener("click", async function () {
    const id = document.getElementById("appId").value;
    const body = {
      company: document.getElementById("f_company").value.trim(),
      role: document.getElementById("f_role").value.trim(),
      status: document.getElementById("f_status").value,
      city: document.getElementById("f_city").value.trim(),
      salary: document.getElementById("f_salary").value.trim(),
      channel: document.getElementById("f_channel").value.trim(),
      contact: document.getElementById("f_contact").value.trim(),
      note: document.getElementById("f_note").value.trim(),
      next_action: document.getElementById("f_next").value.trim(),
      next_action_at: document.getElementById("f_next_at").value || null,
      resume_id: fResume.value ? Number(fResume.value) : null,
      version_id: fVersion.value ? Number(fVersion.value) : null,
      jd_id: document.getElementById("f_jd").value ? Number(document.getElementById("f_jd").value) : null,
      auto_match: document.getElementById("f_automatch").checked
    };
    if (!body.company && !body.role) { APP.toast("公司与岗位至少填一个", "err"); return; }
    const res = id
      ? await APP.api("/api/applications/" + id, { method: "PUT", body: body })
      : await APP.api("/api/applications", { method: "POST", body: body });
    if (!APP.ok(res)) return;
    APP.toast("已保存", "ok");
    location.reload();
  });

  /* 从诊断页跳转过来时预填 */
  const q = window.__QUERY__ || {};
  if (q.company || q.role) {
    showForm(null);
    document.getElementById("f_company").value = q.company || "";
    document.getElementById("f_role").value = q.role || "";
    if (q.resume_id) { fResume.value = q.resume_id; loadVersions(); }
    // 关联岗位库 JD 后，后端会在创建记录时自动快照 JD 原文
    if (q.jd_id) document.getElementById("f_jd").value = q.jd_id;
    if (q.score) document.getElementById("f_note").value = "来自诊断页，匹配分 " + q.score;
  }

  document.getElementById("reload").addEventListener("click", function () { location.href = "/board?q=" + encodeURIComponent(document.getElementById("q").value); });
  document.getElementById("q").addEventListener("keydown", function (e) { if (e.key === "Enter") location.href = "/board?q=" + encodeURIComponent(document.getElementById("q").value); });
})();
</script>
{% endblock %}
