(() => {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pretty = (k) => String(k ?? "").replace(/_/g, " ");
  let token = sessionStorage.getItem("saathi_admin") || "";
  let tab = "overview";
  let states = {};
  const STATUSES = ["interested", "counselled", "enrolled", "in_training", "completed", "dropped", "placed", "self_employed"];
  const KINDS = ["training_partner", "employer", "financial_consultant", "field_coordinator", "department"];

  async function api(path, opts = {}) {
    const res = await fetch(path, { ...opts, headers: { "Content-Type": "application/json", "X-Admin-Token": token, ...(opts.headers || {}) } });
    if (res.status === 401) { logout(); throw new Error("unauthorised"); }
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.status);
    return res.json();
  }
  const stateQ = () => ($("stateFilter").value ? `state=${encodeURIComponent($("stateFilter").value)}` : "");

  function bars(entries, total) {
    const max = Math.max(1, ...entries.map((e) => e[1]));
    return entries.map(([k, v]) => `<div class="bar"><span class="lbl" title="${esc(k)}">${esc(pretty(k))}</span>
      <span class="track"><span class="fill" style="width:${(100 * v) / max}%;display:block"></span></span><span>${v}</span></div>`).join("") || "<p class='meta'>No data yet</p>";
  }
  const sorted = (o) => Object.entries(o || {}).sort((a, b) => b[1] - a[1]);

  async function overview() {
    const s = await api(`/api/admin/stats?${stateQ()}`);
    const kpi = (v, l) => `<div class="kpi"><b>${v}</b><span>${l}</span></div>`;
    $("view").innerHTML = `
      <div class="kpis">
        ${kpi(s.beneficiaries, "Beneficiaries profiled")}
        ${kpi(s.sessions.completion_rate + "%", "Interview completion")}
        ${kpi(s.placement_rate + "%", "Placement / self-employment")}
        ${s.benchmark && s.benchmark.rate ? kpi(Math.round(s.benchmark.rate) + "%", `PMKVY benchmark: ${esc(s.benchmark.name)} ${esc(s.benchmark.years || "")} (data.gov.in)`) : ""}
        ${kpi(s.dropout_rate + "%", "Training dropout")}
        ${kpi("₹" + s.avg_monthly_income_after.toLocaleString("en-IN"), "Avg income after placement")}
        ${kpi(s.with_constraint, "With physical constraints")}
        ${kpi(s.followups.due, "Follow-ups due")}
        ${kpi(s.followups.needs_attention, "Need coordinator help")}
        ${kpi(s.open_jobs, "Open local jobs")}
      </div>
      <div class="grid2">
        <div class="card"><h3>Pipeline</h3>${bars(STATUSES.map((k) => [k, s.funnel[k] || 0]))}</div>
        <div class="card"><h3>Top recommended courses</h3>${bars(s.top_recommended_courses)}</div>
        <div class="card"><h3>Aspirations (interests)</h3>${bars(s.top_interests)}</div>
        <div class="card"><h3>Traditional occupations</h3>${bars(sorted(s.by_family_occupation))}</div>
        <div class="card"><h3>Education</h3>${bars(sorted(s.by_education))}</div>
        <div class="card"><h3>Channel</h3>${bars(sorted(s.sessions.by_channel))}</div>
        <div class="card"><h3>By state</h3>${bars(sorted(s.by_state).map(([k, v]) => [states[k] || k, v]))}</div>
        <div class="card"><h3>Self vs wage employment</h3>${bars(sorted(s.by_work_pref))}</div>
      </div>`;
  }

  async function beneficiaries(q = "") {
    const d = await api(`/api/admin/beneficiaries?limit=200&${stateQ()}&q=${encodeURIComponent(q)}`);
    $("view").innerHTML = `
      <div class="toolbar"><input id="search" placeholder="Search name / phone / id" value="${esc(q)}"><span class="meta">${d.total} records</span></div>
      <div class="tablewrap"><table><thead><tr><th>Name</th><th>Age</th><th>Gender</th><th>State / district</th><th>Education</th><th>Family occupation</th><th>Top course</th><th>Channel</th></tr></thead>
      <tbody>${d.items.map((b) => `<tr class="click" data-id="${esc(b.id)}"><td>${esc(b.name || "-")}</td><td>${esc(b.age)}</td><td>${esc(b.gender)}</td>
        <td>${esc(states[b.state] || b.state)}<br><span class="meta">${esc(b.district || "")}</span></td><td>${esc(pretty(b.education))}</td>
        <td>${esc(pretty(b.family_occupation))}</td><td>${esc(b.top_course || "-")}</td><td>${esc(b.channel)}</td></tr>`).join("")}</tbody></table></div>`;
    $("search").addEventListener("change", (e) => beneficiaries(e.target.value));
    document.querySelectorAll("tr[data-id]").forEach((tr) => tr.addEventListener("click", () => detail(tr.dataset.id)));
  }

  async function detail(id) {
    const d = await api(`/api/admin/beneficiaries/${id}`);
    const b = d.beneficiary;
    $("detailBody").innerHTML = `
      <h3>${esc(b.name || "Beneficiary")} <span class="meta">#${esc(b.id)}</span></h3>
      <p class="meta">${esc(b.phone || "")} · ${esc(b.age)} yrs · ${esc(b.gender)} · ${esc(states[b.state] || b.state)} / ${esc(b.district || "-")} · lang ${esc(b.lang)}</p>
      <p>Education: <b>${esc(pretty(b.education))}</b> · Family: <b>${esc(pretty(b.family_occupation))}</b> · Now: <b>${esc(pretty(b.current_work))}</b><br>
      Interests: <b>${esc((b.interests || []).map(pretty).join(", "))}</b> · Mobility: <b>${esc(pretty(b.mobility))}</b> · Constraint: <b>${esc(pretty(b.constraint))}</b> · Prefers: <b>${esc(pretty(b.work_pref))}</b></p>
      <h4>Recommendations</h4>
      <ol>${d.recommendations.map((r) => `<li><b>${esc(r.title)}</b> (${esc(r.qp_code)}, NSQF ${r.nsqf_level}) - ${r.score}%
        <form class="inline enrol" data-course="${esc(r.course_id)}" style="margin:4px 0"><select>${STATUSES.map((s) => `<option>${s}</option>`).join("")}</select><button class="btn secondary">Record</button></form></li>`).join("")}</ol>
      <h4>Enrolments</h4>
      <ul>${d.enrollments.map((e) => `<li>${esc(e.course_id)} - <b>${esc(pretty(e.status))}</b> ${e.monthly_income ? "· ₹" + e.monthly_income : ""}</li>`).join("") || "<li>None</li>"}</ul>
      <details><summary>Interview transcript</summary>${d.transcript.map((m) => `<div class="msg ${m.role === "user" ? "me" : "bot"}" style="margin:4px 0">${esc(m.text)}</div>`).join("") || "<p class='meta'>No transcript</p>"}</details>`;
    document.querySelectorAll("form.enrol").forEach((f) => f.addEventListener("submit", async (e) => {
      e.preventDefault();
      await api("/api/admin/enrollments", { method: "POST", body: JSON.stringify({ beneficiary_id: id, course_id: f.dataset.course, status: f.querySelector("select").value }) });
      detail(id);
    }));
    $("detail").showModal();
  }

  async function enrollments(status = "") {
    const items = await api(`/api/admin/enrollments${status ? "?status=" + status : ""}`);
    $("view").innerHTML = `
      <div class="toolbar"><select id="statusFilter"><option value="">All statuses</option>${STATUSES.map((s) => `<option ${s === status ? "selected" : ""}>${s}</option>`).join("")}</select></div>
      <div class="tablewrap"><table><thead><tr><th>Beneficiary</th><th>Course</th><th>Status</th><th>Employer</th><th>₹/month</th><th></th></tr></thead>
      <tbody>${items.map((e) => `<tr data-id="${e.id}"><td>${esc(e.name || e.beneficiary_id)}<br><span class="meta">${esc(e.district || "")} ${esc(e.phone || "")}</span></td>
        <td>${esc(e.course_title)}</td>
        <td><select class="st">${STATUSES.map((s) => `<option ${s === e.status ? "selected" : ""}>${s}</option>`).join("")}</select></td>
        <td><input class="emp" value="${esc(e.employer || "")}" size="12"></td><td><input class="inc" type="number" min="0" value="${esc(e.monthly_income || "")}" style="width:7em"></td>
        <td><button class="btn secondary save">Save</button></td></tr>`).join("")}</tbody></table></div>`;
    $("statusFilter").addEventListener("change", (e) => enrollments(e.target.value));
    document.querySelectorAll("button.save").forEach((b) => b.addEventListener("click", async () => {
      const tr = b.closest("tr");
      const inc = tr.querySelector(".inc").value;
      await api(`/api/admin/enrollments/${tr.dataset.id}`, { method: "PATCH", body: JSON.stringify({
        status: tr.querySelector(".st").value, employer: tr.querySelector(".emp").value || null, monthly_income: inc ? Number(inc) : null }) });
      b.textContent = "Saved ✓";
    }));
  }

  async function plan() {
    const p = await api(`/api/admin/perspective-plan?${stateQ()}`);
    $("view").innerHTML = `<p class="meta">Training need per district from beneficiaries' top-2 recommendations, with suggested batches of 30 and partner gaps.</p>` +
      (p.map((d) => `<div class="card"><h3>${esc(d.district)}, ${esc(states[d.state] || d.state)} <span class="meta">· ${d.total_candidates} candidates</span></h3>
        <div class="tablewrap"><table><thead><tr><th>Course</th><th>Sector</th><th>Candidates</th><th>Batches</th><th>Centres in state</th><th>Gap</th></tr></thead>
        <tbody>${d.courses.map((c) => `<tr><td>${esc(c.title)}</td><td>${esc(pretty(c.sector))}</td><td>${c.beneficiaries}</td><td>${c.suggested_batches}</td><td>${c.centres_in_state}</td><td>${esc(c.gap || "-")}</td></tr>`).join("")}</tbody></table></div></div>`).join("") || "<p class='meta'>No data yet</p>");
  }

  async function partners() {
    const items = await api(`/api/admin/partners?${stateQ()}`);
    $("view").innerHTML = `
      <div class="card"><h3>Add partner / stakeholder</h3>
        <form class="inline" id="pForm">
          <select name="kind">${KINDS.map((k) => `<option value="${k}">${pretty(k)}</option>`).join("")}</select>
          <input name="name" placeholder="Name" required><input name="district" placeholder="District">
          <select name="state"><option value="">State</option>${Object.entries(states).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select>
          <input name="phone" placeholder="Phone"><input name="email" placeholder="Email" type="email">
          <input name="capacity" type="number" min="0" placeholder="Capacity">
          <button class="btn">Add</button>
        </form></div>
      <div class="tablewrap"><table><thead><tr><th>Type</th><th>Name</th><th>Location</th><th>Contact</th><th>Capacity</th><th></th></tr></thead>
      <tbody>${items.map((p) => `<tr><td>${esc(pretty(p.kind))}</td><td>${esc(p.name)}</td><td>${esc(p.district || "")} ${esc(states[p.state] || p.state || "")}</td>
        <td>${esc(p.phone || "")} ${esc(p.email || "")}</td><td>${esc(p.capacity ?? "")}</td><td><button class="btn secondary del" data-id="${esc(p.id)}">Remove</button></td></tr>`).join("")}</tbody></table></div>`;
    $("pForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = Object.fromEntries(new FormData(e.target));
      f.capacity = f.capacity ? Number(f.capacity) : null;
      Object.keys(f).forEach((k) => f[k] === "" && (f[k] = null));
      await api("/api/admin/partners", { method: "POST", body: JSON.stringify(f) });
      partners();
    });
    document.querySelectorAll("button.del").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/admin/partners/${b.dataset.id}`, { method: "DELETE" });
      partners();
    }));
  }

  async function followupsView(view = "due") {
    const d = await api(`/api/admin/followups?view=${view}`);
    const c = d.counts;
    const kindLabel = { confirm: "Confirmation", enrol_check: "Day 7: joined?", training_check: "Day 30: attending?", outcome_check: "Day 90: job / own work?" };
    const tabsHtml = [["due", `Due now (${c.due})`], ["attention", `Needs attention (${c.needs_attention})`],
                      ["awaiting", `Awaiting reply (${c.awaiting_reply})`], ["upcoming", "Upcoming"], ["all", "All"]]
      .map(([k, l]) => `<button class="${k === view ? "on" : ""}" data-fv="${k}">${l}</button>`).join("");
    $("view").innerHTML = `
      <p class="meta">After a beneficiary picks a course, Saathi queues a confirmation and check-ins at 7, 30 and 90 days in their language.
        Send them free from your own phone with the WhatsApp / SMS buttons${d.twilio ? ", or automatically via Twilio" : ""}.
        Replies (1-4) on WhatsApp/SMS update the record automatically; after a phone call, record the answer here.</p>
      <div class="toolbar">${d.twilio ? `<button class="btn" id="sendAll">Send all due via Twilio</button>` : ""}</div>
      <nav class="tabs" id="ftabs">${tabsHtml}</nav>
      <div class="tablewrap"><table><thead><tr><th>Beneficiary</th><th>Step</th><th>Due</th><th>Message</th><th>Send</th><th>Answer / status</th></tr></thead>
      <tbody>${d.items.map((f) => `<tr data-id="${f.id}">
        <td><b>${esc(f.name || "-")}</b><br><span class="meta">${esc(f.phone || "no phone")} · ${esc(f.district || "")}</span><br><span class="meta">${esc(f.course_title || "")}</span></td>
        <td>${esc(kindLabel[f.kind] || f.kind)}<br><span class="meta">${esc(f.status)}${f.enrollment_status ? " · " + esc(pretty(f.enrollment_status)) : ""}</span></td>
        <td>${esc((f.due_at || "").slice(0, 10))}</td>
        <td style="max-width:22em">${esc(f.message)}</td>
        <td>${["pending", "sent"].includes(f.status) && f.links.whatsapp ? `<div class="actions">
             <a class="btn secondary" target="_blank" rel="noopener" href="${esc(f.links.whatsapp)}">WhatsApp</a>
             <a class="btn secondary" href="${esc(f.links.sms)}">SMS</a>
             <a class="btn secondary" href="${esc(f.links.call)}">Call</a>
             ${f.status === "pending" ? `<button class="btn secondary sent">Mark sent</button>` : ""}</div>`
            : ["pending", "sent"].includes(f.status) ? "<span class='meta'>no valid phone</span>" : ""}</td>
        <td>${Object.keys(f.reply_options).length && ["pending", "sent"].includes(f.status)
              ? `<select class="ans"><option value="">record answer…</option>${Object.entries(f.reply_options).map(([k, l]) => `<option value="${k}">${k} = ${esc(l)}</option>`).join("")}</select>`
              : esc(f.note || (f.status === "skipped" ? "not needed - outcome already known" : ""))}
            ${f.needs_attention ? `<br><span class="tag warn">needs attention</span> <button class="btn secondary res">Resolved</button>` : ""}
            ${f.needs_attention && f.matching_jobs ? `<br><span class="tag">💼 ${f.matching_jobs} matching opening(s) in Jobs</span>` : ""}</td>
      </tr>`).join("") || "<tr><td colspan=6 class='meta'>Nothing here</td></tr>"}</tbody></table></div>`;
    document.querySelectorAll("#ftabs button").forEach((b) => b.addEventListener("click", () => followupsView(b.dataset.fv)));
    document.querySelectorAll("button.sent").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/admin/followups/${b.closest("tr").dataset.id}/sent`, { method: "POST" }); followupsView(view); }));
    document.querySelectorAll("button.res").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/admin/followups/${b.closest("tr").dataset.id}/resolve`, { method: "POST" }); followupsView(view); }));
    document.querySelectorAll("select.ans").forEach((sel) => sel.addEventListener("change", async () => {
      if (!sel.value) return;
      await api(`/api/admin/followups/${sel.closest("tr").dataset.id}/reply`, { method: "POST", body: JSON.stringify({ answer: sel.value }) });
      followupsView(view); }));
    const sa = $("sendAll");
    if (sa) sa.addEventListener("click", async () => { const r = await api("/api/admin/followups/send-due", { method: "POST" });
      alert(`Sent ${r.sent}, failed ${r.failed}`); followupsView(view); });
  }

  async function jobsView() {
    const [items, courses] = await Promise.all([api(`/api/admin/jobs?${stateQ()}`), fetch("/api/courses").then((r) => r.json())]);
    $("view").innerHTML = `
      <p class="meta">Post real openings from partner employers, SC corporations or coordinators. They appear as "Jobs near you" for
        beneficiaries whose recommended course qualifies, in the same state (same district first), and help coordinators place people who finished training.</p>
      <div class="card"><h3>Add an opening</h3>
        <form class="inline" id="jobForm">
          <input name="title" placeholder="Job title, e.g. Sewing Machine Operator" required style="min-width:18em">
          <input name="employer" placeholder="Employer">
          <select name="state" required><option value="">State</option>${Object.entries(states).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select>
          <input name="district" placeholder="District">
          <select name="mode"><option value="wage">Salaried job</option><option value="apprenticeship">Apprenticeship</option><option value="self">Self-employment / contract</option></select>
          <input name="salary_min" type="number" min="0" placeholder="₹ min / month"><input name="salary_max" type="number" min="0" placeholder="₹ max / month">
          <input name="openings" type="number" min="1" placeholder="Openings">
          <input name="contact_phone" placeholder="Contact phone"><input name="apply_url" placeholder="Apply link (optional)">
          <label class="meta">Expires <input name="expires_on" type="date"></label>
          <select name="course_ids" multiple size="6" required style="min-width:22em" title="Courses that qualify (Ctrl/Cmd-click for several)">
            ${courses.map((c) => `<option value="${c.id}">${esc(c.title)} (NSQF ${c.nsqf_level})</option>`).join("")}</select>
          <button class="btn">Add opening</button>
        </form><p class="meta" id="jobErr"></p></div>
      <div class="tablewrap"><table><thead><tr><th>Opening</th><th>Where</th><th>Qualifying courses</th><th>Pay</th><th>Contact</th><th>Status</th><th></th></tr></thead>
      <tbody>${items.map((j) => `<tr><td><b>${esc(j.title)}</b><br><span class="meta">${esc(j.employer || "")} · ${esc(j.mode)}${j.openings ? " · " + j.openings + " openings" : ""}</span></td>
        <td>${esc(j.district || "-")}, ${esc(states[j.state] || j.state)}</td><td>${esc((j.course_titles || []).join(", "))}</td>
        <td>${j.salary_min ? "₹" + j.salary_min + (j.salary_max ? "–" + j.salary_max : "") : "-"}</td><td>${esc(j.contact_phone || "")}</td>
        <td>${j.active ? (j.expires_on ? "open until " + esc(j.expires_on) : "open") : "closed"}</td>
        <td>${j.active ? `<button class="btn secondary close" data-id="${j.id}">Close</button>` : ""}</td></tr>`).join("") || "<tr><td colspan=7 class='meta'>No openings yet</td></tr>"}</tbody></table></div>`;
    $("jobForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const body = Object.fromEntries([...fd.entries()].filter(([k]) => k !== "course_ids"));
      body.course_ids = fd.getAll("course_ids");
      ["salary_min", "salary_max", "openings"].forEach((k) => (body[k] = body[k] ? Number(body[k]) : null));
      Object.keys(body).forEach((k) => body[k] === "" && (body[k] = null));
      try { await api("/api/admin/jobs", { method: "POST", body: JSON.stringify(body) }); jobsView(); }
      catch (err) { $("jobErr").textContent = "Could not add: " + err.message; }
    });
    document.querySelectorAll("button.close").forEach((b) => b.addEventListener("click", async () => {
      await api(`/api/admin/jobs/${b.dataset.id}/close`, { method: "POST" }); jobsView(); }));
  }

  const VIEWS = { jobs: jobsView, followups: () => followupsView(), overview, beneficiaries, enrollments, plan, partners };
  const render = () => {
    const show = (e) => { $("view").innerHTML = `<p class="meta">Could not load this tab: ${esc(e.message)}. Try a hard refresh (Cmd/Ctrl+Shift+R).</p>`; };
    try {
      if (!VIEWS[tab]) throw new Error(`unknown tab "${tab}"`);
      VIEWS[tab]().catch(show);
    } catch (e) { show(e); }
  };

  async function enter() {
    try {
      await api("/api/admin/stats");
    } catch { $("loginErr").textContent = "Invalid token"; return; }
    sessionStorage.setItem("saathi_admin", token);
    $("login").classList.add("hidden");
    $("app").classList.remove("hidden");
    $("logoutBtn").classList.remove("hidden");
    states = await fetch("/api/states?lang=en").then((r) => r.json());
    $("stateFilter").innerHTML = `<option value="">All states</option>` + Object.entries(states).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
    render();
  }

  function logout() {
    sessionStorage.removeItem("saathi_admin");
    token = "";
    $("app").classList.add("hidden");
    $("login").classList.remove("hidden");
    $("logoutBtn").classList.add("hidden");
  }

  $("loginForm").addEventListener("submit", (e) => { e.preventDefault(); token = $("tokenInput").value; enter(); });
  $("logoutBtn").addEventListener("click", logout);
  $("tabs").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-tab]");
    if (!b) return;
    document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("on", x === b));
    tab = b.dataset.tab;
    render();
  });
  $("stateFilter").addEventListener("change", render);
  $("csvLink").addEventListener("click", async (e) => {
    e.preventDefault();
    const res = await fetch(`/api/admin/export/beneficiaries.csv?${stateQ()}`, { headers: { "X-Admin-Token": token } });
    const url = URL.createObjectURL(await res.blob());
    Object.assign(document.createElement("a"), { href: url, download: "beneficiaries.csv" }).click();
    URL.revokeObjectURL(url);
  });
  $("callForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const r = await api("/api/admin/ivr/call-me", { method: "POST", body: JSON.stringify({ to: $("callTo").value }) });
      alert(`Calling ${r.to} - answer to hear Aajeevika Saathi.`);
    } catch (err) { alert(`Could not place the call: ${err.message}`); }
  });
  $("seedBtn").addEventListener("click", async () => { await api("/api/admin/seed-demo?n=60", { method: "POST" }); render(); });
  if (token) enter();
})();
