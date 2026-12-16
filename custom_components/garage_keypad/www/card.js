class GarageKeypadCard extends HTMLElement {
  setConfig(config) {
    this._config = config;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._built) {
      this._build();
      this._load();
    }
  }

  getCardSize() {
    return 3;
  }

  _build() {
    this._built = true;
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        .body { padding: 0 16px 16px; display: grid; gap: 12px; }
        [hidden] { display: none !important; }
        .rule { display: grid; gap: 4px; }
        .phone { display: flex; gap: 8px; align-items: center; }
        .phone input { padding: 0; }
        select, input, button { font: inherit; padding: 10px; box-sizing: border-box; }
        .row { display: flex; gap: 8px; }
        button { flex: 1; cursor: pointer; }
      </style>
      <ha-card>
        <div class="body">
          <select aria-label="Person"></select>
          <input type="password" inputmode="numeric" autocomplete="new-password"
                 maxlength="8" placeholder="New code (6-8 digits)" aria-label="New code">
          <input type="password" inputmode="numeric" autocomplete="new-password"
                 maxlength="8" placeholder="Repeat new code" aria-label="Repeat new code">
          <label class="phone" hidden>
            <input type="checkbox" class="phone-toggle"> Phone tap enabled (everyone)
          </label>
          <label class="rule" hidden>Unlock rule
            <select class="rule-select">
              <option value="either">Phone or code</option>
              <option value="both">Phone and code</option>
            </select>
          </label>
          <div class="row">
            <button type="button" class="save">Save code</button>
            <button type="button" class="clear">Remove code</button>
          </div>
          <div role="status"></div>
        </div>
      </ha-card>`;
    root.querySelector("ha-card").header = this._config?.title || "Garage code";
    this._select = root.querySelector("select");
    this._rule = root.querySelector(".rule-select");
    this._rule.addEventListener("change", () =>
      this._send(
        { type: "garage_keypad/set_rule", rule: this._rule.value },
        "Rule saved."
      )
    );
    this._phone = root.querySelector(".phone-toggle");
    this._phone.addEventListener("change", () => this._setPhone());
    [this._code, this._repeat] = root.querySelectorAll("input[type=password]");
    this._status = root.querySelector("[role=status]");
    this._buttons = root.querySelectorAll("button");
    root.querySelector(".save").addEventListener("click", () => this._save());
    root.querySelector(".clear").addEventListener("click", () => this._clear());
    this._select.addEventListener("change", () => {
      this._reset();
      this._showRule();
    });
  }

  async _load(message) {
    try {
      const people = await this._hass.callWS({ type: "garage_keypad/people" });
      const selected = this._select.value;
      this._select.replaceChildren(
        ...people.map(
          (p) => new Option(`${p.name} (${p.has_code ? "code set" : "no code"})`, p.person_id)
        )
      );
      if (people.some((p) => p.person_id === selected)) this._select.value = selected;
      this._people = people;
      const settings = await this._hass.callWS({ type: "garage_keypad/settings" });
      this._phone.checked = settings.phone_enabled;
      this.shadowRoot.querySelector(".phone").hidden = !settings.can_change;
      this._showRule();
      this._buttons.forEach((b) => (b.disabled = !people.length));
      this._status.textContent =
        message || (people.length ? "" : "No person is linked to your login.");
    } catch (err) {
      this._status.textContent = err.message;
    }
  }

  _showRule() {
    const person = (this._people || []).find((p) => p.person_id === this._select.value);
    const row = this.shadowRoot.querySelector(".rule");
    row.hidden = !person?.can_set_rule;
    if (!person) return;
    this._rule.value = person.rule;
    this._rule.querySelector('[value="both"]').disabled = !person.has_login;
  }

  async _setPhone() {
    try {
      await this._hass.callWS({
        type: "garage_keypad/set_phone_enabled",
        enabled: this._phone.checked,
      });
      await this._load(this._phone.checked ? "Phone tap on." : "Phone tap off.");
    } catch (err) {
      this._phone.checked = !this._phone.checked;
      this._status.textContent = err.message;
    }
  }

  _reset() {
    this._code.value = "";
    this._repeat.value = "";
    this._status.textContent = "";
  }

  async _save() {
    const code = this._code.value;
    if (code !== this._repeat.value) {
      this._status.textContent = "Codes don't match.";
      return;
    }
    await this._send({ type: "garage_keypad/set_code", code }, "Code saved.");
  }

  async _clear() {
    await this._send({ type: "garage_keypad/clear_code" }, "Code removed.");
  }

  async _send(message, done) {
    try {
      await this._hass.callWS({ ...message, person_id: this._select.value });
      this._reset();
      await this._load(done);
    } catch (err) {
      this._showRule();
      this._status.textContent = err.message;
    }
  }
}

if (!customElements.get("garage-keypad-card")) {
  customElements.define("garage-keypad-card", GarageKeypadCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "garage-keypad-card",
    name: "Garage keypad access",
    description: "Set keypad codes and unlock rules",
  });
}

class GarageKeypadHistoryCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._built) this._build();
    // Reload when a new keypad event arrives
    const entity = this._config.entity || "event.garage_keypad_access";
    const stamp = hass.states?.[entity]?.state;
    if (!this._loaded || stamp !== this._stamp) {
      this._loaded = true;
      this._stamp = stamp;
      this._load();
    }
  }

  getCardSize() {
    return 6;
  }

  _build() {
    this._built = true;
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        .body { padding: 0 16px 16px; }
        .list { max-height: 360px; overflow: auto; }
        .item { padding: 8px 0; border-bottom: 1px solid var(--divider-color, #ccc); }
        .when { color: var(--secondary-text-color, #666); font-size: 0.9em; }
        button { font: inherit; padding: 8px; margin-top: 12px; cursor: pointer; }
      </style>
      <ha-card>
        <div class="body">
          <div class="list"></div>
          <button type="button">Download CSV</button>
          <div role="status"></div>
        </div>
      </ha-card>`;
    root.querySelector("ha-card").header = this._config.title || "Garage access history";
    this._list = root.querySelector(".list");
    this._status = root.querySelector("[role=status]");
    root.querySelector("button").addEventListener("click", () => this._download());
  }

  _fetch(limit) {
    return this._hass.callWS({ type: "garage_keypad/history", limit });
  }

  async _load() {
    try {
      const items = await this._fetch(this._config.limit || 50);
      this._list.replaceChildren(
        ...items.map((item) => {
          const row = document.createElement("div");
          row.className = "item";
          const what = document.createElement("div");
          // A close key has no person, so don't label it "Unknown"
          const who = item.name || (item.result === "close" ? "Keypad" : "Unknown");
          what.textContent = `${who}: ${item.result.replace(/_/g, " ")}`;
          const when = document.createElement("div");
          when.className = "when";
          when.textContent = [
            new Date(item.time).toLocaleString(),
            item.methods.join(" + "),
            (item.reason || "").replace(/_/g, " "),
          ].filter(Boolean).join(" | ");
          row.append(what, when);
          return row;
        })
      );
      this._status.textContent = items.length ? "" : "No attempts yet.";
    } catch (err) {
      this._status.textContent = err.message;
    }
  }

  async _download() {
    try {
      const items = await this._fetch(2000);
      const keys = ["time", "name", "result", "methods", "reason", "person_entity_id"];
      // Quote every cell and neutralize spreadsheet formulas
      const cell = (value) => {
        let text = Array.isArray(value) ? value.join("+") : String(value ?? "");
        if (/^[=+@-]/.test(text)) text = `'${text}`;
        return `"${text.replace(/"/g, '""')}"`;
      };
      const csv = [keys, ...items.map((i) => keys.map((k) => i[k]))]
        .map((row) => row.map(cell).join(","))
        .join("\r\n");
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      link.download = "garage-access-history.csv";
      link.click();
      URL.revokeObjectURL(link.href);
    } catch (err) {
      this._status.textContent = err.message;
    }
  }
}

if (!customElements.get("garage-keypad-history-card")) {
  customElements.define("garage-keypad-history-card", GarageKeypadHistoryCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "garage-keypad-history-card",
    name: "Garage access history",
    description: "Who was authorized, and when",
  });
}
