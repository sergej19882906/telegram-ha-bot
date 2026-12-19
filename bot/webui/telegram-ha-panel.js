/**
 * Карточка «Telegram-панель» для Home Assistant (Lovelace).
 *
 * Установка:
 *   1. Скопируйте файл в /config/www/telegram-ha-panel.js
 *   2. Ресурсы → «Добавить ресурс» → /local/telegram-ha-panel.js → «Язык: JavaScript»
 *   3. В Lovelace (режим YAML) добавьте карточку:
 *
 *        type: custom:telegram-ha-panel
 *        url: http://homeassistant.local:8090/panel
 *        title: Умный дом
 *
 * Карточка показывает кнопку открытия панели: на телефоне — во весь экран,
 * на дашборде — встроенный iframe.
 */
class TelegramHaPanel extends HTMLElement {
  setConfig(config) {
    this._config = {
      url: config.url || "",
      title: config.title || "Умный дом",
      open_in_new_tab: config.open_in_new_tab !== false,
    };
    this.render();
  }

  static getConfigElement() {
    const el = document.createElement("hui-card-options");
    el.innerHTML = `
      <div class="card-options">
        <ha-textfield
          .label="${this.localize?.("url") ?? "URL панели"}"
          .value="${this._config?.url ?? ""}"
          @input="${this._configUrl}"></ha-textfield>
        <ha-textfield
          .label="${this.localize?.("title") ?? "Заголовок"}"
          .value="${this._config?.title ?? ""}"
          @input="${this._configTitle}"></ha-textfield>
      </div>`;
    el.setConfigElement = (cfg) => {
      this._config = cfg;
      this.render();
    };
    return el;
  }

  getCardSize() {
    return 3;
  }

  _configUrl(ev) {
    this._config = { ...this._config, url: ev.target.value };
    this.render();
  }

  _configTitle(ev) {
    this._config = { ...this._config, title: ev.target.value };
    this.render();
  }

  render() {
    if (!this._config) return;
    const url = this._config.url;
    if (!url) {
      this.innerHTML = "<ha-card>Укажите URL панели в настройках карточки</ha-card>";
      return;
    }
    const inner = `
      <div class="row" style="display:flex;align-items:center;gap:12px;justify-content:space-between;">
        <div>
          <div style="font-weight:600;">${this._config.title}</div>
          <div style="opacity:.7;font-size:12px;">${url}</div>
        </div>
        <ha-icon-button
          .path="${this._config.open_in_new_tab ? "mdi:open-in-new" : "mdi:web"}"
          .actionHandler="${this._openPanel}"
          title="Открыть панель"></ha-icon-button>
      </div>`;
    this.innerHTML = `<ha-card>${inner}</ha-card>`;
  }

  _openPanel(ev) {
    ev.stopPropagation();
    const url = this._config.url;
    if (this._config.open_in_new_tab) {
      window.open(url, "_blank", "noopener");
      return;
    }
    // встроенный просмотр поверх дашборда
    const dialog = document.createElement("ha-dialog");
    dialog.open = true;
    dialog.style.setProperty("--dialog-backdrop-filter", "none");
    dialog.innerHTML = `
      <iframe src="${url}" style="width:100%;height:80vh;border:0;border-radius:12px;"></iframe>`;
    document.body.appendChild(dialog);
  }
}

customElements.define("custom:telegram-ha-panel", TelegramHaPanel);
