import { css, html, LitElement, PropertyValues } from 'lit';
import { customElement, property } from 'lit/decorators.js';

@customElement('alarmo-collapsible-group')
class AlarmoCollabsibleGroup extends LitElement {
  static get styles() {
    return css`
      :host {
        display: block;
      }
    `;
  }

  render() {
    return html`
      <slot></slot>
    `;
  }

  constructor() {
    super();
    this.addEventListener('clickHeader', this.manageSpoilers);
  }

  manageSpoilers(ev: Event) {
    const el = ev.target as HTMLElement;
    if (el.getAttribute('active')) el.removeAttribute('active');
    else el.setAttribute('active', 'true');

    let active = this.querySelectorAll('alarmo-collapsible-header[active]');

    active.forEach(function (i) {
      if (i !== el) i.removeAttribute('active');
    });
  }
}

@customElement('alarmo-collapsible-item')
class AcItem extends LitElement {
  static get styles() {
    return css`
      :host {
        display: block;
      }
    `;
  }

  render() {
    return html`
      <slot></slot>
    `;
  }
}

@customElement('alarmo-collapsible-header')
class AlarmoCollabsibleHeader extends LitElement {
  @property({ type: CustomEvent })
  clickHeader = new CustomEvent('clickHeader', {
    detail: { message: 'clickHeader happened.' },
    bubbles: true,
    composed: true,
  });

  @property({
    type: Boolean,
    attribute: true,
    reflect: true,
  })
  active = false;

  constructor() {
    super();
    this.addEventListener('click', this.handleClick);
  }

  handleClick() {
    this.dispatchEvent(this.clickHeader);
  }

  render() {
    return html`
      <div class="row">
        <slot name="icon"></slot>
        <div class="text">
          <span class="title"><slot name="title"></slot></span>
          <span class="description"><slot name="description"></slot></span>
        </div>
        <ha-icon icon="hass:chevron-down" class="chevron"></ha-icon>
      </div>
    `;
  }

  static get styles() {
    return css`
      :host {
        display: block;
        cursor: pointer;
      }
      .row {
        display: flex;
        align-items: center;
        position: relative;
        min-height: 72px;
        padding: 0 16px;
        font-size: 15px;
      }
      .row::before {
        position: absolute;
        top: 0;
        right: 0;
        bottom: 0;
        left: 0;
        pointer-events: none;
        content: '';
        transition: opacity 15ms linear;
        will-change: opacity;
        background-color: black;
        opacity: 0;
      }
      :host .row:hover::before {
        opacity: 0.04;
      }
      :host([active]) .row::before {
        opacity: 0.1;
      }
      :host([active]) .row:hover::before {
        opacity: 0.12;
      }
      :host .row:active::before,
      :host([active]) .row:active::before {
        opacity: 0.14;
      }
      ::slotted(ha-icon), ::slotted(ha-svg-icon) {
        width: 24px;
        height: 24px;
        padding: 6px;
        display: flex;
        align-items: center;
        justify-content: center;
        margin-right: 16px;
      }
      .text {
        display: flex;
        flex: 1;
        flex-direction: column;
        min-width: 0;
        margin-right: 16px;
      }
      .title,
      .description {
        overflow: hidden;
        white-space: nowrap;
        text-overflow: ellipsis;
      }
      .description {
        color: var(--secondary-text-color);
        font-size: 14px;
      }
      :host .chevron {
        display: block;
        transition: 0.4s;
      }
      :host([active]) .chevron {
        transform: rotate(180deg);
      }
    `;
  }

  attributeChangedCallback(name, oldval, newval) {
    if (this.hasAttribute('active') && this.nextElementSibling) {
      (this.nextElementSibling as HTMLElement).style.maxHeight = this.nextElementSibling.scrollHeight + 'px';
    } else if (this.nextElementSibling) {
      (this.nextElementSibling as HTMLElement).style.maxHeight = '0px';
    }
    super.attributeChangedCallback(name, oldval, newval);
  }
}

@customElement('alarmo-collapsible-body')
class AlarmoCollabsibleBody extends LitElement {
  static get styles() {
    return css`
      :host {
        display: block;
        background-color: var(--card-background-color);
        max-height: 0px;
        overflow: hidden;
        transition: max-height 0.2s ease-out;
      }
      .wrapper {
      }
    `;
  }

  render() {
    return html`
      <div class="wrapper">
        <slot>Default details</slot>
      </div>
    `;
  }
}
