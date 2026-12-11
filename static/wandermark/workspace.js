import {WorkspaceMap} from "./map.js?v=9";
import {appendTags, iconElement, pinIcon, setIconControl} from "./icons.js";
import {initOfflineControls} from "./offline-ui.js?v=9";

const byId = (id) => document.getElementById(id);
const config = JSON.parse(byId("map-config").textContent);
const lists = {
  places: {items: [], status: "loading", version: 0},
  routes: {items: [], status: "loading", version: 0},
};
const tabs = [...document.querySelectorAll("[data-kind]")];
const pinOptions = [...document.querySelectorAll("#icon-picker [data-pin-icon]")];
const mapElement = byId("map");
let initialView = {position: {lat: config.center[0], lng: config.center[1]}, zoom: config.zoom};
let map;
let tab = "places";
let selected = null;
let draft = null;
let toastTimer;
let foundPlace = null;
let searchVersion = 0;
let switchOnline;
const swatches = [...document.querySelectorAll("[data-color]")];

class ApiError extends Error {
  constructor(message, status, fields) {
    super(message);
    this.status = status;
    this.fields = fields;
  }
}

async function request(path, method = "GET", data) {
  const options = {method, headers: {"Accept": "application/json"}};
  if (method !== "GET") {
    const csrf = document.cookie.split("; ").find((cookie) => cookie.startsWith("csrftoken="));
    options.headers["X-CSRFToken"] = csrf?.substring("csrftoken=".length) ?? "";
  }
  if (data instanceof FormData) {
    options.body = data;
  } else if (data !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new ApiError("连接失败，请重试。");
  }
  if (response.status === 204) return null;
  const payload = response.headers.get("Content-Type")?.includes("application/json")
    ? await response.json()
    : null;
  if (!response.ok) {
    throw new ApiError(payload?.message ?? "请求失败，请重试。", response.status, payload?.fields);
  }
  return payload;
}

const endpoint = (kind, id) => `/api/${kind}/${id === undefined ? "" : `${id}/`}`;

function assignText(element, value) {
  element.textContent = value;
  element.hidden = !value;
}

function showError(element, error) {
  element.replaceChildren();
  element.hidden = !error;
  if (!error) return;
  for (const message of [error.message, ...Object.values(error.fields ?? {})]) {
    const paragraph = document.createElement("p");
    paragraph.textContent = message;
    element.append(paragraph);
  }
  if ([401, 403].includes(error.status)) {
    const link = document.createElement("a");
    link.href = "/login/";
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = "在新标签页打开登录";
    element.append(link);
  }
}

function toast(message) {
  assignText(byId("toast"), message);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => assignText(byId("toast"), ""), 2800);
}

function screen(active) {
  const open = Boolean(active);
  byId("sidebar").hidden = !open;
  byId("sidebar").parentElement.classList.toggle("has-panel", open);
  byId("toggle-records").setAttribute("aria-expanded", String(open));
  for (const id of ["records", "detail", "editor"]) {
    const element = byId(id);
    const entering = id === active && element.hidden;
    element.hidden = id !== active;
    if (entering) element.scrollTop = 0;
  }
  refreshControls();
}

function refreshControls() {
  byId("add-place").disabled = !map || Boolean(draft || selected?.deleting);
  byId("add-route").disabled = !map || Boolean(draft || selected?.deleting);
  byId("reset-view").disabled = !map;
  byId("save-view").disabled = !map;
  for (const id of ["map-flat", "map-3d"]) byId(id).disabled = !map;
  byId("mark-search-position").disabled = !map || Boolean(draft || selected?.deleting);
  byId("offline-open").disabled = !map;
  byId("export-map").disabled = !map;
  byId("toggle-records").disabled = Boolean(draft || selected?.deleting);
  byId("close-panel").disabled = Boolean(draft?.saving || draft?.uploading || selected?.deleting);
  const closeLabel = draft ? "取消编辑并关闭" : "关闭记录面板";
  byId("close-panel").setAttribute("aria-label", closeLabel);
  byId("close-panel").dataset.tip = closeLabel;
}

