"""The few facts Settings needs from a GGUF file's header, read without
loading the model (stdlib only)."""
import os
import struct

# TUNABLES
MAX_KEYS = 200            # her facts come first; the long word lists follow
MAX_TEXT = 1 << 20        # a longer name or text means the file is damaged
MAX_WORDS = 20000         # list entries read in all, so a crafted file stays quick

_SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
_WHOLE = {2: "<H", 3: "<h", 4: "<I", 5: "<i", 10: "<Q", 11: "<q"}
_TEXT, _LIST = 8, 9
_cache: dict = {}


def _read(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("the file ends inside its header")
    return data


def _number(stream, form):
    return struct.unpack(form, _read(stream, struct.calcsize(form)))[0]


def _text(stream):
    size = _number(stream, "<Q")
    if size > MAX_TEXT:
        raise ValueError("a header text is too long")
    return _read(stream, size)


def _find_context_length(stream) -> int:
    if _read(stream, 4) != b"GGUF" or _number(stream, "<I") < 2:
        return 0
    _number(stream, "<Q")   # tensors
    words = 0
    for _ in range(min(_number(stream, "<Q"), MAX_KEYS)):
        key, kind = _text(stream), _number(stream, "<I")
        if key.startswith(b"tokenizer."):
            return 0
        if kind == _TEXT:
            _text(stream)
        elif kind == _LIST:
            inner, count = _number(stream, "<I"), _number(stream, "<Q")
            if inner in _SIZES:
                stream.seek(_SIZES[inner] * count, os.SEEK_CUR)
            elif inner == _TEXT and words + count <= MAX_WORDS:
                words += count
                for _ in range(count):
                    _text(stream)
            else:
                return 0
        elif kind not in _SIZES:
            return 0
        elif key.endswith(b".context_length") and key.count(b".") == 1 and kind in _WHOLE:
            return max(0, _number(stream, _WHOLE[kind]))
        else:
            _read(stream, _SIZES[kind])
    return 0


def context_length(path) -> int:
    """The largest context this model was made for, 0 when the file does not say."""
    try:
        meta = os.stat(path)
        key = (str(path), meta.st_mtime_ns, meta.st_size)
        value = _cache.get(key)
        if value is None:
            with open(path, "rb") as stream:
                try:
                    value = _find_context_length(stream)
                except (ValueError, struct.error, OverflowError):
                    value = 0
            _cache.clear()
            _cache[key] = value
        return value
    except (OSError, ValueError):
        return 0
