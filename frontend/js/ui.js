import {
  getAreaHeatmap,
  getHourlyForecast,
  predictRoute,
  reverseGeocode,
} from "./api.js";
import {
  clearAreaHeatmap,
  clearLocationMarker,
  clearRouteLayers,
  displayAreaHeatmap,
  displayRoutes,
  getVisibleMapArea,
  getTopCongestionSegments,
  initializeMap,
  setLocationMarker,
  setMapPickHandler,
  setMapMoveEndHandler,
  setMarkerDragHandler,
  showUserLocation,
} from "./map.js";

const form = document.querySelector("#route-form");
const sourceInput = document.querySelector("#source");
const destinationInput = document.querySelector("#destination");
const hourInput = document.querySelector("#hour");
const hourValue = document.querySelector("#hour-value");
const weatherInput = document.querySelector("#weather");
const swapButton = document.querySelector("#swap-locations");
const useMyLocationButton = document.querySelector("#use-my-location");
const cityHeatmapToggle = document.querySelector("#city-heatmap-toggle");
const cityHeatmapStatus = document.querySelector("#city-heatmap-status");
const submitButton = document.querySelector("#submit-button");
const loadingMessage = document.querySelector("#loading-message");
const errorMessage = document.querySelector("#error-message");
const resultsSection = document.querySelector("#route-results");
const resultsTitle = document.querySelector("#results-title");
const routeList = document.querySelector("#route-list");
const hotspotSection = document.querySelector("#hotspot-section");
const hotspotList = document.querySelector("#hotspot-list");
const hourlyForecastCanvas = document.querySelector("#hourly-forecast-chart");
const forecastStatus = document.querySelector("#forecast-status");
const bestTimeMessage = document.querySelector("#best-time-message");

const locationFeedback = {
  source: {
    input: sourceInput,
    matched: document.querySelector("#source-matched"),
    toggle: document.querySelector("#source-alternative-toggle"),
    list: document.querySelector("#source-alternative-list"),
  },
  destination: {
    input: destinationInput,
    matched: document.querySelector("#destination-matched"),
    toggle: document.querySelector("#destination-alternative-toggle"),
    list: document.querySelector("#destination-alternative-list"),
  },
};

let currentRoutes = [];
let selectedRouteIndex = 0;
const selectedMatches = { source: null, destination: null };
const placeAlternatives = { source: [], destination: [] };
const selectedCoordinates = { source: null, destination: null };
const selectedPlaceLabels = { source: "", destination: "" };
const reverseRequestIds = { source: 0, destination: 0 };
let hourUpdateTimer = null;
let predictionInProgress = false;
let pendingHourChange = false;
let forecastRequestId = 0;
let cityHeatmapEnabled = false;
let cityHeatmapTimer = null;
let cityHeatmapRequestId = 0;
let hourlyChart;
let nextMapPick = "source";

/** Update the displayed hour and the filled portion of its slider. */
function updateHourDisplay() {
  const hour = Number(hourInput.value);
  const progress = (hour / Number(hourInput.max)) * 100;
  hourValue.value = `${String(hour).padStart(2, "0")}:00`;
  hourInput.style.background = `linear-gradient(to right, #3678ee 0%, #3678ee ${progress}%, #e8edf5 ${progress}%, #e8edf5 100%)`;
}

/** Debounce visible-area heatmap requests while the map or hour is changing. */
function scheduleCityHeatmapRefresh(delay = 300) {
  if (!cityHeatmapEnabled) {
    return;
  }
  if (cityHeatmapTimer !== null) {
    window.clearTimeout(cityHeatmapTimer);
  }
  cityHeatmapTimer = window.setTimeout(() => {
    cityHeatmapTimer = null;
    refreshCityHeatmap();
  }, delay);
}