function setTab(kind) {
  tab = kind;
  for (const button of tabs) {
    button.setAttribute("aria-pressed", String(tab === button.dataset.kind));
  }
  renderList();
}

function recordLabel(kind, record) {
  return kind === "places" ? config.categories[record.category] : "路线";
}

function renderList() {
  const list = byId("record-list");
  const message = byId("list-message");
  const collection = lists[tab];
  const empty = tab === "places" ? "还没有地点。点击「添加图钉」，标记一个去过的地方。" : "还没有路线。点击「绘制路线」，记录走过的路。";
  const status = {loading: "正在读取记录…", error: collection.message, ready: empty};
  assignText(message, collection.items.length ? (collection.status === "error" ? status.error : "") : status[collection.status]);
  byId("retry-records").hidden = collection.status !== "error";
  list.replaceChildren();
  for (const record of collection.items) {
    const row = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    const icon = document.createElement("span");
    icon.className = "record-icon";
    icon.setAttribute("aria-hidden", "true");
    if (tab === "routes") icon.style.color = record.color;
    icon.append(iconElement(tab === "routes" ? "route" : pinIcon(record.icon, record.category)));
    const text = document.createElement("span");
    const name = document.createElement("strong");
    name.textContent = record.name;
    const info = document.createElement("small");
    info.textContent = `${recordLabel(tab, record)} · ${record.date}`;
    text.append(name, info);
    const kind = tab;
    button.append(icon, text, iconElement("chevron"));
    button.addEventListener("click", () => openDetail(kind, record.id));
    row.append(button);
    list.append(row);
  }
}

async function loadCollection(kind) {
  const collection = lists[kind];
  const version = ++collection.version;
  collection.status = "loading";
  renderList();
  try {
    const {items} = await request(endpoint(kind));
    if (version !== collection.version) return;
    collection.items = items;
    collection.status = "ready";
  } catch (error) {
    if (version !== collection.version) return;
    collection.status = "error";
    collection.message = error.message;
  }
  renderList();
  renderLayers();
  if (kind === "places") {
    if (draft?.kind === "routes") renderEditNodes();
    if (selected?.kind === "routes" && selected.record) renderDetailNodes();
  }
}

function storeRecord(kind, id, record) {
  const collection = lists[kind];
  collection.items = collection.items.filter((item) => item.id !== id);
  if (record) collection.items.push(record);
  collection.items.sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id);
  if (collection.status !== "ready") loadCollection(kind);
  renderList();
}

function renderLayers() {
  if (!map) return;
  const places = lists.places.items.filter((record) => draft?.kind !== "places" || draft.id !== record.id);
  const routes = lists.routes.items.filter((record) => draft?.kind !== "routes" || draft.id !== record.id);
  map.renderSaved(places, routes, selected, {
    onPin: (record) => {
      if (draft?.kind === "routes") {
        map.focus();
        appendRoutePoint({...record.position, place_id: record.id});
      } else {
        openDetail("places", record.id, false);
      }
    },
    drawing: draft?.kind,
  });
}

function focusOn(kind, record) {
  if (!map || !record) return;
  if (kind === "places") map.setView(record.position, Math.max(map.getZoom(), 15));
  else map.fitRoute(record.points);
}

