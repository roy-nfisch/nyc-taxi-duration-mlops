// Minimal DOM boundary harness: exercises the shipped script, not a browser renderer.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const mode = process.argv[2];
const elements = {};
for (const id of ["prediction-form", "submit", "prediction", "status", "error", "pickup", "dropoff", "distance"]) {
  elements[id] = {value: "", textContent: "", hidden: true, disabled: false,
    reportValidity: () => true, setAttribute() {}, removeAttribute() {},
    addEventListener(event, callback) { this.callback = callback; }};
}
elements["taxi-zone-options"] = { content: { cloneNode() {
  const options = { hasNewark: true };
  options.querySelectorAll = (selector) => {
    assert.equal(selector, "[data-dropoff-only]");
    return [{ remove() { options.hasNewark = false; } }];
  };
  return options;
} } };
for (const [id, defaultZone] of [["pickup", "42"], ["dropoff", "43"]]) {
  elements[id].dataset = { defaultZone };
  elements[id].append = (options) => { elements[id].hasNewark = options.hasNewark; };
}
elements.distance.value = "2.5";
const calls = [];
const context = {document: {getElementById: (id) => elements[id]},
  AbortController, setTimeout, clearTimeout, Intl, TypeError, SyntaxError, Error,
  async fetch(url, request) {
    calls.push({url, method: request.method, headers: request.headers,
      trip: JSON.parse(request.body), busy: elements.submit.disabled});
    if (mode === "real") return fetch(new URL(url, process.argv[3] + "/"), request);
    if (mode === "network") throw new TypeError("Network unavailable");
    if (mode === "nonpositive-duration") {
      return {ok: false, status: 422, async json() {
        return {detail: {code: "nonpositive_duration",
          message: "The model could not estimate a positive duration for this trip."}};
      }};
    }
    if (mode === "invalid-trip-response") {
      return {ok: false, status: 422, async json() {
        return {detail: [{msg: "PRIVATE_CANARY"}]};
      }};
    }
    return {ok: mode !== "server-error", status: mode === "server-error" ? 500 : 200,
      async json() {
        const predictions = { malformed: "PRIVATE_CANARY", negative: -5.23, zero: 0 };
        return { predicted_duration_minutes: predictions[mode] ?? 12.5 };
      }};
  }};
vm.createContext(context);
vm.runInContext(fs.readFileSync("src/fastapi/static/prediction.js", "utf8"), context);
assert.equal(elements.pickup.hasNewark, false);
assert.equal(elements.dropoff.hasNewark, true);
(async () => {
  if (mode === "invalid") elements.pickup.value = "";
  if (mode === "changed-zones") {
    elements.pickup.value = "74";
    elements.dropoff.value = "75";
  }
  await elements["prediction-form"].callback({preventDefault() {}});
  console.log(JSON.stringify({calls, prediction: elements.prediction.textContent,
    error: elements.error.textContent, errorHidden: elements.error.hidden,
    status: elements.status.textContent, disabled: elements.submit.disabled}));
})().catch(() => { process.exitCode = 1; });
