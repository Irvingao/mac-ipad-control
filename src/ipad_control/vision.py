"""Visual checks on the current USB image, exclusively in RAM."""

import base64
import ctypes as c
import math
from dataclasses import dataclass
from pathlib import Path
from statistics import median


class Shape(c.Structure):
    _fields_ = [
        (k, c.c_int64 if k == "light" else c.c_int)
        for k in "n x0 y0 x1 y1 light inside ring".split()
    ]


lib = None


def pixels():
    global lib
    if lib is not None:
        return lib
    candidate = c.CDLL(str(Path(__file__).with_name("pixels.dylib")))
    candidate.unpack_image.argtypes = [c.c_char_p, INT, PTR, INT, INT, INT]
    candidate.unpack_image.restype = INT
    candidate.mandarin.argtypes = [c.c_char_p, PTR, INT]
    candidate.mandarin.restype = INT
    candidate.changes.argtypes = [PTR, PTR, PTR, INT, INT, INT, c.POINTER(Shape), INT]
    candidate.changes.restype = INT
    candidate.fraction_changed.argtypes = [PTR, PTR, INT, INT, INT, INT, INT, INT, INT]
    candidate.fraction_changed.restype = c.c_double
    lib = candidate
    return lib


INT, PTR = c.c_int, c.c_void_p


@dataclass(frozen=True)
class Blob:
    x: float
    y: float
    w: int
    h: int
    count: int
    brightness: float
    fill: float
    circle: float

    @property
    def point(self):
        return self.x, self.y

    @property
    def cursor(self):
        return (
            22 <= self.w <= 40
            and 22 <= self.h <= 40
            and abs(self.w - self.h) <= 9
            and 0.34 < self.fill < 0.94
            and self.circle > 0.87
        )

    def brief(self):
        return (
            round(self.x),
            round(self.y),
            self.w,
            self.h,
            round(self.fill, 2),
            round(self.circle, 2),
            round(self.brightness),
        )


class Frame:
    def __init__(self, r, step=2):
        self.width, self.height = r["width"], r["height"]
        self.source_w, self.source_h = r["imageWidth"], r["imageHeight"]
        if (
            type(step) is not int
            or step != 2
            or not all(type(v) is int and 2 <= v <= 4096 for v in (self.source_w, self.source_h))
        ):
            raise ValueError("invalid image size")
        self.step = step
        self.w, self.h = self.source_w // step, self.source_h // step
        if not (1 <= self.w <= 2048 and 1 <= self.h <= 2048):
            raise ValueError("size")
        self.buf = c.create_string_buffer(self.w * self.h * 4)
        data = base64.b64decode(r["data"], validate=True)
        if len(data) > 4_000_000 or not pixels().unpack_image(
            data, len(data), self.buf, self.source_w, self.source_h, step
        ):
            raise ValueError("image")
        self.buf_view = memoryview(self.buf).cast("B")

    @property
    def size(self):
        return self.width, self.height

    @property
    def shape(self):
        return self.source_w, self.source_h, self.step

    def blobs(self, previous, other=None, threshold=12):
        if self.shape != previous.shape or (other and self.shape != other.shape):
            raise ValueError("rotation")
        box = (Shape * 80)()
        n = pixels().changes(
            previous.buf,
            self.buf,
            other.buf if other else None,
            self.w,
            self.h,
            threshold,
            box,
            len(box),
        )
        if n < 0:
            raise ValueError("analysis")
        result = []
        for q in box[:n]:
            w, h = q.x1 + 1 - q.x0, q.y1 + 1 - q.y0
            result.append(
                Blob(
                    (q.x0 + q.x1 + 1) * self.step / 2,
                    (q.y0 + q.y1 + 1) * self.step / 2,
                    w * self.step,
                    h * self.step,
                    q.n,
                    q.light / (3 * q.n),
                    q.n / (w * h),
                    q.inside / q.n,
                )
            )
        return result

    def changed(self, b, box=None, limit=30):
        if self.shape != b.shape:
            raise ValueError("rotation")
        x0, y0, x1, y1 = box or (0, 0, self.source_w, self.source_h)
        return pixels().fraction_changed(
            self.buf,
            b.buf,
            self.w,
            self.h,
            max(0, int(x0 / self.step)),
            max(0, int(y0 / self.step)),
            min(self.w, math.ceil(x1 / self.step)),
            min(self.h, math.ceil(y1 / self.step)),
            limit,
        )

    def colors(self, box, skip=1):
        x0, y0, x1, y1 = box
        v = self.buf_view
        for y in range(max(0, int(y0 / self.step)), min(self.h, int(y1 / self.step)), skip):
            for x in range(max(0, int(x0 / self.step)), min(self.w, int(x1 / self.step)), skip):
                k = (y * self.w + x) * 4
                yield v[k], v[k + 1], v[k + 2]

    def middle(self, box):
        return tuple(median(x) for x in zip(*self.colors(box, 2)))

    def green(self, box):
        return sum(1 for r, g, b in self.colors(box) if g > 111 and g - r > 55 and g - b > 23)


def offset(a, b, area):
    def idx(rows):
        x0, y0, x1, y1 = area
        d = {}
        for row in rows:
            if x0 < row["x"] < x1 and y0 < row["y"] < y1 and row.get("confidence", 1) > 0.25:
                s = row["text"].strip()
                if len(s) > 1:
                    d.setdefault(s, []).append((row["x"], row["y"]))
        return {s: p[0] for s, p in d.items() if len(p) == 1}

    aa, bb = idx(a), idx(b)
    shifts = sorted(
        bb[k][1] - aa[k][1] for k in aa.keys() & bb.keys() if abs(aa[k][0] - bb[k][0]) < 26
    )
    if not shifts:
        return 0, None
    # Ignore pinned labels if at least two distinct moving rows agree. A tie is not evidence.
    moving = [x for x in shifts if abs(x) >= 9]
    values = moving if len(moving) >= 2 else shifts
    clusters = []
    for v in values:
        if not clusters or v - clusters[-1][0] > 6:
            clusters.append([])
        clusters[-1].append(v)
    clusters.sort(key=len, reverse=True)
    if len(clusters) > 1 and len(clusters[0]) == len(clusters[1]):
        return 0, None
    return len(clusters[0]), round(median(clusters[0]))
