(() => {
  const box = document.getElementById("chat");
  if (!box) return;

  const status = document.getElementById("chatStatus");
  const form = document.getElementById("chatForm");
  const input = document.getElementById("chatInput");
  const sendButton = form ? form.querySelector("button[type='submit']") : null;
  const conversationId = box.dataset.conversation;
  let joined = false;
  let sending = false;
  let pendingMessage = "";

  const setStatus = (message) => {
    if (status) status.textContent = message;
  };
  const setReady = (ready) => {
    if (sendButton) sendButton.disabled = !ready || sending;
    if (input) input.disabled = !ready;
  };
  const appendMessage = (message) => {
    const element = document.createElement("div");
    element.className = "chat-message";
    const sender = document.createElement("b");
    sender.textContent = message.sender_name || "User";
    const body = document.createElement("p");
    body.textContent = message.message || "";
    const timestamp = document.createElement("small");
    timestamp.textContent = message.sent_at ? new Date(message.sent_at).toLocaleString() : "";
    element.append(sender, body, timestamp);
    box.append(element);
    box.scrollTop = box.scrollHeight;
  };

  if (typeof window.io !== "function") {
    setStatus("Live messaging could not load. Check your internet connection and reload this page.");
    setReady(false);
    return;
  }

  setReady(false);
  const socket = window.io();

  socket.on("connect", () => {
    joined = false;
    setStatus("Connected. Checking conversation access…");
    socket.emit("join_conversation", { conversation_id: conversationId });
  });

  socket.on("joined_conversation", (data) => {
    if (data.conversation_id !== conversationId) return;
    joined = true;
    setStatus("Connected. You can now send messages.");
    setReady(true);
    socket.emit("mark_read", { conversation_id: conversationId });
  });

  socket.on("disconnect", () => {
    joined = false;
    setReady(false);
    setStatus("Connection lost. Reconnecting…");
  });

  socket.on("connect_error", () => {
    joined = false;
    setReady(false);
    setStatus("Unable to connect to messaging. Please refresh and try again.");
  });

  socket.on("socket_error", (data) => {
    sending = false;
    setReady(joined);
    setStatus((data && data.message) || "Your message could not be processed.");
    if (pendingMessage && input && !input.value) input.value = pendingMessage;
    pendingMessage = "";
  });

  socket.on("message_sent", () => {
    sending = false;
    pendingMessage = "";
    setReady(joined);
    setStatus("Message sent.");
  });

  socket.on("new_message", (message) => {
    if (message.conversation_id !== conversationId) return;
    appendMessage(message);
    socket.emit("mark_read", { conversation_id: conversationId });
  });

  if (form) {
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!joined || sending || !input) return;
      const message = input.value.trim();
      if (!message) return;
      pendingMessage = message;
      sending = true;
      setReady(false);
      setStatus("Sending message…");
      socket.emit("send_message", {
        conversation_id: conversationId,
        message,
      });
      input.value = "";
    });
  }
})();
