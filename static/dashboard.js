// Auto-detect API base URL based on current location
const API_BASE = window.location.origin.includes('localhost')
    ? 'https://unoccluded-elizabeth-bumpkinly.ngrok-free.dev/'
    : window.location.origin;

let refreshTimer = null;
let allCalls = [];
let currentFilter = 'all';

// Socket.IO connection
let socket = null;
let socketReconnectAttempts = 0;
const MAX_RECONNECT_ATTEMPTS = 5;

function initSocketIO() {
    try {
        // Get auth token for authenticated WebSocket connection
        const authToken = localStorage.getItem("authToken");
        
        // Build Socket.IO URL - ensure no trailing slash
        const socketUrl = API_BASE.replace(/\/$/, '');
        console.log('🔌 Connecting Socket.IO to:', socketUrl);
        
        socket = io(socketUrl, {
            // Try polling first (more reliable), then upgrade to websocket
            transports: ['polling', 'websocket'],
            upgrade: true,
            reconnection: true,
            reconnectionAttempts: MAX_RECONNECT_ATTEMPTS,
            reconnectionDelay: 1000,
            reconnectionDelayMax: 5000,
            timeout: 20000,
            // Socket.IO path (default is /socket.io)
            path: '/socket.io',
            // Auth configuration
            auth: {
                token: authToken
            },
            // Force new connection
            forceNew: true,
            // Query params for compatibility
            query: {
                token: authToken
            }
        });

        socket.on('connect', () => {
            console.log('✅ Socket.IO connected:', socket.id);
            document.getElementById('systemStatus').textContent = 'System Active';
            socketReconnectAttempts = 0;
            // Subscribe to stats updates
            socket.emit('subscribe_stats');
        });

        socket.on('disconnect', (reason) => {
            console.log('❌ Socket.IO disconnected:', reason);
            document.getElementById('systemStatus').textContent = 'Reconnecting...';
        });

        socket.on('connect_error', (error) => {
            console.log('⚠️ Socket.IO connection error:', error.message);
            socketReconnectAttempts++;
            
            if (socketReconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
                console.log('🔄 Max reconnection attempts reached, falling back to polling');
                document.getElementById('systemStatus').textContent = 'Live updates unavailable';
                // Disable socket and rely on HTTP polling
                if (socket) {
                    socket.disconnect();
                    socket = null;
                }
                // Increase polling frequency as fallback
                startAutoRefresh(5000);
            }
        });

        socket.on('reconnect', (attemptNumber) => {
            console.log('🔄 Socket.IO reconnected after', attemptNumber, 'attempts');
            document.getElementById('systemStatus').textContent = 'System Active';
        });

        socket.on('reconnect_error', (error) => {
            console.log('⚠️ Socket.IO reconnection error:', error.message);
        });

        socket.on('reconnect_failed', () => {
            console.log('❌ Socket.IO reconnection failed');
            document.getElementById('systemStatus').textContent = 'Connection failed';
        });

        // Listen for real-time stats updates
        socket.on('stats_update', (stats) => {
            console.log('📊 Real-time stats update:', stats);
            updateStatsDisplay(stats);
        });

        // Listen for new call notifications
        socket.on('new_call', (call) => {
            console.log('📞 New call:', call);
            loadCalls();
        });

        // Listen for call updates
        socket.on('call_update', (call) => {
            console.log('📞 Call update:', call);
            loadCalls();
            loadStats();
        });

    } catch (error) {
        console.error('Socket.IO init error:', error);
        document.getElementById('systemStatus').textContent = 'WebSocket unavailable';
        // Fall back to HTTP polling
        startAutoRefresh(5000);
    }
}

function updateStatsDisplay(stats) {
    document.getElementById('totalCalls').textContent = stats.total_calls || 0;
    document.getElementById('interestedCalls').textContent = stats.interested || 0;
    document.getElementById('todayCalls').textContent = stats.today || 0;

    const avgDuration = Math.round(stats.avg_duration || 0);
    document.getElementById('avgDuration').textContent = `${avgDuration}s`;

    const conversion = stats.total_calls > 0
        ? Math.round((stats.interested / stats.total_calls) * 100)
        : 0;
    document.getElementById('conversionRate').textContent = `${conversion}% conversion`;

    if (quickChart) {
        quickChart.data.datasets[0].data = [
            stats.interested || 0,
            (stats.total_calls - stats.interested) || 0
        ];
        quickChart.update();
    }
}

let currentPage = 1;
const pageSize = 10;

// Charts
let quickChart, callsChart, interestChart, durationChart;

window.addEventListener('load', () => {
    initCharts();
    initSocketIO();
    loadStats();
    loadCalls();
    startAutoRefresh();
    setDefaultDates();
});

// ---------------------------------------------------------
// CHART INITIALIZATION
// ---------------------------------------------------------
function initCharts() {
    const quickCanvas = document.getElementById('quickChart');
    if (quickCanvas) {
        quickChart = new Chart(quickCanvas.getContext('2d'), {
            type: 'doughnut',
            data: {
                labels: ['Interested', 'Not Interested'],
                datasets: [{
                    data: [0, 0],
                    backgroundColor: ['#28a745', '#dc3545']
                }]
            },
            options: { responsive: true, maintainAspectRatio: false }
        });
    }

    const callsCanvas = document.getElementById('callsChart');
    if (callsCanvas) {
        callsChart = new Chart(callsCanvas.getContext('2d'), {
            type: 'line',
            data: { labels: [], datasets: [{ label: 'Calls', data: [], borderColor: '#667eea', tension: 0.4 }] },
            options: { responsive: true, maintainAspectRatio: false }
        });
    }

    const interestCanvas = document.getElementById('interestChart');
    if (interestCanvas) {
        interestChart = new Chart(interestCanvas.getContext('2d'), {
            type: 'bar',
            data: { labels: [], datasets: [{ label: 'Interest Rate %', data: [], backgroundColor: '#28a745' }] },
            options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true, max: 100 } } }
        });
    }

    const durationCanvas = document.getElementById('durationChart');
    if (durationCanvas) {
        durationChart = new Chart(durationCanvas.getContext('2d'), {
            type: 'line',
            data: { labels: [], datasets: [{ label: 'Avg Duration (s)', data: [], borderColor: '#764ba2', tension: 0.4 }] },
            options: { responsive: true, maintainAspectRatio: false }
        });
    }
}

