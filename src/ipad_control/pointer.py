"""Position by relative HID pulses, measure USB feedback, click once via upstream report 3."""

import math
import time
from dataclasses import dataclass

from .tablet import Stop, require
from .vision import offset

# Empirical iPadOS pointer acceleration curve. This predicts the next probe only.
GAIN = (
    (0, 0),
    (9, 7),
    (24, 16),
    (38, 23),
    (58, 30),
    (80, 37),
    (103, 43),
    (127, 49),
    (151, 56),
    (182, 64),
    (208, 70),
    (246, 79),
    (288, 89),
)


def length(dx, dy):
    return math.hypot(dx, dy)


def dist(a, b):
    return math.dist(a, b)


def pulse(delta):
    dx, dy = delta
    v = length(dx, dy)
    if v == 0:
        return 0, 0
    a = GAIN[-1][1]
    for (x1, y1), (x2, y2) in zip(GAIN, GAIN[1:]):
        if v <= x2:
            a = y1 + (y2 - y1) * (v - x1) / (x2 - x1)
            break
    return round(dx * a / v), round(dy * a / v)


def direction(delta, vec):
    d = length(*delta) * length(*vec)
    return (delta[0] * vec[0] + delta[1] * vec[1]) / d if d else -1


def bound_region(size, center, dx, dy):
    x, y = center
    return max(0, x - dx), max(0, y - dy), min(size[0], x + dx), min(size[1], y + dy)


def guard_scene(old, new, goal=None):
    require(
        old.size == new.size and old.changed(new, limit=34) < 0.088,
        "页面已切换或出现较大变化，请重新看屏。",
    )
    if goal:
        require(
            old.changed(new, bound_region(old.size, goal, 125, 87), limit=42) < 0.39,
            "目标附近的内容已经变化，请重新定位。",
        )


def candidates(after, before, also=None):
    shapes = after.blobs(before, also, threshold=11)
    balls = [b for b in shapes if b.cursor]
    if not balls:
        balls = [b for b in after.blobs(before, also, threshold=6) if b.cursor]
    return balls, shapes


def vec(a, b):
    return (a[0] - b[0], a[1] - b[1])


def is_beam(b):
    return 5 <= b.w <= 14 and 30 <= b.h <= 50 and b.fill > 0.46 and abs(b.brightness) > 14


def looks_added(frame, b):
    # A round pointer has a gray translucent fill, usually lighter in dark mode.
    sample = frame.middle(bound_region(frame.size, b.point, 7, 7))
    return bool(sample) and (27 < sum(sample) / 3 < 225) and max(sample) - min(sample) < 72


def infer_motion(delta, older, newer, known=None):
    """Check the direction and the image. Never treat the gain curve as a click location."""
    balls, shapes = candidates(newer, older)
    moving = balls + [q for q in shapes if is_beam(q)]
    if known is not None:
        howfar = next((px for px, u in GAIN if u >= length(*delta)), 280)
        estimates = []
        for b in moving:
            step = vec(b.point, known)
            gain = length(*step)
            if not max(10, howfar * 0.42) <= gain <= howfar * 1.55 + 14:
                continue
            if direction(step, delta) < 0.88:
                continue
            if not looks_added(newer, b) and not is_beam(b):
                continue
            estimates.append((abs(gain - howfar) + howfar * 2 * (1 - direction(step, delta)), b))
        if estimates:
            estimates.sort(key=lambda item: item[0])
            if len(estimates) == 1 or estimates[1][0] - estimates[0][0] > 16:
                return estimates[0][1]
    else:
        # Acquire a position from both ends of a measured, directed motion.
        pairs = []
        for a in moving:
            for b in moving:
                if a == b:
                    continue
                step = vec(b.point, a.point)
                if (
                    direction(step, delta) > 0.94
                    and 34 <= length(*step) <= 180
                    and (looks_added(newer, b) or is_beam(b))
                ):
                    pairs.append(b)
        unique = set(pairs)
        if len(unique) == 1:
            return next(iter(unique))
    return None