function setupMap() {
  try {
    map = new WorkspaceMap(mapElement, config, {
      onClick: (position, hit) => {
        if (draft) {
          map.focus();
          if (hit?.draft && draft.kind === "routes") pickDraftNode(Number(hit.node));
          else addPoint(position);
        } else if (hit?.id != null) {
          const node = hit.node == null ? null : Number(hit.node);
          if (selected?.kind === "routes" && selected.id === Number(hit.id) && selected.record && node != null) {
            selectDetailNode(node);
          } else {
            openDetail("routes", Number(hit.id), false, node);
          }
        }
      },
      onStatus: showMapStatus,
      onOfflineCoverage: (pack, outside) => {
        const label = byId("offline-label");
        const text = pack ? (outside ? `超出「${pack.name}」的离线范围` : `离线 · ${pack.name}`) : "";
        if (text !== label.textContent) assignText(label, text);
        byId("offline-current").hidden = !pack;
        byId("offline-current").classList.toggle("is-outside", outside);
      },
    });
    map.markHome(initialView.position);
    switchOnline = initOfflineControls(map, request, toast);
  } catch {
    showMapStatus("当前浏览器无法绘制地图，记录仍可查看。");
  }
}

function showMapStatus(message, retry = false) {
  assignText(byId("tile-message-text"), message);
  byId("tile-message").hidden = !message;
  byId("retry-tiles").hidden = !retry;
}

function showRecords() {
  selected = null;
  renderLayers();
  screen("records");
  tabs.find((button) => button.dataset.kind === tab)?.focus();
}

function closePanel() {
  if (byId("close-panel").disabled) return;
  draft = null;
  selected = null;
  renderDraft();
  renderLayers();
  screen();
  byId("toggle-records").focus();
}

function showDetail(record) {
  selected.record = record;
  byId("detail-data").hidden = false;
  byId("detail-loading").hidden = true;
  byId("edit-record").disabled = false;
  byId("delete-record").disabled = false;
  assignText(byId("detail-type"), recordLabel(selected.kind, record));
  assignText(byId("detail-title"), record.name);
  assignText(byId("detail-date"), record.date);
  appendTags(byId("detail-tags"), record.tags);
  const journal = byId("detail-journal");
  if (selected.kind === "places" && record.html.trim()) {
    journal.innerHTML = record.html;
  } else {
    journal.textContent = selected.kind === "places" ? "还没有探索日志。" : `${record.points.length} 个路线点`;
  }
  byId("detail-nodes").hidden = selected.kind !== "routes";
  if (selected.kind === "routes") renderDetailNodes();
  byId("detail-title").focus();
}

async function openDetail(kind, id, fit = true, node = null) {
  if (draft || selected?.deleting) return;
  const current = {kind, id, node};
  selected = current;
  setTab(kind);
  screen("detail");
  byId("detail-data").hidden = true;
  byId("retry-detail").hidden = true;
  showError(byId("detail-error"), null);
  assignText(byId("detail-loading"), "正在读取记录…");
  renderLayers();
  if (fit) focusOn(kind, lists[kind].items.find((item) => item.id === id));
  try {
    const record = await request(endpoint(kind, id));
    if (selected === current) showDetail(record);
  } catch (error) {
    if (selected !== current) return;
    byId("detail-loading").hidden = true;
    showError(byId("detail-error"), error);
    byId("retry-detail").hidden = false;
    if (error.status === 404) storeRecord(kind, id, null);
    renderLayers();
  }
}

function localDate() {
  const now = new Date();
  const twoDigits = (value) => String(value).padStart(2, "0");
  return `${now.getFullYear()}-${twoDigits(now.getMonth() + 1)}-${twoDigits(now.getDate())}`;
}

function closePreview() {
  byId("journal-preview").hidden = true;
  byId("preview-markdown").setAttribute("aria-expanded", "false");
}

