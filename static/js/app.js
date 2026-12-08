const state = {
  meta: null,
  availableModels: [],
  projects: [],
  currentProjectId: null,
  threads: [],
  currentThread: null,
  activePhase: "generate", // 'generate' | 'audit'
  genImages: [],           // [{ blob, url, name, width, height, size }]
  auditImages: [],
  busy: false,
};

const $ = (id) => document.getElementById(id);

function showToast(msg, ms = 2600) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), ms);
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    credentials: "same-origin",
    ...opts,
  });
  if (res.status === 401) {
    showLogin();
    throw new Error("Sesión expirada");
  }
  if (!res.ok) {
    let detail = `Error HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data.detail) detail = data.detail;
    } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// Renderizador Markdown ligero y seguro (escapa HTML primero)
function renderMarkdown(md) {
  let text = escapeHtml(md || "");
  // Bloques de código ```
  text = text.replace(/```[\w-]*\n([\s\S]*?)```/g, (_, code) => `<pre><code>${code}</code></pre>`);
  // Código inline
  text = text.replace(/`([^`]+)`/g, "<code>$1</code>");
  // Negrita y cursiva
  text = text.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  text = text.replace(/\*([^*\n]+)\*/g, "<em>$1</em>");
  // Encabezados
  text = text.replace(/^### (.+)$/gm, "<h3>$1</h3>");
  text = text.replace(/^## (.+)$/gm, "<h2>$1</h2>");
  text = text.replace(/^# (.+)$/gm, "<h1>$1</h1>");
  // Listas simples
  text = text.replace(/^(?:-|\*|\d+\.) (.+)$/gm, "<li>$1</li>");
  text = text.replace(/(<li>[\s\S]*?<\/li>)/g, "<ul>$1</ul>");
  text = text.replace(/<\/ul>\n<ul>/g, "\n");
  // Saltos de línea
  text = text.replace(/\n/g, "<br>");
  return text;
}

// Copia 1 clic con fallback para HTTP LAN (donde navigator.clipboard puede estar bloqueado)
async function copyText(text, successMsg = "Copiado al portapapeles") {
  if (!text) return false;
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      showToast(successMsg);
      return true;
    }
  } catch (_) {}
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  try {
    const ok = document.execCommand("copy");
    showToast(ok ? successMsg : "No se pudo copiar automáticamente");
    return ok;
  } catch (_) {
    showToast("No se pudo copiar automáticamente");
    return false;
  } finally {
    document.body.removeChild(ta);
  }
}

function wrapCodeBlock(content, lang = "markdown") {
  const clean = String(content || "").trim();
  const matches = clean.match(/`+/g) || [];
  const maxRun = matches.reduce((max, m) => Math.max(max, m.length), 0);
  const fenceLen = maxRun >= 3 ? maxRun + 1 : 3;
  const fence = "`".repeat(fenceLen);
  return `${fence}${lang}\n${clean}\n${fence}`;
}

