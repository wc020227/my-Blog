const writingDialog = document.querySelector("[data-writing-dialog]");
const editor = document.querySelector(".editor-form textarea[data-markdown]");
let editorExcerpt = "";
if (writingDialog?.showModal) {
  document.querySelector("[data-writing-open]")?.addEventListener("click", (event) => {
    event.preventDefault();
    // 打开窗口前保存选区，此后输入焦点会移到对话框。
    editorExcerpt = editor.value.slice(editor.selectionStart, editor.selectionEnd);
    writingDialog.showModal();
    writingDialog.querySelector('[name="prompt"]')?.focus();
  });
  writingDialog.querySelector("[data-writing-close]")?.addEventListener("click", () => writingDialog.close());
}

for (const panel of document.querySelectorAll("[data-writing-panel]")) {
  const form = panel.querySelector("[data-writing-form]");
  if (!form) continue;
  const log = panel.querySelector("[data-writing-log]");
  const status = panel.querySelector("[data-writing-status]");
  const submit = form.querySelector('button[type="submit"]');
  const reset = form.querySelector("[data-writing-reset]");
  const draft = panel.querySelector("[data-writing-draft]");
  const controls = panel.querySelector("[data-writing-actions]");
  const starters = panel.querySelector("[data-agent-starters]");
  const sessionList = document.querySelector("[data-session-list]");
  const isPersistent = panel.dataset.persist === "1";
  let sessionId = panel.dataset.sessionId || "";
  const history = [];

  function syncStarters() {
    if (!starters) return;
    starters.hidden = log.children.length > 0;
  }

  function renderActionsBox(actions) {
    if (!Array.isArray(actions) || !actions.length) return null;
    const reads = actions.filter((item) => item.type === "read");
    const writes = actions.filter((item) => item.type === "write");
    if (!reads.length && !writes.length) return null;

    const box = document.createElement("div");
    box.className = "agent-actions-box";

    if (reads.length) {
      const traceList = document.createElement("div");
      traceList.className = "agent-trace-list";
      for (const item of reads) {
        const pill = document.createElement("span");
        pill.className = "agent-trace-pill";
        pill.textContent = item.detail ? `${item.label} · ${item.detail}` : item.label;
        traceList.append(pill);
      }
      box.append(traceList);
    }

    for (const item of writes) {
      const card = document.createElement("div");
      card.className = "agent-action-card";

      const head = document.createElement("div");
      head.className = "agent-action-head";
      const badge = document.createElement("span");
      badge.className = "status status-public";
      badge.textContent = item.label || "已写入草稿";
      head.append(badge);
      if (item.status) {
        const st = document.createElement("span");
        st.className = "status";
        st.textContent = item.status;
        head.append(st);
      }
      card.append(head);

      const titleEl = document.createElement("strong");
      titleEl.className = "agent-action-title";
      titleEl.textContent = item.title || "";
      card.append(titleEl);

      if (Array.isArray(item.tags) && item.tags.length) {
        const ul = document.createElement("ul");
        ul.className = "tag-list";
        for (const tag of item.tags) {
          const li = document.createElement("li");
          li.textContent = tag;
          ul.append(li);
        }
        card.append(ul);
      }

      const links = document.createElement("div");
      links.className = "agent-action-links";
      if (item.edit_url) {
        const editLink = document.createElement("a");
        editLink.className = "button button-primary";
        editLink.href = item.edit_url;
        editLink.textContent = "去编辑并发布 →";
        links.append(editLink);
      }
      if (item.preview_url) {
        const previewLink = document.createElement("a");
        previewLink.className = "button button-neutral";
        previewLink.href = item.preview_url;
        previewLink.target = "_blank";
        previewLink.rel = "noopener";
        previewLink.textContent = "预览";
        links.append(previewLink);
      }
      card.append(links);
      box.append(card);
    }
    return box;
  }

  function wireAssistantButtons(row, replyText, fallbackTitle) {
    row.querySelector("[data-writing-copy]")?.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(replyText);
        status.textContent = "已复制 Markdown。";
      } catch {
        status.textContent = "请选中回复文字后手动复制。";
      }
    });
    row.querySelector("[data-writing-insert]")?.addEventListener("click", () => {
      editor.value = `${editor.value.trimEnd()}${editor.value.trim() ? "\n\n" : ""}${replyText}`;
      editor.dispatchEvent(new Event("input", {bubbles: true}));
      writingDialog.close();
      editor.focus();
      editor.setSelectionRange(editor.value.length, editor.value.length);
    });
    row.querySelector("[data-writing-save]")?.addEventListener("click", (click) => {
      click.currentTarget.disabled = true;
      draft.elements.body.value = replyText;
      draft.elements.title.value = (fallbackTitle || "AI 写作草稿").slice(0, 140);
      draft.requestSubmit();
    });
  }

  // 为服务端渲染的已有历史消息绑定复制与存草稿按钮
  for (const row of log.querySelectorAll(".writing-message.writing-assistant")) {
    const bodyText = row.querySelector("[data-message-body]")?.textContent || "";
    const prevUser = row.previousElementSibling?.querySelector("[data-message-body]")?.textContent || "";
    wireAssistantButtons(row, bodyText, prevUser);
  }
  if (log.children.length) {
    log.scrollTop = log.scrollHeight;
  }

  function appendMessage(role, text, actions = []) {
    const row = document.createElement("div");
    row.className = `writing-message writing-${role}`;
    const label = document.createElement("strong");
    label.textContent = role === "user" ? "你" : (isPersistent ? "博客智能体" : "写作助手");
    const content = document.createElement("div");
    content.setAttribute("data-message-body", "");
    content.textContent = text;
    row.append(label, content);
    if (role === "assistant") {
      const box = renderActionsBox(actions);
      if (box) row.append(box);
    }
    log.append(row);
    log.scrollTop = log.scrollHeight;
    syncStarters();
    return row;
  }

  function setActiveSessionLink(id) {
    if (!sessionList) return;
    for (const link of sessionList.querySelectorAll("[data-session-id]")) {
      if (String(link.dataset.sessionId) === String(id)) {
        link.setAttribute("aria-current", "true");
      } else {
        link.removeAttribute("aria-current");
      }
    }
  }

  function upsertSessionSidebar(session) {
    if (!sessionList || !session) return;
    sessionList.querySelector("[data-session-empty]")?.remove();
    let item = sessionList.querySelector(`[data-session-item="${session.id}"]`);
    if (!item) {
      item = document.createElement("li");
      item.className = "agent-session-item";
      item.dataset.sessionItem = String(session.id);

      const link = document.createElement("a");
      link.className = "agent-session-link";
      link.href = `?session=${session.id}`;
      link.dataset.sessionId = String(session.id);
      link.dataset.sessionUrl = session.url;
      const strong = document.createElement("strong");
      strong.textContent = session.title;
      const small = document.createElement("small");
      small.textContent = session.updated_at;
      link.append(strong, small);

      const delBtn = document.createElement("button");
      delBtn.className = "icon-button agent-session-delete";
      delBtn.type = "button";
      delBtn.title = "删除会话";
      delBtn.setAttribute("aria-label", `删除会话 ${session.title}`);
      delBtn.dataset.sessionDelete = "";
      delBtn.dataset.deleteUrl = session.delete_url;
      delBtn.textContent = "×";

      item.append(link, delBtn);
    } else {
      const small = item.querySelector("small");
      if (small) small.textContent = session.updated_at;
    }
    sessionList.prepend(item);
    setActiveSessionLink(session.id);
  }

  function startNewSession(updateUrl = true) {
    sessionId = "";
    panel.dataset.sessionId = "";
    history.length = 0;
    log.replaceChildren();
    form.elements.materials.value = "";
    form.elements.files.value = "";
    form.elements.prompt.value = "";
    const includeEditor = form.querySelector("[data-include-editor]");
    if (includeEditor) includeEditor.checked = false;
    setActiveSessionLink("");
    syncStarters();
    status.textContent = "已开启新对话。";
    if (updateUrl && isPersistent) {
      window.history.replaceState(null, "", "?new=1");
    }
    form.elements.prompt.focus();
  }

  reset.addEventListener("click", () => startNewSession(true));
  for (const newBtn of document.querySelectorAll("[data-agent-new]")) {
    newBtn.addEventListener("click", () => startNewSession(true));
  }

  for (const chip of panel.querySelectorAll("[data-starter-prompt]")) {
    chip.addEventListener("click", () => {
      form.elements.prompt.value = chip.dataset.starterPrompt || "";
      form.elements.prompt.focus();
    });
  }

  form.elements.prompt?.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  if (sessionList) {
    sessionList.addEventListener("click", async (event) => {
      const delBtn = event.target.closest("[data-session-delete]");
      if (delBtn) {
        const item = delBtn.closest("[data-session-item]");
        const targetId = item?.dataset.sessionItem || "";
        delBtn.disabled = true;
        try {
          const resp = await fetch(delBtn.dataset.deleteUrl, {
            method: "POST",
            body: new URLSearchParams({csrfmiddlewaretoken: form.elements.csrfmiddlewaretoken.value}),
          });
          if (!resp.ok) throw new Error("删除失败");
          item?.remove();
          if (String(sessionId) === String(targetId)) {
            startNewSession(true);
          }
          if (!sessionList.querySelector("[data-session-item]")) {
            const empty = document.createElement("li");
            empty.className = "agent-session-empty muted";
            empty.dataset.sessionEmpty = "";
            empty.textContent = "还没有保存的对话，发送第一条指令即可开始。";
            sessionList.append(empty);
          }
        } catch {
          status.textContent = "删除会话失败，请重试。";
          delBtn.disabled = false;
        }
        return;
      }

      const link = event.target.closest("[data-session-id]");
      if (!link) return;
      event.preventDefault();
      status.textContent = "正在加载会话记忆…";
      try {
        const resp = await fetch(link.dataset.sessionUrl);
        if (!resp.ok) throw new Error("加载失败");
        const data = await resp.json();
        sessionId = String(data.session.id);
        panel.dataset.sessionId = sessionId;
        log.replaceChildren();
        let lastUserPrompt = "";
        for (const msg of data.messages) {
          const row = appendMessage(msg.role, msg.content, msg.actions || []);
          if (msg.role === "user") {
            lastUserPrompt = msg.content;
          } else {
            row.append(controls.content.cloneNode(true));
            wireAssistantButtons(row, msg.content, lastUserPrompt);
          }
        }
        if (data.session.provider && form.elements.provider.querySelector(`option[value="${data.session.provider}"]`)) {
          form.elements.provider.value = data.session.provider;
        }
        setActiveSessionLink(sessionId);
        syncStarters();
        window.history.replaceState(null, "", `?session=${sessionId}`);
        status.textContent = "";
      } catch {
        status.textContent = "无法加载该会话，请刷新页面重试。";
      }
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const prompt = form.elements.prompt.value.trim();
    if (!prompt || submit.disabled) return;
    if (form.elements.files.files.length > 3) {
      status.textContent = "一次最多选择 3 个文件。";
      return;
    }
    const payload = new FormData(form);
    payload.set("prompt", prompt);
    if (isPersistent) {
      payload.set("persist", "1");
      if (sessionId) payload.set("session_id", sessionId);
      payload.set("history", "[]");
    } else {
      payload.set("history", JSON.stringify(history));
    }
    if (editor && form.querySelector("[data-include-editor]")?.checked) {
      payload.set("editor_text", (editorExcerpt || editor.value).slice(0, 6000));
    }

    const userMessage = appendMessage("user", prompt);
    submit.disabled = reset.disabled = true;
    status.textContent = "智能体正在思考并执行…";
    status.classList.add("is-working");
    try {
      const response = await fetch(form.getAttribute("action"), {method: "POST", body: payload});
      if (response.redirected) throw new Error("登录已过期，请重新登录后再试。");
      if (!response.headers.get("content-type")?.includes("application/json")) {
        throw new Error(response.status === 413 ? "素材文件太大。" : "暂时无法获取回复。");
      }
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "暂时无法获取回复。");

      if (!isPersistent) {
        history.push({role: "user", content: prompt}, {role: "assistant", content: data.reply});
        while (history.length > 16 || JSON.stringify(history).length > 56000) history.splice(0, 2);
      } else if (data.session) {
        sessionId = String(data.session.id);
        panel.dataset.sessionId = sessionId;
        upsertSessionSidebar(data.session);
        window.history.replaceState(null, "", `?session=${sessionId}`);
      }

      const reply = appendMessage("assistant", data.reply, data.actions || []);
      reply.append(controls.content.cloneNode(true));
      log.scrollTop = log.scrollHeight;
      wireAssistantButtons(reply, data.reply, prompt);

      if (form.elements.prompt.value.trim() === prompt) form.elements.prompt.value = "";
      form.querySelector(".writing-sources").open = false;
      status.textContent = data.truncated ? "已回复，部分素材超过长度上限。" : "已完成。";
    } catch (error) {
      userMessage.remove();
      syncStarters();
      status.textContent = error.message;
    } finally {
      submit.disabled = reset.disabled = false;
      status.classList.remove("is-working");
    }
  });
}