function startEditor(kind, record, result) {
  if (draft || selected?.deleting || (!map && !record)) return;
  const isPlace = kind === "places";
  draft = {
    kind,
    id: record?.id,
    position: record?.position ?? result?.position ?? null,
    points: record?.points?.map((point) => ({...point})) ?? [],
    node: record?.points?.length ? selected?.node ?? 0 : null,
    icon: record?.icon ?? "auto",
    category: record?.category ?? "other",
    color: record?.color ?? config.defaultRouteColor,
    moves: [],
    saving: false,
    uploading: false,
  };
  byId("editor-title").textContent = record
    ? (isPlace ? "编辑地点" : "编辑路线")
    : (isPlace ? "添加图钉" : "绘制路线");
  byId("record-name").value = (record?.name ?? result?.name ?? "").slice(0, 120);
  byId("record-tags").value = (record?.tags ?? []).join("，");
  byId("record-date").value = record?.date ?? localDate();
  byId("record-category").value = draft.category;
  byId("icon-picker").open = false;
  updateIconPicker();
  byId("record-color").value = draft.color;
  byId("insert-image").disabled = false;
  setIconControl(byId("insert-image"), "image", "插入图片");
  byId("record-markdown").value = record?.markdown ?? "";
  byId("category-field").hidden = !isPlace;
  byId("icon-field").hidden = !isPlace;
  byId("color-field").hidden = isPlace;
  byId("journal-field").hidden = !isPlace;
  byId("edit-nodes").hidden = isPlace;
  byId("editor-fields").disabled = false;
  byId("preview-markdown").disabled = false;
  byId("cancel-editor").disabled = false;
  closePreview();
  showError(byId("editor-error"), null);
  setTab(kind);
  screen("editor");
  renderLayers();
  renderDraft();
  if (record) byId("editor-title").focus();
  else map?.focus();
}

function renderDraft() {
  refreshControls();
  mapElement.classList.toggle("is-drawing", Boolean(draft && !draft.saving));
  byId("map-draft").hidden = !map || !draft;
  map?.draw(draft, movePin);
  if (!draft) return;
  const isPlace = draft.kind === "places";
  const canSave = isPlace
    ? Boolean(draft.position)
    : draft.points.some((point) => point.lat !== draft.points[0].lat || point.lng !== draft.points[0].lng);
  byId("save-record").disabled = !canSave || draft.saving || draft.uploading;
  byId("undo-point").hidden = false;
  byId("clear-points").hidden = isPlace;
  byId("undo-point").disabled = draft.saving || !(draft.moves.length || draft.points.length);
  byId("clear-points").disabled = draft.saving || !draft.points.length;
  byId("add-center").disabled = draft.saving;
  if (isPlace) {
    assignText(byId("map-draft-text"), draft.position ? "可拖动图钉微调 · Ctrl+Z 撤销" : "拖动地图浏览，单击选择图钉位置。");
  } else {
    assignText(byId("map-draft-text"), `已选 ${draft.points.length} 个点 · Ctrl+Z 撤销`);
    for (const button of swatches) button.setAttribute("aria-pressed", String(button.dataset.color === draft.color));
    renderEditNodes();
  }
}

function movePin(position) {
  if (!draft || draft.saving) return;
  const previous = draft.position;
  if (previous?.lat === position.lat && previous.lng === position.lng) return;
  const current = draft;
  draft.moves.push(() => { current.position = previous; });
  draft.position = position;
  renderDraft();
}

function addPoint(position) {
  if (!draft || draft.saving) return;
  const point = map.point(position);
  if (draft.kind === "places") {
    movePin(point);
  } else appendRoutePoint(point);
}

function appendRoutePoint(point) {
  if (!draft || draft.saving) return;
  if (draft.points.length >= config.maxRoutePoints) {
    toast(`每条路线最多可以有 ${config.maxRoutePoints} 个点。`);
    return;
  }
  const current = draft;
  current.points.push(point);
  current.node = current.points.length - 1;
  current.moves.push(() => current.points.pop());
  renderDraft();
}

function renderNodeList(list, points, active, choose) {
  list.replaceChildren();
  const placeNames = new Map(lists.places.items.map((place) => [place.id, place.name]));
  points.forEach((point, index) => {
    const row = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-pressed", String(index === active));
    const title = document.createElement("strong");
    title.textContent = `节点 ${index + 1}${points.length > 1 && index === 0 ? " · 起点" : index === points.length - 1 && points.length > 1 ? " · 终点" : ""}`;
    const details = document.createElement("small");
    details.textContent = [placeNames.get(point.place_id), point.note].filter(Boolean).join(" · ");
    button.append(title, details);
    button.addEventListener("click", () => choose(index));
    row.append(button);
    list.append(row);
  });
}

