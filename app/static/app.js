/* 前端通用工具：API 调用、提示、任务抽屉、WebSocket 进度。无第三方依赖。 */
(function () {
  "use strict";

  async function api(path, options) {
    const opts = Object.assign({ headers: {} }, options || {});
    if (opts.body !== undefined && !(opts.body instanceof FormData)) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }
    let resp;
    try {
      resp = await fetch(path, opts);
    } catch (e) {
      return { ok: false, error: "网络错误：" + (e && e.message ? e.message : String(e)) };
    }
    let data = null;
    let text = "";
    try {
      text = await resp.text();
    } catch (e) {
      return { ok: false, error: "网络错误：" + (e && e.message ? e.message : String(e)) };
    }
    try { data = text ? JSON.parse(text) : null; } catch (e) { data = { ok: false, error: text || "响应解析失败" }; }
    if (!resp.ok && data && data.ok === undefined) data.ok = false;
    if (!data) data = { ok: false, error: "空响应" };
    return data;
  }

  function toast(message, kind) {
    let wrap = document.querySelector(".toast-wrap");
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.className = "toast-wrap";
      document.body.appendChild(wrap);
    }
    const el = document.createElement("div");
    el.className = "toast " + (kind || "");
    el.textContent = message;
    wrap.appendChild(el);
    setTimeout(function () { el.remove(); }, kind === "err" ? 7000 : 3200);
  }

  function ok(res, fallback) {
    if (res && res.ok) return true;
    toast((res && res.error) || fallback || "操作失败", "err");
    return false;
  }

  function esc(s) {
    return String(s === undefined || s === null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function scoreClass(v) {
    if (v >= 75) return "score-good";
    if (v >= 50) return "score-mid";
    return "score-bad";
  }

  function fmtTime(iso) {
    if (!iso) return "";
    return String(iso).replace("T", " ").slice(0, 16);
  }

  /* ---------------- 任务抽屉 + WebSocket ---------------- */
  const TaskCenter = {
    tasks: {},
    socket: null,
    backoff: 1000,
    init: function () {
      const fab = document.createElement("button");
      fab.className = "btn task-fab";
      fab.id = "taskFab";
      fab.innerHTML = "任务 <span class='badge ghost' id='taskCount'>0</span>";
      document.body.appendChild(fab);

      const drawer = document.createElement("div");
      drawer.className = "task-drawer";
      drawer.id = "taskDrawer";
      drawer.innerHTML =
        "<header><strong>后台任务</strong><button class='btn small ghost' id='taskClose'>关闭</button></header>" +
        "<div class='body' id='taskBody'><div class='empty'>暂无任务。导入 PDF、导出 PDF/Word 时会在这里显示进度。</div></div>";
      document.body.appendChild(drawer);

      fab.addEventListener("click", function () { drawer.classList.toggle("open"); });
      document.getElementById("taskClose").addEventListener("click", function () { drawer.classList.remove("open"); });
      this.connect();
    },
    connect: function () {
      const self = this;
      const proto = location.protocol === "https:" ? "wss:" : "ws:";
      try {
        this.socket = new WebSocket(proto + "//" + location.host + "/ws");
      } catch (e) {
        // 同步构造失败（如协议不支持）也要走退避重连，不能静默断掉
        setTimeout(function () { self.connect(); }, self.backoff);
        self.backoff = Math.min(self.backoff * 2, 30000);
        return;
      }
      this.socket.onmessage = function (ev) {
        let msg = null;
        try { msg = JSON.parse(ev.data); } catch (e) { return; }
        if (msg.type === "snapshot" && Array.isArray(msg.tasks)) {
          msg.tasks.forEach(function (t) { self.tasks[t.id] = t; });
          self.render();
        } else if (msg.task) {
          self.tasks[msg.task.id] = msg.task;
          self.render();
          if (msg.type === "task.done") {
            toast("任务完成：" + (msg.task.message || msg.task.kind), "ok");
            document.dispatchEvent(new CustomEvent("task:done", { detail: msg.task }));
          }
          if (msg.type === "task.failed") {
            toast("任务失败：" + (msg.task.error || msg.task.kind), "err");
            document.dispatchEvent(new CustomEvent("task:failed", { detail: msg.task }));
          }
        }
      };
      this.socket.onopen = function () { self.backoff = 1000; };
      this.socket.onclose = function () {
        setTimeout(function () { self.connect(); }, self.backoff);
        self.backoff = Math.min(self.backoff * 2, 30000);
      };
    },
    render: function () {
      const body = document.getElementById("taskBody");
      const count = document.getElementById("taskCount");
      if (!body) return;
      const list = Object.values(this.tasks).sort(function (a, b) {
        return String(b.created_at || "").localeCompare(String(a.created_at || ""));
      });
      const running = list.filter(function (t) { return t.status === "running" || t.status === "queued"; }).length;
      if (count) count.textContent = String(running);
      if (!list.length) { body.innerHTML = "<div class='empty'>暂无任务。</div>"; return; }
      body.innerHTML = list.map(function (t) {
        const badge = t.status === "done" ? "ok" : (t.status === "failed" ? "danger" : "warn");
        const label = { queued: "排队", running: "进行中", done: "完成", failed: "失败" }[t.status] || t.status;
        return "<div class='task-item'>" +
          "<div class='t'>" + esc(t.message || t.kind) + " <span class='badge " + badge + "'>" + label + "</span></div>" +
          "<div class='bar'><span style='width:" + Math.max(2, Number(t.progress || 0)) + "%'></span></div>" +
          "<div class='s'>" + fmtTime(t.updated_at) + (t.error ? " · " + esc(t.error) : "") + "</div>" +
          "</div>";
      }).join("");
    }
  };

  function tabs(root) {
    (root || document).querySelectorAll(".tabs").forEach(function (bar) {
      bar.addEventListener("click", function (ev) {
        const btn = ev.target.closest("button[data-tab]");
        if (!btn) return;
        const scope = bar.parentElement;
        bar.querySelectorAll("button").forEach(function (b) { b.classList.toggle("active", b === btn); });
        scope.querySelectorAll(":scope > .tab-panel").forEach(function (p) {
          p.classList.toggle("active", p.id === btn.dataset.tab);
        });
      });
    });
  }

  /* ---------------- 导航：可展开列 + 收起图标列 + 窄屏抽屉 ---------------- */
  const Nav = {
    LS_COLLAPSED: "resume_nav_collapsed",
    LS_GROUPS: "resume_nav_groups",
    layout: null,
    sidebar: null,
    scrim: null,

    init: function () {
      this.layout = document.getElementById("layout");
      this.sidebar = document.getElementById("sidebar");
      this.scrim = document.getElementById("scrim");
      if (!this.layout || !this.sidebar) return;
      this.restoreCollapsed();
      this.restoreGroups();
      this.autoOpenActive();
      this.bindGroups();
      this.bindCollapse();
      this.bindDrawer();
      this.bindHotkey();
    },

    readJSON: function (key) {
      try { return JSON.parse(localStorage.getItem(key) || "null"); } catch (e) { return null; }
    },
    write: function (key, value) {
      try { localStorage.setItem(key, typeof value === "string" ? value : JSON.stringify(value)); } catch (e) {}
    },
    groups: function () {
      return Array.prototype.slice.call(this.sidebar.querySelectorAll(".nav-group"));
    },
    saveGroups: function () {
      const state = {};
      this.groups().forEach(function (g) { state[g.dataset.navGroup] = g.dataset.open === "1"; });
      this.write(this.LS_GROUPS, state);
    },

    /* 整栏收起为图标列（窄屏下由 CSS 覆盖，不影响抽屉） */
    restoreCollapsed: function () {
      if (localStorage.getItem(this.LS_COLLAPSED) === "1") this.layout.classList.add("nav-collapsed");
      this.syncCollapseLabel();
    },
    setCollapsed: function (collapsed) {
      this.layout.classList.toggle("nav-collapsed", collapsed);
      this.write(this.LS_COLLAPSED, collapsed ? "1" : "0");
      this.syncCollapseLabel();
    },
    syncCollapseLabel: function () {
      const btn = document.getElementById("navCollapse");
      const collapsed = this.layout.classList.contains("nav-collapsed");
      if (btn) {
        btn.setAttribute("aria-label", collapsed ? "展开导航栏" : "收起导航栏");
        btn.title = "收起 / 展开导航栏（快捷键 [ ）";
      }
      const hint = document.getElementById("navHint");
      if (hint) hint.innerHTML = collapsed ? "按 <kbd>[</kbd> 展开导航" : "按 <kbd>[</kbd> 收起导航";
    },
    bindCollapse: function () {
      const btn = document.getElementById("navCollapse");
      if (!btn) return;
      const self = this;
      btn.addEventListener("click", function () {
        self.setCollapsed(!self.layout.classList.contains("nav-collapsed"));
      });
    },

    restoreGroups: function () {
      const saved = this.readJSON(this.LS_GROUPS);
      if (!saved || typeof saved !== "object") return;
      this.groups().forEach(function (group) {
        const key = group.dataset.navGroup;
        if (key in saved) group.dataset.open = saved[key] ? "1" : "0";
        const toggle = group.querySelector(".nav-group-toggle");
        if (toggle) toggle.setAttribute("aria-expanded", group.dataset.open === "1" ? "true" : "false");
      });
    },
    bindGroups: function () {
      const self = this;
      this.groups().forEach(function (group) {
        const toggle = group.querySelector(".nav-group-toggle");
        if (!toggle) return;
        toggle.addEventListener("click", function () {
          const open = group.dataset.open !== "1";
          group.dataset.open = open ? "1" : "0";
          toggle.setAttribute("aria-expanded", open ? "true" : "false");
          self.saveGroups();
        });
      });
    },
    /* 当前页所在分组始终展开——否则会出现"页面高亮了但被折叠看不见" */
    autoOpenActive: function () {
      const active = this.sidebar.querySelector(".nav-children a.active");
      if (!active) return;
      const group = active.closest(".nav-group");
      if (group) {
        group.dataset.open = "1";
        const toggle = group.querySelector(".nav-group-toggle");
        if (toggle) toggle.setAttribute("aria-expanded", "true");
        this.saveGroups();
      }
      try { active.scrollIntoView({ block: "nearest" }); } catch (e) {}
    },

    /* 窄屏抽屉 */
    bindDrawer: function () {
      const self = this;
      const btn = document.getElementById("navToggle");
      if (!btn) return;
      const setOpen = function (on) {
        self.sidebar.classList.toggle("open", on);
        if (self.scrim) {
          self.scrim.classList.toggle("open", on);
          self.scrim.hidden = !on;
        }
        btn.setAttribute("aria-expanded", on ? "true" : "false");
      };
      btn.addEventListener("click", function () { setOpen(!self.sidebar.classList.contains("open")); });
      if (this.scrim) this.scrim.addEventListener("click", function () { setOpen(false); });
      this.sidebar.addEventListener("click", function (ev) {
        if (ev.target.closest(".nav-children a") && window.matchMedia("(max-width: 1080px)").matches) setOpen(false);
      });
      document.addEventListener("keydown", function (ev) {
        if (ev.key === "Escape") setOpen(false);
      });
    },

    /* 快捷键：[ 收起/展开导航，/ 聚焦搜索框 */
    bindHotkey: function () {
      const self = this;
      document.addEventListener("keydown", function (ev) {
        const tag = (ev.target && ev.target.tagName) || "";
        if (/INPUT|TEXTAREA|SELECT/.test(tag) || (ev.target && ev.target.isContentEditable)) return;
        if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
        if (ev.key === "[") {
          ev.preventDefault();
          self.setCollapsed(!self.layout.classList.contains("nav-collapsed"));
        } else if (ev.key === "/") {
          const box = document.querySelector("input[type=search], #q, #jd");
          if (box) { ev.preventDefault(); box.focus(); }
        }
      });
    }
  };

  window.APP = { api: api, toast: toast, ok: ok, esc: esc, scoreClass: scoreClass, fmtTime: fmtTime, tasks: TaskCenter, tabs: tabs, nav: Nav };

  document.addEventListener("DOMContentLoaded", function () {
    TaskCenter.init();
    tabs(document);
    Nav.init();
  });
})();
