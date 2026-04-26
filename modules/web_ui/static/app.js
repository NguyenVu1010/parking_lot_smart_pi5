/* PLsm Dashboard - Frontend */

// ===== Fetch Helpers =====

async function api(url, opts) {
    try {
        const res = await fetch(url, opts);
        return await res.json();
    } catch (e) {
        console.error("API error:", url, e);
        return null;
    }
}

// ===== Status =====

async function fetchStatus() {
    const d = await api("/api/status");
    const healthDot = document.getElementById("health-dot");
    if (!d) {
        if (healthDot) healthDot.className = "health-dot err";
        return;
    }
    document.getElementById("free-count").textContent = d.free_spots;
    document.getElementById("total-count").textContent = d.total_spots;
    document.getElementById("active-count").textContent = d.active_vehicles;

    const label = document.getElementById("mode-label");
    label.textContent = d.mode === "whitelist" ? "Whitelist" : "Cho tat ca";
    label.className = "badge" + (d.mode === "whitelist" ? " whitelist" : "");

    // Overall health: scanner ready + (IR available OR IR disabled)
    if (healthDot) {
        const ok = d.scanner_ready && (d.ir_sensor_available || !d.ir_sensor_enabled);
        healthDot.className = "health-dot " + (ok ? "ok" : (d.scanner_ready ? "warn" : "err"));
        healthDot.title = `Scanner: ${d.scanner_ready ? "OK" : "OFF"} | IR: ${d.ir_sensor_enabled ? (d.ir_sensor_available ? "live" : "stub") : "disabled"}`;
    }

    // Trigger button enable/disable based on handler availability
    const btnTrig = document.querySelector(".btn-trigger");
    if (btnTrig) btnTrig.disabled = !d.ir_sensor_enabled;

    // Show warning banner neu recognizer khong load duoc
    const warnBanner = document.getElementById("recognizer-warn");
    if (warnBanner) warnBanner.classList.toggle("hidden", d.scanner_ready);
}

async function fetchIRStatus() {
    const d = await api("/api/ir/status");
    const dot = document.getElementById("ir-dot");
    const text = document.getElementById("ir-status-text");
    if (!d || !dot || !text) return;
    if (!d.enabled) {
        dot.className = "ir-dot disabled";
        text.textContent = "Disabled";
    } else if (!d.available) {
        dot.className = "ir-dot disabled";
        text.textContent = "Stub mode";
    } else if (d.triggered_now) {
        dot.className = "ir-dot triggered";
        text.textContent = "TRIGGERED";
    } else {
        dot.className = "ir-dot live";
        const stats = d.stats || {};
        text.textContent = `Idle (${stats.opened || 0} opened / ${stats.triggers || 0})`;
    }
}

// ===== Parking Spots Grid =====

async function fetchSpots() {
    const spots = await api("/api/spots");
    if (!spots) return;
    const grid = document.getElementById("spots-grid");

    if (grid.children.length !== spots.length) {
        grid.innerHTML = "";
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
        if (el) {
            el.className = "spot " + (s.is_occupied === "1" ? "occupied" : "free");
        }
    }
}

// ===== Parking Log =====

async function fetchLog() {
    const rows = await api("/api/log?limit=30");
    if (!rows) return;
    const tbody = document.getElementById("log-body");
    tbody.innerHTML = "";
    for (const r of rows) {
        const tr = document.createElement("tr");
        const ts = r.timestamp ? r.timestamp.replace("T", " ").slice(0, 19) : "";
        const cls = r.action === "IN" ? "action-in" : "action-out";
        const tdTs = document.createElement("td");
        tdTs.textContent = ts;
        const tdPlate = document.createElement("td");
        tdPlate.textContent = r.plate_number;
        const tdAction = document.createElement("td");
        tdAction.className = cls;
        tdAction.textContent = r.action;
        tr.appendChild(tdTs); tr.appendChild(tdPlate); tr.appendChild(tdAction);
        tbody.appendChild(tr);
    }
}

// ===== Whitelist =====