@dataclass
class Landing:
    point: tuple
    proof: str
    frame: object

    def result(self):
        return {"pointer": [round(a) for a in self.point], "evidence": self.proof}


class Tracker:
    def __init__(self, device, baseline, trace=None):
        self.device = device
        self.start = baseline
        self.current = baseline
        self.trace = trace
        self.here = None
        self.verified = None
        self.locked_goal = None
        self.held = False

    def observe(self, delta):
        self.device.relative(*delta)
        time.sleep(0.32)
        f = self.device.image()
        guard_scene(self.start, f)
        if self.trace:
            self.trace(delta, self.current, f)
        return f

    def locate(self, goal, icon=False):
        # A new tablet session has no reliable absolute pointer coordinates.
        xdir = 1 if goal[0] < self.start.width * 0.55 else -1
        ydir = -1 if goal[1] > self.start.height * 0.45 else 1
        regular = [
            (0, ydir * 72),
            (-xdir * 40, 0),
            (0, -ydir * 67),
            (xdir * 39, 0),
            (0, -ydir * 52),
            (-xdir * 41, 0),
        ]
        # Widget magnetism makes a row of icons a poor place to acquire the round pointer.
        # Use a shorter vertical probe followed by two horizontal sweeps across a gap.
        home = [
            (0, -56),
            (-41, 0),
            (41, 0),
            (0, 44),
            (36, -28),
            (42, 0),
            (-40, -29),
            (0, -45),
            (38, 0),
        ]
        for delta in home if icon else regular:
            old = self.current
            self.current = self.observe(delta)
            p = infer_motion(delta, old, self.current)
            if p:
                self.here = p.point
                return
        raise Stop("未能从 USB 画面确认指针。只移动了光标，没有点击或滚动。")

    def seek(self, goal, tolerance=10, widget=None, icon=False):
        x, y = goal
        require(
            4 <= x < self.start.width - 4 and 4 <= y < self.start.height - 4,
            "目标超出可定位的画面区域。",
        )
        self.locate(goal, icon)
        misses = 0
        for _ in range(16):
            old = self.current
            origin = self.here
            step = vec(goal, origin)
            distance = length(*step)
            # End on an isolated, visible change. Small adjustments create crescent-shaped differences.
            dock = icon and goal[1] > old.height - 158
            preflight = (widget is not None or dock) and (
                origin[1] > goal[1] - 85 or abs(origin[0] - goal[0]) > 69
            )
            away = distance < 46 or (distance < 109 and widget is not None)
            if preflight:
                gap = 153 if dock else 206
                delta = pulse((goal[0] - origin[0], goal[1] - gap - origin[1]))
                if delta == (0, 0):
                    delta = (0, -36)
            elif away:
                sign = 1 if goal[0] < old.width / 2 else -1
                delta = (sign * 54, (-19 if goal[1] > old.height / 2 else 19))
            else:
                delta = pulse(step)
            new = self.observe(delta)
            self.current = new
            result = infer_motion(delta, old, new, origin)
            if not away and not preflight and distance <= 380:
                self.approach = old
                # A snapped tab can replace the small circular pointer with a highlighted button.
                if widget and widget(old, new, goal):
                    self.verified = Landing(goal, "validated-tab-hover", new)
                    return self.verified
                if icon and self.icon_hover(old, new, goal, distance):
                    self.verified = Landing(goal, "measured-icon-hover", new)
                    return self.verified
                if result and dist(result.point, goal) <= tolerance:
                    self.verified = Landing(
                        result.point,
                        "measured-cursor" if result.cursor else "measured-text-cursor",
                        new,
                    )
                    return self.verified
            if result:
                self.here = result.point
                continue
            # If an iPadOS hover snaps to a widget, never click the predicted point.
            misses += 1
            if misses > 3:
                break
            self.locate(goal, icon)
        raise Stop("未确认光标落在目标内。本次只移动了指针，没有点击或滚动。")

    @staticmethod
    def icon_hover(old, new, goal, distance):
        # The iPad Dock and Home Screen replace the round cursor by a zoom of the icon.
        # Only accept a new centered square change after a substantial observed approach.
        if not 104 <= distance <= 260:
            return False
        box = bound_region(old.size, goal, 57, 57)
        if old.changed(new, box, limit=13) < 0.14:
            return False
        for b in new.blobs(old, threshold=10):
            if (
                abs(b.x - goal[0]) <= 13
                and abs(b.y - goal[1]) <= 15
                and 91 <= b.w <= 156
                and 94 <= b.h <= 166
                and abs(b.w - b.h) < 26
                and 0.18 < b.fill < 0.92
            ):
                return True
        return False

    def hold(self, goal, tolerance=10, widget=None, icon=False):
        self.held = False
        self.verified = None
        landing = self.seek(goal, tolerance, widget, icon)
        if landing.proof == "measured-icon-hover":
            time.sleep(0.18)
            landing = Landing(landing.point, landing.proof, self.device.image())
            require(
                self.icon_hover(self.approach, landing.frame, goal, 160),
                "没有持续检测到目标图标的悬停效果。",
            )
        # Probe the exact coordinates with the same report family as a click, button up.
        # This checks for mode changes before the irreversible down/up pair.
        self.device.at(*goal)
        time.sleep(0.31)
        last = self.device.image()
        self.safe(landing.frame, last, goal)
        if landing.proof == "measured-icon-hover":
            require(self.icon_hover(self.approach, last, goal, 160), "目标图标已变化。")
        self.current = last
        self.verified = Landing(landing.point, landing.proof, last)
        self.locked_goal = tuple(goal)
        self.held = True
        return self.verified

    def safe(self, earlier, now, goal):
        guard_scene(self.start, now, goal)
        area = (
            bound_region(now.size, goal, 48, 32)
            if self.verified and self.verified.proof == "validated-tab-hover"
            else bound_region(now.size, goal, 62, 52)
        )
        require(
            earlier.changed(now, area, limit=28) < 0.036 and earlier.changed(now, limit=32) < 0.036,
            "定位后指针或页面已改变，停止操作。",
        )

    def initial_target_unchanged(self, goal):
        return (
            self.start.changed(self.approach, bound_region(self.start.size, goal, 68, 45), limit=28)
            < 0.115
        )

    def verify_last(self, goal):
        require(
            self.held and self.verified and tuple(goal) == self.locked_goal,
            "未验证该目标，不能提交。",
        )
        self.held = False
        if self.verified.proof != "validated-tab-hover":
            require(self.initial_target_unchanged(goal), "目标区域在移动过程中发生变化。")
        last = self.device.image()
        self.safe(self.verified.frame, last, goal)
        self.device.check()
        return last

    def click(self, goal):
        self.verify_last(goal)
        self.device.at(*goal, click=True)
        time.sleep(1.18)
        after = self.device.image()
        change = self.verified.frame.changed(after, limit=28)
        return {
            **self.verified.result(),
            "clicked": True,
            "count": 1,
            "changed_fraction": round(change, 4),
            "feedback": "画面已变化，请按界面确认结果。"
            if change > 0.004
            else "已提交单击，画面变化很小，不要自动重试。",
        }

    def scroll(self, goal, direction, steps, area):
        before = self.device.ocr(area)
        self.verify_last(goal)
        self.device.wheel(direction, steps)
        time.sleep(1.24)
        after = self.device.ocr(area)
        matches, px = offset(before, after, area)
        # Keep names and captured content out of the action result.
        moved = matches >= 2 and px is not None and abs(px) >= 9
        right_way = bool(moved and ((direction == "down") == (px < 0)))
        return {
            **self.verified.result(),
            "wheel_sent": True,
            "matches": matches,
            "content_delta_y": px if matches >= 2 else None,
            "movement_confirmed": moved,
            "direction_confirmed": right_way,
            "feedback": "已确认滚动方向。"
            if right_way
            else (
                "实际方向与请求相反，请核对自然滚动设置。"
                if moved
                else "未测到稳定的位移，可能已到边界或可匹配的行太少。"
            ),
        }
