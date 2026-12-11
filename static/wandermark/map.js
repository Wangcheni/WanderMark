import {
  LngLatBounds, Map as MapLibreMap, Marker, NavigationControl, ScaleControl, setWorkerUrl,
} from "../maplibre-gl/maplibre-gl.mjs";
import {exportMapSvg} from "./map-export.js";
import {appendTags, iconElement, pinIcon} from "./icons.js";
import {paperBasemap} from "./map-style.js?v=9";

setWorkerUrl(new URL("../maplibre-gl/maplibre-gl-worker.mjs", import.meta.url).href);

const EMPTY_STYLE = {version: 8, sources: {}, layers: []};
const ROUTES = "wandermark-routes";
const NODES = "wandermark-route-nodes";
const DRAFT = "wandermark-draft";
const BUILDINGS = "wandermark-buildings";
const MIN_ZOOM = 2;
const OFFLINE_PADDING = 40;
const coordinates = ({lat, lng}) => [lng, lat];
const features = (items) => ({type: "FeatureCollection", features: items});
const feature = (type, coordinates, properties) => ({type: "Feature", geometry: {type, coordinates}, properties});

const relativeDate = new Intl.RelativeTimeFormat("zh-CN", {numeric: "auto"});

function dateLabel(isoDate) {
  const today = new Date();
  const [year, month, day] = [today.getFullYear(), today.getMonth() + 1, today.getDate()];
  const localDay = Date.UTC(year, month - 1, day);
  const days = Math.round((Date.parse(isoDate) - localDay) / 86400000);
  const elapsed = Math.abs(days);
  const [value, unit] = elapsed >= 365 ? [Math.trunc(days / 365), "year"]
    : elapsed >= 30 ? [Math.trunc(days / 30), "month"] : [days, "day"];
  const [recordYear, recordMonth, recordDay] = isoDate.split("-").map(Number);
  const date = `${recordYear}年${recordMonth}月${recordDay}日`;
  return `${relativeDate.format(value, unit)} · ${date}`;
}

function routeLine(points) {
  let previous = points[0]?.lng;
  return points.map(({lat, lng}) => {
    lng += 360 * Math.round((previous - lng) / 360);
    previous = lng;
    return [lng, lat];
  });
}

function pin(record, active) {
  const element = document.createElement("button");
  element.type = "button";
  element.className = active ? "map-pin is-selected" : "map-pin";
  element.setAttribute("aria-label", record.name || "拖动图钉");
  const icon = document.createElement("span");
  icon.className = "pin-symbol";
  element.dataset.symbol = pinIcon(record.icon, record.category);
  icon.append(iconElement(element.dataset.symbol));
  element.append(icon);
  return element;
}