async function fetchVehicles() {
    const rows = await api("/api/vehicles");
    if (!rows) return;
    const tbody = document.getElementById("wl-body");
    tbody.innerHTML = "";
    for (const r of rows) {
        const tr = document.createElement("tr");
        const tdPlate = document.createElement("td");
        tdPlate.textContent = r.plate_number;
        const tdOwner = document.createElement("td");
        tdOwner.textContent = r.owner_name || "";
        const tdAct = document.createElement("td");
        const btn = document.createElement("button");
        btn.className = "btn-del";
        btn.textContent = "×";
        btn.onclick = () => removeVehicle(r.plate_number);
        tdAct.appendChild(btn);
        tr.appendChild(tdPlate); tr.appendChild(tdOwner); tr.appendChild(tdAct);
        tbody.appendChild(tr);
    }
}

async function addVehicle(e) {
    e.preventDefault();
    const plate = document.getElementById("input-plate").value.trim();
    const owner = document.getElementById("input-owner").value.trim();
    if (!plate) return;

    const res = await api("/api/vehicles", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({plate_number: plate, owner_name: owner}),
    });
    if (res && res.success) {
        document.getElementById("input-plate").value = "";
        document.getElementById("input-owner").value = "";
        fetchVehicles();
    } else {
        alert(res ? res.error : "Loi ket noi");
    }
}

async function removeVehicle(plate) {
    const res = await api("/api/vehicles/" + encodeURIComponent(plate), {
        method: "DELETE",
    });
    if (res && res.success) fetchVehicles();
}

// ===== Barrier =====

async function barrierOpen() {
    await api("/api/barrier/open", {method: "POST"});
}

async function barrierClose() {
    await api("/api/barrier/close", {method: "POST"});
}

// ===== Mode Toggle =====

async function toggleMode() {
    const d = await api("/api/mode");
    if (!d) return;
    const newMode = d.mode === "all" ? "whitelist" : "all";
    await api("/api/mode", {
        method: "PUT",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({mode: newMode}),
    });
    fetchStatus();
}

// ===== Plate Detection =====

let _autoScanTimer = null;

function _setScanLoading(on) {
    const wrap = document.getElementById("scan-frame-wrap");
    if (!wrap) return;
    wrap.classList.toggle("loading", !!on);
    if (on) {
        wrap.classList.remove("has-result", "denied");
    }
}

function _renderScanResult(res, opts) {
    opts = opts || {};
    const wrap = document.getElementById("scan-frame-wrap");
    const frameImg = document.getElementById("scan-frame-img");
    const plateImg = document.getElementById("scan-plate-img");
    const plateText = document.getElementById("scan-plate-text");
    const confText = document.getElementById("scan-conf");
    const overlay = document.getElementById("trigger-overlay");
    const meta = document.getElementById("trigger-meta");

    if (wrap) wrap.classList.remove("loading");

    if (res.frame) {
        frameImg.src = "data:image/jpeg;base64," + res.frame;
        frameImg.alt = "Scan output";
    }
    if (res.plate_image) {
        plateImg.src = "data:image/jpeg;base64," + res.plate_image;
        plateImg.style.display = "";
    } else {
        plateImg.removeAttribute("src");
        plateImg.style.display = "none";
    }

    // Visual frame highlight: green = OK detect, red = denied/error
    if (wrap) {
        wrap.classList.remove("has-result", "denied");
        if (opts.isTrigger) {
            if (res.allowed) wrap.classList.add("has-result");
            else if (res.plate_number || res.error) wrap.classList.add("denied");
        } else if (res.plate_number) {
            wrap.classList.add("has-result");
        }
    }

    if (res.plate_number) {
        plateText.textContent = res.plate_number;
        plateText.style.color = "var(--green)";
        confText.textContent = (res.confidence * 100).toFixed(0) + "% confidence";
    } else {
        plateText.textContent = res.error === "cooldown" ? "(cooldown)" : "Khong phat hien bien so";
        plateText.style.color = "var(--text-dim)";
        confText.textContent = "";
    }

    // Overlay status (chỉ cho trigger flow)
    if (opts.isTrigger) {
        let cls = "empty", label = "";
        if (res.error === "cooldown") {
            cls = "cooldown"; label = "COOLDOWN - thu lai sau";
        } else if (res.allowed && res.opened) {
            cls = "allowed"; label = "✓ ALLOWED - barrier opened";
        } else if (res.allowed) {
            cls = "allowed"; label = "✓ ALLOWED";
        } else if (res.plate_number) {
            cls = "denied"; label = "✗ DENIED - khong trong whitelist";
        } else if (res.error) {
            cls = "denied"; label = res.error;
        }
        overlay.className = "trigger-overlay " + cls;
        overlay.textContent = label;

        const rows = [
            ["Source", opts.source || "trigger"],
            ["Allowed", res.allowed ? "Yes" : "No"],
            ["Barrier", res.opened ? "Opened" : "Not opened"],
            ["DB log", res.logged ? "Saved" : "Skip"],
        ];
        meta.innerHTML = "";
        for (const [k, v] of rows) {
            const div = document.createElement("div");
            div.className = "row";
            const left = document.createElement("span"); left.textContent = k;
            const right = document.createElement("span"); right.textContent = v;
            div.appendChild(left); div.appendChild(right);
            meta.appendChild(div);
        }
    } else {
        overlay.className = "trigger-overlay empty";
        meta.innerHTML = "";
    }

    fetchRecentPlates();
    fetchLog();
    fetchIRStatus();
}