/** Request predictions for the current map bounds and display their heat layer. */
async function refreshCityHeatmap() {
  if (!cityHeatmapEnabled) {
    return;
  }

  const { zoom, bounds } = getVisibleMapArea();
  const requestId = ++cityHeatmapRequestId;
  if (zoom < 9) {
    clearAreaHeatmap();
    cityHeatmapToggle.classList.remove("is-loading");
    cityHeatmapStatus.textContent =
      "Zoom in to level 9 or closer to view the city heatmap.";
    cityHeatmapStatus.hidden = false;
    return;
  }

  cityHeatmapToggle.classList.add("is-loading");
  cityHeatmapStatus.textContent = "Updating predicted congestion…";
  cityHeatmapStatus.hidden = false;
  try {
    const heatPoints = await getAreaHeatmap(
      bounds,
      Number(hourInput.value),
      weatherInput.value,
    );
    if (!cityHeatmapEnabled || requestId !== cityHeatmapRequestId) {
      return;
    }
    displayAreaHeatmap(heatPoints);
    cityHeatmapStatus.hidden = true;
  } catch (error) {
    if (!cityHeatmapEnabled || requestId !== cityHeatmapRequestId) {
      return;
    }
    clearAreaHeatmap();
    cityHeatmapStatus.textContent =
      error instanceof Error
        ? error.message
        : "Could not update the city heatmap. Please try again.";
    cityHeatmapStatus.hidden = false;
  } finally {
    if (requestId === cityHeatmapRequestId) {
      cityHeatmapToggle.classList.remove("is-loading");
    }
  }
}

/** Turn the visible-area heatmap on or off. */
function toggleCityHeatmap() {
  cityHeatmapEnabled = !cityHeatmapEnabled;
  cityHeatmapToggle.setAttribute("aria-pressed", String(cityHeatmapEnabled));
  cityHeatmapStatus.hidden = true;
  if (cityHeatmapEnabled) {
    scheduleCityHeatmapRefresh(0);
    return;
  }

  cityHeatmapRequestId += 1;
  if (cityHeatmapTimer !== null) {
    window.clearTimeout(cityHeatmapTimer);
    cityHeatmapTimer = null;
  }
  cityHeatmapToggle.classList.remove("is-loading");
  clearAreaHeatmap();
}

/** Format a duration in minutes as hours and minutes. */
function formatDuration(minutes) {
  const totalMinutes = Math.round(minutes);
  const hours = Math.floor(totalMinutes / 60);
  const remainingMinutes = totalMinutes % 60;

  if (hours === 0) {
    return `${remainingMinutes} min`;
  }
  if (remainingMinutes === 0) {
    return `${hours} hr`;
  }
  return `${hours} hr ${remainingMinutes} min`;
}

/** Format the route distance for a summary card. */
function formatDistance(distanceKm) {
  return `${distanceKm.toFixed(1)} km`;
}

/** Format an hour as a 24-hour clock label. */
function formatHour(hour) {
  return `${String(hour).padStart(2, "0")}:00`;
}

/** Return the CSS class used for a congestion level. */
function getLevelClass(level) {
  return `level-${String(level).toLowerCase()}`;
}

/** Show the resolved place and allow the user to choose another match. */
function showPlaceMatch(field, displayName, alternatives) {
  const feedback = locationFeedback[field];
  selectedPlaceLabels[field] = displayName;
  const availableAlternatives = alternatives.filter(
    (match) => match.display_name !== displayName,
  );
  placeAlternatives[field] = availableAlternatives;
  feedback.matched.textContent = `Matched: ${displayName}`;
  feedback.matched.hidden = false;
  feedback.list.replaceChildren();
  feedback.list.hidden = true;
  feedback.toggle.hidden = availableAlternatives.length === 0;

  for (const match of availableAlternatives) {
    const option = document.createElement("button");
    option.type = "button";
    option.className = "alternative-option";
    option.textContent = match.display_name;
    option.addEventListener("click", () => {
      selectedCoordinates[field] = null;
      selectedMatches[field] = {
        lat: match.lat,
        lon: match.lon,
        display_name: match.display_name,
      };
      clearLocationMarker(field);
      feedback.input.value = match.display_name;
      showPlaceMatch(field, match.display_name, placeAlternatives[field]);
      form.requestSubmit();
    });
    feedback.list.append(option);
  }
}

