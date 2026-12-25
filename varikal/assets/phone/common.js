"use strict";
const $ = id => document.getElementById(id);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const say = (kind, more = {}) => fetch("say", {method: "POST", body: JSON.stringify({kind, ...more})}).catch(() => {});
async function awake() {              // keep the screen on; not every phone can
  try { await navigator.wakeLock.request("screen"); } catch (e) {}
}
