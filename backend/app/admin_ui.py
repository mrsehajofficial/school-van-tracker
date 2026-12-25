"""Self-contained HTML Admin Panel for managing School Vans (number plates), members & invite codes."""

ADMIN_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>School Van Tracker — Admin Panel</title>
  <style>
    :root {
      --bg: #f6f7f9;
      --card: #ffffff;
      --primary: #d97706;
      --primary-hover: #b45309;
      --danger: #dc2626;
      --text: #111827;
      --muted: #6b7280;
      --border: #e5e7eb;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      padding: 20px;
    }
    .container { max-width: 1020px; margin: 0 auto; }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 18px;
      margin-bottom: 16px;
      box-shadow: 0 1px 2px rgba(0,0,0,0.04);
    }
    h1 { margin: 0 0 6px; font-size: 22px; }
    h2 { margin: 0 0 12px; font-size: 16px; }
    .muted { color: var(--muted); font-size: 13px; }
    .row { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; }
    .field { display: flex; flex-direction: column; gap: 4px; flex: 1; min-width: 150px; }
    label { font-size: 12px; font-weight: 600; color: var(--muted); }
    input, select {
      padding: 9px 11px;
      border: 1px solid var(--border);
      border-radius: 8px;
      font-size: 14px;
      background: #fff;
    }
    button {
      padding: 10px 14px;
      border: none;
      border-radius: 8px;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      background: var(--primary);
      color: #fff;
    }
    button:hover { background: var(--primary-hover); }
    button.secondary { background: #e5e7eb; color: #111827; }
    button.danger { background: var(--danger); }
    button.small { padding: 5px 9px; font-size: 12px; }
    .badge {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
    }
    .badge.teacher { background: #dbeafe; color: #1e40af; }
    .badge.driver { background: #dcfce7; color: #166534; }
    .badge.live { background: #dcfce7; color: #166534; }
    .badge.idle { background: #f3f4f6; color: #6b7280; }
    .plate {
      font-family: ui-monospace, monospace;
      background: #fef9c3;
      border: 1px solid #facc15;
      color: #111827;
      padding: 2px 8px;
      border-radius: 6px;
      font-weight: 700;
      letter-spacing: 0.5px;
    }
    .code-pill {
      font-family: ui-monospace, monospace;
      background: #fef3c7;
      color: #92400e;
      padding: 3px 8px;
      border-radius: 6px;
      font-weight: 700;
      letter-spacing: 0.5px;
    }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--border); }
    th { color: var(--muted); font-weight: 600; }
    .notice {
      padding: 10px 12px;
      border-radius: 8px;
      margin-bottom: 12px;
      font-size: 13px;
      background: #fef3c7;
      color: #92400e;
      display: none;
    }
    .notice.error { background: #fee2e2; color: #991b1b; }
    .notice.ok { background: #dcfce7; color: #166534; }
    .header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; }
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div>
        <h1>School Van Tracker — Admin Panel</h1>
        <div class="muted">Manage van number plates, see who is driving each van live, and register teachers.</div>
      </div>
      <div id="authActions" style="display:none; gap:8px;">
        <button class="secondary small" onclick="refreshAll()">Refresh</button>
        <button class="secondary small" onclick="logout()">Sign Out</button>
      </div>
    </div>

    <div id="notice" class="notice"></div>

    <div id="loginCard" class="card">
      <h2>Admin Sign In</h2>
      <div class="row">
        <div class="field" style="max-width:260px;">
          <label for="adminPin">Admin PIN</label>
          <input id="adminPin" type="password" placeholder="Enter Admin PIN (default: admin1234)" />
        </div>
        <button onclick="login()">Sign In</button>
      </div>
    </div>

    <div id="panel" style="display:none;">
      <div class="card">
        <h2>Vans (Number Plates)</h2>
        <div class="row" style="margin-bottom:14px;">
          <div class="field" style="max-width:240px;">
            <label for="vPlate">Number Plate</label>
            <input id="vPlate" type="text" placeholder="e.g. DL 01 AB 1234" />
          </div>
          <div class="field" style="max-width:160px;">
            <label for="vPin">Driver PIN (optional)</label>
            <input id="vPin" type="text" placeholder="Default: 1234" />
          </div>
          <button onclick="addVan()">Add Van</button>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Number Plate</th>
                <th>Code</th>
                <th>Status</th>
                <th>Current Driver</th>
                <th>Teachers (Boarded / Total)</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody id="vansBody">
              <tr><td colspan="6" class="muted">Loading vans...</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <h2>Register New Teacher</h2>
        <div class="row">
          <div class="field">
            <label for="tName">Teacher Name</label>
            <input id="tName" type="text" placeholder="e.g. Ms. Priya" />
          </div>
          <div class="field" style="max-width:200px;">
            <label for="tVan">Assigned Van Plate</label>
            <select id="tVan"></select>
          </div>
          <div class="field">
            <label for="tLabel">Stop Landmark (optional)</label>
            <input id="tLabel" type="text" placeholder="e.g. Main Gate" />
          </div>
          <div class="field" style="max-width:110px;">
            <label for="tAlert">Alert (min)</label>
            <input id="tAlert" type="number" value="10" min="1" max="60" />
          </div>
          <button onclick="addTeacher()">Add Teacher</button>
        </div>
      </div>

      <div class="card">
        <div class="header" style="margin-bottom:8px;">
          <h2 style="margin:0;">Registered Members</h2>
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            <button class="secondary small" onclick="clearTrips()">Clear Trips</button>
            <button class="danger small" onclick="clearAll()">Clear All Members & Trips</button>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Role</th>
                <th>Van Plate</th>
                <th>Invite Code</th>
                <th>Last IP</th>
                <th>Saved Stop</th>
                <th>Last Seen</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody id="membersBody">
              <tr><td colspan="8" class="muted">No members yet.</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>

  <script>
    const PIN_KEY = "van_admin_pin";
    const $ = (id) => document.getElementById(id);

    function showNotice(msg, kind = "ok") {
      const el = $("notice");
      el.textContent = msg;
      el.className = "notice " + kind;
      el.style.display = "block";
      setTimeout(() => { el.style.display = "none"; }, 6000);
    }

    function getPin() { return sessionStorage.getItem(PIN_KEY) || ""; }

    async function api(path, opts = {}) {
      const headers = Object.assign({ "X-Admin-Pin": getPin(), "Content-Type": "application/json" }, opts.headers || {});
      const resp = await fetch(path, { ...opts, headers });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.detail || "Request failed (" + resp.status + ")");
      return data;
    }

    function fmtTime(ts) {
      if (!ts) return "—";
      return new Date(ts * 1000).toLocaleString();
    }

    function escapeHtml(s) {
      return String(s).replace(/[&<>"']/g, (c) => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
    }

    async function login() {
      const pin = $("adminPin").value.trim();
      if (!pin) return showNotice("Enter the Admin PIN.", "error");
      sessionStorage.setItem(PIN_KEY, pin);
      try {
        await refreshAll();
        $("loginCard").style.display = "none";
        $("panel").style.display = "block";
        $("authActions").style.display = "flex";
      } catch (e) {
        sessionStorage.removeItem(PIN_KEY);
        showNotice(e.message, "error");
      }
    }

    function logout() {
      sessionStorage.removeItem(PIN_KEY);
      $("loginCard").style.display = "block";
      $("panel").style.display = "none";
      $("authActions").style.display = "none";
      $("adminPin").value = "";
    }

    async function refreshAll() {
      await Promise.all([refreshVans(), refreshMembers()]);
    }

    async function refreshVans() {
      const vans = await api("/api/admin/vans");
      const tbody = $("vansBody");
      const select = $("tVan");
      const prev = select.value;

      if (!vans.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="muted">No vans added yet.</td></tr>';
        select.innerHTML = "";
        return;
      }

      tbody.innerHTML = vans.map(v => `
        <tr>
          <td><span class="plate">${escapeHtml(v.name)}</span></td>
          <td><code>${escapeHtml(v.code)}</code></td>
          <td><span class="badge ${v.is_active ? "live" : "idle"}">${v.is_active ? "Live" : "Parked"}</span></td>
          <td>${v.is_active ? `<strong>${escapeHtml(v.active_driver_name || "Driver")}</strong>` : "—"}</td>
          <td>${v.boarded_count} / ${v.teacher_count}</td>
          <td><button class="danger small" onclick="deleteVan(${v.id}, '${escapeHtml(v.name)}')">Remove</button></td>
        </tr>
      `).join("");

      select.innerHTML = vans.map(v =>
        `<option value="${escapeHtml(v.code)}">${escapeHtml(v.name)}</option>`
      ).join("");
      if (prev && vans.some(v => v.code === prev)) select.value = prev;
    }

    async function refreshMembers() {
      const rows = await api("/api/admin/members");
      const tbody = $("membersBody");
      if (!rows.length) {
        tbody.innerHTML = '<tr><td colspan="8" class="muted">No members registered yet.</td></tr>';
        return;
      }
      tbody.innerHTML = rows.map(r => {
        const stop = (r.stop_lat != null && r.stop_lng != null)
          ? `${Number(r.stop_lat).toFixed(4)}, ${Number(r.stop_lng).toFixed(4)}${r.stop_label ? " (" + escapeHtml(r.stop_label) + ")" : ""}`
          : "Not set";
        const code = r.invite_code ? `<span class="code-pill">${escapeHtml(r.invite_code)}</span>` : "—";
        return `
          <tr>
            <td><strong>${escapeHtml(r.name)}</strong></td>
            <td><span class="badge ${r.role}">${r.role}</span></td>
            <td><span class="plate">${escapeHtml(r.van_code || "—")}</span></td>
            <td>${code}</td>
            <td><code>${escapeHtml(r.last_ip || "—")}</code></td>
            <td>${stop}</td>
            <td>${fmtTime(r.last_heartbeat_at)}</td>
            <td><button class="danger small" onclick="deleteMember('${r.id}', '${escapeHtml(r.name)}')">Remove</button></td>
          </tr>
        `;
      }).join("");
    }

    async function addVan() {
      const plate_number = $("vPlate").value.trim();
      const driver_pin = $("vPin").value.trim() || null;
      if (!plate_number) return showNotice("Enter the van number plate.", "error");
      try {
        const res = await api("/api/admin/vans", {
          method: "POST",
          body: JSON.stringify({ plate_number, driver_pin }),
        });
        $("vPlate").value = "";
        $("vPin").value = "";
        showNotice(`Van "${res.name}" saved (code: ${res.code}).`, "ok");
        await refreshVans();
      } catch (e) {
        showNotice(e.message, "error");
      }
    }

    async function deleteVan(id, name) {
      if (!confirm(`Remove van "${name}"?`)) return;
      try {
        await api("/api/admin/vans/" + id, { method: "DELETE" });
        showNotice(`Removed van "${name}".`, "ok");
        await refreshAll();
      } catch (e) {
        showNotice(e.message, "error");
      }
    }

    async function addTeacher() {
      const name = $("tName").value.trim();
      const van_code = $("tVan").value || "SCHOOL1";
      const stop_label = $("tLabel").value.trim() || null;
      const alert_minutes = parseInt($("tAlert").value, 10) || 10;
      if (!name) return showNotice("Enter the teacher's name.", "error");
      try {
        const res = await api("/api/admin/teachers", {
          method: "POST",
          body: JSON.stringify({ name, van_code, stop_label, alert_minutes }),
        });
        $("tName").value = "";
        $("tLabel").value = "";
        showNotice(`Teacher "${res.name}" ready! Share Invite Code: ${res.invite_code}`, "ok");
        await refreshAll();
      } catch (e) {
        showNotice(e.message, "error");
      }
    }

    async function deleteMember(id, name) {
      if (!confirm(`Remove "${name}"?`)) return;
      try {
        await api("/api/admin/members/" + encodeURIComponent(id), { method: "DELETE" });
        showNotice(`Removed "${name}".`, "ok");
        await refreshAll();
      } catch (e) {
        showNotice(e.message, "error");
      }
    }

    async function clearTrips() {
      if (!confirm("Clear all trips, ETAs, alerts, and events?")) return;
      try {
        await api("/api/admin/clear-trips", { method: "POST" });
        showNotice("All trips cleared.", "ok");
        await refreshVans();
      } catch (e) {
        showNotice(e.message, "error");
      }
    }

    async function clearAll() {
      if (!confirm("Delete ALL members and ALL trips from the database?")) return;
      try {
        await api("/api/admin/clear-all", { method: "POST" });
        showNotice("Backend cleared. Vans kept.", "ok");
        await refreshAll();
      } catch (e) {
        showNotice(e.message, "error");
      }
    }

    if (getPin()) {
      login().catch(() => {});
    }
  </script>
</body>
</html>
"""
