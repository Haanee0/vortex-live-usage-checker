
"use strict";

/*
 * VORTEX VPN - LIVE USAGE CHECKER
 * Passwordless token-based dashboard
 */

const VORTEX = {
    refreshInterval: 3000,
    historyRefreshInterval: 60000,
    liveEndpoint: "/api/usage/",
    connectEndpoint: "/api/subscription/connect"
};

const elements = {
    form: document.getElementById("subscription-form"),
    subscriptionUrl: document.getElementById("subscription-url"),
    connectButton: document.getElementById("connect-button"),
    connectionMessage: document.getElementById("connection-message"),

    downloadSpeed: document.getElementById("download-speed"),
    uploadSpeed: document.getElementById("upload-speed"),

    totalDownload: document.getElementById("total-download"),
    totalUpload: document.getElementById("total-upload"),

    usagePercent: document.getElementById("usage-percent"),
    usageProgress: document.getElementById("usage-progress"),
    usedData: document.getElementById("used-data"),
    remainingData: document.getElementById("remaining-data"),
    packageLimit: document.getElementById("package-limit"),

    subscriptionStatus: document.getElementById("subscription-status"),
    expiryDate: document.getElementById("expiry-date"),
    daysRemaining: document.getElementById("days-remaining"),

    serverLocation: document.getElementById("server-location"),
    trafficChart: document.getElementById("traffic-chart"),

    configList: document.getElementById("config-list"),
    copyConfig: document.getElementById("copy-config"),
    downloadConfig: document.getElementById("download-config"),
    configMessage: document.getElementById("config-message")
};

let accessToken = document.body.dataset.accessToken || "";
let polling = false;
let historyLoading = false;
let lastHistoryUpdate = 0;
let latestHistory = [];


/* -----------------------------
   Formatting helpers
----------------------------- */

function formatBytes(bytes) {
    const value = Number(bytes);

    if (!Number.isFinite(value) || value < 0) {
        return "0 B";
    }

    if (value === 0) {
        return "0 B";
    }

    const units = ["B", "KB", "MB", "GB", "TB", "PB"];

    const index = Math.min(
        Math.floor(Math.log(value) / Math.log(1024)),
        units.length - 1
    );

    return (
        (value / Math.pow(1024, index)).toFixed(2) +
        " " +
        units[index]
    );
}


function formatSpeed(bytesPerSecond) {
    const value = Number(bytesPerSecond);

    if (!Number.isFinite(value) || value < 0) {
        return "0 Mbps";
    }

    const mbps = (value * 8) / 1000000;

    if (mbps >= 1000) {
        return (mbps / 1000).toFixed(2) + " Gbps";
    }

    return mbps.toFixed(2) + " Mbps";
}


function setText(element, value) {
    if (element) {
        element.textContent = String(value);
    }
}


function showMessage(message, type = "info") {
    const element = elements.connectionMessage;

    if (!element) return;

    element.textContent = message;
    element.dataset.type = type;
}


function setButtonLoading(loading) {
    if (!elements.connectButton) return;

    elements.connectButton.disabled = loading;

    elements.connectButton.textContent = loading
        ? "Connecting..."
        : "Connect Subscription";
}


/* -----------------------------
   API helper
----------------------------- */

async function apiRequest(url, options = {}) {
    const response = await fetch(url, {
        ...options,
        cache: "no-store",
        credentials: "same-origin",
        headers: {
            "Accept": "application/json",
            ...(options.headers || {})
        }
    });

    let data;

    try {
        data = await response.json();
    } catch {
        throw new Error("Invalid server response");
    }

    if (!response.ok || data.status === "error") {
        throw new Error(
            data.message || "Request failed"
        );
    }

    return data;
}


/* -----------------------------
   Subscription connection
----------------------------- */

async function connectSubscription(event) {
    event.preventDefault();

    if (!elements.subscriptionUrl) return;

    const subscriptionUrl = elements.subscriptionUrl.value.trim();

    if (!subscriptionUrl) {
        showMessage(
            "Please enter your subscription URL.",
            "error"
        );
        return;
    }

    if (!/^https:\/\//i.test(subscriptionUrl)) {
        showMessage(
            "Only HTTPS subscription URLs are supported.",
            "error"
        );
        return;
    }

    setButtonLoading(true);

    showMessage(
        "Connecting your subscription...",
        "info"
    );

    try {
        const result = await apiRequest(
            VORTEX.connectEndpoint,
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    subscription_url: subscriptionUrl,
                    label: "VORTEX VPN"
                })
            }
        );

        const accessUrl = result.access?.url;

        if (!accessUrl) {
            throw new Error(
                "Server did not return an access URL"
            );
        }

        showMessage(
            "Subscription connected. Opening your dashboard...",
            "success"
        );

        // The secret access URL is the customer's credential.
        // Do not store it in localStorage or sessionStorage.
        window.location.assign(accessUrl);

    } catch (error) {
        showMessage(
            error.message || "Unable to connect subscription.",
            "error"
        );

    } finally {
        setButtonLoading(false);
    }
}


/* -----------------------------
   Live usage dashboard
----------------------------- */

