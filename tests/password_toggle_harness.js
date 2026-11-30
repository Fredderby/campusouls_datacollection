/* Test-only DOM stub: runs the real admin.js click handler and checks its effects. */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const source = fs.readFileSync(
  path.join(__dirname, "..", "static", "admin.js"),
  "utf8"
);

function check(condition, message) {
  if (!condition) throw new Error(message);
}

const listeners = new Map();
const input = {
  id: "password",
  type: "password",
  selectionStart: 3,
  selectionEnd: 3,
  focus() {
    context.document.activeElement = this;
  },
  setSelectionRange(start, end) {
    this.selectionStart = start;
    this.selectionEnd = end;
  },
};

const attributes = {
  "aria-label": "Show password",
  "aria-pressed": "false",
};
const button = {
  id: "passwordToggle",
  textContent: "Show",
  getAttribute(name) {
    return attributes[name] ?? null;
  },
  setAttribute(name, value) {
    attributes[name] = String(value);
  },
  addEventListener(type, handler) {
    listeners.set(type, handler);
  },
};

const context = {
  document: {
    activeElement: null,
    getElementById(id) {
      if (id === "password") return input;
      if (id === "passwordToggle") return button;
      return null;
    },
    querySelectorAll() {
      return [];
    },
  },
  window: { print() {} },
};

vm.runInNewContext(source, context);

check(listeners.has("click"), "toggle button has no click handler");
check(input.type === "password", "password starts visible");
check(button.textContent === "Show", "button starts as Show");

const click = listeners.get("click");
click.call(button);
check(input.type === "text", "first click reveals the password");
check(button.textContent === "Hide", "button becomes Hide");
check(attributes["aria-pressed"] === "true", "aria-pressed becomes true");
check(attributes["aria-label"] === "Hide password", "label becomes Hide password");
check(context.document.activeElement === input, "focus returns to the field");
check(input.selectionStart === 3 && input.selectionEnd === 3, "caret is restored");

click.call(button);
check(input.type === "password", "second click hides the password");
check(button.textContent === "Show", "button returns to Show");
check(attributes["aria-pressed"] === "false", "aria-pressed returns to false");
check(attributes["aria-label"] === "Show password", "label returns to Show password");

console.log("OK");