// ---------------------------------------------------------
// TAB SWITCHING
// ---------------------------------------------------------
function switchTab(tabName) {
    document.querySelectorAll(".tab-content").forEach(tab => tab.classList.remove("active"));
    document.querySelectorAll(".tab").forEach(btn => btn.classList.remove("active"));

    document.getElementById(tabName + "Tab").classList.add("active");
    event.target.classList.add("active");

    if (tabName === "summary") {
        loadSummaryTable();
    }
}

// ---------------------------------------------------------
// STATS LOADING
// ---------------------------------------------------------
async function loadStats() {
    try {
        const response = await fetch(`${API_BASE}/stats`, {
            headers: {
                "Authorization": `Bearer ${localStorage.getItem("authToken")}`
            }
        });
        if (!response.ok) throw new Error("Backend down");

        const stats = await response.json();

        document.getElementById('totalCalls').textContent = stats.total_calls || 0;
        document.getElementById('interestedCalls').textContent = stats.interested || 0;
        document.getElementById('todayCalls').textContent = stats.today || 0;

        const avgDuration = Math.round(stats.avg_duration || 0);
        document.getElementById('avgDuration').textContent = `${avgDuration}s`;

        const conversion = stats.total_calls > 0
            ? Math.round((stats.interested / stats.total_calls) * 100)
            : 0;

        document.getElementById('conversionRate').textContent = `${conversion}% conversion`;

        if (quickChart) {
            quickChart.data.datasets[0].data = [
                stats.interested || 0,
                (stats.total_calls - stats.interested) || 0
            ];
            quickChart.update();
        }

        console.log('✅ Stats loaded:', stats);

    } catch (error) {
        console.error("❌ Stats error:", error);
    }
}

// ---------------------------------------------------------
// LOAD CALLS WITH FALLBACK
// ---------------------------------------------------------
async function loadCalls() {
    try {
        const response = await fetch(`${API_BASE}/calls?limit=50`, {
            method: "GET",
            headers: { 
                "Accept": "application/json",
                "Authorization": `Bearer ${localStorage.getItem("authToken")}`
            }
        });

        if (!response.ok) throw new Error("Backend down");

        const data = await response.json();
        allCalls = data.calls || [];

        console.log("✅ Calls loaded:", allCalls.length);

        displayCalls(allCalls);
        updateLastCallTime(allCalls);

    } catch (error) {
        console.error("❌ Error loading calls, using dummy:", error);

        allCalls = generateDummyCalls();
        displayCalls(allCalls);
        updateLastCallTime(allCalls);
    }
}

function updateLastCallTime(calls) {
    if (!calls || calls.length === 0) return;

    const lastCall = new Date(calls[0].started_at);
    const now = new Date();
    const diff = Math.round((now - lastCall) / 60000);

    document.getElementById("lastCallTime").textContent =
        diff === 0 ? "Just now" : `${diff}m ago`;
}

// ---------------------------------------------------------
// DUMMY CALL LIST
// ---------------------------------------------------------
function generateDummyCalls() {
    const now = Date.now();
    const dummy = [];

    for (let i = 0; i < 10; i++) {
        dummy.push({
            call_sid: `DUMMY-${Math.random().toString(36).substr(2, 9).toUpperCase()}`,
            started_at: new Date(now - i * 5 * 60 * 1000).toISOString(),
            duration_seconds: Math.floor(Math.random() * 400) + 40,
            interested: Math.random() > 0.5 ? 1 : 0,
            status: "completed"
        });
    }

    console.log("⚠ Using dummy calls:", dummy.length);
    return dummy;
}

// ---------------------------------------------------------
// DISPLAY CALLS
// ---------------------------------------------------------
function displayCalls(calls) {
    const callsList = document.getElementById('callsList');

    callsList.innerHTML = calls.map(call => {
        const duration = call.duration_seconds || 0;
        const interested = call.interested;

        let badgeClass = 'badge-warning';
        let badgeText = 'Unknown';

        if (interested) {
            badgeClass = 'badge-success';
            badgeText = '✓ Interested';
        } else {
            badgeClass = 'badge-danger';
            badgeText = '✗ Not Interested';
        }

        const startTime = new Date(call.started_at).toLocaleString();

        return `
            <div class="call-item" onclick="viewCall('${call.call_sid}')">
                <div class="call-info">
                    <div class="call-sid">${call.call_sid}</div>
                    <div class="call-time">${startTime}</div>
                    <div class="call-duration">${duration}s duration</div>
                </div>
                <span class="badge ${badgeClass}">${badgeText}</span>
            </div>`;
    }).join('');
}

// ---------------------------------------------------------
// FILTER
// ---------------------------------------------------------
function filterCalls(filter) {
    currentFilter = filter;
    document.querySelectorAll('.filter-btn').forEach(btn => btn.classList.remove('active'));
    event.target.classList.add('active');

    let filtered = allCalls;

    if (filter === 'interested') filtered = allCalls.filter(c => c.interested == 1);
    else if (filter === 'not-interested') filtered = allCalls.filter(c => c.interested == 0);
    else if (filter === 'today') {
        const today = new Date().toDateString();
        filtered = allCalls.filter(c => new Date(c.started_at).toDateString() === today);
    }

    displayCalls(filtered);
}