async function scanPlate() {
    _setScanLoading(true);
    try {
        const res = await api("/api/plate/scan", {method: "POST"});
        if (!res) {
            _setScanLoading(false);
            return;
        }
        _renderScanResult(res, {isTrigger: false});
    } catch (e) {
        console.error("Scan fail:", e);
        _setScanLoading(false);
    }
}

// ===== Debug Scan =====

async function debugScan() {
    const modal = document.getElementById("debug-modal");
    const info = document.getElementById("debug-info");
    info.innerHTML = "<div>Dang chup va phan tich...</div>";
    modal.classList.remove("hidden");

    try {
        const res = await fetch("/api/plate/scan/debug", {method: "POST"});
        const data = await res.json();
        if (!data.success) {
            info.innerHTML = `<div class="err">Error: ${data.error || "unknown"}</div>`;
            return;
        }
        document.getElementById("debug-raw").src = "data:image/jpeg;base64," + data.raw_frame;
        document.getElementById("debug-ann").src = "data:image/jpeg;base64," + data.annotated_frame;
        _renderDebugInfo(data.debug);
    } catch (e) {
        info.innerHTML = `<div class="err">Exception: ${e}</div>`;
    }
}

function _renderDebugInfo(d) {
    const info = document.getElementById("debug-info");
    if (!d) { info.innerHTML = "<div class='err'>No debug data</div>"; return; }
    const fs = d.frame_size ? `${d.frame_size[0]}x${d.frame_size[1]}` : "?";
    const detectCls = d.detect_count > 0 ? "ok" : "err";
    const finalCls = d.final_plate ? "ok" : "warn";

    let html = "";
    html += '<div class="section">';
    html += '<h4>Camera frame</h4>';
    html += `<div class="row"><span>Resolution</span><span>${fs}</span></div>`;
    html += `<div class="row"><span>Recognizer available</span><span class="${d.available ? 'ok' : 'err'}">${d.available}</span></div>`;
    html += '</div>';

    html += '<div class="section">';
    html += `<h4>YOLO plate detect (lower threshold = 0.10 trong debug)</h4>`;
    html += `<div class="row"><span>Bbox count</span><span class="${detectCls}">${d.detect_count}</span></div>`;
    if (d.detect_boxes && d.detect_boxes.length) {
        html += '<ul class="bbox-list">';
        for (const b of d.detect_boxes) {
            const c = b.confidence;
            const cls = c >= 0.6 ? "ok" : (c >= 0.3 ? "warn" : "err");
            html += `<li><span class="${cls}">conf=${c.toFixed(3)}</span> bbox=(${b.xmin},${b.ymin})-(${b.xmax},${b.ymax}) size=${b.xmax-b.xmin}x${b.ymax-b.ymin}</li>`;
        }
        html += '</ul>';
    } else {
        html += '<div class="err">→ Khong detect duoc plate region. Kiem tra: anh sang/contrast/khoang cach/goc nghieng cua plate trong frame.</div>';
    }
    html += '</div>';

    if (d.ocr_attempts && d.ocr_attempts.length) {
        html += '<div class="section">';
        html += `<h4>OCR attempts (4 deskew variants)</h4>`;
        html += '<ul class="ocr-list">';
        for (const a of d.ocr_attempts) {
            let line = `cc=${a.cc}, ct=${a.ct}: `;
            if (a.deskew_error) {
                line += `<span class="err">deskew error: ${a.deskew_error}</span>`;
            } else if (a.ocr_exception) {
                line += `<span class="err">ocr exception: ${a.ocr_exception}</span>`;
            } else {
                const charsCls = a.chars_detected >= 7 ? "ok" : "warn";
                const plateCls = a.parsed_plate && a.parsed_plate !== "unknown" ? "ok" : "warn";
                line += `<span class="${charsCls}">chars=${a.chars_detected}</span> avg_conf=${a.avg_conf.toFixed(2)} → <span class="${plateCls}">${a.parsed_plate}</span>`;
            }
            html += `<li>${line}</li>`;
        }
        html += '</ul>';
        html += '</div>';
    }

    html += '<div class="section">';
    html += `<h4>Final result</h4>`;
    html += `<div class="row"><span>Plate</span><span class="${finalCls}">${d.final_plate || "(none)"}</span></div>`;
    html += `<div class="row"><span>Confidence</span><span>${(d.final_confidence * 100).toFixed(0)}%</span></div>`;
    html += '</div>';

    // Hint
    if (!d.detect_count) {
        html += '<div class="section warn">';
        html += '<h4>Goi y khac phuc khi quay vao man hinh</h4>';
        html += '<ul style="padding-left:20px"><li>Tat den flash, giam glare tu man hinh</li>';
        html += '<li>Thu xa man hinh hon (plate trong frame phai >100x40px)</li>';
        html += '<li>Goc thang voi man hinh, tranh nghieng</li>';
        html += '<li>Tang anh sang phong, cv2 expose man hinh tu sang -> may bi over-expose</li>';
        html += '<li>Tu kiem tra raw frame ben trai - neu mo/over-exposed thi camera la van de</li></ul>';
        html += '</div>';
    } else if (d.detect_count > 0 && !d.final_plate) {
        html += '<div class="section warn">';
        html += '<h4>YOLO detect duoc plate nhung OCR fail</h4>';
        html += '<ul style="padding-left:20px"><li>Plate qua nho/mo trong frame -> kho doc tung char</li>';
        html += '<li>Thu giam recognition.ocr_conf trong config tu 0.6 → 0.3</li>';
        html += '<li>Tang resolution frame neu duoc</li>';
        html += '<li>Thu zoom in vao plate dang quay</li></ul>';
        html += '</div>';
    }

    info.innerHTML = html;
}