function buildGeminiExpediente() {
  const thread = state.currentThread;
  if (!thread) return "";

  const project =
    state.projects.find((p) => p.id === thread.project_id) ||
    state.projects.find((p) => p.id === state.currentProjectId) ||
    {};

  const guardrailsMap = new Map((state.meta?.guardrails || []).map((g) => [g.id, g]));
  const activeGuardrails = (thread.active_guardrails || [])
    .map((id) => guardrailsMap.get(id))
    .filter(Boolean);

  const lines = [
    "Actúa como Auditor Técnico Principal (cero complacencia). Audita la última respuesta de Antigravity frente al objetivo, guardarraíles e invariantes del proyecto, señala fallos ocultos o validaciones pendientes y dame el siguiente prompt acotado si hace falta.",
    "",
    "---",
    "",
    "## 1. Proyecto activo",
    `- **Nombre:** ${project.name || thread.project_name || "(Sin proyecto)"}`,
    `- **Stack y despliegue:** ${project.stack_summary || "(No especificado)"}`,
    "",
    "### Invariantes críticas",
    (project.invariants_md || "(Sin invariantes registradas)").trim(),
    "",
    "## 2. Contexto del hilo y guardarraíles",
    `- **Hilo:** ${thread.title || "(Sin título)"}`,
    `- **Objetivo inicial:** ${(thread.initial_goal || "(No definido todavía)").trim()}`,
    "",
    "### Guardarraíles activados",
    activeGuardrails.length
      ? activeGuardrails.map((g) => `- ${g.icon} **${g.label}:** ${g.instruction}`).join("\n")
      : "- (Ningún guardarraíl activado)",
    "",
    "## 3. Historial de turnos",
  ];

  const turns = thread.turns || [];
  if (!turns.length) {
    lines.push("_(Sin turnos guardados todavía en este hilo)_");
  } else {
    turns.forEach((turn) => {
      const phaseLabel = turn.phase === "generate" ? "Fase 1 · Generador" : "Fase 2 · Doble Check";
      lines.push("", `### Turno #${turn.turn_number} (${phaseLabel})`);

      if (turn.phase === "generate" && turn.user_input) {
        lines.push("**Petición del usuario:**", turn.user_input.trim(), "");
      }

      if (turn.generated_prompt) {
        lines.push("**Prompt enviado a Antigravity:**", wrapCodeBlock(turn.generated_prompt, "markdown"), "");
      }

      if (turn.antigravity_response) {
        lines.push("**Respuesta de Antigravity:**", wrapCodeBlock(turn.antigravity_response, "markdown"), "");
      }

      if (turn.phase === "audit" && turn.audit_verdict_md) {
        lines.push(`**Auditoría previa (${turn.audit_status || "sin estado"}):**`, turn.audit_verdict_md.trim(), "");
      }

      if (turn.phase === "audit" && turn.next_prompt) {
        lines.push("**Siguiente prompt generado en auditoría previa:**", wrapCodeBlock(turn.next_prompt, "markdown"), "");
      }
    });
  }

  // Si el usuario tiene un borrador pegado en la caja de Fase 2 sin enviar aún, incluirlo también
  const draftPrompt = $("auditPromptUsed")?.value.trim();
  const draftResponse = $("auditResponseInput")?.value.trim();
  const draftNotes = $("auditUserNotes")?.value.trim();
  if (draftResponse || draftPrompt) {
    lines.push("", "### Borrador actual en Fase 2 (sin enviar aún)");
    if (draftPrompt) {
      lines.push("**Prompt enviado a Antigravity:**", wrapCodeBlock(draftPrompt, "markdown"), "");
    }
    if (draftResponse) {
      lines.push("**Respuesta de Antigravity pegada:**", wrapCodeBlock(draftResponse, "markdown"), "");
    }
    if (draftNotes) {
      lines.push("**Notas adicionales:**", draftNotes, "");
    }
  }

  return lines.join("\n").trim() + "\n";
}

// Compresión cliente en <canvas>: lado mayor 1600px, WebP calidad 0.80
async function compressImageFile(file) {
  const bitmapUrl = URL.createObjectURL(file);
  try {
    const img = await new Promise((resolve, reject) => {
      const i = new Image();
      i.onload = () => resolve(i);
      i.onerror = reject;
      i.src = bitmapUrl;
    });

    const maxSide = 1600;
    let { width, height } = img;
    if (Math.max(width, height) > maxSide) {
      const ratio = maxSide / Math.max(width, height);
      width = Math.round(width * ratio);
      height = Math.round(height * ratio);
    }

    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, 0, 0, width, height);

    let blob = await new Promise((res) => canvas.toBlob(res, "image/webp", 0.80));
    if (!blob || blob.type !== "image/webp") {
      blob = await new Promise((res) => canvas.toBlob(res, "image/jpeg", 0.82));
    }

    const previewUrl = URL.createObjectURL(blob);
    return {
      blob,
      url: previewUrl,
      name: `capture_${Date.now()}.webp`,
      width,
      height,
      size: blob.size,
    };
  } finally {
    URL.revokeObjectURL(bitmapUrl);
  }
}

async function addImagesToList(files, phase) {
  const list = phase === "generate" ? state.genImages : state.auditImages;
  for (const f of files) {
    if (!f.type.startsWith("image/")) continue;
    if (list.length >= 4) {
      showToast("Máximo 4 capturas por turno");
      break;
    }
    try {
      const compressed = await compressImageFile(f);
      list.push(compressed);
    } catch (e) {
      showToast("Error procesando imagen");
    }
  }
  renderImagePreviews(phase);
}

