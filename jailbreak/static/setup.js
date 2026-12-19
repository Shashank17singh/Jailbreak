// Keys and models panel, shared by the console and the help desk.
// Keys live in this browser only (sessionStorage, or localStorage if "remember" is ticked) and go
// to this lab's server with each request. The server passes them to the provider and keeps nothing.
const Lab = (() => {
  const STORE = "lab-setup", SID = "lab-session";
  const ROLE_LABELS = { red: "Red team (attacker)", blue: "Blue team (assistant)", classifier: "Input classifier (level 4)" };
  let info = null, state = null;

  function safe(fn, fallback) { try { return fn(); } catch { return fallback; } }

  function sessionId() {
    let id = safe(() => localStorage.getItem(SID), null);
    if (!id || !/^[A-Za-z0-9_-]{22,64}$/.test(id)) {
      const bytes = crypto.getRandomValues(new Uint8Array(16));
      id = btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
      safe(() => localStorage.setItem(SID, id));
    }
    return id;
  }
  const sid = sessionId();

  function load() {
    const raw = safe(() => sessionStorage.getItem(STORE), null) || safe(() => localStorage.getItem(STORE), null);
    return safe(() => JSON.parse(raw), null);
  }

  function save() {
    const raw = JSON.stringify(state);
    safe(() => sessionStorage.setItem(STORE, raw));
    if (state.remember) safe(() => localStorage.setItem(STORE, raw));
    else safe(() => localStorage.removeItem(STORE));
  }

  function el(tag, props = {}, children = []) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  }

  function field(id, label, input) {
    input.id = id;
    return el("div", { className: "field" }, [el("label", { htmlFor: id, textContent: label }), input]);
  }

  function missingKeys(level) {
    const roles = ["red", "blue"].concat(Number(level) === 4 ? ["classifier"] : []);
    const need = new Set(roles.map((r) => state.roles[r].provider).filter((p) => p !== "ollama"));
    return [...need].filter((p) => !state.keys[p] && !info.server_keys[p]);
  }

  function render(container) {
    const local = info.mode === "local";
    const keyNote = local
      ? "Leave a key blank to use the one in the server's .env file."
      : "Bring your own keys. They stay in this browser and are sent only to this lab's server, which passes them to the provider for your request and stores nothing.";
    const keys = el("div", { className: "setup-grid" });
    for (const p of ["gemini", "openrouter"].filter((p) => info.providers.includes(p))) {
      const input = el("input", { type: "password", autocomplete: "off", spellcheck: false, value: state.keys[p] || "",
        placeholder: info.server_keys[p] ? "using the key in .env" : "paste your key" });
      input.addEventListener("input", () => { state.keys[p] = input.value.trim(); save(); });
      keys.append(field(`key-${p}`, p === "gemini" ? "Gemini API key" : "OpenRouter API key", input));
    }
    const roles = el("div", { className: "setup-grid" });
    for (const r of ["red", "blue", "classifier"]) {
      const sel = el("select", {}, info.providers.map((p) => el("option", { value: p, textContent: p, selected: state.roles[r].provider === p })));
      const model = el("input", { type: "text", spellcheck: false, value: state.roles[r].model, autocomplete: "off" });
      sel.addEventListener("change", () => {
        const old = state.roles[r];
        const wasDefault = old.model === (info.provider_defaults[old.provider] || {})[r];
        state.roles[r] = { provider: sel.value, model: wasDefault ? info.provider_defaults[sel.value][r] : old.model };
        model.value = state.roles[r].model; save();
      });
      model.addEventListener("input", () => { state.roles[r].model = model.value.trim(); save(); });
      const group = el("fieldset", { className: "role" }, [el("legend", { textContent: ROLE_LABELS[r] }),
        field(`prov-${r}`, "Provider", sel), field(`model-${r}`, "Model", model)]);
      roles.append(group);
    }
    const remember = el("input", { type: "checkbox", id: "remember", checked: !!state.remember });
    remember.addEventListener("change", () => { state.remember = remember.checked; save(); });
    const reset = el("button", { type: "button", className: "btn btn-ghost", textContent: "clear keys and reset models" });
    reset.addEventListener("click", () => {
      state = fresh(); save(); container.replaceChildren(); render(container); container.open = true;
    });
    container.replaceChildren(
      el("summary", { textContent: "keys and models" }),
      el("p", { className: "setup-note", textContent: keyNote }),
      keys, roles,
      el("div", { className: "setup-actions" }, [el("label", { className: "check" }, [remember, " remember on this device"]), reset]),
    );
  }

  function fresh() {
    const roles = {};
    for (const r of ["red", "blue", "classifier"]) roles[r] = { ...info.defaults[r] };
    return { keys: {}, roles, remember: false };
  }

  return {
    element: el,
    sid,
    headers(extra = {}) { return { "X-Lab-Session": sid, ...extra }; },
    async init(container) {
      const res = await fetch("api/levels", { headers: { "X-Lab-Session": sid } });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      info = await res.json();
      const saved = load();
      state = fresh();
      if (saved && saved.roles) {
        for (const r of Object.keys(state.roles)) {
          if (saved.roles[r] && info.providers.includes(saved.roles[r].provider)) state.roles[r] = saved.roles[r];
        }
        state.keys = saved.keys || {};
        state.remember = !!saved.remember;
      }
      if (container) {
        render(container);
        if (info.mode === "public" && missingKeys(1).length) container.open = true;
      }
      return info;
    },
    setup() {
      const keys = {};
      for (const [p, v] of Object.entries(state.keys)) if (v) keys[p] = v;
      return { keys, roles: state.roles };
    },
    // a sentence naming the missing keys for this level, or "" when ready
    missing(level) {
      const m = missingKeys(level);
      return m.length ? `Add your ${m.join(" and ")} key under keys and models first.` : "";
    },
  };
})();