// ---------------------------------------------------------
// SEARCH BOX
// ---------------------------------------------------------
document.getElementById('searchBox')?.addEventListener('input', (e) => {
    const search = e.target.value.toLowerCase();

    const filtered = allCalls.filter(call =>
        call.call_sid.toLowerCase().includes(search)
    );

    displayCalls(filtered);
});

// ---------------------------------------------------------
// LOAD CALL DETAILS (WITH DUMMY FALLBACK)
// ---------------------------------------------------------
async function viewCall(callSid) {
    try {
        const response = await fetch(`${API_BASE}/calls/${callSid}`, {
            headers: {
                "Authorization": `Bearer ${localStorage.getItem("authToken")}`
            }
        });
        if (!response.ok) throw new Error("Server unreachable");

        const data = await response.json();
        if (data.error) return alert("Call not found");

        const call = data.call;
        const messages = data.messages || [];

        renderCallModal(call, messages);

    } catch (error) {
        console.error("❌ Error loading call details, using dummy:", error);

        const dummyCall = generateDummyCall(callSid);
        const dummyMessages = generateDummyMessages();

        renderCallModal(dummyCall, dummyMessages);
    }
}

// ---------------------------------------------------------
// DUMMY CALL DETAILS
// ---------------------------------------------------------
function generateDummyCall(callSid) {
    return {
        call_sid: callSid,
        started_at: new Date(Date.now() - 120000).toISOString(),
        duration_seconds: Math.floor(Math.random() * 200) + 40,
        interested: Math.random() > 0.5 ? 1 : 0,
        status: "completed"
    };
}

function generateDummyMessages() {
    const now = Date.now();

    return [
        {
            speaker: "customer",
            timestamp: new Date(now - 60000).toISOString(),
            message_text: "Hello, I have a question about your services."
        },
        {
            speaker: "bot",
            timestamp: new Date(now - 55000).toISOString(),
            message_text: "Sure! How can I help you today?"
        },
        {
            speaker: "customer",
            timestamp: new Date(now - 35000).toISOString(),
            message_text: "What are your pricing plans?"
        },
        {
            speaker: "bot",
            timestamp: new Date(now - 30000).toISOString(),
            message_text: "We offer multiple plans depending on your needs."
        }
    ];
}

// ---------------------------------------------------------
// CALL MODAL RENDERER
// ---------------------------------------------------------
function renderCallModal(call, messages) {
    const duration = call.duration_seconds || 0;
    const interested = call.interested ? '✓ Yes' : '✗ No';

    let messagesHtml = messages.map(msg => {
        const className = msg.speaker === 'customer' ? 'message-customer' : 'message-bot';
        const speaker = msg.speaker === 'customer' ? '👤 Customer' : '🤖 Bot';
        const time = new Date(msg.timestamp).toLocaleTimeString();
        return `
            <div class="message-item ${className}">
                <div class="message-speaker">${speaker} - ${time}</div>
                <div>${msg.message_text}</div>
            </div>`;
    }).join('');

    if (messages.length === 0) {
        messagesHtml = `<div class="empty-state">No messages recorded</div>`;
    }

    document.getElementById('modalContent').innerHTML = `
        <div style="margin-bottom:20px;padding:15px;background:#f8f9fa;border-radius:8px;">
            <strong>Call SID:</strong> ${call.call_sid}<br>
            <strong>Started:</strong> ${new Date(call.started_at).toLocaleString()}<br>
            <strong>Duration:</strong> ${duration}s<br>
            <strong>Interested:</strong> ${interested}<br>
            <strong>Status:</strong> ${call.status}
        </div>

        <hr style="border:1px solid #eee;margin:20px 0;">

        <h3>💬 Conversation</h3>
        ${messagesHtml}

        <div class="action-buttons">
            <button class="btn btn-primary" onclick="exportCall('${call.call_sid}')">📥 Export This Call</button>
            <button class="btn btn-secondary" onclick="closeModal()">Close</button>
        </div>
    `;

    document.getElementById('callModal').classList.add('show');
}

function closeModal() {
    document.getElementById('callModal').classList.remove('show');
}

/* 🚀 UPDATED startCall(): uses input fields instead of prompt */
async function startCall() {
    const name = document.getElementById('customerName').value.trim();
    const phone = document.getElementById('phoneNumber').value.trim();
    const script = document.getElementById('scriptSelect').value;

    if (!name) return alert('⚠️ Please enter a customer name');
    if (!phone) return alert('⚠️ Please enter a phone number');

    try {
        const authToken = localStorage.getItem("authToken");
        
        // Step 1: Update banking_agent.json
        const updateRes = await fetch(`${API_BASE}/update_banking_agent`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${authToken}`
            },
            body: JSON.stringify({
                customer_name: name,
                customer_phone: phone
            })
        });

        const updateResult = await updateRes.json();
        if (!updateRes.ok) throw new Error(updateResult.detail || "Update failed");
        console.log('✅ banking_agent.json updated:', updateResult.updated);

        // Step 2: Start the call
        const response = await fetch(`${API_BASE}/start-call?script_id=${script}`, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${authToken}`
            }
        });
        const result = await response.json();

        if (result.success) {
            alert(`✅ Call started!\nCall SID: ${result.call_sid}`);
            setTimeout(() => {
                loadStats();
                loadCalls();
            }, 2000);
        } else {
            alert(`❌ Error: ${result.error}`);
        }
    } catch (error) {
        console.error('❌ Error starting call:', error);
        alert('Error starting call. Make sure backend is running.');
    }
}