function selectDetailNode(index, focus = false) {
  selected.node = index;
  renderDetailNodes();
  renderLayers();
  if (focus) map?.focusNode(selected.record.points[index]);
}

function renderDetailNodes() {
  renderNodeList(byId("detail-node-list"), selected.record.points, selected.node, (index) => selectDetailNode(index, true));
}

function renderEditNodes() {
  const node = draft.points[draft.node];
  byId("node-fields").hidden = !node;
  renderNodeList(byId("edit-node-list"), draft.points, draft.node, (index) => pickDraftNode(index, true));
  if (!node) return;
  const link = byId("node-link");
  link.replaceChildren(new Option("无关联", ""));
  for (const place of lists.places.items) link.add(new Option(place.name, place.id));
  link.value = node.place_id ?? "";
  byId("node-note").value = node.note ?? "";
}

function pickDraftNode(index, focus = false) {
  if (!draft.points[index]) return;
  draft.node = index;
  renderDraft();
  if (focus) map?.focusNode(draft.points[index]);
}

function linkDraftNode(id) {
  if (!draft?.points[draft.node]) return;
  const index = draft.node;
  const current = draft;
  const previous = current.points[index];
  const next = {...previous};
  const place = lists.places.items.find((record) => record.id === Number(id));
  if (place) Object.assign(next, place.position, {place_id: place.id});
  else delete next.place_id;
  current.moves.push(() => { current.points[index] = previous; });
  current.points[index] = next;
  renderDraft();
}

function undoPoint() {
  if (!draft || byId("undo-point").disabled) return;
  const previous = draft.moves.pop();
  if (previous) previous();
  else if (draft.kind === "routes") draft.points.pop();
  if (draft.kind === "routes" && !draft.points[draft.node]) draft.node = draft.points.length ? draft.points.length - 1 : null;
  renderDraft();
}

function clearRoute() {
  const current = draft;
  const previous = current.points;
  current.moves.push(() => { current.points = previous; });
  current.points = [];
  current.node = null;
  renderDraft();
}

function finishEditor() {
  draft = null;
  renderDraft();
  renderLayers();
  if (selected?.record) {
    screen("detail");
    showDetail(selected.record);
  } else {
    closePanel();
  }
}

async function saveRecord(event) {
  event.preventDefault();
  if (!draft || draft.saving || byId("save-record").disabled) return;
  const current = draft;
  const data = {
    name: byId("record-name").value,
    date: byId("record-date").value,
    tags: [...new Set(byId("record-tags").value.split(/[,，、]/).map((tag) => tag.trim()).filter(Boolean))],
    coordinate_system: config.coordinateSystem,
  };
  if (current.kind === "places") {
    data.position = current.position;
    data.category = byId("record-category").value;
    data.icon = current.icon;
    data.markdown = byId("record-markdown").value;
  } else {
    data.points = current.points;
    data.color = current.color;
  }
  current.saving = true;
  byId("editor-fields").disabled = true;
  byId("cancel-editor").disabled = true;
  setIconControl(byId("save-record"), "save", "正在保存");
  showError(byId("editor-error"), null);
  renderDraft();
  try {
    const record = await request(endpoint(current.kind, current.id), current.id ? "PUT" : "POST", data);
    storeRecord(current.kind, record.id, record);
    if (current.kind === "places" && current.id) loadCollection("routes");
    selected = {kind: current.kind, id: record.id, record};
    finishEditor();
    toast("已保存");
  } catch (error) {
    showError(byId("editor-error"), error);
  } finally {
    current.saving = false;
    byId("editor-fields").disabled = false;
    byId("cancel-editor").disabled = false;
    setIconControl(byId("save-record"), "save", "保存");
    renderDraft();
  }
}

