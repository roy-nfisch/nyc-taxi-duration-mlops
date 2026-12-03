"use strict";

const form = document.getElementById("prediction-form");
const button = document.getElementById("submit");
const prediction = document.getElementById("prediction");
const status = document.getElementById("status");
const error = document.getElementById("error");
const pickup = document.getElementById("pickup");
const dropoff = document.getElementById("dropoff");
const zoneOptions = document.getElementById("taxi-zone-options");

for (const select of [pickup, dropoff]) {
  const options = zoneOptions.content.cloneNode(true);
  if (select === pickup) {
    for (const option of options.querySelectorAll("[data-dropoff-only]")) {
      option.remove();
    }
  }
  select.append(options);
  select.value = select.dataset.defaultZone;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (button.disabled || !form.reportValidity()) return;

  const trip = {
    PULocationID: Number(pickup.value),
    DOLocationID: Number(dropoff.value),
    trip_distance: Number(document.getElementById("distance").value),
  };
  error.hidden = true;
  error.textContent = "";
  prediction.textContent = "—";
  if (![trip.PULocationID, trip.DOLocationID].every((id) => Number.isSafeInteger(id) && id > 0)
      || !Number.isFinite(trip.trip_distance) || trip.trip_distance <= 0) {
    error.textContent = "Enter positive whole-number zone IDs and a positive distance.";
    error.hidden = false;
    status.textContent = "Check the trip details.";
    return;
  }

  button.disabled = true;
  form.setAttribute("aria-busy", "true");
  status.textContent = "Calculating duration…";
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch("./predict", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(trip),
      signal: controller.signal,
    });
    if (response.status === 422) {
      const problem = await response.json().catch(() => null);
      const detail = problem?.detail;
      throw new Error(detail?.code === "nonpositive_duration" && typeof detail.message === "string"
        ? detail.message
        : "The API rejected these trip details. Check the values and try again.");
    }
    if (!response.ok) {
      throw new Error("Prediction is unavailable. Please try again later.");
    }
    const result = await response.json();
    if (result === null || typeof result !== "object"
        || !Number.isFinite(result.predicted_duration_minutes)
        || result.predicted_duration_minutes <= 0) {
      throw new Error("The API returned an invalid prediction.");
    }
    prediction.textContent = new Intl.NumberFormat(undefined, {
      maximumFractionDigits: 2,
    }).format(result.predicted_duration_minutes);
    status.textContent = "Prediction received from the trained model.";
  } catch (failure) {
    status.textContent = "No prediction available.";
    error.textContent = failure.name === "AbortError"
      ? "The request timed out. Try again when the service is ready."
      : failure instanceof TypeError
        ? "Cannot reach the prediction service. Check the connection and try again."
        : failure instanceof SyntaxError
          ? "The API returned an invalid response."
          : failure.message;
    error.hidden = false;
  } finally {
    clearTimeout(timeout);
    button.disabled = false;
    form.removeAttribute("aria-busy");
  }
});
