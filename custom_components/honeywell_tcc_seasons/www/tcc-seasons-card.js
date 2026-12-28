/* Honeywell TCC seasons: dashboard card in three sizes. */
const DOMAIN = "honeywell_tcc_seasons";
const DAY_MS = 86400000;
const SIZES = ["small", "medium", "large"];
const MODES = [
  ["Schedule", "mdi:calendar-clock"],
  ["Holiday", "mdi:bag-suitcase"],
  ["Off", "mdi:power"],
];
const TITLE_TEMP = /^\s*(\d{1,2}(?:[.,]\d+)?)\s*°?\s*c?\s*$/i;

const STYLE = `
  :host { display: block; height: 100%; }
  ha-card { height: 100%; box-sizing: border-box; padding: 12px; overflow: hidden;
    display: flex; flex-direction: column; justify-content: space-between; gap: 12px;
    --house: var(--deep-orange-color, #ff6f22); --season: var(--house); }
  ha-card.summer { --house: var(--blue-color, #2196f3); }
  ha-card.off { --season: var(--state-inactive-color, #9e9e9e); }
  button { font: inherit; color: inherit; background: none; border: 0; padding: 0; margin: 0;
    cursor: pointer; text-align: start; }
  button:focus-visible { outline: 2px solid var(--season); outline-offset: 2px; border-radius: 8px; }
  .top { display: flex; align-items: center; gap: 12px; width: 100%; min-width: 0; }
  .icon { flex: none; width: 40px; height: 40px; border-radius: 50%; display: grid; place-items: center;
    color: var(--season); background: color-mix(in srgb, var(--season) 18%, transparent); }
  .text { flex: 1; min-width: 0; }
  .name, .sub { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .name { font-size: 14px; line-height: 20px; font-weight: 500; }
  .sub { font-size: 12px; line-height: 16px; color: var(--secondary-text-color); }
  .temps { flex: none; text-align: end; font-variant-numeric: tabular-nums; }
  .now { font-size: 24px; line-height: 28px; }
  .small .top { flex-wrap: wrap; gap: 8px 10px; height: 100%; align-content: space-between; }
  .small .temps { flex: 1 0 100%; display: flex; justify-content: space-between; align-items: baseline; }
  .modes { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
  .medium .modes { grid-template-columns: repeat(3, 1fr) 40px; }
  .modes button { height: 40px; display: flex; align-items: center; justify-content: center; gap: 6px;
    font-size: 13px; border-radius: 10px; --mdc-icon-size: 18px;
    background: color-mix(in srgb, var(--primary-text-color) 6%, transparent); }
  .modes button[aria-pressed="true"] { font-weight: 500;
    background: color-mix(in srgb, var(--season) 24%, transparent); }
  .modes button[aria-pressed="true"] ha-icon { color: var(--season); }
  /* Shows the season even when the room is off, so it does not turn grey. */
  .season ha-icon { color: var(--house); }
  .week { display: grid; grid-template-columns: 34px 1fr; gap: 6px 8px; align-items: center; font-size: 12px; width: 100%; }
  .day { color: var(--secondary-text-color); }
  .day.today { color: var(--primary-text-color); font-weight: 600; }
  .bar { position: relative; height: 22px; border-radius: 6px; overflow: hidden;
    background: color-mix(in srgb, var(--primary-text-color) 7%, transparent); }
  .block { position: absolute; top: 0; bottom: 0; display: grid; place-items: center; overflow: hidden;
    font-size: 11px; border-radius: 4px; color: var(--primary-text-color);
    background: color-mix(in srgb, var(--season) var(--shade, 45%), transparent); font-variant-numeric: tabular-nums; }
  .line { position: absolute; top: 0; bottom: 0; width: 2px; background: var(--primary-text-color); }
  .hours { grid-column: 2; display: flex; justify-content: space-between; font-size: 11px;
    color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  .foot { display: flex; justify-content: space-between; gap: 12px; font-size: 12px;
    color: var(--secondary-text-color); --mdc-icon-size: 16px; }
  .foot button { display: flex; align-items: center; gap: 6px; min-height: 24px; }
  .problem { color: var(--error-color); }
  .warning { padding: 4px; }
`;

const el = (tag, props = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  node.append(...children.filter((child) => child != null));
  return node;
};
const icon = (name) => el("ha-icon", { icon: name });
const seasonIcon = (season) => (season === "Summer" ? "mdi:snowflake" : "mdi:fire");
const pad = (n) => String(n).padStart(2, "0");
const midnight = (offset = 0) => {
  const day = new Date();
  return new Date(day.getFullYear(), day.getMonth(), day.getDate() + offset);
};

class TccSeasonsCard extends HTMLElement {
  setConfig(config) {
    if (config.size && !SIZES.includes(config.size)) throw new Error("size must be small, medium or large");
    this._config = { size: "medium", ...config };
    this._key = this._loaded = undefined;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
  }