async function insertImage(file) {
  if (!file || !draft || draft.saving || draft.uploading) return;
  const current = draft;
  const button = byId("insert-image");
  const editor = byId("record-markdown");
  const form = new FormData();
  form.append("image", file);
  current.uploading = true;
  button.disabled = true;
  setIconControl(button, "image", "正在插入图片");
  showError(byId("editor-error"), null);
  renderDraft();
  try {
    const result = await request("/api/markdown/images/", "POST", form);
    if (draft !== current) return;
    const alt = file.name.replace(/\.[^.]+$/, "").replace(/[\[\]\\\r\n]/g, " ").slice(0, 80) || "探索照片";
    const markdown = `\n\n![${alt}](${result.url})\n\n`;
    if (editor.value.length + markdown.length - (editor.selectionEnd - editor.selectionStart) > editor.maxLength) {
      throw new ApiError("日志已达到长度上限，请腾出空间后插入图片。");
    }
    editor.setRangeText(markdown, editor.selectionStart, editor.selectionEnd, "end");
    closePreview();
    editor.focus();
  } catch (error) {
    if (draft === current) showError(byId("editor-error"), error);
  } finally {
    current.uploading = false;
    if (draft === current) {
      button.disabled = false;
      setIconControl(button, "image", "插入图片");
      renderDraft();
    }
  }
}

async function previewJournal() {
  if (!draft || draft.saving) return;
  const button = byId("preview-markdown");
  const preview = byId("journal-preview");
  const text = byId("record-markdown").value;
  const current = draft;
  if (!preview.hidden) {
    closePreview();
    return;
  }
  button.disabled = true;
  showError(byId("editor-error"), null);
  try {
    const data = await request("/api/markdown/preview/", "POST", {markdown: text});
    if (draft !== current || byId("record-markdown").value !== text) return;
    preview.innerHTML = data.html;
    if (!data.html.trim()) preview.textContent = "还没有可预览的内容。";
    preview.hidden = false;
    button.setAttribute("aria-expanded", "true");
  } catch (error) {
    if (draft === current) showError(byId("editor-error"), error);
  } finally {
    if (draft === current) button.disabled = false;
  }
}

async function deleteRecord() {
  const selection = selected;
  if (!selection?.record || selection.deleting) return;
  selection.deleting = true;
  refreshControls();
  byId("back-to-records").disabled = true;
  byId("edit-record").disabled = true;
  byId("delete-record").disabled = true;
  showError(byId("detail-error"), null);
  try {
    await request(endpoint(selection.kind, selection.id), "DELETE");
    storeRecord(selection.kind, selection.id, null);
    if (selection.kind === "places") loadCollection("routes");
    showRecords();
    toast("已删除");
  } catch (error) {
    if (error.status === 404) {
      storeRecord(selection.kind, selection.id, null);
      showRecords();
      toast("记录已不存在");
    } else {
      showError(byId("detail-error"), error);
    }
  } finally {
    selection.deleting = false;
    byId("back-to-records").disabled = false;
    byId("edit-record").disabled = false;
    byId("delete-record").disabled = false;
    refreshControls();
  }
}

function searchPanel(open) {
  byId("search-results").hidden = !open;
  byId("search-input").setAttribute("aria-expanded", String(open));
}

function clearSearchPosition() {
  foundPlace = null;
  map?.clearSearch();
  byId("map-result").hidden = true;
}

function selectSearchResult(result) {
  searchPanel(false);
  if (map && !map.offlineCovers(result.position)) {
    switchOnline();
    toast("结果位于当前离线区域外，已切换在线地图。");
  }
  if (result.id && !draft) {
    clearSearchPosition();
    openDetail("places", result.id);
    return;
  }
  if (!map) return;
  foundPlace = result;
  map.setView(result.position, 15.5);
  map.markSearch(result.position);
  assignText(byId("map-result-name"), result.name);
  byId("map-result").hidden = false;
  refreshControls();
}

