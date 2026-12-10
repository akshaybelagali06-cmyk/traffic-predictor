/** Send JSON to the Flask API and return its decoded response. */
async function postJson(path, input) {
  let response;
  try {
    response = await fetch(path, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(input),
    });
  } catch (error) {
    const detail = error instanceof Error ? error.message : "Network request failed.";
    throw new Error(`Could not connect to the traffic service. ${detail}`);
  }

  let result;
  try {
    result = await response.json();
  } catch {
    throw new Error("The traffic service returned an unreadable response.");
  }

  if (!response.ok) {
    const message =
      typeof result === "object" && result !== null && typeof result.error === "string"
        ? result.error
        : `The request failed (${response.status}).`;
    throw new Error(message);
  }

  return result;
}

/** Request route alternatives and resolved place information. */
export async function predictRoute(input) {
  const result = await postJson("/api/predict-route", input);
  if (
    typeof result !== "object" ||
    result === null ||
    !Array.isArray(result.routes) ||
    !result.routes.every(
      (route) =>
        typeof route === "object" &&
        route !== null &&
        Array.isArray(route.reasons) &&
        route.reasons.every((reason) => typeof reason === "string"),
    ) ||
    typeof result.source_resolved !== "string" ||
    typeof result.destination_resolved !== "string" ||
    !Array.isArray(result.source_alternatives) ||
    !Array.isArray(result.destination_alternatives)
  ) {
    throw new Error("The traffic service returned an invalid route response.");
  }

  return result;
}

/** Request the predicted average congestion for each hour of the day. */
export async function getHourlyForecast(points, weather) {
  const result = await postJson("/api/hourly-forecast", { points, weather });
  if (
    typeof result !== "object" ||
    result === null ||
    !Array.isArray(result.hours) ||
    !Array.isArray(result.average_congestion) ||
    result.hours.length !== 24 ||
    result.average_congestion.length !== 24 ||
    result.average_congestion.some(
      (score) => typeof score !== "number" || !Number.isFinite(score),
    )
  ) {
    throw new Error("The traffic service returned an invalid hourly forecast.");
  }

  return result;
}

/** Request model predictions for the visible map area's coordinate grid. */
export async function getAreaHeatmap(bounds, hour, weather) {
  const result = await postJson("/api/area-heatmap", { bounds, hour, weather });
  if (
    typeof result !== "object" ||
    result === null ||
    !Array.isArray(result.heat_points) ||
    result.heat_points.length !== 625 ||
    result.heat_points.some(
      (point) =>
        !Array.isArray(point) ||
        point.length !== 3 ||
        point.some((value) => typeof value !== "number" || !Number.isFinite(value)) ||
        point[0] < -90 ||
        point[0] > 90 ||
        point[1] < -180 ||
        point[1] > 180 ||
        point[2] < 0 ||
        point[2] > 1,
    )
  ) {
    throw new Error("The traffic service returned an invalid city heatmap.");
  }

  return result.heat_points;
}

/** Resolve browser-provided coordinates to a readable place name. */
export async function reverseGeocode(latitude, longitude) {
  const query = new URLSearchParams({
    lat: String(latitude),
    lon: String(longitude),
  });
  let response;
  try {
    response = await fetch(`/api/reverse?${query}`);
  } catch (error) {
    const detail = error instanceof Error ? error.message : "Network request failed.";
    throw new Error(`Could not look up that map location. ${detail}`);
  }

  let result;
  try {
    result = await response.json();
  } catch {
    throw new Error("The location service returned an unreadable response.");
  }

  if (!response.ok) {
    const message =
      typeof result === "object" && result !== null && typeof result.error === "string"
        ? result.error
        : `The location lookup failed (${response.status}).`;
    throw new Error(message);
  }
  if (
    typeof result !== "object" ||
    result === null ||
    typeof result.short_name !== "string" ||
    typeof result.display_name !== "string"
  ) {
    throw new Error("The location service returned an invalid place.");
  }

  return result;
}