function closeDebug() {
    document.getElementById("debug-modal").classList.add("hidden");
}

async function triggerIR() {
    const btn = document.querySelector(".btn-trigger");
    if (btn) { btn.disabled = true; btn.textContent = "..."; }
    _setScanLoading(true);
    try {
        const res = await fetch("/api/ir/trigger", {method: "POST"});
        const data = await res.json();
        if (res.status === 429) {
            data.error = "cooldown";
            data.success = false;
        }
        _renderScanResult(data, {isTrigger: true, source: "manual_web"});
    } catch (e) {
        console.error("Trigger fail:", e);
        _setScanLoading(false);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<span class="dot-trigger"></span> Trigger';
        }
    }
}

async function fetchRecentPlates() {
    const rows = await api("/api/plate/recent?limit=20");
    if (!rows) return;
    const tbody = document.getElementById("plates-body");
    tbody.innerHTML = "";
    for (const r of rows) {
        const tr = document.createElement("tr");
        const tdTs = document.createElement("td");
        tdTs.textContent = r.timestamp || "";
        const tdPlate = document.createElement("td");
        const strong = document.createElement("strong");
        strong.textContent = r.plate_number || "";
        tdPlate.appendChild(strong);
        const tdConf = document.createElement("td");
        tdConf.textContent = (r.confidence * 100).toFixed(0) + "%";
        tr.appendChild(tdTs); tr.appendChild(tdPlate); tr.appendChild(tdConf);
        tbody.appendChild(tr);
    }
}

