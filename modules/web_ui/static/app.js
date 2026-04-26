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
    if (!d) return;
    document.getElementById("free-count").textContent = d.free_spots;
    document.getElementById("total-count").textContent = d.total_spots;
    document.getElementById("active-count").textContent = d.active_vehicles;

    const label = document.getElementById("mode-label");
    label.textContent = d.mode === "whitelist" ? "Whitelist" : "Cho tat ca";
    label.className = "badge" + (d.mode === "whitelist" ? " whitelist" : "");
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

async function scanPlate() {
    const res = await api("/api/plate/scan", {method: "POST"});
    if (!res) return;

    // Show annotated frame
    const frameImg = document.getElementById("scan-frame-img");
    if (res.frame) {
        frameImg.src = "data:image/jpeg;base64," + res.frame;
        frameImg.alt = "Scan result";
    }

    // Show plate info
    const plateImg = document.getElementById("scan-plate-img");
    const plateText = document.getElementById("scan-plate-text");
    const confText = document.getElementById("scan-conf");

    if (res.detected && res.plate_number) {
        if (res.plate_image) {
            plateImg.src = "data:image/jpeg;base64," + res.plate_image;
        }
        plateText.textContent = res.plate_number;
        plateText.style.color = "var(--green)";
        confText.textContent = (res.confidence * 100).toFixed(0) + "%";
    } else if (res.detected) {
        plateText.textContent = "Phat hien bien - chua doc duoc";
        plateText.style.color = "var(--orange)";
        confText.textContent = "";
        if (res.plate_image) {
            plateImg.src = "data:image/jpeg;base64," + res.plate_image;
        }
    } else {
        plateText.textContent = "Khong phat hien bien so";
        plateText.style.color = "var(--text-dim)";
        confText.textContent = "";
    }

    fetchRecentPlates();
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
fetchSpots();
fetchLog();
fetchVehicles();
fetchRecentPlates();

setInterval(fetchStatus, 2000);
setInterval(fetchSpots, 2000);
setInterval(fetchLog, 5000);
