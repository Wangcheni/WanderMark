const id = (name) => document.getElementById(name);

export function initOfflineDownload(dialog, map, request, endpoint, {message, onDownload}) {
  const query = id("offline-region-query");
  const results = id("offline-regions");
  const status = id("offline-region-status");
  const form = id("offline-form");
  const name = id("offline-name");
  const zoom = id("offline-zoom");
  const submit = id("offline-download");
  let selection;
  let version = 0;
  let timer;
  let searching = false;
  let pending;

  function searchStatus(text) {
    status.textContent = text;
    status.hidden = !text;
  }

  function select(area) {
    selection = area;
    form.hidden = !area;
    if (!area) return;
    name.value = Array.from(area.name).slice(0, 80).join("");
    id("offline-selection").textContent = [area.name, area.subtitle].filter(Boolean).join(" · ");
    zoom.replaceChildren(...area.levels.map(({zoom, tiles}) =>
      new Option(tiles == null ? `${zoom} 级` : `${zoom} 级 · ${tiles.toLocaleString("zh-CN")} 张瓦片`, zoom)));
  }

  function render(items) {
    results.replaceChildren();
    for (const item of items) {
      const row = document.createElement("li");
      const choice = document.createElement("button");
      choice.type = "button";
      const title = document.createElement("strong");
      const displayName = item.radiusKm ? `${item.name}周边` : item.name;
      title.textContent = displayName;
      const description = document.createElement("small");
      const scope = item.radiusKm ? `中心点周围约 ${item.radiusKm} 公里` : "区域外接矩形";
      const detail = item.levels[0] ? `最高 ${item.levels[0].zoom} 级` : "单包范围过大";
      description.textContent = [item.subtitle, scope, detail].filter(Boolean).join(" · ");
      choice.append(title, description);
      choice.disabled = !item.levels.length;
      choice.addEventListener("click", () => {
        select({...item, name: displayName});
        for (const option of results.querySelectorAll("button")) {
          option.setAttribute("aria-pressed", String(option === choice));
        }
        submit.focus();
      });
      choice.setAttribute("aria-pressed", "false");
      row.append(choice);
      results.append(row);
    }
  }

  async function search(text, current, retry = true) {
    if (!dialog.open || current !== version) return;
    if (searching) {
      pending = {text, current, retry};
      return;
    }
    searching = true;
    searchStatus("正在查找区域…");
    const center = map.point(map.getCenter());
    const params = new URLSearchParams({q: text, lat: center.lat, lng: center.lng});
    try {
      const {items, onlineStatus} = await request(`${endpoint}regions/?${params}`);
      if (!dialog.open || current !== version) return;
      if (onlineStatus === "busy" && retry) {
        timer = setTimeout(() => search(text, current, false), 850);
        return;
      }
      render(items);
      const messages = {
        ready: items.length ? "" : "没有找到匹配的区域。试试加上城市名或缩短地名。",
        busy: "搜索服务正在处理上一条查询，请稍后重试。",
        unavailable: "区域搜索暂时不可用，仍可选择当前地图视野。",
        disabled: "当前未启用在线地区搜索，仍可选择当前地图视野。",
      };
      searchStatus(messages[onlineStatus]);
    } catch (error) {
      if (dialog.open && current === version) searchStatus(error.message);
    } finally {
      searching = false;
      if (pending) {
        const next = pending;
        pending = null;
        search(next.text, next.current, next.retry);
      }
    }
  }

  function queueSearch(immediate = false) {
    clearTimeout(timer);
    const current = ++version;
    const text = query.value.trim();
    select(null);
    results.replaceChildren();
    searchStatus("");
    if (!text || (!immediate && Array.from(text).length < 2)) return;
    if (immediate) search(text, current);
    else timer = setTimeout(() => search(text, current), 500);
  }

  query.addEventListener("input", (event) => {
    if (!event.isComposing) queueSearch();
  });
  query.addEventListener("compositionstart", () => {
    clearTimeout(timer);
    version += 1;
  });
  query.addEventListener("compositionend", () => queueSearch());
  id("offline-region-search").addEventListener("submit", (event) => {
    event.preventDefault();
    queueSearch(true);
  });
  id("offline-viewport").addEventListener("click", () => {
    clearTimeout(timer);
    version += 1;
    searchStatus("");
    for (const option of results.querySelectorAll("button")) option.setAttribute("aria-pressed", "false");
    const levels = [];
    for (let detail = map.config.offlineMaxZoom; detail >= map.config.offlineMinDownloadZoom; detail -= 1) {
      levels.push({zoom: detail});
    }
    select({name: "当前地图视野", bounds: map.getBounds(), levels});
    submit.focus();
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!selection || submit.disabled) return;
    const submitted = selection;
    const packName = name.value.trim();
    submit.disabled = true;
    message("");
    try {
      await request(endpoint, "POST", {
        name: packName, bounds: submitted.bounds, zoom: Number(zoom.value),
      });
      if (selection === submitted) select(null);
      if (dialog.open) searchStatus(`已开始下载「${packName}」。`);
      onDownload();
    } catch (error) {
      if (dialog.open) message(error.message);
    } finally {
      submit.disabled = false;
    }
  });
  dialog.addEventListener("close", () => {
    clearTimeout(timer);
    version += 1;
    query.value = "";
    select(null);
    results.replaceChildren();
    searchStatus("");
  });
}