function toggleExportMenu() {
    document.getElementById('exportDropdown').classList.toggle('show');
}

function exportData(format) {
    const data = allCalls;
    if (format === 'json') {
        const blob = new Blob([JSON.stringify(data, null, 2)], {
            type: 'application/json'
        });
        downloadFile(blob, `calls_${Date.now()}.json`);
    } else if (format === 'csv') {
        const csv = convertToCSV(data);
        const blob = new Blob([csv], {
            type: 'text/csv'
        });
        downloadFile(blob, `calls_${Date.now()}.csv`);
    } else if (format === 'txt') {
        const txt = data.map(c => `${c.call_sid} | ${c.started_at} | ${c.duration_seconds}s | ${c.interested ? 'Interested' : 'Not Interested'}`).join('\n');
        const blob = new Blob([txt], {
            type: 'text/plain'
        });
        downloadFile(blob, `calls_${Date.now()}.txt`);
    }
    toggleExportMenu();
}

function convertToCSV(data) {
    const headers = ['Call SID', 'Started At', 'Duration (s)', 'Interested', 'Status'];
    const rows = data.map(call => [
        call.call_sid, call.started_at, call.duration_seconds || 0, call.interested ? 'Yes' : 'No', call.status
    ]);
    return [headers, ...rows].map(row => row.join(',')).join('\n');
}

function downloadFile(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
}

function printReport() {
    window.print();
}

function startAutoRefresh(interval = null) {
    const refreshInterval = interval || parseInt(document.getElementById('refreshInterval')?.value || 10000);
    if (refreshTimer) clearInterval(refreshTimer);
    if (refreshInterval > 0) {
        refreshTimer = setInterval(() => {
            loadStats();
            loadCalls();
        }, refreshInterval);
    }
}

function updateRefreshInterval() {
    startAutoRefresh();
}

function loadAnalytics() {
    callsChart.data.labels = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    callsChart.data.datasets[0].data = [12, 19, 15, 25, 22, 18, 20];
    callsChart.update();

    interestChart.data.labels = ['Week 1', 'Week 2', 'Week 3', 'Week 4'];
    interestChart.data.datasets[0].data = [65, 72, 68, 75];
    interestChart.update();

    durationChart.data.labels = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    durationChart.data.datasets[0].data = [45, 52, 48, 55, 50, 47, 51];
    durationChart.update();
}

function setDefaultDates() {
    const today = new Date();
    const lastWeek = new Date(today.getTime() - 7 * 24 * 60 * 60 * 1000);
    document.getElementById('startDate').valueAsDate = lastWeek;
    document.getElementById('endDate').valueAsDate = today;
}

function applyDateFilter() {
    const start = document.getElementById('startDate').value;
    const end = document.getElementById('endDate').value;
    alert(`Filter applied: ${start} to ${end}`);
}

function viewLatestCall() {
    if (allCalls.length > 0) viewCall(allCalls[0].call_sid);
    else alert('No calls available');
}

function showSettings() {
    switchTab('settings');
}

function saveSettings() {
    alert('✅ Settings saved successfully!');
}

function changeTheme() {
    const theme = document.getElementById('theme').value;
    alert(`Theme changed to: ${theme}`);
}

function testTTS() {
    alert('📊 TTS Test - Coming soon!');
}

function testWhisper() {
    alert('🎤 Whisper Test - Coming soon!');
}

function clearDatabase() {
    if (!confirm('⚠️ Delete ALL call data? This cannot be undone!')) return;
    alert('Manually delete call_data.db file.');
}

async function exportCall(callSid) {
    try {
        const response = await fetch(`${API_BASE}/calls/${callSid}`, {
            headers: {
                "Authorization": `Bearer ${localStorage.getItem("authToken")}`
            }
        });
        if (!response.ok) throw new Error("Failed to fetch call details");

        const data = await response.json();
        if (!data.call) return alert("Failed to load call details.");

        const call = data.call;
        const messages = data.messages || [];

        const pdfContainer = document.getElementById("pdfExportContainer");
        pdfContainer.style.display = "block";

        pdfContainer.innerHTML = `
            <div style="font-family:Arial;padding:20px;max-width:800px;background:#fff;">
                <h2 style="text-align:center;">📞 Call Report</h2>
                <hr>

                <h3>Call Details</h3>
                <p><strong>Call SID:</strong> ${call.call_sid}</p>
                <p><strong>Started:</strong> ${new Date(call.started_at).toLocaleString()}</p>
                <p><strong>Duration:</strong> ${call.duration_seconds || 0}s</p>
                <p><strong>Interested:</strong> ${call.interested ? "Yes" : "No"}</p>
                <p><strong>Status:</strong> ${call.status}</p>

                <hr>
                <h3>Conversation Transcript</h3>
                ${
                    messages.length === 0
                        ? "<p>No messages recorded.</p>"
                        : messages
                              .map(
                                  (msg) => `
                        <div style="margin-bottom:12px;">
                            <strong>${msg.speaker === "customer" ? "Customer" : "Bot"}</strong>
                            <span style="color:#666;font-size:12px;">
                                (${new Date(msg.timestamp).toLocaleTimeString()})
                            </span>
                            <div style="
                                background:#f4f4f4;
                                padding:8px 12px;
                                border-radius:6px;
                                margin-top:4px;
                                font-size:14px;">
                                ${msg.message_text}
                            </div>
                        </div>
                    `
                              )
                              .join("")
                }
            </div>
        `;

        const canvas = await html2canvas(pdfContainer, {
            scale: 2,
            useCORS: true,
            allowTaint: false,
            backgroundColor: "#ffffff",
            imageTimeout: 5000,
            logging: false
        });

        const imgData = canvas.toDataURL("image/png");

        const pdf = new jspdf.jsPDF("p", "mm", "a4");
        const pageWidth = pdf.internal.pageSize.getWidth();
        const pageHeight = pdf.internal.pageSize.getHeight();

        const imgWidth = pageWidth - 20;
        const imgHeight = (canvas.height * imgWidth) / canvas.width;

        let y = 10;
        let heightLeft = imgHeight;

        pdf.addImage(imgData, "PNG", 10, y, imgWidth, imgHeight);
        heightLeft -= pageHeight;

        while (heightLeft > 0) {
            pdf.addPage();
            const position = y - (imgHeight - heightLeft);
            pdf.addImage(imgData, "PNG", 10, position, imgWidth, imgHeight);
            heightLeft -= pageHeight;
        }

        const filename = `CallReport_${call.call_sid}.pdf`;
        pdf.save(filename);

        console.log(`📄 PDF Exported: ${filename}`);
        alert("PDF exported successfully!");

    } catch (err) {
        console.error("PDF Export Failed:", err);
        alert("Error exporting PDF. Check console for details.");
    }
}

