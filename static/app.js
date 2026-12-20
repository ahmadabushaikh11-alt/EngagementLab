// Live updates for the dashboard and the demo post.
(function () {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  async function post(url) {
    const r = await fetch(url, { method: "POST", headers: { Accept: "application/json" } });
    return r.json();
  }

  document.querySelectorAll("button[data-action]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (btn.dataset.confirm && !confirm(btn.dataset.confirm)) return;
      const res = await post(btn.dataset.action);
      if (!res.ok) alert(res.message);
      refresh();
    });
  });

  const pt = $("padlet-test");
  if (pt) pt.addEventListener("click", async () => {
    $("padlet-result").textContent = "جاري الاختبار...";
    const res = await post("/padlet/test");
    $("padlet-result").textContent = JSON.stringify(res, null, 2);
  });

  function set(id, v) { const el = $(id); if (el) el.textContent = v; }

  async function refresh() {
    try {
      const s = await (await fetch("/api/status")).json();
      set("state", s.state); set("s-processed", s.processed); set("s-users", s.users);
      set("s-likes", s.likes); set("s-plikes", s.planned_likes);
      set("s-comments", s.comments); set("s-pcomments", s.planned_comments);
      set("s-dups", s.duplicates_blocked); set("s-elapsed", s.elapsed_seconds ?? 0);
      set("p-likes", s.likes); set("p-comments", s.comments);
      const fill = $("bar-fill"); if (fill) fill.style.width = s.progress + "%";

      if ($("logs")) {
        const logs = await (await fetch("/api/logs?limit=40")).json();
        $("logs").innerHTML = logs.map((l) => `<li class="lv-${esc(l.level)}"><time>${esc(l.created_at)}</time> ${esc(l.message)}</li>`).join("");
      }
      if ($("p-comment-list")) {
        const cs = await (await fetch("/api/comments?limit=30")).json();
        $("p-comment-list").innerHTML = cs.map((c) => `<li><b>${esc(c.name)}</b><p>${esc(c.text)}</p></li>`).join("");
      }
    } catch (e) { /* server restarting; try again next tick */ }
  }

  if ($("state") || $("post")) setInterval(refresh, 1500);
})();
