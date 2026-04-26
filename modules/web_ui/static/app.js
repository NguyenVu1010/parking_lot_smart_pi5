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
