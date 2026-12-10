const DEFAULT_MAP_CENTER = [12.9716, 77.5946];

let map;
let routeLayers = [];
let activeHeatLayer;
let areaHeatLayer;
let mapPickHandler;
let markerDragHandler;
let mapMoveEndHandler;
let userLocationMarker;
const locationMarkers = { source: null, destination: null };

/** Adjust heat points so they appear smaller when the map is zoomed out. */
function updateHeatLayerRadius() {
  if (!map || !activeHeatLayer) {
    return;
  }

  const radius = Math.max(8, Math.min(35, 25 + (map.getZoom() - 12) * 3));
  if (activeHeatLayer.options.radius === radius) {
    return;
  }

  activeHeatLayer.setOptions({ radius });
  if (activeHeatLayer._frame != null) {
    L.Util.cancelAnimFrame(activeHeatLayer._frame);
    activeHeatLayer._frame = null;
  }
  activeHeatLayer._redraw();
}

/** Create the Leaflet map and its base layer. */
export function initializeMap() {
  map = L.map("map", {
    zoomControl: true,
  }).setView(DEFAULT_MAP_CENTER, 12);
  map.on("zoomend", updateHeatLayerRadius);
  map.on("moveend", () => {
    if (typeof mapMoveEndHandler === "function") {
      mapMoveEndHandler();
    }
  });
  map.on("click", (event) => {
    if (typeof mapPickHandler === "function") {
      mapPickHandler(event.latlng);
    }
  });

  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(map);

  window.setTimeout(() => map.invalidateSize(), 0);
}

/** Register the callback used when the user clicks the map. */
export function setMapPickHandler(handler) {
  mapPickHandler = handler;
}

/** Register the callback used after a draggable endpoint marker is moved. */
export function setMarkerDragHandler(handler) {
  markerDragHandler = handler;
}

/** Register the callback used when the visible map area changes. */
export function setMapMoveEndHandler(handler) {
  mapMoveEndHandler = handler;
}

/** Return the current zoom level and visible map bounds. */
export function getVisibleMapArea() {
  if (!map) {
    throw new Error("The map is not ready yet.");
  }

  const bounds = map.getBounds();
  return {
    zoom: map.getZoom(),
    bounds: {
      south: bounds.getSouth(),
      west: bounds.getWest(),
      north: bounds.getNorth(),
      east: bounds.getEast(),
    },
  };
}

/** Replace the heat layer for the whole visible map area. */
export function displayAreaHeatmap(heatPoints) {
  if (!map) {
    throw new Error("The map is not ready yet.");
  }
  if (typeof L.heatLayer !== "function") {
    throw new Error("The heat-map layer did not load. Refresh the page to try again.");
  }

  clearAreaHeatmap();
  areaHeatLayer = L.heatLayer(heatPoints, {
    radius: 24,
    blur: 18,
    maxZoom: 17,
    max: 1.0,
    gradient: {
      0.0: "green",
      0.5: "yellow",
      1.0: "red",
    },
  }).addTo(map);
}

/** Remove the current whole-area heat layer. */
export function clearAreaHeatmap() {
  if (map && areaHeatLayer) {
    map.removeLayer(areaHeatLayer);
    areaHeatLayer = null;
  }
}

/** Create or reposition a draggable source or destination marker. */
export function setLocationMarker(field, coordinates) {
  if (!map) {
    throw new Error("The map is not ready yet.");
  }

  if (!locationMarkers[field]) {
    const label = field === "source" ? "Starting point" : "Destination";
    const marker = L.marker(coordinates, {
      draggable: true,
      title: label,
    })
      .bindPopup(label)
      .addTo(map);
    marker.on("dragend", () => {
      if (typeof markerDragHandler === "function") {
        markerDragHandler(field, marker.getLatLng());
      }
    });
    locationMarkers[field] = marker;
    return;
  }

  locationMarkers[field].setLatLng(coordinates);
}

/** Show the device's current position with a small blue dot. */
export function showUserLocation(coordinates) {
  if (!map) {
    throw new Error("The map is not ready yet.");
  }

  if (!userLocationMarker) {
    userLocationMarker = L.circleMarker(coordinates, {
      radius: 6,
      color: "#ffffff",
      weight: 3,
      fillColor: "#2872e8",
      fillOpacity: 1,
      interactive: false,
    }).addTo(map);
    userLocationMarker.bindTooltip("Your current location");
  } else {
    userLocationMarker.setLatLng(coordinates);
  }

  map.setView(coordinates, Math.max(map.getZoom(), 14));
}

/** Remove one draggable endpoint marker when its text input is edited. */
export function clearLocationMarker(field) {
  const marker = locationMarkers[field];
  if (map && marker) {
    map.removeLayer(marker);
    locationMarkers[field] = null;
  }
}

/** Remove the current route and heat layer. */
export function clearRouteLayers() {
  if (!map) {
    return;
  }

  if (activeHeatLayer && activeHeatLayer._frame != null) {
    // leaflet.heat 0.2.0 does not cancel a queued redraw when its layer is removed.
    L.Util.cancelAnimFrame(activeHeatLayer._frame);
    activeHeatLayer._frame = null;
  }
  activeHeatLayer = null;
  map.stop();
  for (const layer of routeLayers) {
    map.removeLayer(layer);
  }
  routeLayers = [];
}