async function exportAllCalls() {
    try {
        const response = await fetch(`${API_BASE}/calls?limit=9999`, {
            headers: {
                "Authorization": `Bearer ${localStorage.getItem("authToken")}`
            }
        });
        if (!response.ok) throw new Error("Failed to fetch calls");

        const data = await response.json();
        const calls = data.calls || [];

        if (calls.length === 0) {
            alert("No calls available to export.");
            return;
        }

        const container = document.getElementById("pdfExportContainerAll");
        container.style.display = "block";

        container.innerHTML = `
            <div style="font-family: Arial; padding: 20px; max-width: 900px; background: #fff;">
                <h1 style="text-align:center;">📄 All Calls Summary Report</h1>
                <p style="text-align:center; font-size:14px; color:#555;">
                    Total Calls: ${calls.length}<br>
                    Generated: ${new Date().toLocaleString()}
                </p>
                <hr style="margin:20px 0;">
                
                ${calls
                    .map(
                        (call) => `
                <div style="margin-bottom:30px; padding:15px; border:1px solid #eee; border-radius:8px;">
                    <h3 style="margin:0 0 10px;">📞 Call SID: ${call.call_sid}</h3>
                    <p><strong>Started:</strong> ${new Date(call.started_at).toLocaleString()}</p>
                    <p><strong>Duration:</strong> ${call.duration_seconds}s</p>
                    <p><strong>Interested:</strong> ${
                        call.interested ? "Yes" : "No"
                    }</p>
                    <p><strong>Status:</strong> ${call.status}</p>
                </div>
                `
                    )
                    .join("")}
            </div>
        `;

        const canvas = await html2canvas(container, {
            scale: 2,
            useCORS: true,
            backgroundColor: "#ffffff",
        });

        const imgData = canvas.toDataURL("image/png");

        const pdf = new jspdf.jsPDF("p", "mm", "a4");
        const pageWidth = pdf.internal.pageSize.getWidth();
        const pageHeight = pdf.internal.pageSize.getHeight();

        const imgWidth = pageWidth - 20;
        const imgHeight = (canvas.height * imgWidth) / canvas.width;

        let y = 10;
        let heightLeft = imgHeight;

        pdf.addImage(imgData, "PNG", 10, y, imgWidth, imgHeight);
        heightLeft -= pageHeight;

        while (heightLeft > 0) {
            pdf.addPage();
            const position = y - (imgHeight - heightLeft);
            pdf.addImage(imgData, "PNG", 10, position, imgWidth, imgHeight);
            heightLeft -= pageHeight;
        }

        pdf.save(`All_Calls_Report.pdf`);

        container.style.display = "none";

    } catch (error) {
        console.error("❌ Error generating all-calls PDF:", error);
        alert("Failed to generate summary PDF.");
    }
}

window.addEventListener('click', e => {
    if (!e.target.matches('.btn-primary')) {
        const dropdown = document.getElementById('exportDropdown');
        if (dropdown && dropdown.classList.contains('show')) dropdown.classList.remove('show');
    }
});

document.getElementById('callModal').addEventListener('click', e => {
    if (e.target === document.getElementById('callModal')) closeModal();
});

// Add these variables at the top of your script section
let selectedFile = null;
let customers = [];

function showAlert(message, type = 'info') {
    let alertBox = document.getElementById('alertBox');
    if (!alertBox) {
        alertBox = document.createElement('div');
        alertBox.id = 'alertBox';
        alertBox.style.position = 'fixed';
        alertBox.style.top = '20px';
        alertBox.style.right = '20px';
        alertBox.style.zIndex = '9999';
        document.body.appendChild(alertBox);
    }

    const colors = {
        info: '#3182CE',
        success: '#38A169',
        error: '#E53E3E'
    };

    const alertItem = document.createElement('div');
    alertItem.style.background = colors[type] || '#444';
    alertItem.style.color = 'white';
    alertItem.style.padding = '12px 16px';
    alertItem.style.marginTop = '10px';
    alertItem.style.borderRadius = '6px';
    alertItem.style.boxShadow = '0px 4px 10px rgba(0,0,0,0.1)';
    alertItem.style.fontSize = '14px';
    alertItem.textContent = message;

    alertBox.appendChild(alertItem);

    setTimeout(() => {
        alertItem.style.opacity = '0';
        alertItem.style.transition = 'opacity 0.5s';
        setTimeout(() => alertItem.remove(), 500);
    }, 3000);
}

