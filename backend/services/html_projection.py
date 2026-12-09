"""Parsed public rich HTML with structural tables and no executable attributes."""
from html import escape
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit

from services.html_text import safe_url


class SafeHTML(str):
    """Only produced by the allowlist parser below, never by document fields."""


_ALLOWED = set("p br div span ul ol li dl dt dd h2 h3 h4 h5 h6 blockquote pre code strong b em i u s sub sup a table caption colgroup col thead tbody tfoot tr th td img hr".split())
_DISCLOSURE = {"details", "summary"}
_VOID = {"br", "hr", "col", "img"}
_BLOCKED = {"script", "style", "iframe", "object", "embed", "svg", "math", "template", "form", "button", "input", "textarea", "select"}
TABLE_SCROLL_START = '<div class="hp-native-table" role="region" aria-label="Таблица" tabindex="0">'


def _link(value):
    safe = safe_url(value)
    if safe:
        return safe
    if isinstance(value, str) and (re.fullmatch(r"mailto:[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+", value)
                                  or re.fullmatch(r"tel:[+0-9() .-]+", value)):
        return value
    return None


def _video_link(attrs):
    safe = safe_url(dict(attrs).get("src"), fragment=False)
    if not safe:
        return None
    parts = urlsplit(safe)
    if parts.scheme != "https":
        return None
    if parts.hostname in {"youtube.com", "www.youtube.com", "www.youtube-nocookie.com"}:
        video = re.fullmatch(r"/embed/([\w-]{11})", parts.path, flags=re.ASCII)
        return f"https://www.youtube.com/watch?v={video[1]}" if video else None
    return safe if parts.hostname in {"vk.com", "vkvideo.ru"} and parts.path == "/video_ext.php" else None


class ProjectionParser(HTMLParser):
    def __init__(self, allow_disclosure):
        super().__init__(convert_charrefs=True)
        self.parts, self.open, self.blocked = [], [], []
        self.allowed = _ALLOWED | _DISCLOSURE if allow_disclosure else _ALLOWED

    def handle_starttag(self, tag, attrs):
        if tag in _BLOCKED:
            if tag == "iframe" and not self.blocked and (url := _video_link(attrs)):
                self.parts.append(f'<a href="{escape(url, quote=True)}">Смотреть видео</a>')
            if tag not in {"embed", "input"}: self.blocked.append(tag)
            return
        if self.blocked or tag not in self.allowed:
            return
        cleaned = []
        for key, value in attrs:
            if not isinstance(value, str): continue
            if key in {"id", "name"} and len(value) <= 256 and value and not any(c.isspace() or ord(c) < 32 for c in value):
                cleaned.append((key, value))
            elif key in {"title", "alt"}:
                cleaned.append((key, value))
            elif tag == "summary" and key == "aria-label":
                cleaned.append((key, value))
            elif tag == "a" and key == "href" and (url := _link(value)):
                cleaned.append((key, url))
            elif tag == "img" and key == "src" and (url := safe_url(value, fragment=False)):
                cleaned.append((key, url))
            elif tag in {"th", "td", "col", "colgroup"} and key in {"rowspan", "colspan", "span"} and value.isdigit() and 0 <= int(value) <= 10000:
                cleaned.append((key, str(int(value))))
            elif tag == "th" and key == "scope" and value in {"row", "col", "rowgroup", "colgroup"}:
                cleaned.append((key, value))
            elif tag == "ol" and key == "start" and re.fullmatch(r"-?\d{1,6}", value):
                cleaned.append((key, value))
        attributes = "".join(' ' + key + '="' + escape(value, quote=True) + '"' for key, value in cleaned)
        if tag == "table": self.parts.append(TABLE_SCROLL_START)
        self.parts.append("<" + tag + attributes + ">")
        if tag not in _VOID: self.open.append(tag)

    def handle_endtag(self, tag):
        if self.blocked:
            if tag in self.blocked:
                index = len(self.blocked) - 1 - self.blocked[::-1].index(tag)
                self.blocked = self.blocked[:index]
            return
        if tag in self.open:
            while self.open:
                current = self.open.pop()
                self._close(current)
                if current == tag: break

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in _VOID: self.handle_endtag(tag)

    def handle_data(self, data):
        if not self.blocked: self.parts.append(escape(data))

    def _close(self, tag):
        self.parts.append("</" + tag + ">")
        if tag == "table": self.parts.append("</div>")

    def finish(self):
        while self.open: self._close(self.open.pop())
        return SafeHTML("".join(self.parts))


def project_html(value, *, allow_disclosure=False):
    parser = ProjectionParser(allow_disclosure)
    parser.feed(value if isinstance(value, str) else "")
    parser.close()
    return parser.finish()