/** Return the three highest-scoring segments with their midpoint and rank. */
export function getTopCongestionSegments(segments) {
  return segments
    .map((segment, index) => {
      if (
        !Array.isArray(segment.from) ||
        segment.from.length < 2 ||
        !Array.isArray(segment.to) ||
        segment.to.length < 2 ||
        typeof segment.score !== "number" ||
        !Number.isFinite(segment.score)
      ) {
        throw new Error("This route contains an invalid traffic segment.");
      }

      const level = segment.score < 0.35
        ? "Low"
        : segment.score <= 0.65
          ? "Medium"
          : "High";
      return {
        ...segment,
        index,
        level,
        midpoint: [
          (segment.from[0] + segment.to[0]) / 2,
          (segment.from[1] + segment.to[1]) / 2,
        ],
      };
    })
    .sort((first, second) => second.score - first.score || first.index - second.index)
    .slice(0, 3)
    .map((segment, index) => ({ ...segment, rank: index + 1 }));
}

/** Display all route options and focus the selected route's heat map. */
export function displayRoutes(routes, selectedIndex, onSelectRoute) {
  if (!map) {
    throw new Error("The map is not ready yet.");
  }
  if (
    !Array.isArray(routes) ||
    routes.length === 0 ||
    !Number.isInteger(selectedIndex) ||
    selectedIndex < 0 ||
    selectedIndex >= routes.length
  ) {
    throw new Error("No valid route is selected.");
  }

  const routeLatLngs = routes.map((route) => {
    if (!Array.isArray(route.coordinates) || route.coordinates.length === 0) {
      throw new Error("A route does not contain map coordinates.");
    }
    return route.coordinates.map(([longitude, latitude]) => [latitude, longitude]);
  });
  const route = routes[selectedIndex];
  const latLngs = routeLatLngs[selectedIndex];
  if (!Array.isArray(route.segments)) {
    throw new Error("This route does not contain traffic segments.");
  }
  if (typeof L.heatLayer !== "function") {
    throw new Error("The traffic heat-map layer did not load. Refresh the page to try again.");
  }

  clearRouteLayers();
  const segmentLines = route.segments.map((segment) => {
    if (
      !Array.isArray(segment.from) ||
      segment.from.length < 2 ||
      !Array.isArray(segment.to) ||
      segment.to.length < 2 ||
      typeof segment.score !== "number" ||
      !Number.isFinite(segment.score)
    ) {
      throw new Error("This route contains an invalid traffic segment.");
    }

    const level = segment.score < 0.35
      ? "Low"
      : segment.score <= 0.65
        ? "Medium"
        : "High";
    const colors = {
      Low: "#20a36a",
      Medium: "#e5a817",
      High: "#df4d4d",
    };

    return {
      coordinates: [
        [segment.from[0], segment.from[1]],
        [segment.to[0], segment.to[1]],
      ],
      color: colors[level],
      tooltip: `${level} · ${segment.score.toFixed(2)}`,
    };
  });

  activeHeatLayer = L.heatLayer(route.heat_points, {
    radius: 25,
    blur: 20,
    maxZoom: 17,
    max: 1.0,
    gradient: {
      0.0: "green",
      0.5: "yellow",
      1.0: "red",
    },
  }).addTo(map);
  routeLayers.push(activeHeatLayer);
  updateHeatLayerRadius();

  for (let index = 0; index < routes.length; index += 1) {
    if (index === selectedIndex) {
      continue;
    }

    const alternativeLine = L.polyline(routeLatLngs[index], {
      color: "#7b8798",
      weight: 5,
      opacity: 0.8,
      lineJoin: "round",
      lineCap: "round",
      bubblingMouseEvents: false,
    }).addTo(map);
    if (typeof onSelectRoute === "function") {
      alternativeLine.on("click", () => onSelectRoute(index));
    }
    routeLayers.push(alternativeLine);
  }

  const routeOutline = L.polyline(latLngs, {
    color: "#687386",
    weight: 8,
    opacity: 0.85,
    lineJoin: "round",
    bubblingMouseEvents: false,
  }).addTo(map);
  routeLayers.push(routeOutline);

  for (const segment of segmentLines) {
    const segmentLine = L.polyline(segment.coordinates, {
      color: segment.color,
      weight: 6,
      opacity: 0.98,
      lineJoin: "round",
      lineCap: "round",
      bubblingMouseEvents: false,
    })
      .bindTooltip(segment.tooltip)
      .addTo(map);
    routeLayers.push(segmentLine);
  }

  for (const segment of getTopCongestionSegments(route.segments)) {
    const marker = L.marker(segment.midpoint, {
      icon: L.divIcon({
        className: "congestion-marker-icon",
        html: `<span class="congestion-marker-number">${segment.rank}</span>`,
        iconSize: [27, 27],
        iconAnchor: [13.5, 13.5],
      }),
      bubblingMouseEvents: false,
      title: `Congestion hotspot ${segment.rank}`,
    })
      .bindPopup(
        `Segment ${segment.rank}<br>${segment.level} congestion · ${segment.score.toFixed(2)}`,
      )
      .addTo(map);
    routeLayers.push(marker);
  }

  setLocationMarker("source", latLngs[0]);
  setLocationMarker("destination", latLngs[latLngs.length - 1]);

  const allLatLngs = routeLatLngs.flat();
  if (allLatLngs.length > 1) {
    map.fitBounds(L.latLngBounds(allLatLngs).pad(0.16), { maxZoom: 15 });
  } else {
    map.setView(allLatLngs[0], 14);
  }
}