/** Hide the resolved place and alternative controls for one input. */
function hidePlaceFeedback(field) {
  const feedback = locationFeedback[field];
  feedback.matched.textContent = "";
  feedback.matched.hidden = true;
  feedback.toggle.hidden = true;
  feedback.list.replaceChildren();
  feedback.list.hidden = true;
}

/** Clear stale place feedback when the user edits an input. */
function clearPlaceMatch(field) {
  reverseRequestIds[field] += 1;
  selectedMatches[field] = null;
  selectedCoordinates[field] = null;
  selectedPlaceLabels[field] = "";
  placeAlternatives[field] = [];
  hidePlaceFeedback(field);
  clearLocationMarker(field);
}

/** Display the places selected by the server, including available alternatives. */
function showResolvedPlaces(prediction) {
  for (const field of ["source", "destination"]) {
    if (selectedCoordinates[field]) {
      showPlaceMatch(
        field,
        selectedPlaceLabels[field] || prediction[`${field}_resolved`],
        [],
      );
      continue;
    }

    const alternatives = prediction[`${field}_alternatives`];
    showPlaceMatch(
      field,
      prediction[`${field}_resolved`],
      alternatives.length > 0 ? alternatives : placeAlternatives[field],
    );
  }
}

/** Reverse-geocode a map pick, then optionally refresh the current route. */
async function resolveMapLocation(field, position, shouldPredict) {
  const coordinates = { lat: position.lat, lon: position.lng };
  const requestId = ++reverseRequestIds[field];
  selectedCoordinates[field] = coordinates;
  selectedMatches[field] = null;
  placeAlternatives[field] = [];
  selectedPlaceLabels[field] = "Finding place…";
  locationFeedback[field].matched.textContent = "Matched: Finding place…";
  locationFeedback[field].matched.hidden = false;
  locationFeedback[field].toggle.hidden = true;
  locationFeedback[field].list.replaceChildren();
  locationFeedback[field].list.hidden = true;
  setLocationMarker(field, [coordinates.lat, coordinates.lon]);

  let reverseError = "";
  try {
    const place = await reverseGeocode(coordinates.lat, coordinates.lon);
    if (requestId !== reverseRequestIds[field]) {
      return;
    }
    locationFeedback[field].input.value = place.short_name;
    showPlaceMatch(field, place.short_name, []);
  } catch {
    if (requestId !== reverseRequestIds[field]) {
      return;
    }
    const coordinateLabel =
      `${coordinates.lat.toFixed(5)}, ${coordinates.lon.toFixed(5)}`;
    locationFeedback[field].input.value = coordinateLabel;
    showPlaceMatch(field, coordinateLabel, []);
    reverseError =
      "Couldn't find a nearby place name. The selected coordinates are still available.";
  }

  if (reverseError) {
    errorMessage.textContent = reverseError;
    errorMessage.hidden = false;
  }
  if (
    shouldPredict &&
    sourceInput.value.trim() &&
    destinationInput.value.trim()
  ) {
    form.requestSubmit();
    if (reverseError) {
      errorMessage.textContent = reverseError;
      errorMessage.hidden = false;
    }
  }
}

/** Fill source and destination from successive map clicks. */
function handleMapClick(position) {
  const field = nextMapPick;
  nextMapPick = field === "source" ? "destination" : "source";
  resolveMapLocation(field, position, false);
}

/** Re-run the route prediction after an endpoint marker is dragged. */
function handleMarkerDrag(field, position) {
  resolveMapLocation(field, position, true);
}

