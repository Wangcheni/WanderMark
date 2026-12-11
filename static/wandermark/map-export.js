import {pinIcon} from "./icons.js";
import {mapPaper} from "./map-style.js";

const NS = "http://www.w3.org/2000/svg";

function element(type, attributes, text) {
  const node = document.createElementNS(NS, type);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (text) node.textContent = text;
  return node;
}

const families = '"Noto Sans CJK SC","PingFang SC","Microsoft YaHei",sans-serif';
const layerColors = {
  water: "#dbe8ea", waterway: "#c2d9df", landcover: "#f0e7ca", park: "#f3eccf",
  landuse: "#f5eedb", building: "#e8ddc8", transportation: "#e6ce97", boundary: "#c6b8a5",
};

function screenPoint(map, position) {
  const [longitude, latitude] = position;
  const lng = longitude + 360 * Math.round((map.getCenter().lng - longitude) / 360);
  return map.project([lng, latitude]);
}

function pathFor(map, line, close = false) {
  if (!line.length) return "";
  const coordinates = line.map((point) => {
    const {x, y} = screenPoint(map, point);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  return `M${coordinates.join("L")}${close ? "Z" : ""}`;
}

function geometryPath(map, geometry) {
  const {type, coordinates} = geometry;
  if (type === "LineString") return pathFor(map, coordinates);
  if (type === "MultiLineString") return coordinates.map((line) => pathFor(map, line)).join("");
  if (type === "Polygon") return coordinates.map((ring) => pathFor(map, ring, true)).join("");
  if (type === "MultiPolygon") return coordinates.flat().map((ring) => pathFor(map, ring, true)).join("");
  return "";
}

function paint(feature, property, fallback) {
  const color = feature.layer.paint?.[property];
  return typeof color === "string" && /^(#[\da-f]{3,8}|rgba?\([\d., %]+\)|hsla?\([\d., %]+\)|[a-z]+)$/i.test(color)
    ? color : fallback;
}

function addBasemap(map, group, bounds) {
  const style = map.getStyle();
  if (!style?.layers) return false;
  const layers = style.layers.filter((layer) => style.sources[layer.source]?.type === "vector" &&
    ["line", "fill", "symbol"].includes(layer.type));
  if (!layers.length) return false;
  const visible = map.queryRenderedFeatures(bounds, {layers: layers.map((layer) => layer.id)});
  const byLayer = new Map();
  for (const feature of visible) {
    const id = feature.layer.id;
    if (!byLayer.has(id)) byLayer.set(id, []);
    byLayer.get(id).push(feature);
  }
  const labels = new Set();
  for (const layer of layers) {
    for (const feature of byLayer.get(layer.id) ?? []) {
      const color = layerColors[feature.sourceLayer];
      if (layer.type === "fill" || layer.type === "line") {
        const d = geometryPath(map, feature.geometry);
        if (!d) continue;
        if (layer.type === "fill") {
          group.append(element("path", {d, fill: paint(feature, "fill-color", color || "#e9e5da"), "fill-rule": "evenodd"}));
        } else {
          const width = feature.layer.paint?.["line-width"];
          group.append(element("path", {
            d, fill: "none", stroke: paint(feature, "line-color", color || "#b9a88f"),
            "stroke-width": typeof width === "number" ? Math.max(.25, Math.min(width, 10)) : 1.5,
            "stroke-linecap": "round", "stroke-linejoin": "round",
          }));
        }
      } else {
        const p = feature.properties;
        const name = p["name:zh"] || p.name_zh || p.name || p["name:en"];
        if (!name || !["Point", "LineString"].includes(feature.geometry.type)) continue;
        const points = feature.geometry.coordinates;
        const {x, y} = screenPoint(map, feature.geometry.type === "Point" ? points : points[Math.floor(points.length / 2)]);
        const key = `${name}|${Math.round(x / 35)}|${Math.round(y / 20)}`;
        if (labels.has(key)) continue;
        labels.add(key);
        group.append(element("text", {
          x: x.toFixed(1), y: y.toFixed(1), fill: "#554b3b", stroke: "#fffdf6",
          "stroke-width": 2, "paint-order": "stroke", "text-anchor": "middle", "font-size": 10,
        }, name));
      }
    }
  }
  return visible.length > 0;
}

export function exportMapSvg(map, places, routes, {attribution}) {
  const width = map.getCanvas().clientWidth;
  const height = map.getCanvas().clientHeight;
  const svg = element("svg", {width, height, viewBox: `0 0 ${width} ${height}`, "font-family": families});
  svg.append(element("title", {}, "WanderMark 探索地图"));
  svg.append(element("rect", {width, height, fill: mapPaper}));
  const clip = element("clipPath", {id: "map-area"});
  clip.append(element("rect", {width, height}));
  svg.append(clip);
  const content = element("g", {"clip-path": "url(#map-area)"});
  svg.append(content);
  const hasBasemap = addBasemap(map, content, [[0, 0], [width, height]]);
  for (const route of routes) {
    const points = route.points.map(({lng, lat}) => [lng, lat]);
    content.append(element("path", {
      d: pathFor(map, points), fill: "none", stroke: route.color, "stroke-width": 4,
      "stroke-linecap": "round", "stroke-linejoin": "round",
    }));
    for (const [index, position] of points.entries()) {
      const {x, y} = screenPoint(map, position);
      if (x < 0 || y < 0 || x > width || y > height) continue;
      const node = element("circle", {cx: x, cy: y, r: 4, stroke: route.color, "stroke-width": 2, fill: "white"});
      node.append(element("title", {}, `${route.name} · 节点 ${index + 1}${route.points[index].note ? ` · ${route.points[index].note}` : ""}`));
      content.append(node);
      if (route.points[index].note) {
        content.append(element("text", {
          x: x + 7, y: y - 5, fill: "#49371f", stroke: "white", "stroke-width": 2,
          "paint-order": "stroke", "font-size": 10,
        }, route.points[index].note.replace(/\s+/g, " ").slice(0, 24)));
      }
    }
  }
  for (const place of places) {
    const {x, y} = screenPoint(map, [place.position.lng, place.position.lat]);
    if (x < 0 || y < 0 || x > width || y > height) continue;
    content.append(element("circle", {cx: x, cy: y, r: 10, fill: "white", stroke: "#d4b27b", "stroke-width": 1}));
    const glyph = element("g", {
      transform: `translate(${x - 7} ${y - 7}) scale(${14 / 24})`,
      fill: "none", stroke: "#855323", color: "#855323", "stroke-width": 1.8,
      "stroke-linejoin": "round", "stroke-linecap": "round",
    });
    const symbol = document.getElementById(`i-${pinIcon(place.icon, place.category)}`);
    for (const part of symbol.children) glyph.append(part.cloneNode(true));
    content.append(glyph);
    content.append(element("text", {
      x: x + 12, y: y + 4, fill: "#49371f", stroke: "white", "stroke-width": 2,
      "paint-order": "stroke", "font-size": 12,
    }, place.name));
  }
  svg.append(element("rect", {x: 0, y: height - 22, width, height: 22, fill: "#fffdf7", opacity: .95}));
  svg.append(element("text", {x: 8, y: height - 7, fill: "#554b3b", "font-size": 10}, `WanderMark · ${attribution}`));
  const xml = new XMLSerializer().serializeToString(svg);
  const url = URL.createObjectURL(new Blob([xml], {type: "image/svg+xml;charset=utf-8"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = `WanderMark-${new Date().toISOString().slice(0, 10)}.svg`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return hasBasemap;
}
