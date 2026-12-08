"""Remove author-supplied foreground colors while preserving editorial HTML."""
import html
import re
from html.parser import HTMLParser


# Recognize declarations at CSS boundaries, never within comments, strings or URLs.
_CSS_TOKENS = re.compile(r'''/\*[\s\S]*?(?:\*/|$)|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\\(?:[0-9a-fA-F]{1,6}\s?|.)|[(){};\[\]]''')
_COLOR_PROPERTY = re.compile(r"^\s*(?:-webkit-text-fill-color|color)\s*:", re.I)
_ATTRIBUTE = re.compile(r'''(\s+)([^\s/=>]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?''')
_TAG_NAME = re.compile(r"<[^\s/>]+")
_CSS_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})\s?|(.))", re.S)
_PALETTE = r"(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-(?:50|[1-9]00|950)"
_TEXT_UTILITY = re.compile(r"(?:^|:)!?text-(?:" + _PALETTE + r"|white|black|transparent|current|inherit|"
                           r"\[(?:[a-zA-Z]+|(?:#|(?:rgb|rgba|hsl|hsla|hwb|oklch|oklab|lab|lch|color|var)\(|color:)[^\]]+)\])(?:/[^\s]+)?!?$")


def _property_name(raw):
    name = re.sub(r"/\*[\s\S]*?\*/", "", raw)
    def unescape(match):
        if not match[1]:
            return match[2]
        code = int(match[1], 16)
        return chr(code) if 0 < code <= 0x10ffff else "\ufffd"
    return _CSS_ESCAPE.sub(unescape, name)


def strip_css_colors(css):
    chunks = []
    start = depth = 0
    for match in _CSS_TOKENS.finditer(css):
        token = match[0]
        if token in ("(", "["):
            depth += 1
        elif token in (")", "]"):
            depth = max(0, depth - 1)
        elif not depth and token in (";", "{", "}"):
            segment = css[start:match.start()]
            if token == "{" or not _COLOR_PROPERTY.match(_property_name(segment)):
                chunks.append(segment + token)
            elif token == "}":
                chunks.append("}")
            start = match.end()
    tail = css[start:]
    if not _COLOR_PROPERTY.match(_property_name(tail)):
        chunks.append(tail)
    return "".join(chunks)


def _without_color_utilities(value):
    if not any(_TEXT_UTILITY.search(item) for item in value.split()):
        return value
    return " ".join(item for item in value.split() if not _TEXT_UTILITY.search(item))


class _EditorialMarkup(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.lines = [0] + [m.end() for m in re.finditer("\n", source)]
        self.edits = []
        self.in_style = False
        self.graphic_depth = 0

    def source_offset(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag, attrs):
        if tag in ("svg", "math"):
            self.graphic_depth += 1
        if self.graphic_depth:
            return
        self.in_style = tag == "style"
        if not any(k in ("color", "style", "class", "text", "link", "alink", "vlink") for k, _ in attrs):
            return
        raw = self.get_starttag_text()
        pos = self.source_offset()
        for attr in _ATTRIBUTE.finditer(raw, _TAG_NAME.match(raw).end()):
            key = attr[2].lower()
            if (tag == "font" and key == "color") or (tag == "body" and key in ("text", "link", "alink", "vlink")):
                self.edits.append((pos + attr.start(), pos + attr.end(), ""))
                continue
            if key not in ("style", "class"):
                continue
            group = next((i for i in (3, 4, 5) if attr[i] is not None), None)
            if group is None:
                continue
            value = html.unescape(attr[group])
            clean = strip_css_colors(value) if key == "style" else _without_color_utilities(value)
            if clean != value:
                if clean.strip(" \t\r\n;"):
                    escaped = html.escape(clean, quote=True)
                    replacement = f'"{escaped}"' if group == 5 else escaped
                    self.edits.append((pos + attr.start(group), pos + attr.end(group), replacement))
                else:
                    self.edits.append((pos + attr.start(), pos + attr.end(), ""))

    def handle_endtag(self, tag):
        if tag in ("svg", "math") and self.graphic_depth:
            self.graphic_depth -= 1
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            clean = strip_css_colors(data)
            if clean != data:
                start = self.source_offset()
                self.edits.append((start, start + len(data), clean))


def strip_html_colors(value):
    if "<" not in value or not re.search(r"\b(?:style|class|color|body|font)\b", value, re.I):
        return value
    parser = _EditorialMarkup(value)
    parser.feed(value)
    parser.close()
    if not parser.edits:
        return value
    start = 0
    result = []
    for left, right, replacement in parser.edits:
        result.extend((value[start:left], replacement))
        start = right
    return "".join(result) + value[start:]


# Only public editorial fields. Provenance, URLs, audit logs and original imports are outside this set.
EDITORIAL_FIELDS = frozenset({
    "modules", "content", "description", "excerpt", "facts", "bio", "history", "intro_html", "extra_sections",
    "season_data", "stages", "metadata", "extra", "questions", "options", "text", "notes",
    "default_modules", "blocks",
})
_REFERENCES = {
    "url", "href", "src", "slug", "full_path", "source", "sources", "source_url", "import_source",
    "raw", "raw_html", "source_html", "snapshot", "audit", "provenance", "editorial_notes",
    "old_value", "proposed_value", "final_value",
}


def clean_values(value):
    if isinstance(value, str):
        return strip_html_colors(value)
    if isinstance(value, list):
        return [clean_values(item) for item in value]
    if isinstance(value, dict):
        return {k: v if k in _REFERENCES else clean_values(v) for k, v in value.items()}
    return value


def clean_editorial_fields(document):
    return {k: clean_values(v) if k in EDITORIAL_FIELDS else v for k, v in document.items()}