/** Use the browser's current position as the starting point. */
async function useMyLocation() {
  errorMessage.hidden = true;
  if (!navigator.geolocation) {
    errorMessage.textContent =
      "Your browser doesn't support location access. Choose a start point on the map instead.";
    errorMessage.hidden = false;
    return;
  }

  useMyLocationButton.disabled = true;
  useMyLocationButton.classList.add("is-loading");
  useMyLocationButton.setAttribute("aria-busy", "true");
  useMyLocationButton.querySelector(".location-button-label").textContent =
    "Locating…";

  try {
    const position = await new Promise((resolve, reject) => {
      navigator.geolocation.getCurrentPosition(resolve, reject, {
        enableHighAccuracy: true,
        timeout: 10000,
        maximumAge: 60000,
      });
    });
    const { latitude, longitude } = position.coords;
    const coordinates = [latitude, longitude];

    nextMapPick = "destination";
    showUserLocation(coordinates);
    await resolveMapLocation(
      "source",
      { lat: latitude, lng: longitude },
      false,
    );
  } catch (error) {
    if (
      typeof error === "object" &&
      error !== null &&
      "code" in error &&
      error.code === 1
    ) {
      errorMessage.textContent =
        "Location permission was denied. Allow location access or choose a start point on the map.";
    } else {
      errorMessage.textContent =
        "We couldn't determine your location. Check your device settings or choose a start point on the map.";
    }
    errorMessage.hidden = false;
  } finally {
    useMyLocationButton.disabled = false;
    useMyLocationButton.classList.remove("is-loading");
    useMyLocationButton.removeAttribute("aria-busy");
    useMyLocationButton.querySelector(".location-button-label").textContent =
      "Use my location";
  }
}

/** Swap both the visible inputs and the coordinates used for routing. */
function swapLocations() {
  [sourceInput.value, destinationInput.value] = [
    destinationInput.value,
    sourceInput.value,
  ];
  [selectedCoordinates.source, selectedCoordinates.destination] = [
    selectedCoordinates.destination,
    selectedCoordinates.source,
  ];
  [selectedMatches.source, selectedMatches.destination] = [
    selectedMatches.destination,
    selectedMatches.source,
  ];
  [selectedPlaceLabels.source, selectedPlaceLabels.destination] = [
    selectedPlaceLabels.destination,
    selectedPlaceLabels.source,
  ];
  [placeAlternatives.source, placeAlternatives.destination] = [
    placeAlternatives.destination,
    placeAlternatives.source,
  ];

  for (const field of ["source", "destination"]) {
    if (selectedCoordinates[field]) {
      setLocationMarker(field, [
        selectedCoordinates[field].lat,
        selectedCoordinates[field].lon,
      ]);
    } else {
      clearLocationMarker(field);
    }
    if (selectedPlaceLabels[field]) {
      showPlaceMatch(
        field,
        selectedPlaceLabels[field],
        placeAlternatives[field],
      );
    } else {
      hidePlaceFeedback(field);
    }
  }
  form.requestSubmit();
}

/** Update or create the hourly congestion chart. */
function renderHourlyForecast(forecast) {
  if (typeof Chart !== "function") {
    throw new Error("The hourly forecast chart did not load. Refresh the page to try again.");
  }

  const labels = forecast.hours.map(formatHour);
  const scores = forecast.average_congestion;
  const bestIndex = scores.indexOf(Math.min(...scores));
  bestTimeMessage.textContent =
    `Lowest congestion: ${formatHour(forecast.hours[bestIndex])} · ${Math.round(scores[bestIndex] * 100)}%`;

  if (!hourlyChart) {
    hourlyChart = new Chart(hourlyForecastCanvas, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Average congestion",
            data: scores,
            borderColor: "#2867e8",
            backgroundColor: "rgb(40 103 232 / 12%)",
            fill: true,
            tension: 0.3,
            pointRadius: 2,
            pointHoverRadius: 4,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: (context) => `${Math.round(context.parsed.y * 100)}% congestion`,
            },
          },
        },
        scales: {
          x: {
            ticks: { autoSkip: true, maxTicksLimit: 12, maxRotation: 0 },
          },
          y: {
            min: 0,
            max: 1,
            ticks: {
              callback: (value) => `${Math.round(value * 100)}%`,
            },
          },
        },
      },
    });
    return;
  }

  hourlyChart.data.labels = labels;
  hourlyChart.data.datasets[0].data = scores;
  hourlyChart.update();
}