  set hass(hass) {
    this._hass = hass;
    const found = this._find();
    const minute = Math.floor(Date.now() / 60000);
    const key = found && [
      ...Object.values(found).map((id) => {
        const s = hass.states[id];
        return s && [s.state, s.last_updated];
      }), minute].join();
    if (key === this._key && this.shadowRoot.childElementCount) return;
    this._key = key;
    this._render(found);
    if (found && this._config.size !== "small") this._load(found, minute);
  }

  /* All entities come from the room's device, so renaming one of them is fine. */
  _find() {
    const { entities, states } = this._hass;
    const mode = this._config.entity;
    const device = entities[mode]?.device_id;
    if (!device || !states[mode]) return undefined;
    const own = Object.values(entities).filter((e) => e.platform === DOMAIN);
    const planned = own.find((e) => e.device_id === device && states[e.entity_id]?.attributes.thermostat);
    if (!planned) return undefined;
    const a = states[planned.entity_id].attributes;
    return { mode, planned: planned.entity_id, thermostat: a.thermostat, calendar: a.calendar,
      status: a.status_entity, season: a.season_entity };
  }

  async _load(found, minute) {
    const states = this._hass.states;
    const stamp = [found.calendar, states[found.calendar]?.last_updated, states[found.planned].last_updated,
      Math.floor(minute / 5), midnight().getTime()].join();
    if (stamp === this._loaded) return;
    this._loaded = stamp;
    const range = `start=${midnight().toISOString()}&end=${midnight(7).toISOString()}`;
    try {
      const events = await this._hass.callApi("GET", `calendars/${found.calendar}?${range}`);
      this._events = events.map((e) => ({
        start: new Date(e.start.dateTime ?? `${e.start.date}T00:00`),
        end: new Date(e.end.dateTime ?? `${e.end.date}T00:00`),
        title: TITLE_TEMP.exec(e.summary ?? ""),
      }));
      this._render(this._find());
    } catch (err) {
      this._loaded = undefined;
    }
  }

  _temp(value) {
    if (value == null || Number.isNaN(Number(value))) return "–";
    return `${Number(value).toLocaleString(this._hass.locale?.language, { maximumFractionDigits: 1 })}°`;
  }

  _more(entityId) {
    this.dispatchEvent(new CustomEvent("hass-more-info", { bubbles: true, composed: true, detail: { entityId } }));
  }

  _nextChange() {
    const now = Date.now();
    const edges = (this._events ?? []).flatMap((e) => [e.start, e.end]).filter((d) => d > now);
    if (!edges.length) return undefined;
    const next = new Date(Math.min(...edges));
    const clock = `${pad(next.getHours())}:${pad(next.getMinutes())}`;
    return next < midnight(1) ? clock
      : `${next.toLocaleDateString(this._hass.locale?.language, { weekday: "short" })} ${clock}`;
  }

  _render(found) {
    const root = this.shadowRoot;
    root.replaceChildren(el("style", {}, STYLE));
    if (!found) {
      root.append(el("ha-card", {}, el("div", { class: "warning" },
        "Choose a room: edit this card and pick the room's Mode entity.")));
      return;
    }
    const { states, devices, entities } = this._hass;
    const { size } = this._config;
    const mode = states[found.mode].state;
    const planned = states[found.planned];
    const active = planned.attributes.active_mode ?? mode;
    const season = planned.attributes.season;
    const thermostat = states[found.thermostat];
    const reachable = thermostat && !["unavailable", "unknown"].includes(thermostat.state);
    const device = devices[entities[found.mode].device_id];
    const name = this._config.name ?? device?.name_by_user ?? device?.name ?? "";
    const until = active === "Schedule" && size !== "small" ? this._nextChange() : undefined;
    const target = reachable ? thermostat.attributes.temperature : planned.state;

    let sub = active === "Schedule" ? season : active;
    if (until) sub += ` · until ${until}`;
    if (!reachable) sub = "Thermostat offline";
    const symbol = active === "Off" ? "mdi:power" : active === "Holiday" ? "mdi:bag-suitcase"
      : seasonIcon(season);

    const card = el("ha-card", { class: `${size} ${season.toLowerCase()} ${active === "Off" ? "off" : ""}` },
      el("button", { class: "top", onclick: () => this._more(found.thermostat) },
        el("div", { class: "icon" }, icon(symbol)),
        el("div", { class: "text" }, el("div", { class: "name" }, name), el("div", { class: "sub" }, sub)),
        el("div", { class: "temps" },
          el("div", { class: "now" }, this._temp(reachable ? thermostat.attributes.current_temperature : undefined)),
          el("div", { class: "sub" }, `${reachable ? "Set to" : "Planned"} ${this._temp(target)}`))));

    if (size !== "small") {
      card.append(el("div", { class: "modes", role: "group", "aria-label": "Mode" },
        ...MODES.map(([option, symbolName]) => el("button", {
          "aria-pressed": String(option === mode),
          onclick: () => this._hass.callService("select", "select_option", { entity_id: found.mode, option }),
        }, icon(symbolName), option)),
        size === "medium" ? el("button", {
          class: "season",
          title: `Season: ${season} (whole house)`, "aria-label": `Season: ${season} (whole house)`,
          onclick: () => this._more(found.season),
        }, icon(seasonIcon(season))) : null));
    }
    if (size === "large") card.append(this._week(found, planned), this._foot(found, season));
    root.append(card);
  }