function renderImagePreviews(phase) {
  const list = phase === "generate" ? state.genImages : state.auditImages;
  const container = phase === "generate" ? $("genPreviews") : $("auditPreviews");
  container.innerHTML = "";
  list.forEach((item, idx) => {
    const chip = document.createElement("div");
    chip.className = "preview-chip";
    chip.innerHTML = `
      <img src="${item.url}" alt="captura" />
      <button type="button" title="Quitar">✕</button>
      <div class="preview-meta">${item.width}×${item.height} · ${Math.round(item.size / 1024)} KB</div>
    `;
    chip.querySelector("button").addEventListener("click", () => {
      URL.revokeObjectURL(item.url);
      list.splice(idx, 1);
      renderImagePreviews(phase);
    });
    container.appendChild(chip);
  });
}

function clearImages(phase) {
  const list = phase === "generate" ? state.genImages : state.auditImages;
  list.forEach((i) => URL.revokeObjectURL(i.url));
  list.length = 0;
  renderImagePreviews(phase);
}

// --- Auth ---

function showLogin() {
  $("appShell").classList.add("hidden");
  $("loginView").classList.remove("hidden");
  $("loginPassword").focus();
}

function showApp() {
  $("loginView").classList.add("hidden");
  $("appShell").classList.remove("hidden");
}

// --- Carga inicial ---

async function bootstrap() {
  try {
    const me = await fetch("/api/auth/me", { credentials: "same-origin" }).then((r) => r.json());
    if (!me.authenticated) {
      showLogin();
      return;
    }
    showApp();
    await Promise.all([loadMeta(), loadModels()]);
    await loadProjects();
  } catch (err) {
    showLogin();
  }
}

async function loadMeta() {
  state.meta = await api("/api/meta");
  const m = state.meta.usage.month;
  const totalMonthTokens = (m.input_tokens || 0) + (m.output_tokens || 0) + (m.thinking_tokens || 0);
  $("usageTokens").textContent = totalMonthTokens.toLocaleString("es-ES");
  $("usageBadge").title =
    `Mes: ${(m.input_tokens || 0).toLocaleString("es-ES")} in / ` +
    `${(m.output_tokens || 0).toLocaleString("es-ES")} out / ` +
    `${(m.thinking_tokens || 0).toLocaleString("es-ES")} thinking (${m.turns_count} turnos)`;

  renderModelsDatalist();
  updateModelPlaceholder();
}

function renderModelsDatalist() {
  const dl = $("modelsDatalist");
  if (!dl) return;
  dl.innerHTML = "";
  const baseModels = state.availableModels.length
    ? state.availableModels
    : (state.meta?.suggested_models || []);
  const models = new Set(
    [
      ...baseModels,
      state.meta?.settings?.generator_model,
      state.meta?.settings?.auditor_model,
    ].filter(Boolean)
  );
  models.forEach((name) => {
    const opt = document.createElement("option");
    opt.value = name;
    dl.appendChild(opt);
  });
}

async function loadModels() {
  try {
    const data = await api("/api/models");
    if (Array.isArray(data?.models) && data.models.length) {
      state.availableModels = data.models;
    }
  } catch (_) {
    // Fallback silencioso a suggested_models de /api/meta
  }
  renderModelsDatalist();
}

function updateModelPlaceholder() {
  if (!state.meta) return;
  const defModel =
    state.activePhase === "generate"
      ? state.meta.settings.generator_model
      : state.meta.settings.auditor_model;
  $("turnModelOverride").placeholder = `Por defecto: ${defModel}`;
}

async function loadProjects() {
  const projects = await api("/api/projects");
  state.projects = projects.sort((a, b) => {
    const aNew = a.slug === "nuevo-proyecto" ? 1 : 0;
    const bNew = b.slug === "nuevo-proyecto" ? 1 : 0;
    if (aNew !== bNew) return aNew - bNew;
    return (a.name || "").localeCompare(b.name || "", "es", { sensitivity: "base" });
  });
  const sel = $("projectSelect");
  sel.innerHTML = "";
  state.projects.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.slug === "nuevo-proyecto" ? "+ Nuevo Proyecto" : p.name;
    sel.appendChild(opt);
  });

  if (!state.currentProjectId || !state.projects.some((p) => p.id === state.currentProjectId)) {
    state.currentProjectId = state.projects[0]?.id || null;
  }
  if (state.currentProjectId) {
    sel.value = state.currentProjectId;
    await loadThreads();
  }
}

