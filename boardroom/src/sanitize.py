"""Sanitize inline-edit HTML before it lands in inline_edits.content.

Browser paste (Word/Teams/Outlook) carries source formatting - style attrs,
span/font wrappers, data-teams markers - that renders over the page CSS.
Server-side allowlist so a client-side bug or a bypassed paste handler can
never store style back into the DB. Stdlib only (no bleach dependency).
"""

import html
from html.parser import HTMLParser

_ALLOWED_TAGS = {"b", "i", "ul", "li", "br", "p"}
_VOID_TAGS = {"br"}
_DROP_CONTENT_TAGS = {"script", "style"}


class _InlineSanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.stack = []
        self._drop_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in _DROP_CONTENT_TAGS:
            self._drop_depth += 1
            return
        if self._drop_depth:
            return
        if tag in _ALLOWED_TAGS:
            self.out.append(f"<{tag}>")
            if tag not in _VOID_TAGS:
                self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag in _DROP_CONTENT_TAGS or self._drop_depth:
            return
        if tag in _ALLOWED_TAGS:
            self.out.append(f"<{tag}></{tag}>" if tag not in _VOID_TAGS else f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in _DROP_CONTENT_TAGS:
            if self._drop_depth:
                self._drop_depth -= 1
            return
        if self._drop_depth:
            return
        if tag in _ALLOWED_TAGS and tag not in _VOID_TAGS and tag in self.stack:
            while self.stack:
                t = self.stack.pop()
                self.out.append(f"</{t}>")
                if t == tag:
                    break

    def handle_data(self, data):
        if self._drop_depth:
            return
        self.out.append(html.escape(data, quote=False))

    def close(self):
        super().close()
        while self.stack:
            self.out.append(f"</{self.stack.pop()}>")


def sanitize_inline_html(raw: str) -> str:
    """Strip everything except b/i/ul/li/br/p, with no attributes on any of them.
    Non-whitelisted tags (span, div, font, a, table...) are unwrapped: dropped,
    inner text kept. script/style content is dropped entirely."""
    parser = _InlineSanitizer()
    parser.feed(raw)
    parser.close()
    return "".join(parser.out)
