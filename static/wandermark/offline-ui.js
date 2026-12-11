import {iconElement} from "./icons.js";
import {initOfflineDownload} from "./offline-download.js";

const id = (name) => document.getElementById(name);
const endpoint = "/api/offline-maps/";
const selectedPackKey = "wandermark.offline-pack";
const labels = {queued: "排队中", running: "正在下载", ready: "已保存", error: "下载中断", paused: "等待续传"};

function button(icon, label, action) {
  const element = document.createElement("button");
  element.type = "button";
  element.className = "button button-small offline-action";
  element.append(iconElement(icon), label);
  element.addEventListener("click", action);
  return element;
}

export function initOfflineControls(map, request, toast) {
  if (!map) return;
  const dialog = id("offline-dialog");
  const list = id("offline-list");
  let timer;
  let generation = 0;

  function message(text) {
    id("offline-status").textContent = text;
    id("offline-status").hidden = !text;
  }

  function use(pack) {
    if (pack) localStorage.setItem(selectedPackKey, pack.id);
    else localStorage.removeItem(selectedPackKey);
    map.useOffline(pack ? {...pack, styleUrl: `${endpoint}${pack.id}/style/`} : null);
    id("offline-online").hidden = !pack;
  }

  function switchOnline() {
    use(null);
    if (dialog.open) dialog.close();
  }

  function render(items) {
    list.replaceChildren();
    if (!items.length) {
      const empty = document.createElement("li");
      empty.textContent = "还没有离线地图。";
      list.append(empty);
    }
    for (const pack of items) {
      const row = document.createElement("li");
      const heading = document.createElement("strong");
      heading.textContent = pack.name;
      const detail = document.createElement("small");
      detail.textContent = `${labels[pack.state]} · ${pack.done}/${pack.total} 张 · ${(pack.size / 1_000_000).toFixed(1)} MB`;
      row.append(heading, detail);
      if (pack.error) {
        const error = document.createElement("small");
        error.textContent = pack.error;
        row.append(error);
      }
      if (pack.state === "running" || pack.state === "queued") {
        const progress = document.createElement("progress");
        progress.max = Math.max(1, pack.total);
        progress.value = pack.done;
        progress.setAttribute("aria-label", `${pack.name}下载进度`);
        row.append(progress);
      }
      const actions = document.createElement("div");
      actions.className = "offline-actions";
      if (pack.state === "ready") {
        actions.append(button("play", "使用离线", () => { use(pack); dialog.close(); }));
        const archive = document.createElement("a");
        archive.className = "button button-small offline-action";
        archive.href = `${endpoint}${pack.id}/archive/`;
        archive.append(iconElement("download"), "保存 MBTiles");
        actions.append(archive);
      } else if (["paused", "error"].includes(pack.state)) {
        actions.append(button("refresh", "续传", async (event) => {
          const control = event.currentTarget;
          control.disabled = true;
          try {
            await request(`${endpoint}${pack.id}/resume/`, "POST");
            message("");
            refresh();
          } catch (error) {
            message(error.message);
            control.disabled = false;
          }
        }));
      }
      row.append(actions);
      list.append(row);
    }
  }

  async function refresh() {
    const current = ++generation;
    clearTimeout(timer);
    try {
      const {items} = await request(endpoint);
      if (current !== generation || !dialog.open) return;
      render(items);
      if (items.some((pack) => ["running", "queued"].includes(pack.state))) timer = setTimeout(refresh, 1400);
    } catch (error) {
      if (dialog.open && current === generation) message(error.message);
    }
  }

  id("offline-open").addEventListener("click", () => {
    message("");
    dialog.showModal();
    refresh();
  });
  dialog.addEventListener("close", () => {
    generation += 1;
    clearTimeout(timer);
  });
  id("offline-online").addEventListener("click", switchOnline);
  id("offline-leave").addEventListener("click", switchOnline);
  id("offline-return").addEventListener("click", () => map.fitOffline());
  initOfflineDownload(dialog, map, request, endpoint, {
    message,
    onDownload: () => {
      toast("已开始下载，可以继续使用地图");
      if (dialog.open) refresh();
    },
  });

  const remembered = localStorage.getItem(selectedPackKey);
  if (!remembered) {
    map.loadBasemap();
  } else {
    request(endpoint).then(({items}) => {
      use(items.find((pack) => pack.id === remembered && pack.state === "ready") || null);
    }).catch(() => map.loadBasemap());
  }
  return switchOnline;
}