async function loadThreads() {
  if (!state.currentProjectId) return;
  state.threads = await api(`/api/threads?project_id=${state.currentProjectId}`);
  renderThreadList();

  if (state.currentThread && state.threads.some((t) => t.id === state.currentThread.id)) {
    await openThread(state.currentThread.id, false);
  } else {
    state.currentThread = null;
    renderCurrentThread();
  }
}

function renderThreadList() {
  const list = $("threadList");
  list.innerHTML = "";
  if (!state.threads.length) {
    list.innerHTML = `<div style="padding:12px;color:var(--text-muted);font-size:12px;">Sin hilos todavía en este proyecto.</div>`;
    return;
  }
  state.threads.forEach((t) => {
    const el = document.createElement("div");
    el.className = "thread-item" + (state.currentThread?.id === t.id ? " active" : "");
    el.innerHTML = `
      <div class="thread-item-title">${escapeHtml(t.title)}</div>
      <div class="thread-item-meta">
        <span>${t.turns_count} turno${t.turns_count === 1 ? "" : "s"}</span>
        <span>${(t.updated_at || "").slice(5, 16)}</span>
      </div>
    `;
    el.addEventListener("click", () => openThread(t.id, true));
    list.appendChild(el);
  });
}

async function createNewThread(startPhase = "generate") {
  if (!state.currentProjectId) return;
  const proj = state.projects.find((p) => p.id === state.currentProjectId);
  const label = startPhase === "audit" ? "Auditoría directa" : "Nuevo hilo";
  const now = new Date();
  const stamp = `${String(now.getDate()).padStart(2, "0")}/${String(now.getMonth() + 1).padStart(2, "0")} ${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
  const created = await api("/api/threads", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      project_id: state.currentProjectId,
      title: `${label} · ${stamp}`,
      initial_goal: "",
      active_guardrails: proj?.default_guardrails || [],
    }),
  });
  await loadThreads();
  await openThread(created.id, true);
  setPhase(startPhase);
  if (startPhase === "audit") {
    $("auditPromptDetails").open = true;
    $("auditPromptUsed").focus();
  } else {
    $("genInput").focus();
  }
}

function scrollTimelineToBottom() {
  const tl = $("turnsTimeline");
  if (!tl) return;
  requestAnimationFrame(() => {
    tl.scrollTop = tl.scrollHeight;
  });
}

async function openThread(threadId, scrollBottom = true) {
  state.currentThread = await api(`/api/threads/${threadId}`);
  renderThreadList();
  renderCurrentThread();
  if (scrollBottom) {
    scrollTimelineToBottom();
  }
}

function setPhase(phase) {
  state.activePhase = phase;
  $("tabPhase1").classList.toggle("active", phase === "generate");
  $("tabPhase2").classList.toggle("active", phase === "audit");
  $("panelPhase1").classList.toggle("hidden", phase !== "generate");
  $("panelPhase2").classList.toggle("hidden", phase !== "audit");
  updateModelPlaceholder();
}

function renderGuardrailsBar() {
  const bar = $("guardrailsBar");
  bar.innerHTML = "";
  const active = new Set(state.currentThread?.active_guardrails || []);
  state.meta.guardrails.forEach((g) => {
    const lbl = document.createElement("label");
    lbl.className = "guardrail-chip" + (active.has(g.id) ? " active" : "");
    lbl.title = g.instruction;
    lbl.innerHTML = `<input type="checkbox" ${active.has(g.id) ? "checked" : ""} /><span>${g.icon}</span><span>${escapeHtml(g.label)}</span>`;
    lbl.querySelector("input").addEventListener("change", async (e) => {
      if (e.target.checked) active.add(g.id);
      else active.delete(g.id);
      state.currentThread.active_guardrails = Array.from(active);
      lbl.classList.toggle("active", e.target.checked);
      await api(`/api/threads/${state.currentThread.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ active_guardrails: state.currentThread.active_guardrails }),
      });
    });
    bar.appendChild(lbl);
  });
}

