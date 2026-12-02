let currentThreadId = localStorage.getItem("travel_thread_id") || null;
let latestAnswerMarkdown = "";
let statusTimer = null;

const progressMessages = [
    "Looking up flights...",
    "Comparing hotels...",
    "Mapping out your days...",
    "Putting the plan together..."
];

function setPrompt(text) {
    const input = document.getElementById("userInput");
    input.value = text;
    input.focus();
}

function setLoading(isLoading) {
    const status = document.getElementById("status");

    document.getElementById("sendBtn").disabled = isLoading;
    document.getElementById("btnText").classList.toggle("hidden", isLoading);
    document.getElementById("btnLoader").classList.toggle("hidden", !isLoading);

    clearInterval(statusTimer);

    if (isLoading) {
        let i = 0;
        status.textContent = progressMessages[0];
        statusTimer = setInterval(() => {
            i = (i + 1) % progressMessages.length;
            status.textContent = progressMessages[i];
        }, 4000);
    } else {
        status.textContent = "";
    }
}

function showError(message) {
    const errorBox = document.getElementById("errorBox");
    errorBox.textContent = message;
    errorBox.classList.remove("hidden");
}

function hideError() {
    const errorBox = document.getElementById("errorBox");
    errorBox.classList.add("hidden");
    errorBox.textContent = "";
}

function showResult(answer, threadId) {
    latestAnswerMarkdown = answer;

    const resultBox = document.getElementById("resultBox");

    if (typeof marked !== "undefined") {
        resultBox.innerHTML = marked.parse(answer);
    } else {
        resultBox.innerText = answer;
    }

    document.getElementById("threadInfo").textContent = `Trip ID: ${threadId}`;

    const section = document.getElementById("resultSection");
    section.classList.remove("hidden");
    section.scrollIntoView({ behavior: "smooth", block: "start" });
}

async function sendMessage() {
    hideError();

    const message = document.getElementById("userInput").value.trim();

    if (!message) {
        showError("Tell us where you want to go first.");
        return;
    }

    setLoading(true);

    try {
        const response = await fetch("/api/travel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ message: message, thread_id: currentThreadId })
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || "Something went wrong. Please try again.");
        }

        currentThreadId = data.thread_id;
        localStorage.setItem("travel_thread_id", currentThreadId);

        showResult(data.answer, data.thread_id);
    } catch (error) {
        showError(error.message);
    } finally {
        setLoading(false);
    }
}

function newTrip() {
    currentThreadId = null;
    latestAnswerMarkdown = "";
    localStorage.removeItem("travel_thread_id");

    document.getElementById("resultSection").classList.add("hidden");
    document.getElementById("resultBox").innerHTML = "";

    const input = document.getElementById("userInput");
    input.value = "";
    input.focus();
    window.scrollTo({ top: 0, behavior: "smooth" });
}

function copyResult() {
    const text = document.getElementById("resultBox").innerText;
    if (!text) return;

    navigator.clipboard.writeText(text)
        .then(() => {
            const btn = document.querySelector(".copy-btn");
            const old = btn.textContent;
            btn.textContent = "Copied";
            setTimeout(() => { btn.textContent = old; }, 1400);
        })
        .catch(() => showError("Could not copy the plan."));
}

function downloadPDF() {
    const pdfContent = document.getElementById("pdfContent");

    if (!latestAnswerMarkdown || !pdfContent) {
        showError("There is no plan to save yet.");
        return;
    }

    const btn = document.querySelector(".download-btn");
    const old = btn.textContent;
    btn.textContent = "Preparing...";
    btn.disabled = true;

    const done = () => {
        btn.textContent = old;
        btn.disabled = false;
    };

    html2pdf()
        .set({
            margin: 0.5,
            filename: "tripmate-itinerary.pdf",
            image: { type: "jpeg", quality: 0.98 },
            html2canvas: { scale: 2, useCORS: true, backgroundColor: "#ffffff" },
            jsPDF: { unit: "in", format: "a4", orientation: "portrait" },
            pagebreak: { mode: ["css", "legacy"] }
        })
        .from(pdfContent)
        .save()
        .then(done)
        .catch(() => {
            done();
            showError("Could not save the PDF.");
        });
}

document.addEventListener("keydown", function (event) {
    if (event.ctrlKey && event.key === "Enter") {
        sendMessage();
    }
});

function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;

    const toggle = document.getElementById("themeToggle");
    if (toggle) {
        toggle.setAttribute("aria-label", theme === "day" ? "Switch to night mode" : "Switch to day mode");
    }

    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) {
        meta.content = theme === "day" ? "#eef8fb" : "#070f1f";
    }
}

function toggleTheme() {
    const next = document.documentElement.dataset.theme === "day" ? "night" : "day";
    applyTheme(next);

    try {
        localStorage.setItem("tm_theme", next);
    } catch (e) {}
}

applyTheme(document.documentElement.dataset.theme || "night");