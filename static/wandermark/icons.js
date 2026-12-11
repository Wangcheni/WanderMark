const NS = "http://www.w3.org/2000/svg";
const CATEGORY_ICONS = {shop: "shop", park: "park", attraction: "view", other: "pin"};

export function pinIcon(icon, category) {
  const name = icon === "auto" || !icon ? CATEGORY_ICONS[category] : icon;
  return document.getElementById(`i-${name}`) ? name : "pin";
}

export function iconElement(name) {
  const icon = document.createElementNS(NS, "svg");
  icon.setAttribute("class", "icon");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(NS, "use");
  use.setAttribute("href", `#i-${name}`);
  icon.append(use);
  return icon;
}

export function setIconControl(element, name, label) {
  element.classList.add("icon-button");
  element.dataset.tip = label;
  element.setAttribute("aria-label", label);
  element.replaceChildren(iconElement(name));
}

export function appendTags(element, tags = []) {
  element.replaceChildren();
  for (const tag of tags) {
    const chip = document.createElement("span");
    chip.textContent = tag;
    element.append(chip);
  }
  element.hidden = !tags.length;
}
