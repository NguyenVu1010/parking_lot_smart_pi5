/* PLsm Dashboard - 2-gate frontend.
 *
 * Per-gate panels rendered dynamically tu /api/status.gates dict.
 * Polling pause khi tab hidden (Page Visibility API). MJPEG src
 * cleared khi tab khong active de giam load Pi 5 CPU.
 */

(function () {
    "use strict";

    // ===== State =====
    const state = {
        gates: [],           // ["gate_in", "gate_out"]
        activeTab: "live",
        autoScanTimer: null,
        polling: { active: true, timers: [] },
        debugGate: null,
    };

    // ===== Fetch helper =====
    async function api(url, opts) {
        try {
            const res = await fetch(url, opts);
            const data = await res.json();
            return { data, status: res.status, ok: res.ok };
        } catch (e) {
            console.warn("API error:", url, e);
            return { data: null, status: 0, ok: false };
        }
    }

    // ===== DOM helpers =====
    const $ = (sel, root) => (root || document).querySelector(sel);
    const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

    function setText(sel, text) {
        const el = typeof sel === "string" ? $(sel) : sel;
        if (el && el.textContent !== String(text)) el.textContent = text;
    }

    function clearChildren(el) {
        while (el && el.firstChild) el.removeChild(el.firstChild);
    }

    // ===== Status =====
    async function fetchStatus() {
        const { data } = await api("/api/status");
        const healthDot = $("#health-dot");
        if (!data) {
            if (healthDot) healthDot.className = "health-dot err";
            return;
        }

        setText("#free-count", data.free_spots);
        setText("#total-count", data.total_spots);
        // "Xe trong bai" = so xe THUC TE tren cam overview (= total - free), KHONG phai
        // active_vehicles (DB log entries cumulative IN-OUT, co the lech thuc te).
        const occupiedFromCam = (data.total_spots != null && data.free_spots != null)
            ? Math.max(0, data.total_spots - data.free_spots)
            : data.active_vehicles;
        setText("#active-count", occupiedFromCam);

        const label = $("#mode-label");
        if (label) {
            label.textContent = data.mode === "whitelist" ? "Whitelist" : "Cho tat ca";
            label.className = "badge" + (data.mode === "whitelist" ? " whitelist" : "");
        }

        // Sync gate panels: if gate list changed, re-render
        const gateNames = Object.keys(data.gates || {});
        if (gateNames.join(",") !== state.gates.join(",")) {
            state.gates = gateNames;
            renderGatePanels(gateNames, data.gates);
        } else {
            updateGatePanels(data.gates);
        }
        updateGatesStateCard(data.gates);

        // Health: recognizer ready + tat ca gate available (hoac stub)
        if (healthDot) {
            const ok = data.recognizer_available;
            healthDot.className = "health-dot " + (ok ? "ok" : "err");
            healthDot.title = `Recognizer: ${ok ? "ready" : "NOT loaded"}`;
        }

        // Recognizer warning banner
        const warnBanner = $("#recognizer-warn");
        if (warnBanner) warnBanner.classList.toggle("hidden", data.recognizer_available);

        // Toggle overview cam stream if camera available
        const camOverview = $("#cam-overview");
        if (camOverview) {
            const want = data.cameras && data.cameras.overview;
            if (want && state.activeTab === "live" && !camOverview.src) {
                camOverview.src = "/video/overview";
            }
            if (!want) {
                camOverview.alt = "Camera toan canh: chua kha dung";
                camOverview.style.display = "none";
            }
        }
    }

    function updateGatesStateCard(gates) {
        const wrap = $("#gates-state-list");
        if (!wrap || !gates) return;
        clearChildren(wrap);
        for (const name of Object.keys(gates)) {
            const g = gates[name];
            const span = document.createElement("span");
            span.className = "gate-state-pill " + (g.state === "OPEN" ? "open" : "closed");
            span.textContent = `${name}: ${g.state}`;
            wrap.appendChild(span);
        }
        if (!Object.keys(gates).length) {
            wrap.textContent = "Khong co gate";
        }
    }

    // ===== Per-gate panels =====
    function renderGatePanels(names, gatesData) {
        const container = $("#gates-container");
        if (!container) return;
        clearChildren(container);

        const tpl = $("#gate-panel-tpl");
        for (const name of names) {
            const node = tpl.content.firstElementChild.cloneNode(true);
            node.dataset.gate = name;
            node.querySelector(".gate-name").textContent = labelForGate(name);
            container.appendChild(node);
        }
        // Now bind stream + initial state
        for (const name of names) bindGateStream(name);
        updateGatePanels(gatesData);
    }

    function labelForGate(name) {
        if (name === "gate_in") return "Cong VAO (gate_in)";
        if (name === "gate_out") return "Cong RA (gate_out)";
        return name;
    }

    function gateNode(name) {
        return $(`.gate-card[data-gate="${name}"]`);
    }

    function bindGateStream(name) {
        // Set MJPEG src only if Live tab active. Cleared on tab leave / hidden.
        const node = gateNode(name);
        if (!node) return;
        const img = node.querySelector(".gate-stream-img");
        if (!img) return;
        const detect = $("#chk-detect")?.checked;
        const url = `/video/${name}${detect ? "/detect" : ""}`;
        if (state.activeTab === "live" && document.visibilityState === "visible") {
            if (img.src !== location.origin + url) img.src = url;
        } else {
            // Drop connection to save server CPU
            if (img.src) img.removeAttribute("src");
        }
    }

    function updateGatePanels(gatesData) {
        if (!gatesData) return;
        for (const name of Object.keys(gatesData)) {
            const node = gateNode(name);
            if (!node) continue;
            const g = gatesData[name];

            const badge = node.querySelector(".gate-state-badge");
            badge.textContent = g.state;
            badge.className = "gate-state-badge " + (g.state === "OPEN" ? "open" : "closed");

            const irDot = node.querySelector(".gate-ir-indicator .ir-dot");
            const irText = node.querySelector(".gate-ir-indicator .ir-text");
            if (!g.available) {
                irDot.className = "ir-dot disabled";
                irText.textContent = "Stub";
            } else if (g.is_obstacle) {
                irDot.className = "ir-dot triggered";
                irText.textContent = "TRIGGERED";
            } else {
                irDot.className = "ir-dot live";
                const stats = g.ir_handler_stats || {};
                irText.textContent = `Idle (${stats.opened || 0}/${stats.triggers || 0})`;
            }

            // Disable trigger button if no scanner
            const btnTrig = node.querySelector('[data-gate-action="trigger"]');
            if (btnTrig) btnTrig.disabled = !g.scanner_ready;
            const btnScan = node.querySelector('[data-gate-action="scan"]');
            if (btnScan) btnScan.disabled = !g.camera_ready;
        }
    }

    function setGateLoading(name, on) {
        const node = gateNode(name);
        if (!node) return;
        const frame = node.querySelector(".gate-result-frame");
        frame.classList.toggle("loading", !!on);
        if (on) frame.classList.remove("has-result", "denied");
    }

    function renderGateResult(name, res, opts) {
        opts = opts || {};
        const node = gateNode(name);
        if (!node) return;

        const frame = node.querySelector(".gate-result-frame");
        const frameImg = node.querySelector(".gate-result-img");
        const plateImg = node.querySelector(".gate-plate-img");
        const plateText = node.querySelector(".gate-plate-text");
        const confText = node.querySelector(".gate-plate-conf");
        const overlay = node.querySelector(".gate-result-overlay");
        const meta = node.querySelector(".gate-meta");

        frame.classList.remove("loading", "has-result", "denied");

        if (res.frame) frameImg.src = "data:image/jpeg;base64," + res.frame;
        if (res.plate_image) {
            plateImg.src = "data:image/jpeg;base64," + res.plate_image;
            plateImg.parentElement.classList.add("has-img");
        } else {
            plateImg.removeAttribute("src");
            plateImg.parentElement.classList.remove("has-img");
        }

        if (opts.isTrigger) {
            if (res.allowed) frame.classList.add("has-result");
            else if (res.plate_number || res.error) frame.classList.add("denied");
        } else if (res.plate_number) {
            frame.classList.add("has-result");
        }

        if (res.plate_number) {
            plateText.textContent = res.plate_number;
            plateText.className = "gate-plate-text ok";
            confText.textContent = (res.confidence * 100).toFixed(0) + "% confidence";
        } else {
            plateText.textContent = res.error === "cooldown" ? "(cooldown)" : "Khong phat hien";
            plateText.className = "gate-plate-text dim";
            confText.textContent = "";
        }

        if (opts.isTrigger) {
            let cls = "empty", label = "";
            if (res.error === "cooldown") { cls = "cooldown"; label = "COOLDOWN"; }
            else if (res.allowed && res.opened) { cls = "allowed"; label = "✓ ALLOWED + opened"; }
            else if (res.allowed) { cls = "allowed"; label = "✓ ALLOWED"; }
            else if (res.plate_number) { cls = "denied"; label = "✗ DENIED - khong trong whitelist"; }
            else if (res.error) { cls = "denied"; label = res.error; }
            overlay.className = "gate-result-overlay " + cls;
            overlay.textContent = label;

            const rows = [
                ["Source", opts.source || "trigger"],
                ["Allowed", res.allowed ? "Yes" : "No"],
                ["Gate", res.opened ? "Opened" : "Not opened"],
                ["DB log", res.logged ? "Saved" : "Skip"],
            ];
            clearChildren(meta);
            for (const [k, v] of rows) {
                const div = document.createElement("div"); div.className = "row";
                const left = document.createElement("span"); left.textContent = k;
                const right = document.createElement("span"); right.textContent = v;
                div.append(left, right);
                meta.appendChild(div);
            }
        } else {
            overlay.className = "gate-result-overlay empty";
            clearChildren(meta);
        }

        // Refresh shared lists
        fetchRecentPlates();
        if (state.activeTab === "logs") fetchLog();
    }

    // ===== Per-gate actions =====
    async function gateAction(name, action) {
        if (action === "open") {
            await api(`/api/gates/${name}/open`, { method: "POST" });
            fetchStatus();
        } else if (action === "close") {
            await api(`/api/gates/${name}/close`, { method: "POST" });
            fetchStatus();
        } else if (action === "scan") {
            setGateLoading(name, true);
            const { data } = await api(`/api/plate/scan?gate=${encodeURIComponent(name)}`, { method: "POST" });
            if (data) renderGateResult(name, data, { isTrigger: false });
            else setGateLoading(name, false);
        } else if (action === "trigger") {
            setGateLoading(name, true);
            const r = await api(`/api/ir/${encodeURIComponent(name)}/trigger`, { method: "POST" });
            const data = r.data || {};
            if (r.status === 429) { data.error = "cooldown"; data.success = false; }
            renderGateResult(name, data, { isTrigger: true, source: "manual_web" });
        } else if (action === "debug") {
            openDebugScan(name);
        }
    }

    // ===== Debug modal =====
    async function openDebugScan(gateName) {
        const modal = $("#debug-modal");
        const info = $("#debug-info");
        const gateBadge = $("#debug-gate-name");
        state.debugGate = gateName;
        gateBadge.textContent = gateName;
        info.innerHTML = "<div>Dang chup va phan tich tu " + gateName + "...</div>";
        modal.classList.remove("hidden");

        const { data, ok } = await api(`/api/plate/scan/debug?gate=${encodeURIComponent(gateName)}`, { method: "POST" });
        if (!ok || !data || !data.success) {
            info.innerHTML = `<div class="err">Error: ${(data && data.error) || "request failed"}</div>`;
            return;
        }
        $("#debug-raw").src = "data:image/jpeg;base64," + data.raw_frame;
        $("#debug-ann").src = "data:image/jpeg;base64," + data.annotated_frame;
        renderDebugInfo(data.debug);
    }

    function closeDebug() { $("#debug-modal").classList.add("hidden"); }

    function renderDebugInfo(d) {
        const info = $("#debug-info");
        if (!d) { info.innerHTML = "<div class='err'>No debug data</div>"; return; }
        const fs = d.frame_size ? `${d.frame_size[0]}x${d.frame_size[1]}` : "?";
        const detectCls = d.detect_count > 0 ? "ok" : "err";
        const finalCls = d.final_plate ? "ok" : "warn";

        let html = "";
        html += `<div class="section"><h4>Camera frame</h4>
            <div class="row"><span>Resolution</span><span>${fs}</span></div>
            <div class="row"><span>Recognizer available</span><span class="${d.available ? "ok" : "err"}">${d.available}</span></div>
        </div>`;

        html += `<div class="section">
            <h4>YOLO plate detect (threshold=0.10 trong debug mode)</h4>
            <div class="row"><span>Bbox count</span><span class="${detectCls}">${d.detect_count}</span></div>`;
        if (d.detect_boxes?.length) {
            html += '<ul class="bbox-list">';
            for (const b of d.detect_boxes) {
                const c = b.confidence;
                const cls = c >= 0.6 ? "ok" : (c >= 0.3 ? "warn" : "err");
                html += `<li><span class="${cls}">conf=${c.toFixed(3)}</span> bbox=(${b.xmin},${b.ymin})-(${b.xmax},${b.ymax}) size=${b.xmax - b.xmin}x${b.ymax - b.ymin}</li>`;
            }
            html += "</ul>";
        } else {
            html += `<div class="err">→ Khong detect duoc plate region.</div>`;
        }
        html += "</div>";

        if (d.ocr_attempts?.length) {
            html += `<div class="section"><h4>OCR attempts (4 deskew variants)</h4><ul class="ocr-list">`;
            for (const a of d.ocr_attempts) {
                let line = `cc=${a.cc}, ct=${a.ct}: `;
                if (a.deskew_error) line += `<span class="err">deskew error: ${a.deskew_error}</span>`;
                else if (a.ocr_exception) line += `<span class="err">ocr exception: ${a.ocr_exception}</span>`;
                else {
                    const cc = a.chars_detected >= 7 ? "ok" : "warn";
                    const pc = a.parsed_plate && a.parsed_plate !== "unknown" ? "ok" : "warn";
                    line += `<span class="${cc}">chars=${a.chars_detected}</span> avg_conf=${a.avg_conf.toFixed(2)} → <span class="${pc}">${a.parsed_plate}</span>`;
                }
                html += `<li>${line}</li>`;
            }
            html += "</ul></div>";
        }

        html += `<div class="section"><h4>Final result</h4>
            <div class="row"><span>Plate</span><span class="${finalCls}">${d.final_plate || "(none)"}</span></div>
            <div class="row"><span>Confidence</span><span>${(d.final_confidence * 100).toFixed(0)}%</span></div>
        </div>`;

        if (!d.detect_count) {
            html += `<div class="section warn"><h4>Goi y khac phuc</h4><ul style="padding-left:20px">
                <li>Tat den flash, giam glare</li>
                <li>Plate trong frame phai >100x40px</li>
                <li>Goc thang voi plate, tranh nghieng</li>
                <li>Xem raw frame ben trai - neu mo/over-exposed thi camera la van de</li></ul></div>`;
        } else if (d.detect_count > 0 && !d.final_plate) {
            html += `<div class="section warn"><h4>YOLO detect duoc plate nhung OCR fail</h4><ul style="padding-left:20px">
                <li>Plate qua nho/mo trong frame</li>
                <li>Thu giam <code>recognition.ocr_conf</code> tu 0.6 → 0.3</li>
                <li>Tang resolution frame neu duoc</li></ul></div>`;
        }

        info.innerHTML = html;
    }

    // ===== Spots, Log, Whitelist =====
    async function fetchSpots() {
        const { data: spots } = await api("/api/spots");
        if (!spots) return;
        const grid = $("#spots-grid");

        if (grid.children.length !== spots.length) {
            clearChildren(grid);
            for (const s of spots) {
                const div = document.createElement("div");
                div.id = "spot-" + s.id;
                div.className = "spot";
                div.textContent = s.label;
                grid.appendChild(div);
            }
        }
        for (const s of spots) {
            const el = document.getElementById("spot-" + s.id);
            if (el) el.className = "spot " + (s.is_occupied === "1" ? "occupied" : "free");
        }
        OverviewOverlay.updateSpots(spots);
    }

    async function fetchLog() {
        const { data: rows } = await api("/api/log?limit=30");
        if (!rows) return;
        const tbody = $("#log-body");
        clearChildren(tbody);
        for (const r of rows) {
            const tr = document.createElement("tr");
            const ts = r.timestamp ? r.timestamp.replace("T", " ").slice(0, 19) : "";
            tr.appendChild(td(ts));
            tr.appendChild(td(r.plate_number));
            tr.appendChild(td(r.action, r.action === "IN" ? "action-in" : "action-out"));
            tbody.appendChild(tr);
        }
    }

    async function fetchVehicles() {
        const { data: rows } = await api("/api/vehicles");
        if (!rows) return;
        const tbody = $("#wl-body");
        clearChildren(tbody);
        for (const r of rows) {
            const tr = document.createElement("tr");
            tr.appendChild(td(r.plate_number));
            tr.appendChild(td(r.owner_name || ""));
            const tdAct = document.createElement("td");
            const btn = document.createElement("button");
            btn.className = "btn-del";
            btn.textContent = "×";
            btn.dataset.action = "remove-vehicle";
            btn.dataset.plate = r.plate_number;
            tdAct.appendChild(btn);
            tr.appendChild(tdAct);
            tbody.appendChild(tr);
        }
    }

    async function addVehicle(e) {
        e.preventDefault();
        const plate = $("#input-plate").value.trim();
        const owner = $("#input-owner").value.trim();
        if (!plate) return;
        const { data, ok } = await api("/api/vehicles", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ plate_number: plate, owner_name: owner }),
        });
        if (ok && data?.success) {
            $("#input-plate").value = "";
            $("#input-owner").value = "";
            fetchVehicles();
        } else {
            alert((data && data.error) || "Loi ket noi");
        }
    }

    async function removeVehicle(plate) {
        const { data, ok } = await api(`/api/vehicles/${encodeURIComponent(plate)}`, { method: "DELETE" });
        if (ok && data?.success) fetchVehicles();
    }

    async function fetchRecentPlates() {
        const { data: rows } = await api("/api/plate/recent?limit=20");
        if (!rows) return;
        const tbody = $("#plates-body");
        clearChildren(tbody);
        for (const r of rows) {
            const tr = document.createElement("tr");
            tr.appendChild(td(r.timestamp || ""));
            tr.appendChild(td(r.gate || "—", "dim"));
            const tdP = document.createElement("td");
            const strong = document.createElement("strong");
            strong.textContent = r.plate_number || "";
            tdP.appendChild(strong);
            tr.appendChild(tdP);
            tr.appendChild(td(((r.confidence || 0) * 100).toFixed(0) + "%"));
            tbody.appendChild(tr);
        }
    }

    function td(text, cls) {
        const el = document.createElement("td");
        el.textContent = text;
        if (cls) el.className = cls;
        return el;
    }

    // ===== Mode =====
    async function toggleMode() {
        const { data } = await api("/api/mode");
        if (!data) return;
        const newMode = data.mode === "all" ? "whitelist" : "all";
        await api("/api/mode", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ mode: newMode }),
        });
        fetchStatus();
    }

    // ===== Tabs =====
    function switchTab(name) {
        state.activeTab = name;
        $$(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
        $$(".tab-pane").forEach(p => p.classList.toggle("active", p.id === "tab-" + name));

        // Pause/resume MJPEG streams khi roi tab Live
        for (const g of state.gates) bindGateStream(g);
        const camOverview = $("#cam-overview");
        if (camOverview) {
            if (name === "live" && document.visibilityState === "visible") {
                if (!camOverview.src) camOverview.src = "/video/overview";
            } else if (camOverview.src) {
                camOverview.removeAttribute("src");
            }
        }

        // Lazy refresh per tab
        if (name === "logs") { fetchLog(); fetchRecentPlates(); }
        else if (name === "vehicles") fetchVehicles();
        else if (name === "settings") fetchStoreStatus();
        else if (name === "map") MapEditor.onTabActive();
        else if (name === "training") TrainingLabel.onTabActive();
        else if (name === "settings") {
            api("/api/lcd/text").then(r => {
                const inp = $("#lcd-text-input");
                if (inp && r.data && r.data.text != null) inp.value = r.data.text;
            });
        }
    }

    function toggleDetect() {
        for (const g of state.gates) bindGateStream(g);
    }

    // ===== Store / Retention =====
    async function fetchStoreStatus() {
        const { data: d } = await api("/api/store/status");
        if (!d) return;
        const grid = $("#store-stats");
        clearChildren(grid);
        const stats = [
            ["Log entries", d.log_count],
            ["Whitelist", d.vehicles_count],
            ["Plate images", d.plates_count],
            ["Plates size", d.plates_size_mb + " MB"],
            ["Retention", d.retention_enabled ? "Enabled" : "Disabled"],
        ];
        for (const [label, value] of stats) {
            const div = document.createElement("div");
            div.className = "store-stat";
            const v = document.createElement("div"); v.className = "v"; v.textContent = value;
            const l = document.createElement("div"); l.className = "l"; l.textContent = label;
            div.append(v, l);
            grid.appendChild(div);
        }

        const info = $("#retention-info");
        if (!d.retention_enabled) {
            info.innerHTML = `<div class="hint">Retention disabled. Enable trong <code>config.yaml</code>: <code>retention.enabled: true</code></div>`;
        } else {
            const s = d.retention_stats || {};
            info.innerHTML = `
                <div class="row"><span>Keep days</span><span>${s.keep_days ?? "?"}</span></div>
                <div class="row"><span>Interval</span><span>${s.interval_hours ?? "?"} hours</span></div>
                <div class="row"><span>Last run</span><span>${s.last_run || "(never)"}</span></div>
                <div class="row"><span>Last log removed</span><span>${s.last_log_removed ?? 0}</span></div>
                <div class="row"><span>Last plates removed</span><span>${s.last_plates_removed ?? 0}</span></div>
            `;
        }
    }

    async function clearStore() {
        const target = $("#clear-target").value;
        const daysInput = $("#clear-days").value.trim();
        const older_than_days = daysInput === "" ? null : parseInt(daysInput);
        const result = $("#clear-result");

        let msg = `Xoa ${target}` + (older_than_days ? ` cu hon ${older_than_days} ngay` : " (TOAN BO)");
        if (target === "vehicles" || (target === "all" && !older_than_days)) {
            if (!confirm(msg + " - khong the undo. Tiep tuc?")) return;
        }

        result.className = "clear-result";
        result.textContent = "Dang xoa...";
        result.style.display = "block";

        const { data, ok } = await api("/api/store/clear", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ target, older_than_days }),
        });
        if (ok && data?.success) {
            const removed = [];
            if (data.log_removed != null) removed.push(`log: ${data.log_removed}`);
            if (data.plates_removed != null) removed.push(`plates: ${data.plates_removed}`);
            if (data.spots_reset != null) removed.push(`spots reset: ${data.spots_reset}`);
            if (data.vehicles_removed != null) removed.push(`vehicles: ${data.vehicles_removed}`);
            result.className = "clear-result success";
            result.textContent = `Da xoa - ${removed.join(", ")}`;
            fetchStoreStatus();
            if (target === "log" || target === "all") fetchLog();
            if (target === "vehicles") fetchVehicles();
        } else {
            result.className = "clear-result err";
            result.textContent = "Loi: " + ((data && data.error) || "request failed");
        }
    }

    async function runRetentionNow() {
        const { data, ok } = await api("/api/store/retention/run", { method: "POST" });
        if (!ok || !data) { alert("Loi ket noi"); return; }
        if (data.success) {
            alert(`Retention OK: ${data.log_removed ?? 0} log + ${data.plates_removed ?? 0} plates xoa (kept ${data.keep_days} days)`);
            fetchStoreStatus();
        } else {
            alert("Loi: " + data.error);
        }
    }

    // ===== Event delegation =====
    function onClick(e) {
        const btn = e.target.closest("[data-action], [data-gate-action], .tab-btn");
        if (!btn) return;

        // Tab switch
        if (btn.classList.contains("tab-btn")) {
            switchTab(btn.dataset.tab);
            return;
        }

        // Per-gate action
        const ga = btn.dataset.gateAction;
        if (ga) {
            const card = btn.closest(".gate-card");
            const name = card?.dataset.gate;
            if (name) gateAction(name, ga);
            return;
        }

        // Global actions
        switch (btn.dataset.action) {
            case "toggle-mode":         toggleMode(); break;
            case "close-debug":         closeDebug(); break;
            case "close-debug-bg":      if (e.target === btn) closeDebug(); break;
            case "clear-store":         clearStore(); break;
            case "run-retention":       runRetentionNow(); break;
            case "remove-vehicle":      removeVehicle(btn.dataset.plate); break;
            case "training-capture":    TrainingLabel.captureSnapshot(); break;
            case "cam-fps-apply": {
                const camName = btn.dataset.cam;
                const slider = $(`.fps-slider[data-cam="${camName}"]`);
                const valLabel = $(`.fps-value[data-cam="${camName}"]`);
                const status = $("#cam-fps-status");
                const fps = parseInt(slider.value, 10);
                api(`/api/cameras/${camName}/fps`, {
                    method: "POST",
                    headers: {"Content-Type": "application/json"},
                    body: JSON.stringify({fps}),
                }).then(r => {
                    if (r.data && r.data.success) {
                        if (status) status.textContent = `${camName}: ${r.data.fps} FPS OK`;
                        if (valLabel) valLabel.textContent = r.data.fps;
                    } else {
                        if (status) status.textContent = `Loi: ${(r.data && r.data.error) || "fail"}`;
                    }
                });
                break;
            }
            case "lcd-set": {
                const inp = $("#lcd-text-input");
                const status = $("#lcd-status");
                const text = inp ? inp.value : "";
                api("/api/lcd/text", {
                    method: "POST",
                    headers: {"Content-Type": "application/json"},
                    body: JSON.stringify({text}),
                }).then(r => {
                    if (status) {
                        if (r.data && r.data.success) status.textContent = "OK: \"" + r.data.text + "\"";
                        else status.textContent = "Loi: " + (r.data && r.data.error || "unknown");
                    }
                });
                break;
            }
            case "training-clear":      TrainingLabel.clearTarget(btn.dataset.target); break;
            case "training-set":        TrainingLabel.labelByIdx(parseInt(btn.dataset.idx, 10), btn.dataset.label); break;
            case "map-snapshot":        MapEditor.takeSnapshot(); break;
            case "map-reload":          MapEditor.reload(); break;
            case "map-save":            MapEditor.save(); break;
            case "map-delete-spot":     MapEditor.deleteSpot(parseInt(btn.dataset.spotId, 10)); break;
            case "map-mode-edit":       MapEditor.setMode("edit"); break;
            case "map-mode-draw":       MapEditor.setMode("draw"); break;
            case "map-finish-draw":     MapEditor.finishDrawing(); break;
            case "map-cancel-draw":     MapEditor.cancelDrawing(); break;
            case "threshold-apply":     MapEditor.applyThreshold(); break;
            case "threshold-preview":   MapEditor.previewThreshold(); break;
        }
    }

    // Expose api helper to MapEditor module
    window.__plsm_api = api;
    window.__plsm_$ = $;
    window.__plsm_$$ = $$;

    // ===== Training data labeler =====
    const TrainingLabel = (() => {
        const tlState = { items: [], emptyCount: 0, occupiedCount: 0, selected: 0 };

        async function refresh() {
            const [q, e, o] = await Promise.all([
                api("/api/training/queue"),
                api("/api/training/list?label=empty"),
                api("/api/training/list?label=occupied"),
            ]);
            if (q.data) {
                tlState.items = q.data.items || [];
                tlState.emptyCount = q.data.empty_count || 0;
                tlState.occupiedCount = q.data.occupied_count || 0;
                if (tlState.selected >= tlState.items.length) tlState.selected = Math.max(0, tlState.items.length - 1);
            }
            tlState.labeledEmpty = (e.data && e.data.files) || [];
            tlState.labeledOccupied = (o.data && o.data.files) || [];
            render();
            renderLabeled();
        }

        function renderLabeled() {
            for (const [label, items] of [["empty", tlState.labeledEmpty || []], ["occupied", tlState.labeledOccupied || []]]) {
                const grid = $(`#labeled-${label}-grid`);
                const counter = $(`#labeled-${label}-count`);
                if (counter) counter.textContent = String(items.length);
                if (!grid) continue;
                clearChildren(grid);
                if (items.length === 0) {
                    const d = document.createElement("div");
                    d.className = "training-empty";
                    d.textContent = `Chua co anh "${label}".`;
                    grid.appendChild(d);
                    continue;
                }
                for (const it of items) {
                    const card = document.createElement("div");
                    card.className = "labeled-card";
                    card.title = `${it.spot_label} - click de XOA`;
                    card.innerHTML =
                        `<img src="/api/training/image/${encodeURIComponent(it.filename)}" alt="${it.spot_label}">` +
                        `<div class="labeled-card-label">${it.spot_label}</div>` +
                        `<div class="labeled-card-x">x</div>`;
                    card.addEventListener("click", async () => {
                        if (!confirm(`Xoa anh ${it.spot_label} (${it.filename})?`)) return;
                        const r = await api("/api/training/delete", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ filename: it.filename, label }),
                        });
                        if (r.data && r.data.success) {
                            await refresh();
                        } else {
                            alert("Xoa fail: " + ((r.data && r.data.error) || "unknown"));
                        }
                    });
                    grid.appendChild(card);
                }
            }
        }

        function render() {
            const grid = $("#training-grid");
            if (!grid) return;
            const counters = $("#training-counters");
            if (counters) {
                counters.innerHTML =
                    `<span class="pill pill-empty">Empty: ${tlState.emptyCount}</span>` +
                    `<span class="pill pill-occupied">Occupied: ${tlState.occupiedCount}</span>` +
                    `<span class="pill pill-queue">Queue: ${tlState.items.length}</span>`;
            }
            clearChildren(grid);
            if (tlState.items.length === 0) {
                const d = document.createElement("div");
                d.className = "training-empty";
                d.innerHTML = "Khong co crop trong queue. Bam <em>Capture snapshot</em>.";
                grid.appendChild(d);
                return;
            }
            for (let i = 0; i < tlState.items.length; i++) {
                const it = tlState.items[i];
                const card = document.createElement("div");
                card.className = "training-card" + (i === tlState.selected ? " selected" : "");
                card.dataset.index = String(i);
                card.innerHTML =
                    `<img src="/api/training/image/${encodeURIComponent(it.filename)}" alt="${it.spot_label}">` +
                    `<div class="training-card-label">${it.spot_label}</div>` +
                    `<div class="training-card-actions">` +
                        `<button class="btn-empty" data-action="training-set" data-label="empty" data-idx="${i}">E</button>` +
                        `<button class="btn-occupied" data-action="training-set" data-label="occupied" data-idx="${i}">O</button>` +
                        `<button class="btn-skip" data-action="training-set" data-label="skip" data-idx="${i}">S</button>` +
                    `</div>` +
                    `<div class="training-card-key">${i < 9 ? i + 1 : 0}</div>`;
                card.addEventListener("click", (e) => {
                    if (e.target.tagName === "BUTTON") return;
                    tlState.selected = i; render();
                });
                grid.appendChild(card);
            }
        }

        async function captureSnapshot() {
            const r = await api("/api/training/capture", { method: "POST" });
            if (!r.data || !r.data.success) {
                alert("Capture fail: " + ((r.data && r.data.error) || r.err || "unknown"));
                return;
            }
            await refresh();
        }

        async function labelByIdx(idx, label) {
            if (idx < 0 || idx >= tlState.items.length) return;
            const item = tlState.items[idx];
            const r = await api("/api/training/label", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ filename: item.filename, label }),
            });
            if (!r.data || !r.data.success) {
                console.warn("label fail", r);
                return;
            }
            tlState.items.splice(idx, 1);
            if (label === "empty") tlState.emptyCount++;
            if (label === "occupied") tlState.occupiedCount++;
            if (tlState.selected >= tlState.items.length) tlState.selected = Math.max(0, tlState.items.length - 1);
            render();
        }

        async function labelSelected(label) { await labelByIdx(tlState.selected, label); }

        function isActive() {
            const t = document.getElementById("tab-training");
            return t && t.classList.contains("active");
        }

        function onKey(e) {
            if (!isActive()) return;
            if (e.target.matches("input,textarea,select")) return;
            const k = e.key;
            if (k === "e" || k === "E") { e.preventDefault(); labelSelected("empty"); }
            else if (k === "o" || k === "O") { e.preventDefault(); labelSelected("occupied"); }
            else if (k === "s" || k === "S") { e.preventDefault(); labelSelected("skip"); }
            else if (k === " ") { e.preventDefault(); captureSnapshot(); }
            else if (/^[0-9]$/.test(k)) {
                const n = k === "0" ? 9 : parseInt(k, 10) - 1;
                if (n < tlState.items.length) { tlState.selected = n; render(); }
            }
        }

        function init() { document.addEventListener("keydown", onKey); }
        function onTabActive() { refresh(); }

        async function clearTarget(target) {
            const labels = { "_unlabeled": "queue (chua label)", "empty": "empty", "occupied": "occupied" };
            const lbl = labels[target] || target;
            if (!confirm(`Xoa SACH tat ca anh trong ${lbl}? Khong the hoan tac.`)) return;
            const r = await api("/api/training/clear", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ target }),
            });
            if (r.data && r.data.success) {
                await refresh();
            } else {
                alert("Clear fail: " + ((r.data && r.data.error) || "unknown"));
            }
        }

        return { init, onTabActive, captureSnapshot, labelByIdx, clearTarget };
    })();
    window.__plsm_training = TrainingLabel;

    // ===== Overview cam ROI overlay (red=occupied, green=free) =====
    const OverviewOverlay = (() => {
        let parkingMap = null;
        let lastSpots = null;
        let canvas = null, ctx = null, img = null, raf = null;

        async function loadMap() {
            try {
                const r = await fetch("/api/parking-map");
                if (!r.ok) return;
                const d = await r.json();
                if (d && d.spots) { parkingMap = d; scheduleDraw(); }
            } catch (e) {}
        }

        function updateSpots(spots) { lastSpots = spots; scheduleDraw(); }

        function scheduleDraw() {
            if (raf) cancelAnimationFrame(raf);
            raf = requestAnimationFrame(draw);
        }

        function ensure() {
            if (!canvas) canvas = document.getElementById("cam-overview-overlay");
            if (!ctx && canvas) ctx = canvas.getContext("2d");
            if (!img) img = document.getElementById("cam-overview");
        }

        function draw() {
            ensure();
            if (!canvas || !ctx || !img || !parkingMap || !parkingMap.spots) return;
            const rect = img.getBoundingClientRect();
            const w = Math.round(rect.width), h = Math.round(rect.height);
            if (w === 0 || h === 0) return;
            const dpr = window.devicePixelRatio || 1;
            if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
                canvas.width = w * dpr; canvas.height = h * dpr;
                canvas.style.width = w + "px"; canvas.style.height = h + "px";
            }
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
            ctx.clearRect(0, 0, w, h);

            const fw = img.naturalWidth || 640, fh = img.naturalHeight || 480;
            // IMG dung object-fit: contain trong container co aspect khac (16:9 vs 4:3),
            // nen image hien thi letterbox trong element. Tinh display area thuc te
            // de polygon align voi pixel image, KHONG stretch theo container.
            const frameAspect = fw / fh;
            const elementAspect = w / h;
            let displayW, displayH, offsetX, offsetY;
            if (frameAspect > elementAspect) {
                // Frame wider -> letterbox top/bottom
                displayW = w;
                displayH = w / frameAspect;
                offsetX = 0;
                offsetY = (h - displayH) / 2;
            } else {
                // Frame taller (hoac vuong) -> letterbox left/right (case 4:3 trong 16:9)
                displayH = h;
                displayW = h * frameAspect;
                offsetX = (w - displayW) / 2;
                offsetY = 0;
            }
            const sx = displayW / fw, sy = displayH / fh;

            const occ = {};
            if (lastSpots) for (const s of lastSpots)
                occ[String(s.id)] = (s.is_occupied === "1" || s.is_occupied === 1 || s.is_occupied === true);

            for (const sp of parkingMap.spots) {
                const poly = sp.polygon || [[sp.x1, sp.y1], [sp.x2, sp.y1], [sp.x2, sp.y2], [sp.x1, sp.y2]];
                if (!poly || poly.length < 3) continue;
                const isOcc = occ[String(sp.id)] === true;
                ctx.beginPath();
                for (let i = 0; i < poly.length; i++) {
                    const px = offsetX + poly[i][0] * sx;
                    const py = offsetY + poly[i][1] * sy;
                    i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py);
                }
                ctx.closePath();
                ctx.fillStyle = isOcc ? "rgba(220,60,60,0.28)" : "rgba(60,200,90,0.28)";
                ctx.fill();
                ctx.lineWidth = 2;
                ctx.strokeStyle = isOcc ? "#dc3c3c" : "#3cc85a";
                ctx.stroke();

                let cx = 0, cy = 0;
                for (const p of poly) { cx += p[0]; cy += p[1]; }
                cx = offsetX + (cx / poly.length) * sx;
                cy = offsetY + (cy / poly.length) * sy;
                ctx.font = "bold 13px sans-serif";
                ctx.textAlign = "center"; ctx.textBaseline = "middle";
                ctx.lineWidth = 3; ctx.strokeStyle = "rgba(0,0,0,0.75)";
                ctx.strokeText(sp.label, cx, cy);
                ctx.fillStyle = "#fff";
                ctx.fillText(sp.label, cx, cy);
            }
        }

        function init() {
            ensure();
            if (img) img.addEventListener("load", scheduleDraw);
            window.addEventListener("resize", scheduleDraw);
            loadMap();
        }

        return { init, loadMap, updateSpots, redraw: scheduleDraw };
    })();
    window.__plsm_overview_overlay = OverviewOverlay;

    // ===== Auto-scan result polling per gate =====
    const lastSeenScanTs = {};

    async function fetchAutoScanResults() {
        for (const gateName of state.gates) {
            try {
                const r = await api(`/api/gates/${gateName}/last_scan`);
                if (!r.data || !r.data.result) continue;
                const result = r.data.result;
                const ts = result._ts || 0;
                if (ts <= (lastSeenScanTs[gateName] || 0)) continue;
                lastSeenScanTs[gateName] = ts;
                displayAutoScanResult(gateName, result);
            } catch (e) {}
        }
    }

    function displayAutoScanResult(gateName, result) {
        const node = gateNode(gateName);
        if (!node) return;
        const resultImg = node.querySelector(".gate-result-img");
        const plateImg = node.querySelector(".gate-plate-img");
        const plateThumbWrap = node.querySelector(".gate-plate-thumb");
        if (resultImg && result.frame_b64) {
            resultImg.src = "data:image/jpeg;base64," + result.frame_b64;
            resultImg.style.display = "";
        }
        if (plateImg && result.plate_b64) {
            plateImg.src = "data:image/jpeg;base64," + result.plate_b64;
            if (plateThumbWrap) plateThumbWrap.style.display = "";
        }
        // Show plate text + status banner
        let banner = node.querySelector(".gate-auto-result");
        if (!banner) {
            banner = document.createElement("div");
            banner.className = "gate-auto-result";
            node.appendChild(banner);
        }
        const allowed = result.allowed ? "ALLOWED" : (result.error === "no_plate" ? "NO_PLATE" : "DENIED");
        const plateName = result.plate || "—";
        const conf = result.confidence ? `(${(result.confidence*100).toFixed(0)}%)` : "";
        banner.textContent = `[AUTO] ${plateName} ${conf} ${allowed} · ${(result.source || "").substring(0,30)}`;
        banner.className = "gate-auto-result " + (result.opened ? "ok" : "warn");
    }

    // ===== Polling =====
    function startPolling() {
        stopPolling();
        state.polling.timers.push(setInterval(fetchStatus, 2000));
        state.polling.timers.push(setInterval(fetchSpots, 2000));
        state.polling.timers.push(setInterval(fetchLog, 5000));
        state.polling.timers.push(setInterval(fetchAutoScanResults, 1500));
        state.polling.active = true;
    }

    function stopPolling() {
        for (const t of state.polling.timers) clearInterval(t);
        state.polling.timers = [];
        state.polling.active = false;
    }

    function onVisibilityChange() {
        if (document.visibilityState === "hidden") {
            stopPolling();
            // Drop MJPEG src to free server CPU
            for (const g of state.gates) bindGateStream(g);
            const cam = $("#cam-overview");
            if (cam && cam.src) cam.removeAttribute("src");
        } else {
            // Visible again: refresh + resume
            fetchStatus();
            fetchSpots();
            startPolling();
            for (const g of state.gates) bindGateStream(g);
            if (state.activeTab === "live") {
                const cam = $("#cam-overview");
                if (cam && !cam.src) cam.src = "/video/overview";
            }
        }
    }

    // ===== Init =====
    function init() {
        document.addEventListener("click", onClick);
        OverviewOverlay.init();
        TrainingLabel.init();
        document.addEventListener("submit", (e) => {
            if (e.target.id === "add-form") addVehicle(e);
        });
        $("#chk-detect")?.addEventListener("change", toggleDetect);
        document.addEventListener("visibilitychange", onVisibilityChange);
        document.addEventListener("keydown", (e) => {
            if (e.key === "Escape") closeDebug();
        });

        // Initial fetch + render
        fetchStatus();
        fetchSpots();
        fetchVehicles();
        fetchRecentPlates();
        startPolling();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();


/* ===== Map Editor module =====
 * Visual ROI editor cho overview camera + threshold tuner.
 *
 * Schema spot: {id, label, polygon: [[x,y], ...] (>=3 dinh), x1,y1,x2,y2 (bbox auto)}.
 * Toa do polygon = "image space" (kich thuoc frame goc, vd 1280x720). SVG overlay
 * dat viewBox = image size + preserveAspectRatio="xMidYMid meet" -> match
 * can math toImg/toDisplay rieng.
 *
 * 2 mode:
 *   - "edit"  (default): chon polygon -> keo cham tron tai dinh de keo dinh,
 *                        keo than polygon de di chuyen ca vung
 *   - "draw" : cham diem tao polygon moi -> bam Hoan tat / double-click /
 *                        Enter (>=3 dinh). ESC de huy.
 */
const MapEditor = (function () {
    "use strict";
    const api = window.__plsm_api;
    const $ = window.__plsm_$;
    const SVG_NS = "http://www.w3.org/2000/svg";

    const state = {
        mode: "edit",       // "edit" | "draw"
        spots: [],          // [{id, label, polygon: [[x,y],...], x1,y1,x2,y2}]
        nextId: 1,
        selectedId: null,
        snapshot: { url: null, width: 1280, height: 720, loaded: false },
        drawing: null,      // {points: [[x,y],...], cursor: [x,y]}
        drag: null,         // {kind:"vertex"|"body", spotId, vid?, startMouse, origPolygon}
    };

    function img() { return $("#map-snapshot-img"); }
    function svgEl() { return $("#map-overlay"); }
    function emptyMsg() { return $("#map-empty-msg"); }

    // ----- SVG helpers -----
    function svg(tag, attrs) {
        const el = document.createElementNS(SVG_NS, tag);
        for (const k in attrs) el.setAttribute(k, attrs[k]);
        return el;
    }

    function eventToImgCoords(e) {
        const s = svgEl();
        if (!s) return [0, 0];
        const pt = s.createSVGPoint();
        pt.x = e.clientX !== undefined ? e.clientX : e.touches?.[0]?.clientX;
        pt.y = e.clientY !== undefined ? e.clientY : e.touches?.[0]?.clientY;
        const ctm = s.getScreenCTM();
        if (!ctm) return [pt.x, pt.y];
        const r = pt.matrixTransform(ctm.inverse());
        return [r.x, r.y];
    }

    // ----- Polygon utils -----
    function recomputeBbox(s) {
        const xs = s.polygon.map(p => p[0]);
        const ys = s.polygon.map(p => p[1]);
        s.x1 = Math.min.apply(null, xs);
        s.x2 = Math.max.apply(null, xs);
        s.y1 = Math.min.apply(null, ys);
        s.y2 = Math.max.apply(null, ys);
    }

    function clampInt(v, lo, hi) {
        return Math.max(lo, Math.min(hi, Math.round(v)));
    }

    function polygonCentroid(poly) {
        const xs = poly.map(p => p[0]);
        const ys = poly.map(p => p[1]);
        return [
            xs.reduce((a, b) => a + b, 0) / xs.length,
            ys.reduce((a, b) => a + b, 0) / ys.length,
        ];
    }

    // ----- Render -----
    function render() {
        const s = svgEl();
        if (!s) return;

        // Update viewBox to match snapshot dim (one-off after snapshot loaded)
        s.setAttribute("viewBox",
            `0 0 ${state.snapshot.width} ${state.snapshot.height}`);

        const empty = emptyMsg();
        if (empty) empty.style.display = state.snapshot.loaded ? "none" : "";

        // Clear + rebuild
        while (s.firstChild) s.removeChild(s.firstChild);

        // Spots
        for (const sp of state.spots) {
            const sel = state.selectedId === sp.id;
            const g = svg("g", { class: "map-spot-group" + (sel ? " selected" : "") });

            const points = sp.polygon.map(p => `${p[0]},${p[1]}`).join(" ");
            const poly = svg("polygon", {
                class: "map-spot-poly",
                "data-spot-id": sp.id,
                points,
            });
            g.appendChild(poly);

            const [cx, cy] = polygonCentroid(sp.polygon);
            const lbl = svg("text", {
                class: "map-spot-label",
                x: cx, y: cy,
                "text-anchor": "middle",
                "dominant-baseline": "central",
            });
            lbl.textContent = sp.label;
            g.appendChild(lbl);

            // Vertex handles when selected
            if (sel) {
                for (let i = 0; i < sp.polygon.length; i++) {
                    const [vx, vy] = sp.polygon[i];
                    const c = svg("circle", {
                        class: "map-vertex-handle",
                        cx: vx, cy: vy, r: 8,
                        "data-spot-id": sp.id,
                        "data-vid": i,
                    });
                    g.appendChild(c);
                }
            }
            s.appendChild(g);
        }

        // Drawing preview
        if (state.drawing) {
            const dg = svg("g", { class: "map-drawing" });
            const pts = state.drawing.points;
            if (pts.length > 0) {
                const allPts = pts.map(p => `${p[0]},${p[1]}`).join(" ");
                dg.appendChild(svg("polyline", {
                    class: "map-drawing-line",
                    points: allPts,
                    fill: "none",
                }));
                // Rubber band tu diem cuoi den cursor
                const last = pts[pts.length - 1];
                dg.appendChild(svg("line", {
                    class: "map-drawing-rubber",
                    x1: last[0], y1: last[1],
                    x2: state.drawing.cursor[0], y2: state.drawing.cursor[1],
                }));
                // Close-line preview khi >=3 diem
                if (pts.length >= 3) {
                    const first = pts[0];
                    dg.appendChild(svg("line", {
                        class: "map-drawing-rubber close",
                        x1: state.drawing.cursor[0], y1: state.drawing.cursor[1],
                        x2: first[0], y2: first[1],
                    }));
                }
                // Vertex dots
                for (const [x, y] of pts) {
                    dg.appendChild(svg("circle", {
                        class: "map-drawing-vertex",
                        cx: x, cy: y, r: 6,
                    }));
                }
            }
            s.appendChild(dg);
        }

        renderTable();
        renderToolbar();
    }

    function renderTable() {
        const tbody = $("#map-spots-body");
        if (!tbody) return;
        tbody.innerHTML = "";
        for (const s of state.spots) {
            const tr = document.createElement("tr");
            tr.dataset.spotId = String(s.id);
            if (state.selectedId === s.id) tr.classList.add("selected");
            tr.innerHTML = `
                <td>${s.id}</td>
                <td><input type="text" data-spot-id="${s.id}" data-spot-field="label"
                       value="${escAttr(s.label)}" maxlength="20"></td>
                <td>${s.polygon.length} dinh</td>
                <td>${s.x1},${s.y1} - ${s.x2},${s.y2}</td>
                <td class="edge-col" data-spot-id="${s.id}">--</td>
                <td class="state-col" data-spot-id="${s.id}">--</td>
                <td><button class="btn-del" data-action="map-delete-spot"
                       data-spot-id="${s.id}">x</button></td>`;
            tbody.appendChild(tr);
        }
    }

    function renderToolbar() {
        const info = $("#map-mode-info");
        if (info) {
            if (state.mode === "draw") {
                const n = state.drawing ? state.drawing.points.length : 0;
                info.textContent = `Draw mode (${n} dinh)`;
                info.className = "map-mode-info draw";
            } else {
                info.textContent = state.selectedId !== null
                    ? `Edit mode - selected #${state.selectedId}`
                    : "Edit mode";
                info.className = "map-mode-info edit";
            }
        }
        for (const btn of document.querySelectorAll("[data-mode]")) {
            btn.classList.toggle("active", btn.dataset.mode === state.mode);
        }
    }

    function escAttr(v) {
        return String(v).replace(/[&<>"']/g, c =>
            ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    }

    // ----- Snapshot -----
    async function takeSnapshot() {
        const i = img();
        if (!i) return;
        const url = `/api/snapshot/overview?_t=${Date.now()}`;
        try {
            const res = await fetch(url);
            if (!res.ok) {
                const data = await res.json().catch(() => ({ error: "fetch fail" }));
                alert("Snapshot loi: " + (data.error || res.status));
                return;
            }
            const w = parseInt(res.headers.get("X-Frame-Width") || "1280", 10);
            const h = parseInt(res.headers.get("X-Frame-Height") || "720", 10);
            const blob = await res.blob();
            if (state.snapshot.url) URL.revokeObjectURL(state.snapshot.url);
            state.snapshot.url = URL.createObjectURL(blob);
            state.snapshot.width = w;
            state.snapshot.height = h;
            i.src = state.snapshot.url;
            i.onload = () => { state.snapshot.loaded = true; render(); };
        } catch (e) {
            alert("Snapshot exception: " + e.message);
        }
    }

    async function reload() {
        const r = await api("/api/parking-map");
        if (!r.ok || !r.data) { alert("Reload fail"); return; }
        state.spots = (r.data.spots || []).map(s => ({
            id: s.id,
            label: s.label,
            polygon: (s.polygon || []).map(p => [p[0], p[1]]),
            x1: s.x1, y1: s.y1, x2: s.x2, y2: s.y2,
        }));
        // Backfill bbox neu thieu
        for (const s of state.spots) {
            if (typeof s.x1 !== "number") recomputeBbox(s);
        }
        state.nextId = state.spots.reduce((m, s) => Math.max(m, s.id), 0) + 1;
        state.selectedId = null;
        const t = r.data.threshold;
        if (t != null) {
            $("#threshold-slider").value = t;
            $("#threshold-input").value = t;
        }
        render();
    }

    async function save() {
        // Pull labels tu inputs
        for (const inp of document.querySelectorAll('[data-spot-field="label"]')) {
            const sid = parseInt(inp.dataset.spotId, 10);
            const sp = state.spots.find(s => s.id === sid);
            if (sp) sp.label = (inp.value || "").trim() || sp.label;
        }
        // Send polygon-shape spots
        const payload = {
            spots: state.spots.map(s => ({
                id: s.id, label: s.label,
                polygon: s.polygon,
            })),
        };
        const r = await api("/api/parking-map", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (!r.ok || !r.data?.success) {
            alert("Save fail: " + ((r.data && r.data.error) || "unknown"));
            return;
        }
        alert(`Saved ${r.data.count} spots OK`);
        // Reload tu server (giu shape chuan)
        state.spots = r.data.spots.map(s => ({
            id: s.id, label: s.label,
            polygon: (s.polygon || []).map(p => [p[0], p[1]]),
            x1: s.x1, y1: s.y1, x2: s.x2, y2: s.y2,
        }));
        render();
    }

    function deleteSpot(id) {
        state.spots = state.spots.filter(s => s.id !== id);
        if (state.selectedId === id) state.selectedId = null;
        render();
    }

    // ----- Mode + Drawing -----
    function setMode(newMode) {
        if (newMode !== "edit" && newMode !== "draw") return;
        if (state.mode === "draw" && newMode !== "draw") {
            cancelDrawing();
        }
        state.mode = newMode;
        if (newMode === "draw") {
            state.selectedId = null;
        }
        render();
    }

    function finishDrawing() {
        if (!state.drawing || state.drawing.points.length < 3) {
            alert("Polygon can it nhat 3 dinh");
            return;
        }
        const id = state.nextId++;
        const label = pickLabel();
        const W = state.snapshot.width, H = state.snapshot.height;
        const polygon = state.drawing.points.map(([x, y]) => [
            clampInt(x, 0, W), clampInt(y, 0, H),
        ]);
        const sp = { id, label, polygon };
        recomputeBbox(sp);
        // Bao dam bbox >= 2px (validate o backend cung kiem tra)
        if (sp.x2 - sp.x1 < 2 || sp.y2 - sp.y1 < 2) {
            alert("Polygon qua nho. Hay ve to hon.");
            state.nextId--;
            return;
        }
        state.spots.push(sp);
        state.drawing = null;
        state.mode = "edit";
        state.selectedId = id;
        render();
    }

    function cancelDrawing() {
        state.drawing = null;
        render();
    }

    function pickLabel() {
        const taken = new Set(state.spots.map(s => s.label));
        for (const r of "ABCD") {
            for (let i = 1; i <= 9; i++) {
                const n = `${r}${i}`;
                if (!taken.has(n)) return n;
            }
        }
        for (let i = state.spots.length + 1; i < 999; i++) {
            const n = `S${i}`;
            if (!taken.has(n)) return n;
        }
        return "X";
    }

    // ----- Threshold -----
    async function applyThreshold() {
        const val = parseInt($("#threshold-input").value, 10);
        const persist = $("#threshold-persist").checked;
        if (!Number.isFinite(val)) { alert("Threshold invalid"); return; }
        const r = await api("/api/detection/threshold", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ threshold: val, persist }),
        });
        if (!r.ok || !r.data?.success) {
            alert("Apply fail: " + ((r.data && r.data.error) || "unknown"));
            return;
        }
        const flag = r.data.persisted ? " (persisted)" : " (runtime)";
        flashThresholdResult(`Applied threshold=${r.data.threshold}${flag}`, "ok");
    }

    async function previewThreshold() {
        const r = await api("/api/parking-map/preview");
        if (!r.ok || !r.data) {
            flashThresholdResult("Preview fail: " +
                ((r.data && r.data.error) || "no overview cam"), "err");
            return;
        }
        const thr = r.data.threshold;
        const spots = r.data.spots || [];
        let occ = 0;
        for (const s of spots) {
            const edgeCol = document.querySelector(`.edge-col[data-spot-id="${s.id}"]`);
            const stateCol = document.querySelector(`.state-col[data-spot-id="${s.id}"]`);
            if (edgeCol) edgeCol.textContent = `${s.edge_count}/${thr}`;
            if (stateCol) {
                stateCol.textContent = s.is_occupied ? "OCCUPIED" : "free";
                stateCol.className = "state-col " + (s.is_occupied ? "occ" : "free");
            }
            if (s.is_occupied) occ++;
        }
        flashThresholdResult(`Preview: ${occ}/${spots.length} occupied at threshold=${thr}`, "ok");
    }

    function flashThresholdResult(msg, cls) {
        const el = $("#threshold-preview-result");
        if (!el) return;
        el.textContent = msg;
        el.className = "threshold-preview " + (cls || "");
    }

    // ----- Pointer events -----
    function onPointerDown(e) {
        if (!state.snapshot.loaded) return;
        if (e.target.closest("input,button")) return;
        e.preventDefault();
        const [ix, iy] = eventToImgCoords(e);

        if (state.mode === "draw") {
            if (!state.drawing) state.drawing = { points: [], cursor: [ix, iy] };
            state.drawing.points.push([ix, iy]);
            state.drawing.cursor = [ix, iy];
            render();
            return;
        }

        // EDIT mode
        // 1. Vertex handle?
        const handle = e.target.closest(".map-vertex-handle");
        if (handle) {
            const sid = parseInt(handle.dataset.spotId, 10);
            const vid = parseInt(handle.dataset.vid, 10);
            const sp = state.spots.find(s => s.id === sid);
            if (!sp) return;
            state.drag = {
                kind: "vertex", spotId: sid, vid,
                startMouse: [ix, iy],
                origPolygon: sp.polygon.map(p => [p[0], p[1]]),
            };
            state.selectedId = sid;
            render();
            return;
        }

        // 2. Polygon body?
        const poly = e.target.closest(".map-spot-poly");
        if (poly) {
            const sid = parseInt(poly.dataset.spotId, 10);
            const sp = state.spots.find(s => s.id === sid);
            if (!sp) return;
            state.selectedId = sid;
            state.drag = {
                kind: "body", spotId: sid,
                startMouse: [ix, iy],
                origPolygon: sp.polygon.map(p => [p[0], p[1]]),
            };
            render();
            return;
        }

        // 3. Empty area: deselect
        state.selectedId = null;
        state.drag = null;
        render();
    }

    function onPointerMove(e) {
        if (state.mode === "draw" && state.drawing) {
            const [ix, iy] = eventToImgCoords(e);
            state.drawing.cursor = [ix, iy];
            render();
            return;
        }
        if (!state.drag) return;
        e.preventDefault();
        const [ix, iy] = eventToImgCoords(e);
        const dx = ix - state.drag.startMouse[0];
        const dy = iy - state.drag.startMouse[1];
        const sp = state.spots.find(s => s.id === state.drag.spotId);
        if (!sp) return;

        if (state.drag.kind === "vertex") {
            const i = state.drag.vid;
            sp.polygon[i] = [
                state.drag.origPolygon[i][0] + dx,
                state.drag.origPolygon[i][1] + dy,
            ];
        } else {
            sp.polygon = state.drag.origPolygon.map(p => [p[0] + dx, p[1] + dy]);
        }
        recomputeBbox(sp);
        render();
    }

    function onPointerUp(e) {
        if (!state.drag) return;
        const sp = state.spots.find(s => s.id === state.drag.spotId);
        if (sp) {
            const W = state.snapshot.width, H = state.snapshot.height;
            sp.polygon = sp.polygon.map(([x, y]) => [
                clampInt(x, 0, W), clampInt(y, 0, H),
            ]);
            recomputeBbox(sp);
        }
        state.drag = null;
        render();
    }

    function onDblClick(e) {
        if (state.mode === "draw" && state.drawing && state.drawing.points.length >= 3) {
            finishDrawing();
        }
    }

    function onKey(e) {
        // Bo qua khi typing trong input/textarea
        const tag = (e.target.tagName || "").toLowerCase();
        if (tag === "input" || tag === "textarea") return;
        if (e.key === "Escape") {
            if (state.drawing) cancelDrawing();
            else if (state.mode === "draw") setMode("edit");
        } else if (e.key === "Enter" && state.mode === "draw" && state.drawing
                   && state.drawing.points.length >= 3) {
            finishDrawing();
        } else if (e.key === "Delete" && state.selectedId !== null && state.mode === "edit") {
            deleteSpot(state.selectedId);
        }
    }

    // ----- Init -----
    let attached = false;
    function attachOnce() {
        if (attached) return;
        attached = true;
        const s = svgEl();
        if (!s) return;
        s.addEventListener("mousedown", onPointerDown);
        document.addEventListener("mousemove", onPointerMove);
        document.addEventListener("mouseup", onPointerUp);
        s.addEventListener("dblclick", onDblClick);
        s.addEventListener("touchstart", onPointerDown, { passive: false });
        document.addEventListener("touchmove", onPointerMove, { passive: false });
        document.addEventListener("touchend", onPointerUp);
        document.addEventListener("keydown", onKey);

        const slider = $("#threshold-slider");
        const num = $("#threshold-input");
        if (slider && num) {
            slider.addEventListener("input", () => { num.value = slider.value; });
            num.addEventListener("input", () => { slider.value = num.value; });
        }
    }

    async function onTabActive() {
        attachOnce();
        if (!state.spots.length) await reload();
        render();
    }

    return {
        takeSnapshot, reload, save, deleteSpot,
        setMode, finishDrawing, cancelDrawing,
        applyThreshold, previewThreshold, onTabActive,
    };
})();