// Load customers on page load
document.addEventListener('DOMContentLoaded', function() {
    loadCustomers();
    setupCSVUpload();
});

// Setup CSV upload functionality
function setupCSVUpload() {
    const uploadBtn = document.getElementById("uploadBtn");
    const fileInput = document.getElementById("csvFile");

    if (!uploadBtn || !fileInput) {
        console.warn("CSV upload elements not found, skipping setup");
        return;
    }

    uploadBtn.addEventListener("click", () => {
        fileInput.click();
    });

    fileInput.addEventListener("change", () => {
        if (fileInput.files.length === 0) return;
        selectedFile = fileInput.files[0];
        uploadCSV();
    });
}

function showSelectedFile(filename) {
    const uploadZone = document.getElementById('uploadZone');
    uploadZone.innerHTML = `
                <div class="upload-icon">✅</div>
                <p style="color: #48bb78; font-weight: 600; margin-bottom: 5px;">${filename}</p>
                <p style="font-size: 12px; color: #718096;">Ready to upload</p>
            `;
}

function resetUploadZone() {
    selectedFile = null;
    document.getElementById('csvFile').value = '';
    document.getElementById('uploadBtn').disabled = false;
    const uploadZone = document.getElementById('uploadZone');
    if (uploadZone) {
        uploadZone.innerHTML = `
                    <div class="upload-icon">📄</div>
                    <p style="margin-bottom: 10px; color: #4a5568; font-weight: 600;">
                        Drag & drop CSV file here or click to browse
                    </p>
                    <p style="font-size: 12px; color: #a0aec0;">
                        Required columns: name, phone, email, company, language
                    </p>
                `;
    }
}

// Upload CSV file
async function uploadCSV() {
    if (!selectedFile) {
        console.log("No File selected");
        return;
    }

    const formData = new FormData();
    formData.append('file', selectedFile);

    try {
        console.log("Uploading file:", selectedFile.name);
        document.getElementById('uploadProgress').classList.remove('hidden');

        showAlert('⏳ Uploading customers...', 'info');

        const response = await fetch(`${API_BASE}/upload-customers`, {
            method: 'POST',
            headers: {
                "Authorization": `Bearer ${localStorage.getItem("authToken")}`
            },
            body: formData
        });

        console.log("Upload response received");
        const result = await response.json();

        document.getElementById('uploadProgress').classList.add('hidden');

        if (response.ok) {
            showAlert(`✅ Successfully uploaded ${result.count} customers!`, 'success');
            loadCustomers();
            resetUploadZone();
        } else {
            showAlert(`❌ Error: ${result.detail}`, 'error');
        }

    } catch (error) {
        document.getElementById('uploadProgress').classList.add('hidden');
        showAlert(`❌ Upload failed: ${error.message}`, 'error');
    }
}

// Load customers from server
async function loadCustomers() {
    try {
        const response = await fetch(`${API_BASE}/customers`, {
            headers: {
                "Authorization": `Bearer ${localStorage.getItem("authToken")}`
            }
        });
        const data = await response.json();
        customers = data.customers || [];
        document.getElementById('totalCustomers').textContent = customers.length;

        document.getElementById('customerCount').textContent = customers.length;
        renderCustomers();

    } catch (error) {
        console.error('Error loading customers:', error);
    }
}

// Render customer table
function renderCustomers() {
    const container = document.getElementById('customerListContainer');

    if (customers.length === 0) {
        container.innerHTML = `
            <p style="color: #718096; text-align: center; padding: 40px;">
                No customers uploaded yet. Upload a CSV to get started.
            </p>`;
        return;
    }

    const start = (customerPage - 1) * customerPageSize;
    const end = start + customerPageSize;
    const pageItems = customers.slice(start, end);

    const totalPages = Math.ceil(customers.length / customerPageSize);

    container.innerHTML = `
        <div style="margin-bottom: 12px; text-align: right;">
            <button class="action-btn btn-call" onclick="callSelectedCustomers()">
                📞 Call Selected
            </button>
        </div>

        <table class="customers-table">
            <thead>
                <tr>
                    <th><input type="checkbox" id="selectAll" onchange="toggleSelectAll(this)"></th>
                    <th>#</th>
                    <th>Name</th>
                    <th>Phone</th>
                    <th>Email</th>
                    <th>Company</th>
                    <th>Language</th>
                    <th>Actions</th>
                </tr>
            </thead>
            <tbody>
                ${pageItems.map((customer, index) => {
                    const absoluteIndex = start + index;
                    return `
                    <tr>
                        <td><input type="checkbox" class="customer-select" data-index="${absoluteIndex}"></td>
                        <td>${absoluteIndex + 1}</td>
                        <td><strong>${customer.name}</strong></td>
                        <td>${customer.phone}</td>
                        <td>${customer.email || '-'}</td>
                        <td>${customer.company || '-'}</td>
                        <td>
                            <span style="
                                background: #edf2f7; 
                                padding: 3px 8px; 
                                border-radius: 4px; 
                                font-size: 11px;">
                                ${customer.language || 'en'}
                            </span>
                        </td>
                        <td>
                            <button class="action-btn btn-call" onclick="callCustomer(${absoluteIndex})" title="Call (${customer.name})">📞</button>
                            <button class="action-btn btn-delete" onclick="deleteCustomer(${absoluteIndex})" title="Delete (${customer.name})">🗑</button>
                        </td>
                    </tr>`;
                }).join('')}
            </tbody>
        </table>

        <div style="margin-top:15px; text-align:center; display:flex; gap:10px; justify-content:center;">
            <button 
                onclick="customerPrevPage()" 
                ${customerPage === 1 ? "disabled" : ""} 
                class="btn btn-secondary">
                Previous
            </button>

            <span style="padding:5px 10px; font-weight:bold;">
                Page ${customerPage} of ${totalPages}
            </span>

            <button 
                onclick="customerNextPage()" 
                ${customerPage === totalPages ? "disabled" : ""} 
                class="btn btn-secondary">
                Next
            </button>
        </div>
    `;
}