function toggleAutoScan() {
    const chk = document.getElementById("chk-autoscan");
    if (chk.checked) {
        scanPlate();
        _autoScanTimer = setInterval(scanPlate, 3000);
    } else {
        if (_autoScanTimer) clearInterval(_autoScanTimer);
        _autoScanTimer = null;
    }
}

function toggleDetect() {
    const chk = document.getElementById("chk-detect");
    const img = document.getElementById("cam-gate");
    img.src = chk.checked ? "/video/gate/detect" : "/video/gate";
}

// ===== Tab switching =====

function switchTab(name) {
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
    document.querySelectorAll(".tab-pane").forEach(p => p.classList.toggle("active", p.id === "tab-" + name));
    // Lazy refresh per tab
    if (name === "logs") { fetchLog(); fetchRecentPlates(); }
    else if (name === "vehicles") { fetchVehicles(); }
    else if (name === "settings") { fetchStoreStatus(); }
}

// ===== Store / Retention =====

async function fetchStoreStatus() {
    const d = await api("/api/store/status");
    if (!d) return;
    const grid = document.getElementById("store-stats");
    grid.innerHTML = "";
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
        div.appendChild(v); div.appendChild(l);
        grid.appendChild(div);
    }

    const info = document.getElementById("retention-info");
    if (!d.retention_enabled) {
        info.innerHTML = '<div class="hint">Retention scheduler disabled. Enable trong config.yaml: <code>retention.enabled: true</code></div>';
    } else {
        const s = d.retention_stats || {};
        info.innerHTML = `
            <div class="row"><span>Keep days</span><span>${s.keep_days || "?"}</span></div>
            <div class="row"><span>Interval</span><span>${s.interval_hours || "?"} hours</span></div>
            <div class="row"><span>Last run</span><span>${s.last_run || "(never)"}</span></div>
            <div class="row"><span>Last log removed</span><span>${s.last_log_removed ?? 0}</span></div>
            <div class="row"><span>Last plates removed</span><span>${s.last_plates_removed ?? 0}</span></div>
        `;
    }
}

async function clearStore() {
    const target = document.getElementById("clear-target").value;
    const daysInput = document.getElementById("clear-days").value.trim();
    const older_than_days = daysInput === "" ? null : parseInt(daysInput);
    const result = document.getElementById("clear-result");

    let msg = `Xoa ${target}`;
    if (older_than_days) msg += ` cu hon ${older_than_days} ngay`;
    else msg += " (TOAN BO)";
    if (target === "vehicles" || (target === "all" && !older_than_days)) {
        if (!confirm(msg + " - khong the undo. Tiep tuc?")) return;
    }

    result.className = "clear-result";
    result.textContent = "Dang xoa...";
    result.style.display = "block";

    try {
        const res = await fetch("/api/store/clear", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({target, older_than_days}),
        });
        const data = await res.json();
        if (data.success) {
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
            result.textContent = "Loi: " + data.error;
        }
    } catch (e) {
        result.className = "clear-result err";
        result.textContent = "Exception: " + e;
    }
}

async function runRetentionNow() {
    const data = await api("/api/store/retention/run", {method: "POST"});
    if (!data) return;
    if (data.success) {
        alert(`Retention OK: ${data.log_removed} log + ${data.plates_removed} plates xoa (kept ${data.keep_days} days)`);
        fetchStoreStatus();
    } else {
        alert("Loi: " + data.error);
    }
}

// ===== Init & Polling =====

fetchStatus();
fetchIRStatus();
fetchSpots();
fetchLog();
fetchVehicles();
fetchRecentPlates();

setInterval(fetchStatus, 2000);
setInterval(fetchIRStatus, 1500);    // poll IR nhanh hon de thay realtime "TRIGGERED"
setInterval(fetchSpots, 2000);
setInterval(fetchLog, 5000);
