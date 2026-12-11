import re

from .markdown import JOURNAL_IMAGE_URL, journal
from .models import Place


INLINE_MARKDOWN = re.compile(r"([\\`*_~\[\]<>|#&])")
IMAGE_DESTINATION = re.compile(rf"(\]\(\s*<?)({JOURNAL_IMAGE_URL.pattern})(?=[>\s)])")


def inline_text(value):
    return INLINE_MARKDOWN.sub(r"\\\1", " ".join(value.split()))


def note_body(source, level, image_url):
    lines = source.replace("\r\n", "\n").replace("\r", "\n").strip("\n").split("\n")
    tokens = journal.parse("\n".join(lines))

    def replace_image(match):
        return match[1] + image_url(match[2])

    # Work backwards so that converting a two-line heading preserves earlier source ranges.
    for index in reversed(range(len(tokens))):
        token = tokens[index]
        if token.map is None:
            continue
        start, end = token.map
        if token.type == "inline" and any(child.type == "image" for child in (token.children or [])):
            lines[start:end] = [IMAGE_DESTINATION.sub(replace_image, line) for line in lines[start:end]]
        if token.type == "fence" and token.level == 0:
            marker = token.markup[0]
            closing = re.fullmatch(rf" {{0,3}}{re.escape(marker)}{{{len(token.markup)},}}[ \t]*", lines[end - 1])
            if end == start + 1 or not closing:
                lines.insert(end, token.markup)
        if token.type == "heading_open" and token.level == 0:
            marker = "#" * min(6, int(token.tag[1:]) + level - 1)
            title = " ".join(line.strip() for line in tokens[index + 1].content.splitlines())
            # The inline token may already have rewritten local image destinations.
            lines[start:end] = [f"{marker} {IMAGE_DESTINATION.sub(replace_image, title)}"]
    return "\n".join(lines) if any(line.strip() for line in lines) else "暂无笔记。"


def record_markdown(record, places, image_url, level=1):
    heading = "#" * level
    is_place = isinstance(record, Place)
    kind = f"地点 · {record.get_category_display()}" if is_place else "路线"
    parts = [f"{heading} {inline_text(record.name)}", "", f"- 日期：{record.date}", f"- 类型：{kind}"]
    if record.tags:
        parts.append("- 标签：" + "、".join(inline_text(tag) for tag in record.tags))
    if is_place:
        parts.extend([
            f"- 坐标：{record.latitude:.6f}, {record.longitude:.6f}（{record.coordinate_system}）",
            "", f"{heading}# 笔记", "", note_body(record.markdown, level + 2, image_url),
        ])
    else:
        parts.extend([
            f"- 节点：{len(record.points)}（{record.coordinate_system}）",
            "", f"{heading}# 路线节点", "",
        ])
        for index, node in enumerate(record.points, 1):
            place = places.get(node.get("place_id"))
            name = f" · {inline_text(place)}" if place else ""
            note = f" · {inline_text(node['note'])}" if node.get("note") else ""
            parts.append(f"{index}. {node['lat']:.6f}, {node['lng']:.6f}{name}{note}")
    return "\n".join(parts)