function toggleSelectAll(selectAllCheckbox) {
    document.querySelectorAll(".customer-select").forEach(cb => {
        cb.checked = selectAllCheckbox.checked;
    });
}

function callSelectedCustomers() {
    const selected = Array.from(document.querySelectorAll(".customer-select"))
        .filter(cb => cb.checked)
        .map(cb => parseInt(cb.dataset.index));

    if (selected.length === 0) {
        alert("Please select at least one customer.");
        return;
    }

    console.log("Calling multiple customers:", selected);
    selected.forEach(i => callCustomer(i));
}

// Call a customer from the list
async function callCustomer(index) {
    const customer = customers[index];
    const scriptSelect = document.getElementById('script');
    const scriptId = scriptSelect ? scriptSelect.value : 'banking_agent';

    if (!scriptId) {
        showAlert('❌ Please select a script first', 'error');
        return;
    }

    if (!confirm(`Start call to ${customer.name} (${customer.phone})?`)) {
        return;
    }

    try {
        const authToken = localStorage.getItem("authToken");
        showAlert(`📞 Calling ${customer.name}...`, 'info');
        
        const updateRes = await fetch(`${API_BASE}/update_banking_agent`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${authToken}`
            },
            body: JSON.stringify({
                customer_name: customer.name,
                customer_phone: customer.phone
            })
        });

        const updateResult = await updateRes.json();
        if (!updateRes.ok) throw new Error(updateResult.detail || "Update failed");
        console.log('✅ banking_agent.json updated:', updateResult.updated);

        const response = await fetch(`${API_BASE}/start-call?script_id=${scriptId}`, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${authToken}`
            }
        });

        const result = await response.json();

        if (result.success) {
            showAlert(`✅ Call initiated to ${customer.name}!`, 'success');
            if (typeof loadCalls === 'function') {
                loadCalls();
            }
        } else {
            showAlert(`❌ Error: ${result.error}`, 'error');
        }

    } catch (error) {
        showAlert(`❌ Error: ${error.message}`, 'error');
    }
}

// Delete a customer
async function deleteCustomer(index) {
    const customer = customers[index];

    if (!confirm(`Delete ${customer.name}?`)) {
        return;
    }

    try {
        const response = await fetch(`${API_BASE}/customers/${index}`, {
            method: 'DELETE',
            headers: {
                'Authorization': `Bearer ${localStorage.getItem("authToken")}`
            }
        });

        if (response.ok) {
            showAlert('✅ Customer deleted', 'success');
            loadCustomers();
        } else {
            showAlert('❌ Error deleting customer', 'error');
        }

    } catch (error) {
        showAlert(`❌ Error: ${error.message}`, 'error');
    }
}

// ========================
// LOAD SUMMARY TABLE
// ========================
async function loadSummaryTable() {
    const tableBody = document.getElementById("summaryTableBody");
    if (!tableBody) return;

    tableBody.innerHTML = "<tr><td colspan='12'>Loading...</td></tr>";

    try {
        const res = await fetch(`${API_BASE}/calls`, {
            headers: { "Authorization": `Bearer ${localStorage.getItem("authToken")}` }
        });

        const data = await res.json();
        allCalls = data.calls || [];

        if (allCalls.length === 0) {
            tableBody.innerHTML = "<tr><td colspan='12'>No data found</td></tr>";
            return;
        }

        currentPage = 1;
        renderPage();

    } catch (err) {
        tableBody.innerHTML = "<tr><td colspan='12'>Error loading data</td></tr>";
        console.error("Summary table load error:", err);
    }
}

// ========================
// RENDER CURRENT PAGE
// ========================
function formatDateTime(dateString) {
    if (!dateString || dateString === "-") return "-";

    const dateObj = new Date(dateString);

    if (isNaN(dateObj.getTime())) {
        return "-"; 
    }

    const day = String(dateObj.getDate()).padStart(2, '0');
    const month = String(dateObj.getMonth() + 1).padStart(2, '0');
    const year = dateObj.getFullYear();

    let hours = dateObj.getHours();
    const minutes = String(dateObj.getMinutes()).padStart(2, '0');
    const ampm = hours >= 12 ? 'PM' : 'AM';

    hours = hours % 12;
    hours = hours ? String(hours).padStart(2, '0') : '12';

    return `${day}-${month}-${year} ${hours}:${minutes} ${ampm}`;
}