  _week(found, planned) {
    const week = el("button", { class: "week", "aria-label": "Open schedule", onclick: () => this._more(found.calendar) });
    const degreesOf = (e) => Number(e.title ? e.title[1].replace(",", ".") : planned.attributes.comfort);
    const all = (this._events ?? []).map(degreesOf);
    const low = Math.min(...all);
    const high = Math.max(...all);
    /* The stronger the colour, the more heating (or cooling) that period asks for. */
    const shade = (t) => {
      if (high === low) return 45;
      const part = (t - low) / (high - low);
      return Math.round(22 + 38 * (planned.attributes.season === "Summer" ? 1 - part : part));
    };
    for (let i = 0; i < 7; i++) {
      const start = midnight(i);
      const end = midnight(i + 1);
      const length = end - start;
      const bar = el("div", { class: "bar" });
      for (const e of this._events ?? []) {
        if (e.end <= start || e.start >= end) continue;
        const from = Math.max(e.start, start) - start;
        const width = ((Math.min(e.end, end) - start - from) / length) * 100;
        const degrees = degreesOf(e);
        const label = this._temp(degrees);
        bar.append(el("div", { class: "block", style: `left:${(from / length) * 100}%;width:${width}%;--shade:${shade(degrees)}%`, title: label },
          width > (label.length > 3 ? 9 : 7) ? label : ""));
      }
      if (i === 0) bar.append(el("div", { class: "line", style: `left:${((Date.now() - start) / length) * 100}%` }));
      week.append(el("div", { class: i ? "day" : "day today" },
        start.toLocaleDateString(this._hass.locale?.language, { weekday: "short" })), bar);
    }
    week.append(el("div", { class: "hours" }, ...["0", "6", "12", "18", "24"].map((h) => el("span", {}, h))));
    return week;
  }

  _foot(found, season) {
    const status = this._hass.states[found.status]?.state;
    const texts = {
      Sent: ["mdi:cloud-check", "Saved in Honeywell"], Sending: ["mdi:cloud-upload", "Sending to Honeywell"],
      Problem: ["mdi:cloud-alert", "Not saved in Honeywell"], "Not supported": ["mdi:home-assistant", "Run by Home Assistant"],
    };
    const [symbol, text] = texts[status] ?? ["mdi:cloud-question", "Honeywell status unknown"];
    return el("div", { class: "foot" },
      el("button", { class: status === "Problem" ? "problem" : "", onclick: () => this._more(found.status) }, icon(symbol), text),
      el("button", { class: "season", onclick: () => this._more(found.season) }, icon(seasonIcon(season)), `Season: ${season}`));
  }

  getCardSize() {
    return { small: 2, medium: 2, large: 6 }[this._config.size];
  }

  getGridOptions() {
    return {
      small: { columns: 6, rows: 2, min_columns: 4, min_rows: 2 },
      medium: { columns: 12, rows: 2, min_columns: 9, min_rows: 2 },
      large: { columns: 12, rows: 6, min_columns: 9, min_rows: 6 },
    }[this._config.size];
  }

  static getStubConfig(hass) {
    const room = Object.values(hass.entities).find((e) => e.platform === DOMAIN && e.entity_id.endsWith("_mode"));
    return { entity: room?.entity_id ?? "", size: "medium" };
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "entity", required: true, selector: { entity: { filter: { integration: DOMAIN, domain: "select" } } } },
        { name: "size", selector: { select: { mode: "dropdown", options: SIZES.map((value) => ({ value, label: value[0].toUpperCase() + value.slice(1) })) } } },
        { name: "name", selector: { text: {} } },
      ],
      computeLabel: ({ name }) => ({ entity: "Room (its Mode entity)", size: "Size", name: "Name (optional)" })[name],
    };
  }
}

if (!customElements.get("tcc-seasons-card")) {
  customElements.define("tcc-seasons-card", TccSeasonsCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "tcc-seasons-card", name: "Honeywell TCC seasons",
    description: "One room in small, medium or large.", preview: true,
  });
}