async function searchPlaces(event) {
  event.preventDefault();
  const query = byId("search-input").value.trim();
  if (!query) return;
  const version = ++searchVersion;
  const list = byId("search-list");
  const status = byId("search-status");
  list.replaceChildren();
  assignText(status, "正在搜索…");
  searchPanel(true);
  try {
    const scope = byId("search-scope").value;
    const params = new URLSearchParams({q: query, scope});
    if (map) {
      const center = map.point(map.getCenter());
      params.set("lat", center.lat);
      params.set("lng", center.lng);
    }
    const result = await request(`/api/search/?${params}`);
    if (version !== searchVersion) return;
    const messages = {
      ready: result.items.length ? "" : scope === "nearby" ? "附近没有结果。可移动地图或切到「全部地区」。" : "没有找到地点，可以加上城市、区名或道路再试。",
      busy: "搜索太快，请稍后再试。",
      unavailable: result.items.length ? "在线搜索暂时不可用。下方是本机可用结果。" : "在线搜索暂时不可用，请稍后再试。",
      disabled: result.items.length ? "" : scope === "saved" ? "没有找到匹配的个人地点。" : "没有找到匹配的地点，当前未启用在线搜索。",
    };
    assignText(status, messages[result.onlineStatus]);
    for (const item of result.items) {
      const row = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      const name = document.createElement("strong");
      name.textContent = item.name;
      const details = document.createElement("small");
      details.textContent = item.subtitle;
      button.append(name, details);
      button.addEventListener("click", () => selectSearchResult(item));
      row.append(button);
      list.append(row);
    }
  } catch (error) {
    if (version === searchVersion) assignText(status, error.message);
  }
}

async function saveCurrentView() {
  const button = byId("save-view");
  button.disabled = true;
  try {
    const view = await request("/api/map-view/", "PUT", {
      position: map.point(map.getCenter()),
      zoom: map.getZoom(),
    });
    initialView = {position: {lat: view.center[0], lng: view.center[1]}, zoom: view.zoom};
    map.markHome(initialView.position);
    toast("已保存当前地图中心和缩放");
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
  }
}

function set3D(enabled) {
  map.set3D(enabled);
  byId("map-flat").setAttribute("aria-pressed", String(!enabled));
  byId("map-3d").setAttribute("aria-pressed", String(enabled));
}

function setColor(color) {
  draft.color = color;
  byId("record-color").value = color;
  renderDraft();
}

function updateIconPicker() {
  setIconControl(byId("icon-picker-toggle"), pinIcon(draft.icon, draft.category), `图钉样式 · ${config.icons[draft.icon]}`);
  for (const button of pinOptions) {
    button.setAttribute("aria-pressed", String(button.dataset.pinIcon === draft.icon));
  }
}

