window.renderAssistantAttendanceCharts = function (messages, chartData) {
    if (!Array.isArray(chartData?.students) || chartData.students.length === 0) return;

    const charts = document.createElement("div");
    charts.className = "assistant-attendance-charts";
    charts.setAttribute("aria-label", `Attendance charts for ${chartData.period}`);

    chartData.students.forEach(student => {
        const present = Math.max(0, Math.trunc(Number(student.present) || 0));
        const leave = Math.max(0, Math.trunc(Number(student.leave) || 0));
        const absent = Math.max(0, Math.trunc(Number(student.absent) || 0));
        const total = present + leave + absent;
        const presentPercent = total ? (present / total) * 100 : 0;
        const leaveEndPercent = total
            ? presentPercent + (leave / total) * 100
            : presentPercent;
        const card = document.createElement("article");
        card.className = "assistant-attendance-chart-card";

        const pie = document.createElement("div");
        pie.className = "assistant-attendance-pie";
        pie.setAttribute("role", "img");
        pie.setAttribute(
            "aria-label",
            `${student.name}${chartData.grade == null ? `, grade ${student.grade}` : ""}, ${present} present, ${leave} on leave, ${absent} absent`,
        );
        pie.style.background = total
            ? `conic-gradient(#287a4b 0 ${presentPercent}%, #d69e2e ${presentPercent}% ${leaveEndPercent}%, #c94747 ${leaveEndPercent}% 100%)`
            : "#e5e9e3";

        const details = document.createElement("div");
        const name = document.createElement("h3");
        const gradeLabel = chartData.grade == null ? `, grade ${student.grade}` : "";
        name.textContent = `${student.name} (${student.roll_number})${gradeLabel}`;
        const legend = document.createElement("p");
        legend.className = "assistant-attendance-legend";
        legend.textContent = `Present: ${present} · Leave: ${leave} · Absent: ${absent}`;
        details.append(name, legend);

        if (!total) {
            const note = document.createElement("p");
            note.className = "assistant-attendance-no-records";
            note.textContent = "No completed attendance days yet.";
            details.appendChild(note);
        }

        card.append(pie, details);
        charts.appendChild(card);
    });

    messages.appendChild(charts);
    messages.scrollTop = messages.scrollHeight;
};

(() => {
    const widget = document.getElementById("assistantWidget");
    const toggle = document.getElementById("assistantWidgetToggle");
    if (!widget || !toggle) return;

    const homeAssistantInput = document.getElementById("chatbotInput");
    if (homeAssistantInput) {
        toggle.addEventListener("click", () => {
            document.querySelector(".chatbot-section")?.scrollIntoView({
                behavior: "smooth",
                block: "center"
            });
            window.setTimeout(() => homeAssistantInput.focus(), 250);
        });
        return;
    }

    const panel = document.getElementById("assistantWidgetPanel");
    const closeButton = document.getElementById("assistantWidgetClose");
    const form = document.getElementById("assistantWidgetForm");
    const input = document.getElementById("assistantWidgetInput");
    const messages = document.getElementById("assistantWidgetMessages");
    const sendButton = form.querySelector("button[type='submit']");

    function setOpen(open) {
        panel.hidden = !open;
        toggle.setAttribute("aria-expanded", String(open));
        toggle.setAttribute("aria-label", open ? "Close system assistant" : "Open system assistant");
        if (open) {
            input.focus();
        } else {
            toggle.focus();
        }
    }

    function addMessage(text, sender) {
        const message = document.createElement("div");
        message.className = `assistant-widget-message assistant-widget-${sender}-message`;
        message.textContent = text;
        messages.appendChild(message);
        messages.scrollTop = messages.scrollHeight;
        return message;
    }

    toggle.addEventListener("click", () => setOpen(panel.hidden));
    closeButton.addEventListener("click", () => setOpen(false));

    document.addEventListener("keydown", event => {
        if (event.key === "Escape" && !panel.hidden) {
            setOpen(false);
        }
    });

    form.addEventListener("submit", async event => {
        event.preventDefault();
        const question = input.value.trim();
        if (!question || sendButton.disabled) return;

        addMessage(question, "user");
        input.value = "";
        input.disabled = true;
        sendButton.disabled = true;
        const typingIndicator = addMessage("Looking through system help...", "bot");
        typingIndicator.setAttribute("role", "status");

        try {
            const response = await fetch("/api/system-assistant", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ question })
            });
            const result = await response.json();
            if (!response.ok || !result.success) {
                addMessage(result.message || "I couldn't answer that. Please try again.", "bot");
            } else {
                addMessage(result.message, "bot");
                if (result.attendance_chart) {
                    window.renderAssistantAttendanceCharts(messages, result.attendance_chart);
                }
            }
        } catch (error) {
            console.error("System assistant request failed:", error);
            addMessage("Could not connect to the system assistant. Please try again.", "bot");
        } finally {
            typingIndicator.remove();
            input.disabled = false;
            sendButton.disabled = false;
            input.focus();
        }
    });
})();
