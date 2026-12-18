"""Tiny parser for Valve's text KeyValues format (libraryfolders.vdf, appmanifest_*.acf)."""


class KV(dict):
    """dict with case-insensitive get (Valve files mix 'path'/'Path', 'installdir'/'InstallDir')."""

    def iget(self, key, default=None):
        k = key.lower()
        for kk, v in self.items():
            if kk.lower() == k:
                return v
        return default


def _tokens(text):
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif c == "/" and text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j + 1
        elif c in "{}":
            yield c
            i += 1
        elif c == '"':
            i += 1
            buf = []
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    buf.append({"n": "\n", "t": "\t", "\\": "\\", '"': '"'}.get(nxt, "\\" + nxt))
                    i += 2
                else:
                    buf.append(text[i])
                    i += 1
            i += 1
            yield ("s", "".join(buf))
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in '{}"':
                j += 1
            yield ("s", text[i:j])
            i = j


def loads(text):
    if text.startswith("\ufeff"):
        text = text[1:]
    stack = [KV()]
    key = None
    for t in _tokens(text):
        if t == "{":
            child = KV()
            if key is not None:
                stack[-1][key] = child
            stack.append(child)
            key = None
        elif t == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        else:
            if key is None:
                key = t[1]
            else:
                stack[-1][key] = t[1]
                key = None
    return stack[0]


def load_file(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return loads(f.read())
    except OSError:
        return KV()
