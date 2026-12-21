(() => {
    if (document.querySelector(".system-assistant-widget")) return;

    const widget = document.createElement("div");
    widget.className = "system-assistant-widget";
    widget.innerHTML = `
        <section class="system-assistant-panel" aria-label="System Assistant" aria-hidden="true">
            <header class="system-assistant-header">
                <div class="system-assistant-title">
                    <span class="system-assistant-title-icon" aria-hidden="true">AI</span>
                    <div>
                        <strong>System Assistant</strong>
                        <span>Here to help</span>
                    </div>
                </div>
                <button class="system-assistant-close" type="button" aria-label="Close System Assistant">&times;</button>
            </header>
            <div class="system-assistant-messages" aria-live="polite">
                <div class="message bot-message">Hi! Ask me about attendance, accounts, permissions, setup, or troubleshooting.</div>
            </div>
            <form class="system-assistant-form">
                <input type="text" maxlength="300" placeholder="Ask about the system..." aria-label="Ask the system assistant" autocomplete="off" required>
                <button type="submit" aria-label="Send question">Send</button>
            </form>
        </section>
        <button class="system-assistant-launcher" type="button" aria-label="Open System Assistant" aria-expanded="false">
            <span aria-hidden="true">AI</span>
            <span>Assistant</span>
        </button>
    `;
    document.body.appendChild(widget);

    const panel = widget.querySelector(".system-assistant-panel");
    const launcher = widget.querySelector(".system-assistant-launcher");
    const closeButton = widget.querySelector(".system-assistant-close");
    const form = widget.querySelector(".system-assistant-form");
    const input = form.querySelector("input");
    const sendButton = form.querySelector("button");
    const messages = widget.querySelector(".system-assistant-messages");

    function setOpen(open) {
        panel.classList.toggle("is-open", open);
        panel.setAttribute("aria-hidden", String(!open));
        launcher.setAttribute("aria-expanded", String(open));
        if (open) input.focus();
    }

    function addMessage(message, sender) {
        const messageBox = document.createElement("div");
        messageBox.className = `message ${sender === "user" ? "user-message" : "bot-message"}`;
        messageBox.textContent = message;
        messages.appendChild(messageBox);
        messages.scrollTop = messages.scrollHeight;
    }

    async function sendQuestion(question) {
        if (!question || sendButton.disabled) return;
        addMessage(question, "user");
        sendButton.disabled = true;
        input.disabled = true;

        const typingIndicator = document.createElement("div");
        typingIndicator.className = "message bot-message typing-indicator";
        typingIndicator.setAttribute("role", "status");
        typingIndicator.textContent = "Looking through system help...";
        messages.appendChild(typingIndicator);
        messages.scrollTop = messages.scrollHeight;

        try {
            const response = await fetch("/api/system-assistant", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ question })
            });
            const result = await response.json();
<<<<<<< HEAD
            if (!response.ok || !result.success) {
                addChatMessage(result.message || "I couldn't answer that. Please try again.", "bot");
            } else {
                addChatMessage(result.message, "bot");
                if (result.attendance_chart) {
                    window.renderAssistantAttendanceCharts(
                        chatbotMessages,
                        result.attendance_chart,
                    );
                }
            }
=======
            addMessage(
                response.ok && result.success
                    ? result.message
                    : (result.message || "I couldn't answer that. Please try again."),
                "bot"
            );
>>>>>>> 03d3aeb4 (asfg)
        } catch (error) {
            console.error("System assistant request failed:", error);
            addMessage("Could not connect to the system assistant. Please try again.", "bot");
        } finally {
            typingIndicator.remove();
            sendButton.disabled = false;
            input.disabled = false;
            input.focus();
        }
    }

    launcher.addEventListener("click", () => setOpen(!panel.classList.contains("is-open")));
    closeButton.addEventListener("click", () => setOpen(false));
    form.addEventListener("submit", event => {
        event.preventDefault();
        const question = input.value.trim();
        if (!question) return;
        input.value = "";
        sendQuestion(question);
    });
<<<<<<< HEAD

    chatbotSuggestions.addEventListener("click", event => {
        const button = event.target.closest("button[data-question]");
        if (!button) return;
        sendQuestion(button.dataset.question);
    });

    chatbotReset.addEventListener("click", () => {
        chatbotMessages.replaceChildren();
        addChatMessage(
            "Hi! I’m your AI Attendance System assistant. I can explain how to use the app and help troubleshoot setup, login, student registration, camera or voice verification, attendance, and reports. What can I help with?",
            "bot"
        );
        chatbotInput.value = "";
        chatbotInput.focus();
    });
}
=======
})();
>>>>>>> 03d3aeb4 (asfg)
