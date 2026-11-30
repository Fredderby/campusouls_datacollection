/* Test-only DOM/network stubs: drives the real live-update code in static/admin.js. */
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

function makeElement(tag) {
  return {
    tagName: String(tag || "div").toUpperCase(),
    id: "",
    className: "",
    type: "",
    name: "",
    value: "",
    textContent: "",
    innerHTML: "",
    children: [],
    parentNode: null,
    dataset: {},
    attributes: {},
    listeners: {},
    selectionStart: null,
    selectionEnd: null,
    appendChild(child) {
      child.parentNode = this;
      this.children.push(child);
      return child;
    },
    removeChild(child) {
      this.children = this.children.filter((item) => item !== child);
      child.parentNode = null;
      return child;
    },
    setAttribute(name, value) {
      this.attributes[name] = String(value);
      if (name === "id") this.id = String(value);
    },
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(this.attributes, name)
        ? this.attributes[name]
        : null;
    },
    addEventListener(name, handler) {
      if (!this.listeners[name]) this.listeners[name] = [];
      this.listeners[name].push(handler);
    },
    focus() {
      context.document.activeElement = this;
    },
    setSelectionRange(start, end) {
      this.selectionStart = start;
      this.selectionEnd = end;
    },
    contains() {
      return false;
    },
    querySelectorAll() {
      return [];
    },
  };
}

const content = makeElement("div");
content.id = "adminContent";
content.dataset.latestId = "7";
content.innerHTML = "old panel";

const body = makeElement("body");

const documentStub = {
  activeElement: null,
  body,
  getElementById(id) {
    if (id === "adminContent") return content;
    function find(node) {
      if (node.id === id) return node;
      for (const child of node.children || []) {
        const hit = find(child);
        if (hit) return hit;
      }
      return null;
    }
    return find(body);
  },
  createElement(tag) {
    return makeElement(tag);
  },
  querySelectorAll() {
    return [];
  },
};

class DOMParserStub {
  parseFromString(html) {
    const match = html.match(
      /<div id="adminContent" data-latest-id="(\d+)">([\s\S]*?)<\/div>/
    );
    return {
      getElementById(id) {
        if (id !== "adminContent" || !match) return null;
        const element = makeElement("div");
        element.id = "adminContent";
        element.dataset.latestId = match[1];
        element.innerHTML = match[2];
        return element;
      },
    };
  }
}

let nextItems = [{ id: 8, division: "Kumasi South div" }];
let responseLatestId = 8;
let pageHtml = '<div id="adminContent" data-latest-id="8">fresh panel</div>';
const fetchCalls = [];

function fakeFetch(url, options) {
  fetchCalls.push({ url, options });
  if (url.includes("/admin/api/submissions")) {
    return Promise.resolve({
      ok: true,
      json: async () => ({ ok: true, items: nextItems, latest_id: responseLatestId }),
    });
  }
  return Promise.resolve({ ok: true, text: async () => pageHtml });
}

let interval = null;
const timeouts = [];
let nextTimeoutId = 1;
let reloadCalled = false;

const context = {
  document: documentStub,
  window: {
    location: {
      href: "http://localhost:8080/admin?tab=reports",
      reload() {
        reloadCalled = true;
      },
    },
    print() {},
  },
  DOMParser: DOMParserStub,
  fetch: fakeFetch,
  setInterval(fn, ms) {
    interval = { fn, ms };
    return 1;
  },
  setTimeout(fn, ms) {
    const id = nextTimeoutId++;
    timeouts.push({ id, fn, ms });
    return id;
  },
  clearTimeout(id) {
    const index = timeouts.findIndex((entry) => entry.id === id);
    if (index >= 0) timeouts.splice(index, 1);
  },
  console,
};

vm.runInNewContext(source, context);

function toast() {
  return documentStub.getElementById("liveSubmissionToast");
}

function toastText() {
  const current = toast();
  const message = current.children.find(
    (child) => child.className === "admin-toast-message"
  );
  return message && message.textContent;
}

async function run() {
  check(interval !== null, "no poll was scheduled");
  check(interval.ms === 5000, "poll interval is not five seconds");
  check(!reloadCalled, "script performed a full page reload");

  await interval.fn();

  check(fetchCalls.length >= 2, "poll did not fetch the update endpoint");
  check(
    fetchCalls[0].url.includes("since=7"),
    "poll did not start from the rendered baseline"
  );
  check(
    fetchCalls[1].url === context.window.location.href,
    "panel refresh did not reuse the current URL"
  );
  check(fetchCalls[1].options.credentials === "same-origin", "fetch is not credentialed");
  check(toast() !== null, "no submission toast was shown");
  check(toast().getAttribute("role") === "status", "toast has no status role");
  check(
    toastText() === "Kumasi South div just submitted",
    `unexpected toast text: ${toastText()}`
  );
  check(content.innerHTML === "fresh panel", "panel content was not swapped");
  check(
    content.dataset.latestId === "8",
    "baseline did not advance to the refreshed page"
  );
  check(
    timeouts.some((entry) => entry.ms === 6000),
    "toast has no auto-dismiss timer"
  );

  nextItems = [];
  await interval.fn();
  check(
    fetchCalls[2].url.includes("since=8"),
    "second poll did not use the advanced baseline"
  );
  check(toast() !== null, "an empty poll removed the toast");

  const dismiss = timeouts.find((entry) => entry.ms === 6000);
  dismiss.fn();
  check(toast() === null, "toast did not auto-dismiss");

  nextItems = [
    { id: 9, division: "Tarkwa div" },
    { id: 10, division: "Tema div" },
  ];
  responseLatestId = 10;
  pageHtml = '<div id="adminContent" data-latest-id="10">newest panel</div>';
  await interval.fn();
  check(toastText() === "Tema div just submitted", "newest toast did not win");
  check(
    documentStub.getElementById("liveSubmissionToast") === toast(),
    "more than one toast is present"
  );
  check(content.dataset.latestId === "10", "baseline did not track a newer batch");

  const close = toast().children.find(
    (child) => child.className === "admin-toast-close"
  );
  check(close && close.listeners.click, "toast has no close handler");
  close.listeners.click[0].call(close);
  check(toast() === null, "close button did not dismiss the toast");

  check(!reloadCalled, "script performed a full page reload");
  console.log("OK");
}

run().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