/** Request and display the hourly forecast for the selected route. */
async function updateHourlyForecast(route) {
  const requestId = ++forecastRequestId;
  forecastStatus.textContent = "Calculating hourly forecast…";
  forecastStatus.hidden = false;
  bestTimeMessage.textContent = "";
  if (hourlyChart) {
    hourlyChart.data.datasets[0].data = [];
    hourlyChart.update();
  }

  try {
    const points = route.heat_points.map(([latitude, longitude]) => [
      latitude,
      longitude,
    ]);
    const forecast = await getHourlyForecast(points, weatherInput.value);
    if (requestId !== forecastRequestId) {
      return;
    }

    renderHourlyForecast(forecast);
    forecastStatus.hidden = true;
  } catch (error) {
    if (requestId !== forecastRequestId) {
      return;
    }
    forecastStatus.textContent =
      error instanceof Error
        ? error.message
        : "Could not load the hourly forecast. Please try again.";
  }
}

/** Create a route choice card with its key congestion and duration details. */
function createRouteCard(route, index) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "route-card";
  button.setAttribute("aria-pressed", "false");

  const top = document.createElement("div");
  top.className = "route-card-top";

  const name = document.createElement("span");
  name.className = "route-name";
  name.textContent = `Route ${index + 1}`;
  top.append(name);

  const badges = document.createElement("div");
  badges.className = "route-card-badges";
  if (route.recommended) {
    const badge = document.createElement("span");
    badge.className = "recommended-badge";
    badge.textContent = "Recommended";
    badges.append(badge);
  }

  const congestion = document.createElement("span");
  congestion.className = `congestion-badge ${getLevelClass(route.level)}`;
  congestion.textContent = `${route.level} · ${Math.round(route.avg_congestion * 100)}%`;
  badges.append(congestion);
  top.append(badges);

  const summary = document.createElement("div");
  summary.className = "route-card-summary";
  const metrics = [
    ["Distance", formatDistance(route.distance_km)],
    ["Normal ETA", formatDuration(route.base_duration_min)],
    ["Adjusted ETA", formatDuration(route.adjusted_duration_min)],
  ];
  for (const [label, value] of metrics) {
    const metric = document.createElement("div");
    metric.className = "route-summary-metric";
    const metricLabel = document.createElement("span");
    metricLabel.className = "route-summary-label";
    metricLabel.textContent = label;
    const metricValue = document.createElement("strong");
    metricValue.className = "route-summary-value";
    metricValue.textContent = value;
    metric.append(metricLabel, metricValue);
    summary.append(metric);
  }

  const reasonSummary = document.createElement("span");
  reasonSummary.className = "route-reasons";
  const reasonTitle = document.createElement("span");
  reasonTitle.className = "route-reasons-title";
  reasonTitle.textContent = "Why this score?";
  reasonSummary.append(reasonTitle);
  for (const reason of route.reasons) {
    const reasonItem = document.createElement("span");
    reasonItem.className = "route-reason-item";
    reasonItem.textContent = reason;
    reasonSummary.append(reasonItem);
  }

  button.append(top, summary, reasonSummary);
  button.addEventListener("click", () => selectRoute(index));
  return button;
}

/** Show the highest-scoring segments for the currently selected route. */
function renderTopSegments(route) {
  const topSegments = getTopCongestionSegments(route.segments);
  hotspotList.replaceChildren();
  hotspotSection.hidden = topSegments.length === 0;

  for (const segment of topSegments) {
    const item = document.createElement("li");
    item.className = "hotspot-list-item";

    const rank = document.createElement("span");
    rank.className = "hotspot-rank";
    rank.textContent = String(segment.rank);

    const details = document.createElement("span");
    details.className = "hotspot-details";
    const score = document.createElement("span");
    score.className = "hotspot-score";
    score.textContent = `${segment.level} congestion · ${segment.score.toFixed(2)}`;
    const location = document.createElement("span");
    location.className = "hotspot-location";
    location.textContent =
      `Near ${segment.midpoint[0].toFixed(5)}, ${segment.midpoint[1].toFixed(5)}`;
    details.append(score, location);
    item.append(rank, details);
    hotspotList.append(item);
  }
}

/** Mark a route as selected and show it on the map. */
function selectRoute(index) {
  selectedRouteIndex = index;
  const buttons = routeList.querySelectorAll(".route-card");
  buttons.forEach((button, buttonIndex) => {
    const selected = buttonIndex === selectedRouteIndex;
    button.classList.toggle("is-selected", selected);
    button.setAttribute("aria-pressed", String(selected));
  });
  renderTopSegments(currentRoutes[selectedRouteIndex]);
  displayRoutes(currentRoutes, selectedRouteIndex, selectRoute);
  updateHourlyForecast(currentRoutes[selectedRouteIndex]);
}