function rasterStyle(config) {
  const label = document.createElement(/^https?:\/\//i.test(config.attributionUrl) ? "a" : "span");
  label.textContent = config.attribution;
  if (label.tagName === "A") label.href = config.attributionUrl;
  return {
    version: 8,
    sources: {basemap: {type: "raster", tiles: [config.tileUrl], tileSize: 256, attribution: label.outerHTML}},
    layers: [{id: "basemap", type: "raster", source: "basemap"}],
  };
}

export class WorkspaceMap {
  constructor(element, config, {onClick, onStatus, onOfflineCoverage}) {
    this.element = element;
    this.config = config;
    this.onStatus = onStatus;
    this.onOfflineCoverage = onOfflineCoverage;
    this.routes = [];
    this.routeRecords = new Map();
    this.draftPoints = [];
    this.markers = [];
    this.map = new MapLibreMap({
      container: element,
      style: EMPTY_STYLE,
      center: [config.center[1], config.center[0]],
      zoom: config.zoom,
      minZoom: MIN_ZOOM,
      maxZoom: 19,
      maxPitch: 60,
      pitch: 0,
      pitchWithRotate: false,
      dragRotate: false,
      touchPitch: false,
      doubleClickZoom: false,
      attributionControl: {compact: true},
      locale: {"NavigationControl.ZoomIn": "放大", "NavigationControl.ZoomOut": "缩小", "NavigationControl.ResetBearing": "重置方向"},
    });
    this.map.touchZoomRotate.disableRotation();
    this.map.addControl(new NavigationControl({showCompass: false}), "top-right");
    this.map.addControl(new ScaleControl({unit: "metric"}), "bottom-left");
    this.preview = document.getElementById("map-preview");
    element.append(this.preview);
    this.preview.addEventListener("pointerenter", () => {
      clearTimeout(this.previewTimer);
      this.previewTimer = null;
    });
    this.preview.addEventListener("pointerleave", () => this.schedulePreviewHide());
    const scalePins = () => {
      const size = Math.max(25, Math.min(48, 25 + (this.map.getZoom() - 10.5) * 3.4));
      element.style.setProperty("--pin-size", `${size}px`);
    };
    this.map.on("zoom", scalePins);
    scalePins();
    this.map.on("dragstart", () => this.focus());
    this.map.on("movestart", () => this.hidePreview());
    this.map.on("moveend", () => this.reportOfflineCoverage());
    this.map.on("resize", () => {
      this.hidePreview();
      if (this.offline) this.updateOfflineMinZoom();
      this.reportOfflineCoverage();
    });
    this.map.on("mousemove", (event) => this.hoverRoute(event));
    this.map.getCanvas().addEventListener("pointerleave", () => {
      if (!this.previewPin) this.schedulePreviewHide();
    });
    this.map.on("style.load", () => this.addLayers());
    this.map.on("click", (event) => {
      this.hidePreview();
      const hit = this.hitAt(event.point, [DRAFT + "-points", NODES, ROUTES]);
      onClick(event.lngLat, hit ? {...hit.properties, draft: hit.layer.id === DRAFT + "-points"} : null);
    });
  }

  hitAt({x, y}, order) {
    const layers = order.filter((id) => this.map.getLayer(id));
    if (!layers.length) return null;
    const hits = this.map.queryRenderedFeatures([[x - 5, y - 5], [x + 5, y + 5]], {layers});
    for (const id of layers) {
      const hit = hits.find((item) => item.layer.id === id);
      if (hit) return hit;
    }
    return null;
  }

  hidePreview() {
    clearTimeout(this.previewTimer);
    this.previewTimer = null;
    this.previewPin?.removeAttribute("aria-describedby");
    this.previewPin = null;
    this.previewKey = null;
    this.preview.hidden = true;
    this.element.classList.remove("over-route");
  }

  schedulePreviewHide() {
    if (this.preview.hidden || this.previewTimer) return;
    this.previewTimer = setTimeout(() => this.hidePreview(), 250);
  }

  showPreview(record, kind, {x, y, gap}, pinElement = null) {
    clearTimeout(this.previewTimer);
    this.previewTimer = null;
    const key = `${kind}:${record.id}`;
    if (key === this.previewKey) return;
    this.hidePreview();
    this.previewKey = key;
    this.previewPin = pinElement;
    pinElement?.setAttribute("aria-describedby", this.preview.id);
    this.preview.style.setProperty("--preview-icon-color", kind === "routes" ? record.color : "");
    this.element.classList.toggle("over-route", kind === "routes");
    this.preview.querySelector(".preview-icon").replaceChildren(
      iconElement(pinElement ? pinIcon(record.icon, record.category) : "route"),
    );
    this.preview.querySelector(".preview-name").textContent = record.name;
    const date = this.preview.querySelector(".preview-date");
    date.dateTime = record.date;
    date.textContent = dateLabel(record.date);
    appendTags(this.preview.querySelector(".tag-list"), record.tags);
    const width = this.element.clientWidth;
    const mapHeight = this.element.clientHeight;
    const rightPanel = document.querySelector(".workspace.has-panel .sidebar");
    const mapRect = this.element.getBoundingClientRect();
    const panel = rightPanel?.getBoundingClientRect();
    const desktopPanel = panel && panel.top < mapRect.top + 100;
    const visibleWidth = desktopPanel ? panel.left - mapRect.left : width;
    const visibleHeight = panel && !desktopPanel ? panel.top - mapRect.top : mapHeight;
    const edge = 10;
    const fromLeft = x <= visibleWidth / 2;
    const available = (fromLeft ? visibleWidth - x : x) - gap - edge;
    const beside = available >= 140;
    this.preview.style.setProperty("--preview-width", `${Math.min(235, beside ? available : visibleWidth - 2 * edge)}px`);
    this.preview.hidden = false;
    this.preview.scrollTop = 0;
    const {offsetWidth: cardWidth, offsetHeight: cardHeight} = this.preview;
    const left = beside ? (fromLeft ? x + gap : x - gap - cardWidth) : x - cardWidth / 2;
    const top = beside ? y - Math.min(28, cardHeight / 2)
      : (y > visibleHeight / 2 ? y - gap - cardHeight : y + gap);
    this.preview.style.left = `${Math.max(edge, Math.min(left, visibleWidth - cardWidth - edge))}px`;
    this.preview.style.top = `${Math.max(edge, Math.min(top, visibleHeight - cardHeight - edge))}px`;
    this.preview.style.setProperty("--preview-entry", fromLeft ? "-9px" : "9px");
  }

  hoverRoute(event) {
    if (this.drawing || this.previewPin || this.map.isMoving() || event.originalEvent.target.closest(".map-pin, .map-preview")) return;
    const hit = this.hitAt(event.point, [NODES, ROUTES]);
    const record = this.routeRecords.get(hit?.properties.id);
    if (record) this.showPreview(record, "routes", {x: event.point.x, y: event.point.y, gap: 14});
    else this.schedulePreviewHide();
  }

  loadBasemap() {
    this.cancelLoad?.();
    const style = this.offline?.styleUrl || (this.config.tileUrl == null ? this.config.vectorStyleUrl
      : this.config.tileUrl && rasterStyle(this.config));
    if (!style) {
      this.onStatus("当前未配置底图。");
      return;
    }
    this.onStatus("正在加载底图…");
    const finish = () => {
      this.cancelLoad();
      this.onStatus("");
    };
    const check = () => {
      if (this.map.isStyleLoaded() && this.map.areTilesLoaded()) finish();
    };
    const timeout = setTimeout(() => {
      this.onStatus("底图加载较慢。可重试，也可切换地图来源。", true);
    }, 8000);
    this.cancelLoad = () => {
      clearTimeout(timeout);
      this.map.off("idle", check);
      this.cancelLoad = null;
    };
    this.map.on("idle", check);
    this.map.setStyle(style, {diff: false, transformStyle: paperBasemap});
  }

  useOffline(pack) {
    this.offline = pack;
    this.map.setMinZoom(MIN_ZOOM);
    if (pack) {
      this.updateOfflineMinZoom();
      this.fitOffline();
    }
    this.reportOfflineCoverage();
    this.loadBasemap();
  }

  offlineBounds() {
    const [west, south, east, north] = this.offline.bounds;
    return [[west, south], [east, north]];
  }

  updateOfflineMinZoom() {
    const camera = this.map.cameraForBounds(this.offlineBounds(), {padding: OFFLINE_PADDING, maxZoom: this.offline.zoom});
    this.map.setMinZoom(Math.max(this.offline.minZoom, camera?.zoom ?? this.offline.minZoom));
  }

  fitOffline() {
    this.map.fitBounds(this.offlineBounds(), {padding: OFFLINE_PADDING, duration: 0, maxZoom: this.offline.zoom});
  }

  offlineCovers({lng, lat}) {
    if (!this.offline) return true;
    const [west, south, east, north] = this.offline.bounds;
    return lng >= west && lng <= east && lat >= south && lat <= north;
  }

  reportOfflineCoverage() {
    this.onOfflineCoverage(this.offline, !this.offlineCovers(this.map.getCenter().wrap()));
  }

  exportSvg(places, routes) {
    const attribution = this.offline || !this.config.tileUrl
      ? "OpenFreeMap · © OpenMapTiles · © OpenStreetMap contributors"
      : this.config.attribution;
    return exportMapSvg(this.map, places, routes, {attribution});
  }

  getBounds() {
    return this.map.getBounds().toArray().flat()
      .map((number, index) => index % 2 ? number : number + 360 * Math.round((this.map.getCenter().wrap().lng - number) / 360));
  }

  addLayers() {
    const style = this.map.getStyle();
    if (style.sources.openmaptiles && !style.layers.some((layer) => layer.type === "fill-extrusion")) {
      const label = style.layers.find((layer) => layer.type === "symbol");
      this.map.addLayer({
        id: BUILDINGS,
        type: "fill-extrusion",
        source: "openmaptiles",
        "source-layer": "building",
        minzoom: 14,
        paint: {
          "fill-extrusion-height": ["to-number", ["get", "render_height"], 8],
          "fill-extrusion-base": ["to-number", ["get", "render_min_height"], 0],
          "fill-extrusion-color": "#dacbb1",
          "fill-extrusion-opacity": .82,
        },
      }, label?.id);
    }
    this.updateBuildingVisibility();

    this.map.addSource(ROUTES, {type: "geojson", data: features(this.routes)});
    this.map.addLayer({
      id: ROUTES, source: ROUTES, type: "line",
      layout: {"line-join": "round", "line-cap": "round"},
      paint: {"line-color": ["get", "color"], "line-width": ["get", "width"], "line-opacity": .9},
    });
    this.map.addLayer({
      id: NODES, source: ROUTES, type: "circle",
      paint: {
        "circle-radius": ["case", ["get", "active"], 6, 4],
        "circle-color": ["case", ["get", "linked"], ["get", "color"], "#fffefb"],
        "circle-stroke-color": ["case", ["get", "linked"], "white", ["get", "color"]],
        "circle-stroke-width": 2,
      },
    });
    this.map.addSource(DRAFT, {type: "geojson", data: features(this.draftPoints)});
    this.map.addLayer({
      id: DRAFT, source: DRAFT, type: "line",
      layout: {"line-join": "round", "line-cap": "round"},
      paint: {"line-color": ["get", "color"], "line-width": 4},
    });
    this.map.addLayer({
      id: DRAFT + "-points", source: DRAFT, type: "circle",
      paint: {"circle-radius": ["case", ["get", "active"], 7, 5], "circle-color": "#fffefb", "circle-stroke-width": 2, "circle-stroke-color": ["get", "color"]},
    });
  }

  updateBuildingVisibility() {
    for (const layer of this.map.getStyle()?.layers ?? []) {
      if (layer.type === "fill-extrusion") {
        this.map.setLayoutProperty(layer.id, "visibility", this.is3D ? "visible" : "none");
      }
    }
  }

  set3D(enabled) {
    this.is3D = enabled;
    this.updateBuildingVisibility();
    this.map.easeTo({pitch: enabled ? 52 : 0, duration: 450});
  }

  point(position) {
    const wrapped = position.wrap();
    const lng = Number(wrapped.lng.toFixed(7));
    const lat = Math.max(-this.config.maxLatitude, Math.min(this.config.maxLatitude, Number(wrapped.lat.toFixed(7))));
    return {lat, lng: lng === 180 ? -180 : lng};
  }

  getCenter() { return this.map.getCenter(); }

  getZoom() { return this.map.getZoom(); }

  focus() { this.map.getCanvas().focus({preventScroll: true}); }

  setView(position, zoom) {
    this.map.jumpTo({center: coordinates(position), zoom});
  }

  fitRoute(points) {
    const bounds = new LngLatBounds();
    for (const position of routeLine(points)) bounds.extend(position);
    this.map.fitBounds(bounds, {padding: 44, maxZoom: 17, duration: 0});
  }

  focusNode(position) {
    this.setView(position, Math.max(this.getZoom(), 15.5));
  }

  markHome(position) {
    if (!this.homeMarker) {
      const element = document.createElement("span");
      element.className = "home-pin";
      element.append(iconElement("home"));
      this.homeMarker = new Marker({element}).setLngLat(coordinates(position)).addTo(this.map);
    } else {
      this.homeMarker.setLngLat(coordinates(position));
    }
  }

  renderSaved(places, routes, selected, {onPin, drawing}) {
    this.hidePreview();
    this.drawing = drawing;
    for (const marker of this.markers) marker.remove();
    this.markers = places.map((record) => {
      const active = selected?.kind === "places" && selected.id === record.id;
      const element = pin(record, active);
      element.addEventListener("click", (event) => {
        event.stopPropagation();
        onPin(record);
      });
      const preview = () => {
        if (this.drawing || this.map.isMoving()) return;
        const rect = element.getBoundingClientRect();
        const bounds = this.element.getBoundingClientRect();
        this.showPreview(record, "places", {
          x: rect.left + rect.width / 2 - bounds.left,
          y: rect.top + rect.height / 2 - bounds.top,
          gap: rect.width / 2 + 11,
        }, element);
      };
      element.addEventListener("pointerenter", (event) => {
        if (event.pointerType !== "touch") preview();
      });
      element.addEventListener("focus", () => {
        if (element.matches(":focus-visible")) preview();
      });
      element.addEventListener("pointerleave", () => {
        if (this.previewPin === element && !element.matches(":focus-visible")) this.schedulePreviewHide();
      });
      element.addEventListener("blur", () => {
        if (this.previewPin === element) this.hidePreview();
      });
      element.classList.toggle("drawing", drawing === "places");
      return new Marker({element, anchor: "bottom"}).setLngLat(coordinates(record.position)).addTo(this.map);
    });
    this.routeRecords = new Map(routes.map((record) => [record.id, record]));
    this.routes = routes.flatMap((record) => {
      const path = routeLine(record.points);
      const active = selected?.kind === "routes" && selected.id === record.id;
      const props = {id: record.id, color: record.color};
      return [
        feature("LineString", path, {...props, width: active ? 6 : 4}),
        ...path.map((point, node) => feature("Point", point, {
          ...props, node, active: active && selected.node === node, linked: Boolean(record.points[node].place_id),
        })),
      ];
    });
    this.map.getSource(ROUTES)?.setData(features(this.routes));
  }

  draw(draft, onMove) {
    this.draftMarker?.remove();
    this.draftMarker = null;
    const points = draft?.kind === "routes" ? routeLine(draft.points) : [];
    const color = draft?.color;
    this.draftPoints = points.map((point, node) => feature("Point", point, {color, node, active: draft.node === node}));
    if (points.length > 1) this.draftPoints.push(feature("LineString", points, {color}));
    this.map.getSource(DRAFT)?.setData(features(this.draftPoints));
    if (draft?.kind === "places" && draft.position) {
      const element = pin(draft, true);
      element.addEventListener("click", (event) => event.stopPropagation());
      const marker = new Marker({element, anchor: "bottom", draggable: !draft.saving})
        .setLngLat(coordinates(draft.position)).addTo(this.map);
      marker.on("dragstart", () => this.focus());
      marker.on("dragend", () => onMove(this.point(marker.getLngLat())));
      this.draftMarker = marker;
    }
  }

  markSearch(position) {
    this.searchMarker?.remove();
    const element = document.createElement("span");
    element.className = "search-pin";
    this.searchMarker = new Marker({element}).setLngLat(coordinates(position)).addTo(this.map);
  }

  clearSearch() {
    this.searchMarker?.remove();
    this.searchMarker = null;
  }
}
