import re
from urllib.parse import urlsplit

from markdown_it import MarkdownIt
from markdown_it.common.utils import escapeHtml

JOURNAL_IMAGE_URL = re.compile(r"/media/journal/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}/")

class JournalMarkdown(MarkdownIt):
    def validateLink(self, url):
        if JOURNAL_IMAGE_URL.fullmatch(url):
            return True
        try:
            parts = urlsplit(url)
            return parts.scheme.lower() in {"http", "https"} and bool(parts.hostname) and super().validateLink(url)
        except ValueError:
            return False


def render_image(renderer, tokens, index, options, env):
    token = tokens[index]
    source = token.attrGet("src") or ""
    if not JOURNAL_IMAGE_URL.fullmatch(source):
        return escapeHtml(renderer.renderInlineAsText(token.children or [], options, env))
    if image_url := env.get("journal_image_url"):
        token.attrSet("src", image_url(source))
    token.attrSet("loading", "lazy")
    return renderer.image(tokens, index, options, env)


journal = JournalMarkdown("js-default", {"typographer": False})
journal.add_render_rule("image", render_image)
MAX_MARKDOWN_LENGTH = 50_000