/** Render route choices and open the recommended one on the map. */
function showRoutes(routes) {
  if (routes.length === 0) {
    throw new Error("No routes were returned. Try different locations.");
  }

  currentRoutes = routes;
  selectedRouteIndex = Math.max(
    0,
    routes.findIndex((route) => route.recommended),
  );
  routeList.replaceChildren(...routes.map(createRouteCard));
  resultsTitle.textContent = `${routes.length} route${routes.length === 1 ? "" : "s"} found`;
  resultsSection.hidden = false;
  selectRoute(selectedRouteIndex);
}

/** Toggle the form's loading feedback while a request is running. */
function setLoading(isLoading) {
  predictionInProgress = isLoading;
  submitButton.disabled = isLoading;
  submitButton.classList.toggle("is-loading", isLoading);
  submitButton.querySelector(".button-label").textContent = isLoading
    ? "Finding routes…"
    : "Predict traffic";
  loadingMessage.hidden = !isLoading;
  form.setAttribute("aria-busy", String(isLoading));
}

/** Debounce route updates while the user moves the departure-time slider. */
function scheduleHourPrediction() {
  if (hourUpdateTimer !== null) {
    window.clearTimeout(hourUpdateTimer);
  }
  hourUpdateTimer = window.setTimeout(() => {
    hourUpdateTimer = null;
    if (predictionInProgress) {
      pendingHourChange = true;
      return;
    }
    if (currentRoutes.length > 0) {
      form.requestSubmit();
    }
  }, 350);
}

hourInput.value = String(new Date().getHours());
updateHourDisplay();
initializeMap();
setMapPickHandler(handleMapClick);
setMapMoveEndHandler(() => scheduleCityHeatmapRefresh());
setMarkerDragHandler(handleMarkerDrag);

hourInput.addEventListener("input", () => {
  updateHourDisplay();
  if (predictionInProgress) {
    pendingHourChange = true;
  } else if (currentRoutes.length > 0) {
    scheduleHourPrediction();
  }
  scheduleCityHeatmapRefresh();
});
for (const field of ["source", "destination"]) {
  const feedback = locationFeedback[field];
  feedback.input.addEventListener("input", () => clearPlaceMatch(field));
  feedback.toggle.addEventListener("click", () => {
    feedback.list.hidden = !feedback.list.hidden;
  });
}
swapButton.addEventListener("click", swapLocations);
useMyLocationButton.addEventListener("click", useMyLocation);
cityHeatmapToggle.addEventListener("click", toggleCityHeatmap);
weatherInput.addEventListener("change", () => scheduleCityHeatmapRefresh());

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (hourUpdateTimer !== null) {
    window.clearTimeout(hourUpdateTimer);
    hourUpdateTimer = null;
  }
  pendingHourChange = false;
  forecastRequestId += 1;
  errorMessage.hidden = true;
  resultsSection.hidden = true;
  routeList.replaceChildren();
  currentRoutes = [];
  clearRouteLayers();
  setLoading(true);

  try {
    const input = {
      source: selectedCoordinates.source || sourceInput.value.trim(),
      destination:
        selectedCoordinates.destination || destinationInput.value.trim(),
      hour: Number(hourInput.value),
      weather: weatherInput.value,
    };
    if (selectedMatches.source) {
      input.source_match = selectedMatches.source;
    }
    if (selectedMatches.destination) {
      input.destination_match = selectedMatches.destination;
    }

    const prediction = await predictRoute(input);
    showResolvedPlaces(prediction);
    showRoutes(prediction.routes);
  } catch (error) {
    errorMessage.textContent =
      error instanceof Error
        ? error.message
        : "Something went wrong while finding your route. Please try again.";
    errorMessage.hidden = false;
  } finally {
    setLoading(false);
    if (pendingHourChange) {
      pendingHourChange = false;
      if (currentRoutes.length > 0) {
        scheduleHourPrediction();
      }
    }
  }
});