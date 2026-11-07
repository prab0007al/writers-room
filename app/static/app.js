"use strict";

function adminKey() {
  return sessionStorage.getItem("adminKey") || "";
}

function setKey() {
  const key = prompt("Admin key (needed to generate, approve or reject):");
  if (key !== null) sessionStorage.setItem("adminKey", key);
}

async function api(path, method = "GET", body) {
  const response = await fetch(path, {
    method,
    body: body === undefined ? undefined : JSON.stringify(body),
    headers: {
      "Content-Type": "application/json",
      "X-Admin-Key": adminKey(),
    },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(
      typeof data.detail === "string" ? data.detail : `HTTP ${response.status}`,
    );
  }
  return data;
}

function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on") && typeof value === "function") {
      element.addEventListener(key.slice(2), value);
    } else {
      element.setAttribute(key, value);
    }
  }
  for (const child of children.flat(Infinity)) {
    element.append(
      child instanceof Node
        ? child
        : document.createTextNode(String(child ?? "")),
    );
  }
  return element;
}
