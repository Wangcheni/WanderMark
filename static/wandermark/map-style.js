export const mapPaper = "#f9f5e8";

const land = {
  park: "#f3eccf", landcover: "#f0e7ca", landuse: "#f5eedb",
  water: "#dbe8ea", building: "#e8ddc8", aeroway: "#eee4d1",
};
const lines = {
  waterway: "#c2d9df", park: "#e3d6a9", boundary: "#c6b8a5", aeroway: "#d4c5ab",
};
const POI_ZOOM = {poi_r1: 12, poi_r7: 13, poi_r20: 14, "poi-label": 12};
const EXPLORATION_PLACES = [
  "shop", "clothing_store", "supermarket", "convenience", "bakery", "cafe", "restaurant", "fast_food",
  "bar", "pub", "marketplace", "park", "garden", "museum", "attraction", "viewpoint", "library",
];

function roadColor(id) {
  if (/rail/.test(id)) return "#b9ab9c";
  if (/casing/.test(id)) return /motorway|trunk|primary/.test(id) ? "#e0c58a" : "#ded1b7";
  if (/motorway|trunk|primary/.test(id)) return "#f5dfa6";
  if (/secondary|tertiary/.test(id)) return "#fff0c8";
  return "#fffefa";
}

export function paperBasemap(_previous, style) {
  const layers = style.layers.map((layer) => {
    const family = layer["source-layer"];
    const paint = {...layer.paint};
    if (layer.type === "background") paint["background-color"] = mapPaper;
    if (layer.type === "raster") {
      Object.assign(paint, {"raster-saturation": -.85, "raster-brightness-min": .24, "raster-contrast": -.12});
    }
    if (layer.type === "fill" && land[family]) {
      paint["fill-color"] = land[family];
      if (paint["fill-outline-color"]) paint["fill-outline-color"] = "#d8c9ab";
    }
    if (layer.type === "fill-extrusion" && family === "building") {
      paint["fill-extrusion-color"] = "#dacbb1";
    }
    if (layer.type === "line" && lines[family]) paint["line-color"] = lines[family];
    if (layer.type === "line" && family === "transportation") {
      // The offline style combines road classes in one layer.
      paint["line-color"] = layer.id === "road"
        ? ["match", ["get", "class"], ["motorway", "trunk", "primary"], "#f5dfa6", ["secondary", "tertiary"], "#fff0c8", "#fffefa"]
        : roadColor(layer.id);
    }
    if (layer.type === "symbol" && layer.layout?.["text-field"]) {
      paint["text-color"] = /water/.test(family) ? "#52737c" : "#554b3b";
      paint["text-halo-color"] = "#fffdf4";
      if (family === "transportation_name") paint["text-color"] = "#776c5d";
    }
    if (layer.type === "symbol" && family === "poi" && Object.hasOwn(POI_ZOOM, layer.id)) {
      const layout = {
        ...layer.layout,
        "text-field": ["coalesce", ["get", "name:zh"], ["get", "name:zh-CN"], ["get", "name"],
          ["get", "name:nonlatin"], ["get", "name:latin"], ""],
        "text-variable-anchor": ["top", "bottom", "right", "left"],
        "text-radial-offset": .45,
        "text-padding": 2,
        "text-size": ["interpolate", ["linear"], ["zoom"], 12, 11, 14, 12, 17, 13],
        "icon-optional": true,
        "symbol-sort-key": ["+", ["match", ["get", "class"], EXPLORATION_PLACES, 0, 1000],
          ["to-number", ["get", "rank"], 100]],
      };
      if (layout["icon-image"]) layout["icon-image"] = ["step", ["zoom"], "", 15, layout["icon-image"]];
      return {...layer, layout, minzoom: Math.min(layer.minzoom ?? 0, POI_ZOOM[layer.id]),
        paint: {...paint, "text-color": "#694321", "text-halo-width": 1.25}};
    }
    return {...layer, paint};
  });
  const streetIndex = layers.findLastIndex((layer) => layer.type === "symbol" && layer["source-layer"] === "transportation_name");
  if (streetIndex === -1) return {...style, layers};
  // MapLibre places symbols from higher layers first. Keep settlement labels above both.
  const before = layers.slice(0, streetIndex + 1);
  const promoted = before.filter((layer) => layer["source-layer"] === "poi" && Object.hasOwn(POI_ZOOM, layer.id));
  return {...style, layers: [...before.filter((layer) => !promoted.includes(layer)), ...promoted, ...layers.slice(streetIndex + 1)]};
}