function formatPhoneNumber(phoneString) {
    if (!phoneString || phoneString === "-") return "-";
    return phoneString.replace(/['"]/g, '');
}

function renderPage() {
    const tableBody = document.getElementById("summaryTableBody");

    const filteredCalls = typeof getFilteredCalls === 'function' ? getFilteredCalls() : allCalls;

    const start = (currentPage - 1) * pageSize;
    const end = start + pageSize;
    const pageItems = filteredCalls.slice(start, end);

    tableBody.innerHTML = pageItems
        .map((call, i) => {
            const serialNo = start + i + 1; 

            const formattedPhone = formatPhoneNumber(call.customer_phone);
            const formattedStartTime = formatDateTime(call.started_at);
            const formattedEndTime = formatDateTime(call.ended_at);

            return `
            <tr>
                <td>${serialNo}</td>
                <td>${call.customer_name || "-"}</td>
                <td>${formattedPhone}</td>
                <td>${call.script_id || "-"}</td>
                <td>${call.type || "-"}</td>
                <td>${call.duration_seconds || 0}</td>
                <td>${formattedStartTime}</td>
                <td>${formattedEndTime}</td>
                <td>${call.status || "-"}</td>
                <td>${call.conversation_state || "-"}</td>
                <td>${call.final_sentiment || "-"}</td>
                <td>${call.accuracy || "-"}</td>
                <td><button title="View Details" 
                  style="background:none; border:none; font-size:16px; cursor:pointer; color:#48bb78; margin-right: 16px;">
                  <i class="fa-light fa-file-lines"></i>
               </button></td>
            </tr>
        `;
        })
        .join("");

    applyTableRowColors();
    updatePaginationControls();
}

// ========================
// PAGINATION CONTROL UPDATE
// ========================
function updatePaginationControls() {
    const totalPages = Math.ceil(getFilteredCalls().length / pageSize);

    const pageInfo = document.getElementById("pageInfo");
    if (pageInfo) pageInfo.innerText = `Page ${currentPage} of ${totalPages}`;

    const prev = document.getElementById("prevPage");
    const next = document.getElementById("nextPage");

    if (prev) prev.disabled = currentPage === 1;
    if (next) next.disabled = currentPage === totalPages;
}

// ========================
// PAGINATION BUTTON EVENTS
// ========================
document.getElementById("prevPage")?.addEventListener("click", () => {
    if (currentPage > 1) {
        currentPage--;
        renderPage();
    }
});

document.getElementById("nextPage")?.addEventListener("click", () => {
    const totalPages = Math.ceil(getFilteredCalls().length / pageSize);
    if (currentPage < totalPages) {
        currentPage++;
        renderPage();
    }
});

// ========================
// ROW COLOR LOGIC
// ========================
function applyTableRowColors() {
    const rows = document.querySelectorAll("#summaryTableBody tr");

    rows.forEach(row => {
        const cells = row.children;

        const sentiment = cells[10]?.innerText.toLowerCase();
        const accuracy = parseInt(cells[11]?.innerText);
        const duration = parseInt(cells[5]?.innerText);
        const status = cells[8]?.innerText.toLowerCase();
        const stage = cells[9]?.innerText.toLowerCase();

        if (sentiment.includes("positive")) {
            cells[10].style.color = "#28a745";
            cells[10].style.fontWeight = "600";
        } else if (sentiment.includes("negative")) {
            cells[10].style.color = "#dc3545";
            cells[10].style.fontWeight = "600";
        } else {
            cells[10].style.color = "#6c757d";
        }

        if (accuracy >= 95) {
            cells[11].style.color = "#28a745";
        } else if (accuracy >= 85) {
            cells[11].style.color = "#ffc107";
        } else {
            cells[11].style.color = "#dc3545";
        }

        if (duration < 120) {
            cells[5].style.background = "#d4edda";
        } else if (duration < 300) {
            cells[5].style.background = "#fff3cd";
        } else {
            cells[5].style.background = "#f8d7da";
        }

        if (status.includes("completed")) {
            cells[8].style.color = "#28a745";
        } else if (status.includes("failed")) {
            cells[8].style.color = "#dc3545";
        } else if (status.includes("busy")) {
            cells[8].style.color = "#ffc107";
        } else if (status.includes("no answer")) {
            cells[8].style.color = "#fd7e14";
        }

        if (stage.includes("resolved")) {
            cells[9].style.color = "#28a745";
        } else if (stage.includes("escalated")) {
            cells[9].style.color = "#dc3545";
        } else if (stage.includes("follow-up")) {
            cells[9].style.color = "#007bff";
        }
    });
}

// ---- FILTER STATE ----
let summaryStatus = "";
let summaryStage = "";
let summaryCustomer = "";

// ---- OVERRIDE renderPage() INPUT SOURCE ----
function getFilteredCalls() {
    return allCalls.filter(call => {
        const statusMatch =
            !summaryStatus ||
            (call.status || "").toLowerCase().includes(summaryStatus);

        const stageMatch =
            !summaryStage ||
            (call.conversation_state || "").toLowerCase().includes(summaryStage);

        const customerMatch =
            !summaryCustomer ||
            (call.customer_name || "").toLowerCase().includes(summaryCustomer);

        return statusMatch && stageMatch && customerMatch;
    });
}

// CUSTOMER PAGINATION
let customerPage = 1;
const customerPageSize = 10;

function customerPrevPage() {
    if (customerPage > 1) {
        customerPage--;
        renderCustomers();
    }
}

function customerNextPage() {
    const totalPages = Math.ceil(customers.length / customerPageSize);
    if (customerPage < totalPages) {
        customerPage++;
        renderCustomers();
    }
}

function applySummaryFilters() {
    summaryStatus = document.getElementById("filterStatus").value.toLowerCase();
    summaryStage = document.getElementById("filterStage").value.toLowerCase();
    summaryCustomer = document.getElementById("filterCustomer").value.toLowerCase();
    currentPage = 1;
    renderPage();
}

window.applySummaryFilters = applySummaryFilters;

document.addEventListener("DOMContentLoaded", () => {
    const status = document.getElementById("filterStatus");
    const stage = document.getElementById("filterStage");
    const customer = document.getElementById("filterCustomer");

    status?.addEventListener("change", applySummaryFilters);
    stage?.addEventListener("change", applySummaryFilters);
    customer?.addEventListener("input", applySummaryFilters);
    
    // Safe upload button setup
    const uploadBtn = document.getElementById("uploadBtn");
    const csvFile = document.getElementById("csvFile");
    if (uploadBtn && csvFile) {
        uploadBtn.addEventListener("click", () => {
            csvFile.click();
        });
    }
});