function updateLiveDashboard(data) {
    const usage = data.usage || {};
    const speed = data.speed || {};
    const panel = data.panel || {};

    setText(
        elements.downloadSpeed,
        formatSpeed(speed.download_bytes_per_second)
    );

    setText(
        elements.uploadSpeed,
        formatSpeed(speed.upload_bytes_per_second)
    );

    setText(
        elements.totalDownload,
        formatBytes(usage.download_bytes)
    );

    setText(
        elements.totalUpload,
        formatBytes(usage.upload_bytes)
    );

    setText(
        elements.usedData,
        formatBytes(usage.total_used_bytes)
    );

    // Package quota and expiry are not currently supplied
    // by the backend. Never display invented values.
    setText(elements.remainingData, "Unavailable");
    setText(elements.packageLimit, "Not configured");
    setText(elements.usagePercent, "--");
    setText(elements.expiryDate, "Unavailable");
    setText(elements.daysRemaining, "--");

    if (elements.usageProgress) {
        elements.usageProgress.style.width = "0%";
    }

    setText(
        elements.subscriptionStatus,
        "Connected"
    );

    setText(
        elements.serverLocation,
        panel.status === "connected"
            ? "3X-UI Connected"
            : "Unavailable"
    );

    if (elements.subscriptionStatus) {
        elements.subscriptionStatus.dataset.status = "active";
    }

    document.body.dataset.panelVersion =
        panel.version || "unknown";

    document.body.dataset.panelAdapter =
        panel.adapter || "unknown";
}


async function refreshLiveUsage() {
    if (!accessToken || polling) return;

    polling = true;

    try {
        const result = await apiRequest(
            VORTEX.liveEndpoint +
            encodeURIComponent(accessToken) +
            "/live"
        );

        updateLiveDashboard(result);

    } catch (error) {
        if (
            error.message.includes("invalid") ||
            error.message.includes("expired") ||
            error.message.includes("revoked")
        ) {
            setText(
                elements.subscriptionStatus,
                "Access unavailable"
            );

            polling = false;
            return;
        }

        setText(
            elements.subscriptionStatus,
            "Connection error"
        );

        console.error(
            "VORTEX live usage error:",
            error.message
        );

    } finally {
        polling = false;
    }
}


/* -----------------------------
   Traffic history
----------------------------- */

function renderHistory(records) {
    latestHistory = Array.isArray(records)
        ? records
        : [];

    if (!elements.trafficChart) return;

    if (latestHistory.length === 0) {
        elements.trafficChart.textContent =
            "No traffic history available yet.";
        return;
    }

    const summary = document.createElement("div");
    summary.className = "vortex-history-summary";

    const title = document.createElement("p");
    title.textContent =
        "Traffic history records: " + latestHistory.length;

    summary.appendChild(title);

    const latest = latestHistory[latestHistory.length - 1];

    const latestTime = document.createElement("p");
    latestTime.textContent = latest.timestamp
        ? "Latest update: " + new Date(
            Number(latest.timestamp) * 1000
        ).toLocaleString()
        : "Latest update available";

    summary.appendChild(latestTime);

    elements.trafficChart.replaceChildren(summary);
}


async function refreshHistory() {
    if (!accessToken || historyLoading) return;

    historyLoading = true;

    try {
        const result = await apiRequest(
            VORTEX.liveEndpoint +
            encodeURIComponent(accessToken) +
            "/history?hours=24"
        );

        renderHistory(result.records);

        lastHistoryUpdate = Date.now();

    } catch (error) {
        console.error(
            "VORTEX history error:",
            error.message
        );

    } finally {
        historyLoading = false;
    }
}


/* -----------------------------
   Config actions
----------------------------- */

function showConfigMessage(message) {
    setText(elements.configMessage, message);
}


if (elements.copyConfig) {
    elements.copyConfig.addEventListener("click", async () => {
        showConfigMessage(
            "Config copy will be available after config API integration."
        );
    });
}


if (elements.downloadConfig) {
    elements.downloadConfig.addEventListener("click", () => {
        showConfigMessage(
            "Config download will be available after config API integration."
        );
    });
}


/* -----------------------------
   Polling controller
----------------------------- */

function startLivePolling() {
    if (!accessToken) return;

    const poll = async () => {
        await refreshLiveUsage();

        if (!accessToken) return;

        if (
            Date.now() - lastHistoryUpdate >=
            VORTEX.historyRefreshInterval
        ) {
            await refreshHistory();
        }

        window.setTimeout(
            poll,
            VORTEX.refreshInterval
        );
    };

    poll();
}


/* -----------------------------
   Application startup
----------------------------- */

function initializeVortexDashboard() {
    if (elements.form) {
        elements.form.addEventListener(
            "submit",
            connectSubscription
        );
    }

    if (accessToken) {
        showMessage(
            "VORTEX secure dashboard connected.",
            "success"
        );

        startLivePolling();

    } else {
        setText(
            elements.subscriptionStatus,
            "Waiting for subscription"
        );
    }

    console.info(
        "VORTEX LIVE USAGE CHECKER initialized."
    );
}


if (document.readyState === "loading") {
    document.addEventListener(
        "DOMContentLoaded",
        initializeVortexDashboard
    );
} else {
    initializeVortexDashboard();
  }
          