for (const button of tabs) button.addEventListener("click", () => setTab(button.dataset.kind));
for (const button of swatches) {
  button.style.setProperty("--swatch", button.dataset.color);
  button.dataset.tip = button.getAttribute("aria-label");
  button.addEventListener("click", () => setColor(button.dataset.color));
}
for (const button of pinOptions) {
  button.addEventListener("click", () => {
    if (!draft) return;
    draft.icon = button.dataset.pinIcon;
    updateIconPicker();
    byId("icon-picker").open = false;
    byId("icon-picker-toggle").focus();
    renderDraft();
  });
}
byId("record-category").addEventListener("change", (event) => {
  if (!draft) return;
  draft.category = event.target.value;
  updateIconPicker();
  renderDraft();
});
byId("record-color").addEventListener("input", (event) => setColor(event.target.value));
byId("toggle-records").addEventListener("click", () => {
  if (byId("sidebar").hidden) showRecords();
  else closePanel();
});
byId("close-panel").addEventListener("click", closePanel);
byId("retry-records").addEventListener("click", () => loadCollection(tab));
byId("back-to-records").addEventListener("click", showRecords);
byId("retry-detail").addEventListener("click", () => openDetail(selected.kind, selected.id));
byId("add-place").addEventListener("click", () => startEditor("places"));
byId("add-route").addEventListener("click", () => startEditor("routes"));
byId("edit-record").addEventListener("click", () => startEditor(selected.kind, selected.record));
byId("cancel-editor").addEventListener("click", finishEditor);
byId("record-form").addEventListener("submit", saveRecord);
byId("reset-view").addEventListener("click", () => map.setView(initialView.position, initialView.zoom));
byId("save-view").addEventListener("click", saveCurrentView);
byId("map-flat").addEventListener("click", () => set3D(false));
byId("map-3d").addEventListener("click", () => set3D(true));
byId("retry-tiles").addEventListener("click", () => map.loadBasemap());
byId("add-center").addEventListener("click", () => addPoint(map.getCenter()));
byId("undo-point").addEventListener("click", undoPoint);
byId("clear-points").addEventListener("click", clearRoute);
byId("node-link").addEventListener("change", (event) => linkDraftNode(event.target.value));
byId("node-note").addEventListener("input", (event) => {
  if (draft?.points[draft.node]) draft.points[draft.node].note = event.target.value;
});
byId("node-note").addEventListener("change", () => { if (draft?.kind === "routes") renderEditNodes(); });
byId("export-map").addEventListener("click", () => {
  const complete = map.exportSvg(lists.places.items, lists.routes.items);
  toast(complete ? "已导出当前视野的 SVG" : "已导出探索记录 SVG，当前没有可用的矢量底图");
});
byId("search-form").addEventListener("submit", searchPlaces);
byId("search-scope").addEventListener("change", (event) => {
  const control = byId("search-scope-control");
  control.dataset.tip = `搜索范围 · ${event.target.selectedOptions[0].textContent}`;
  const icons = {nearby: "target", all: "globe", saved: "pin"};
  control.querySelector("svg").replaceWith(iconElement(icons[event.target.value]));
});
byId("close-search").addEventListener("click", () => {
  searchPanel(false);
  byId("search-input").focus();
});
byId("mark-search-position").addEventListener("click", () => {
  const result = foundPlace;
  if (!result) return;
  clearSearchPosition();
  startEditor("places", null, result);
});
byId("clear-search-position").addEventListener("click", clearSearchPosition);
document.addEventListener("pointerdown", (event) => {
  if (!byId("search-area").contains(event.target)) searchPanel(false);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !document.querySelector("dialog[open]")) {
    if (!byId("search-results").hidden) searchPanel(false);
    else if (!draft && !byId("sidebar").hidden) closePanel();
    else map?.hidePreview();
  }
  if (!draft || event.target.closest?.("input, textarea, select, [contenteditable=true]")) return;
  if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === "z") {
    event.preventDefault();
    undoPoint();
  }
  if (event.key === "Enter" && event.target.matches?.(".maplibregl-canvas")) {
    event.preventDefault();
    addPoint(map.getCenter());
  }
});
byId("preview-markdown").addEventListener("click", previewJournal);
byId("record-markdown").addEventListener("input", closePreview);
byId("insert-image").addEventListener("click", () => byId("journal-image-file").click());
byId("journal-image-file").addEventListener("change", (event) => {
  insertImage(event.target.files[0]);
  event.target.value = "";
});
byId("record-markdown").addEventListener("paste", (event) => {
  const image = [...(event.clipboardData?.files ?? [])].find((file) => file.type.startsWith("image/"));
  if (image) {
    event.preventDefault();
    insertImage(image);
  }
});
byId("delete-record").addEventListener("click", () => {
  byId("delete-prompt").textContent = `要删除「${selected.record.name}」吗？`;
  const dialog = byId("delete-dialog");
  dialog.returnValue = "cancel";
  dialog.showModal();
});
byId("delete-dialog").addEventListener("close", (event) => {
  if (event.target.returnValue === "delete") deleteRecord();
});

setupMap();
refreshControls();
loadCollection("places");
loadCollection("routes");