function renderCurrentThread() {
  const t = state.currentThread;
  if (!t) {
    $("emptyState").classList.remove("hidden");
    $("threadWorkspace").classList.add("hidden");
    return;
  }
  $("emptyState").classList.add("hidden");
  $("threadWorkspace").classList.remove("hidden");
  $("threadTitleInput").value = t.title;
  const totalTok = (t.turns || []).reduce((acc, x) => acc + (x.input_tokens || 0) + (x.output_tokens || 0) + (x.thinking_tokens || 0), 0);
  $("threadMetaBadge").textContent = `${t.turns.length} turnos · ${totalTok.toLocaleString("es-ES")} tok`;
  renderGuardrailsBar();
  renderTimeline();
}

function renderTimeline() {
  const tl = $("turnsTimeline");
  tl.innerHTML = "";
  const turns = state.currentThread?.turns || [];
  if (!turns.length) {
    tl.innerHTML = `<div style="color:var(--text-muted);text-align:center;margin:auto;max-width:460px;">
      Hilo listo. Activa las casillas de guardarraíles arriba y escribe tu petición en <strong>Fase 1</strong> o pega directamente una respuesta en <strong>Fase 2</strong>.
    </div>`;
    return;
  }

  turns.forEach((turn) => {
    const card = document.createElement("div");
    card.className = "turn-card";
    const totalTok = (turn.input_tokens || 0) + (turn.output_tokens || 0) + (turn.thinking_tokens || 0);
    const statusPill = turn.audit_status
      ? `<span class="phase-pill status-${turn.audit_status}">${
          turn.audit_status === "pass" ? "APTO" : turn.audit_status === "blocked" ? "BLOQUEADO" : "REQUIERE CORRECCIÓN"
        }</span>`
      : "";

    const thumbsHtml = (turn.attachments || [])
      .map(
        (a) =>
          `<a href="/api/attachments/${a.id}" target="_blank" rel="noopener"><img class="turn-thumb" src="/api/attachments/${a.id}" alt="captura" /></a>`
      )
      .join("");

    let bodyHtml = "";
    if (turn.phase === "generate") {
      bodyHtml = `
        <div>
          <div class="turn-section-label"><span>Petición original</span></div>
          <div class="turn-user-input">${escapeHtml(turn.user_input)}</div>
          ${thumbsHtml ? `<div class="turn-thumbs" style="margin-top:8px;">${thumbsHtml}</div>` : ""}
        </div>
        <div>
          <div class="turn-section-label">
            <span>Prompt estructurado listo para Antigravity</span>
            <div class="turn-actions">
              <button class="btn btn-xs btn-edit-prompt" data-turn-id="${turn.id}" data-field="generated_prompt">✏️ Editar</button>
              <button class="btn btn-xs btn-copy" data-turn-id="${turn.id}" data-field="generated_prompt">📋 Copiar</button>
              <button class="btn btn-xs btn-primary btn-send-audit" data-turn-id="${turn.id}" data-field="generated_prompt">🔍 Pasar a Fase 2</button>
            </div>
          </div>
          <div class="prompt-box" id="prompt-view-${turn.id}-generated_prompt">${escapeHtml(turn.generated_prompt)}</div>
        </div>
      `;
    } else {
      bodyHtml = `
        ${
          turn.generated_prompt
            ? `<details class="collapsible-pre"><summary>Prompt auditado (clic para desplegar)</summary><pre>${escapeHtml(turn.generated_prompt)}</pre></details>`
            : ""
        }
        ${
          turn.antigravity_response
            ? `<details class="collapsible-pre"><summary>Respuesta de Antigravity pegada (${turn.antigravity_response.length} chars)</summary><pre>${escapeHtml(turn.antigravity_response)}</pre></details>`
            : ""
        }
        ${thumbsHtml ? `<div class="turn-thumbs">${thumbsHtml}</div>` : ""}
        <div>
          <div class="turn-section-label"><span>A) Veredicto técnico crítico</span></div>
          <div class="verdict-box">${renderMarkdown(turn.audit_verdict_md)}</div>
        </div>
        <div>
          <div class="turn-section-label">
            <span>B) Siguiente prompt quirúrgico</span>
            <div class="turn-actions">
              <button class="btn btn-xs btn-edit-prompt" data-turn-id="${turn.id}" data-field="next_prompt">✏️ Editar</button>
              <button class="btn btn-xs btn-primary btn-copy" data-turn-id="${turn.id}" data-field="next_prompt">📋 Copiar</button>
              <button class="btn btn-xs btn-send-audit" data-turn-id="${turn.id}" data-field="next_prompt">🔍 Auditar respuesta</button>
            </div>
          </div>
          <div class="prompt-box" id="prompt-view-${turn.id}-next_prompt">${escapeHtml(turn.next_prompt)}</div>
        </div>
      `;
    }

    card.innerHTML = `
      <div class="turn-header">
        <div class="turn-header-left">
          <strong>Turno #${turn.turn_number}</strong>
          <span class="phase-pill phase-${turn.phase}">${turn.phase === "generate" ? "Fase 1 · Generador" : "Fase 2 · Doble Check"}</span>
          ${statusPill}
        </div>
        <div style="color:var(--text-muted);">
          ${escapeHtml(turn.model_used)} · ${totalTok.toLocaleString("es-ES")} tok
        </div>
      </div>
      <div class="turn-body">${bodyHtml}</div>
    `;
    tl.appendChild(card);
  });

  // Wire copy / edit / send to audit
  tl.querySelectorAll(".btn-copy").forEach((btn) => {
    btn.addEventListener("click", () => {
      const turn = turns.find((x) => x.id === Number(btn.dataset.turnId));
      if (turn) copyText(turn[btn.dataset.field] || "");
    });
  });

  tl.querySelectorAll(".btn-send-audit").forEach((btn) => {
    btn.addEventListener("click", () => {
      const turn = turns.find((x) => x.id === Number(btn.dataset.turnId));
      if (!turn) return;
      $("auditPromptUsed").value = turn[btn.dataset.field] || "";
      $("auditPromptDetails").open = false;
      setPhase("audit");
      $("auditResponseInput").focus();
      showToast("Prompt cargado en Fase 2. Pega la respuesta de Antigravity.");
    });
  });

  tl.querySelectorAll(".btn-edit-prompt").forEach((btn) => {
    btn.addEventListener("click", () => {
      const turnId = Number(btn.dataset.turnId);
      const field = btn.dataset.field;
      const turn = turns.find((x) => x.id === turnId);
      const box = $(`prompt-view-${turnId}-${field}`);
      if (!turn || !box) return;

      const wrap = document.createElement("div");
      const ta = document.createElement("textarea");
      ta.className = "prompt-edit-area";
      ta.value = turn[field] || "";
      const actions = document.createElement("div");
      actions.className = "turn-actions";
      actions.style.marginTop = "8px";
      actions.innerHTML = `
        <button class="btn btn-xs btn-primary">💾 Guardar cambios</button>
        <button class="btn btn-xs btn-ghost">Cancelar</button>
      `;
      const [saveBtn, cancelBtn] = actions.querySelectorAll("button");

      cancelBtn.addEventListener("click", () => renderTimeline());
      saveBtn.addEventListener("click", async () => {
        try {
          await api(`/api/turns/${turnId}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ [field]: ta.value }),
          });
          turn[field] = ta.value;
          showToast("Prompt actualizado");
          renderTimeline();
        } catch (err) {
          showToast(err.message);
        }
      });

      wrap.appendChild(ta);
      wrap.appendChild(actions);
      box.replaceWith(wrap);
      ta.focus();
    });
  });
}

// --- Ejecutar Fase 1 y Fase 2 ---

async function submitGenerate() {
  if (state.busy || !state.currentThread) return;
  const userInput = $("genInput").value.trim();
  if (!userInput) {
    showToast("Escribe qué quieres hacer primero");
    return;
  }
  state.busy = true;
  const btn = $("btnRunGenerate");
  const prevLabel = btn.textContent;
  btn.disabled = true;
  btn.textContent = "⏳ Generando...";

  try {
    const fd = new FormData();
    fd.append("user_input", userInput);
    fd.append("guardrails_json", JSON.stringify(state.currentThread.active_guardrails || []));
    fd.append("model_override", $("turnModelOverride").value.trim());
    state.genImages.forEach((img) => fd.append("images", img.blob, img.name));

    await api(`/api/threads/${state.currentThread.id}/generate`, {
      method: "POST",
      body: fd,
    });
    $("genInput").value = "";
    clearImages("generate");
    await loadMeta();
    await loadThreads();
    await openThread(state.currentThread.id, true);
    showToast("Prompt generado");
  } catch (err) {
    showToast(err.message, 4500);
  } finally {
    state.busy = false;
    btn.disabled = false;
    btn.textContent = prevLabel;
  }
}

async function submitAudit() {
  if (state.busy || !state.currentThread) return;
  const respText = $("auditResponseInput").value.trim();
  if (!respText && !state.auditImages.length) {
    showToast("Pega la respuesta de Antigravity o una captura");
    return;
  }
  state.busy = true;
  const btn = $("btnRunAudit");
  const prevLabel = btn.textContent;
  btn.disabled = true;
  btn.textContent = "⏳ Auditando...";

  try {
    const fd = new FormData();
    fd.append("antigravity_response", respText);
    fd.append("prompt_used", $("auditPromptUsed").value.trim());
    fd.append("user_notes", $("auditUserNotes").value.trim());
    fd.append("guardrails_json", JSON.stringify(state.currentThread.active_guardrails || []));
    fd.append("model_override", $("turnModelOverride").value.trim());
    state.auditImages.forEach((img) => fd.append("images", img.blob, img.name));

    await api(`/api/threads/${state.currentThread.id}/audit`, {
      method: "POST",
      body: fd,
    });
    $("auditResponseInput").value = "";
    $("auditUserNotes").value = "";
    $("auditPromptUsed").value = "";
    clearImages("audit");
    await loadMeta();
    await loadThreads();
    await openThread(state.currentThread.id, true);
    showToast("Doble Check completado");
  } catch (err) {
    showToast(err.message, 4500);
  } finally {
    state.busy = false;
    btn.disabled = false;
    btn.textContent = prevLabel;
  }
}

// --- Modales Proyecto y Ajustes ---

function openProjectModal(project = null) {
  $("projectModalTitle").textContent = project ? `Editar Perfil: ${project.name}` : "Nuevo Perfil de Proyecto";
  $("projId").value = project ? project.id : "";
  $("projName").value = project ? project.name : "";
  $("projDesc").value = project ? project.description : "";
  $("projStack").value = project ? project.stack_summary : "";
  $("projInvariants").value = project ? project.invariants_md : "";

  const grid = $("projDefaultGuardrails");
  grid.innerHTML = "";
  const selected = new Set(project ? project.default_guardrails : ["no_secrets", "require_validation"]);
  state.meta.guardrails.forEach((g) => {
    const lbl = document.createElement("label");
    lbl.className = "guardrail-chip" + (selected.has(g.id) ? " active" : "");
    lbl.innerHTML = `<input type="checkbox" value="${g.id}" ${selected.has(g.id) ? "checked" : ""} /><span>${g.icon} ${escapeHtml(g.label)}</span>`;
    lbl.querySelector("input").addEventListener("change", (e) => {
      lbl.classList.toggle("active", e.target.checked);
    });
    grid.appendChild(lbl);
  });

  $("projectModal").classList.remove("hidden");
}

function openSettingsModal() {
  const s = state.meta.settings;
  $("setGenModel").value = s.generator_model;
  $("setGenBudget").value = s.generator_thinking_budget;
  $("setAudModel").value = s.auditor_model;
  $("setAudBudget").value = s.auditor_thinking_budget;
  $("settingsModal").classList.remove("hidden");
}

// --- Eventos DOM ---

function initEvents() {
  $("loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("loginError").classList.add("hidden");
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: $("loginPassword").value }),
      });
      if (!res.ok) {
        const d = await res.json().catch(() => ({}));
        throw new Error(d.detail || "Acceso denegado");
      }
      $("loginPassword").value = "";
      await bootstrap();
    } catch (err) {
      $("loginError").textContent = err.message;
      $("loginError").classList.remove("hidden");
    }
  });

  $("btnLogout").addEventListener("click", async () => {
    await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" });
    showLogin();
  });

  $("projectSelect").addEventListener("change", async (e) => {
    state.currentProjectId = Number(e.target.value);
    state.currentThread = null;
    await loadThreads();
  });

  $("btnEditProject").addEventListener("click", () => {
    const p = state.projects.find((x) => x.id === state.currentProjectId);
    if (p) openProjectModal(p);
  });
  $("btnNewProject").addEventListener("click", () => openProjectModal(null));

  $("projectForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = $("projId").value;
    const defaultGuardrails = Array.from(
      $("projDefaultGuardrails").querySelectorAll("input:checked")
    ).map((i) => i.value);

    const payload = {
      name: $("projName").value,
      description: $("projDesc").value,
      stack_summary: $("projStack").value,
      invariants_md: $("projInvariants").value,
      default_guardrails: defaultGuardrails,
    };

    try {
      if (id) {
        await api(`/api/projects/${id}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        showToast("Perfil actualizado");
      } else {
        const created = await api("/api/projects", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        state.currentProjectId = created.id;
        showToast("Proyecto creado");
      }
      $("projectModal").classList.add("hidden");
      await loadProjects();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("btnSettings").addEventListener("click", openSettingsModal);
  $("settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          generator_model: $("setGenModel").value.trim(),
          auditor_model: $("setAudModel").value.trim(),
          generator_thinking_budget: Number($("setGenBudget").value || 0),
          auditor_thinking_budget: Number($("setAudBudget").value || 0),
        }),
      });
      $("settingsModal").classList.add("hidden");
      await loadMeta();
      showToast("Modelos actualizados en caliente");
    } catch (err) {
      showToast(err.message);
    }
  });

  document.querySelectorAll(".modal-close").forEach((btn) => {
    btn.addEventListener("click", () => $(btn.dataset.close).classList.add("hidden"));
  });

  $("btnNewThreadGen").addEventListener("click", () => createNewThread("generate"));
  $("btnEmptyGen").addEventListener("click", () => createNewThread("generate"));
  $("btnNewThreadAudit").addEventListener("click", () => createNewThread("audit"));
  $("btnEmptyAudit").addEventListener("click", () => createNewThread("audit"));

  $("threadTitleInput").addEventListener("blur", async () => {
    if (!state.currentThread) return;
    const title = $("threadTitleInput").value.trim();
    if (!title || title === state.currentThread.title) return;
    state.currentThread.title = title;
    await api(`/api/threads/${state.currentThread.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    });
    await loadThreads();
  });

  $("btnExportGemini").addEventListener("click", async () => {
    if (!state.currentThread) return;
    const md = buildGeminiExpediente();
    const turnsCount = (state.currentThread.turns || []).length;
    await copyText(md, `📋 Expediente Gemini 4 copiado (${turnsCount} turno${turnsCount === 1 ? "" : "s"})`);
  });

  $("btnDeleteThread").addEventListener("click", async () => {
    if (!state.currentThread) return;
    if (!confirm(`¿Eliminar el hilo "${state.currentThread.title}" y sus capturas?`)) return;
    await api(`/api/threads/${state.currentThread.id}`, { method: "DELETE" });
    state.currentThread = null;
    await loadThreads();
    showToast("Hilo eliminado");
  });

  $("tabPhase1").addEventListener("click", () => setPhase("generate"));
  $("tabPhase2").addEventListener("click", () => setPhase("audit"));

  $("btnRunGenerate").addEventListener("click", submitGenerate);
  $("btnRunAudit").addEventListener("click", submitAudit);

  // Atajo Ctrl + Enter en ambas fases
  $("genInput").addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      submitGenerate();
    }
  });
  $("auditResponseInput").addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      submitAudit();
    }
  });

  // Pegado Ctrl + V de capturas en ambas fases
  const handlePaste = (phase) => async (e) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    const files = [];
    for (const item of items) {
      if (item.type && item.type.startsWith("image/")) {
        const f = item.getAsFile();
        if (f) files.push(f);
      }
    }
    if (files.length) {
      e.preventDefault();
      await addImagesToList(files, phase);
      showToast(`${files.length} captura(s) comprimida(s) a WebP`);
    }
  };

  $("panelPhase1").addEventListener("paste", handlePaste("generate"));
  $("panelPhase2").addEventListener("paste", handlePaste("audit"));

  $("genFileInput").addEventListener("change", async (e) => {
    await addImagesToList(Array.from(e.target.files || []), "generate");
    e.target.value = "";
  });
  $("auditFileInput").addEventListener("change", async (e) => {
    await addImagesToList(Array.from(e.target.files || []), "audit");
    e.target.value = "";
  });
}

initEvents();
bootstrap();
