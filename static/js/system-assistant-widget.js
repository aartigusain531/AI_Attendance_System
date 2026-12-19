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
