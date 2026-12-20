"""Lossless application codec for CLI checkpoints. Keep LangGraph's original typed serializer."""

import zlib


class PackedCheckpoints:
    tag = "mediplan.msgpack.zlib.v1"
    ceiling = 64 * 1024 * 1024

    def __init__(self, base):
        self.base = base

    @classmethod
    def pack(cls, item):
        kind, raw = item
        if kind == "msgpack" and 4096 <= len(raw) <= cls.ceiling:
            compressed = zlib.compress(raw, level=1)
            if len(compressed) + 64 < len(raw):
                return cls.tag, compressed
        return item

    @classmethod
    def unpack(cls, item):
        kind, raw = item
        if kind != cls.tag:
            return item
        stream = zlib.decompressobj()
        try:
            data = stream.decompress(raw, cls.ceiling + 1)
        except zlib.error as exc:
            raise ValueError("Damaged compressed checkpoint") from exc
        if not stream.eof or stream.unused_data or len(data) > cls.ceiling:
            raise ValueError("Invalid compressed checkpoint size or end marker")
        return "msgpack", data

    def dumps_typed(self, value):
        return self.pack(self.base.dumps_typed(value))

    def loads_typed(self, item):
        return self.base.loads_typed(self.unpack(item))
