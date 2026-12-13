import math
import pygame
from OpenGL.GL import *
from OpenGL.GLU import *

# ---------------------------------------------------------------- theme
ACCENT = (0.25, 0.78, 1.0)
PANEL = (0.04, 0.07, 0.11, 0.72)
PANEL_BORDER = (1.0, 1.0, 1.0, 0.12)
GOOD = (0.3, 0.9, 0.45)
WARN = (1.0, 0.75, 0.2)
BAD = (1.0, 0.3, 0.3)
TEXT = (235, 240, 245)
TEXT_DIM = (150, 165, 180)
TEXT_ACCENT = (110, 210, 255)


# ---------------------------------------------------------------- 2D mode
def begin_2d(width, height):
    glMatrixMode(GL_PROJECTION)
    glPushMatrix()
    glLoadIdentity()
    gluOrtho2D(0, width, 0, height)
    glMatrixMode(GL_MODELVIEW)
    glPushMatrix()
    glLoadIdentity()
    glDisable(GL_DEPTH_TEST)
    glDisable(GL_LIGHTING)
    glDisable(GL_FOG)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)


def end_2d():
    glDisable(GL_BLEND)
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)
    glPopMatrix()
    glEnable(GL_DEPTH_TEST)
    glEnable(GL_LIGHTING)
    glEnable(GL_FOG)


def world_to_screen(x, y, z):
    """Project a world point with the current 3D matrices. Returns (sx, sy) or None if off-screen/behind."""
    model = glGetDoublev(GL_MODELVIEW_MATRIX)
    proj = glGetDoublev(GL_PROJECTION_MATRIX)
    view = glGetIntegerv(GL_VIEWPORT)
    sx, sy, sz = gluProject(x, y, z, model, proj, view)
    if sz >= 1.0 or sz < 0.0:
        return None
    return sx, sy


# ---------------------------------------------------------------- text
_fonts = {}
_text_cache = {}
_MAX_CACHE = 400


def _font(size, bold):
    key = (size, bold)
    if key not in _fonts:
        f = pygame.font.Font(None, size)
        f.set_bold(bold)
        _fonts[key] = f
    return _fonts[key]


def text_width(text, font_size=24, bold=False):
    return _font(font_size, bold).size(str(text))[0]


def _texture_for(text, font_size, color, bold):
    key = (text, font_size, color, bold)
    entry = _text_cache.get(key)
    if entry:
        return entry
    if len(_text_cache) > _MAX_CACHE:
        glDeleteTextures([e[0] for e in _text_cache.values()])
        _text_cache.clear()
    surf = _font(font_size, bold).render(text or ' ', True, color)
    data = pygame.image.tostring(surf.convert_alpha(), "RGBA", True)
    tex = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, tex)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, surf.get_width(), surf.get_height(), 0, GL_RGBA, GL_UNSIGNED_BYTE, data)
    entry = (tex, surf.get_width(), surf.get_height())
    _text_cache[key] = entry
    return entry


def lerp_angle(current, target, t):
    return current + ((target - current + 180) % 360 - 180) * t


def draw_text(x, y, text, font_size=24, color=TEXT, anchor='left', alpha=1.0, shadow=True, bold=False, valign='bottom'):
    """Draw text with its bottom-left (or bottom-center/right) corner at (x, y). Call between begin_2d/end_2d."""
    text = str(text)
    color = tuple(int(c) for c in color[:3])
    tex, w, h = _texture_for(text, font_size, color, bold)
    if anchor == 'center':
        x -= w / 2
    elif anchor == 'right':
        x -= w
    if valign == 'middle':
        y -= h / 2
    glEnable(GL_TEXTURE_2D)
    glBindTexture(GL_TEXTURE_2D, tex)
    passes = [(1.5, -1.5, False), (0.0, 0.0, True)] if shadow else [(0.0, 0.0, True)]
    for dx, dy, lit in passes:
        glColor4f(1, 1, 1, alpha) if lit else glColor4f(0, 0, 0, 0.6 * alpha)
        glBegin(GL_QUADS)
        glTexCoord2f(0, 0); glVertex2f(x + dx, y + dy)
        glTexCoord2f(1, 0); glVertex2f(x + dx + w, y + dy)
        glTexCoord2f(1, 1); glVertex2f(x + dx + w, y + dy + h)
        glTexCoord2f(0, 1); glVertex2f(x + dx, y + dy + h)
        glEnd()
    glDisable(GL_TEXTURE_2D)


# ---------------------------------------------------------------- 2D shapes
def _rounded_outline(x, y, w, h, r, step=15):
    r = min(r, w / 2, h / 2)
    pts = []
    for cx, cy, start in [(x + w - r, y + r, 270), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)]:
        for a in range(start, start + 91, step):
            pts.append((cx + math.cos(math.radians(a)) * r, cy + math.sin(math.radians(a)) * r))
    return pts


def _rgba(c):
    return c if len(c) == 4 else (*c, 1.0)


def draw_rounded_box(x, y, width, height, radius=12, color=PANEL, border=PANEL_BORDER):
    pts = _rounded_outline(x, y, width, height, radius)
    glColor4f(*_rgba(color))
    glBegin(GL_TRIANGLE_FAN)
    glVertex2f(x + width / 2, y + height / 2)
    for p in pts + [pts[0]]:
        glVertex2f(*p)
    glEnd()
    if border:
        glLineWidth(1.5)
        glColor4f(*_rgba(border))
        glBegin(GL_LINE_LOOP)
        for p in pts:
            glVertex2f(*p)
        glEnd()


def draw_bar(x, y, width, height, ratio, color, back=(1, 1, 1, 0.12)):
    ratio = max(0.0, min(1.0, ratio))
    glColor4f(*_rgba(back))
    glBegin(GL_QUADS)
    glVertex2f(x, y); glVertex2f(x + width, y); glVertex2f(x + width, y + height); glVertex2f(x, y + height)
    glEnd()
    if ratio > 0:
        glColor4f(*(color if len(color) == 4 else (*color, 0.95)))
        glBegin(GL_QUADS)
        glVertex2f(x, y); glVertex2f(x + width * ratio, y)
        glVertex2f(x + width * ratio, y + height); glVertex2f(x, y + height)
        glEnd()


def health_color(ratio):
    ratio = max(0.0, min(1.0, ratio))
    if ratio > 0.5:
        return (0.3 + (1 - ratio) * 1.4, 0.9, 0.35)
    return (1.0, 0.25 + ratio * 1.3, 0.25)


def draw_health_bar(x, y, width, height, health, max_health=100):
    ratio = health / max_health
    draw_bar(x, y, width, height, ratio, health_color(ratio), back=(0, 0, 0, 0.55))


def draw_throttle(x, y, width, height, thrust_level):
    draw_bar(x, y, width, height, 0, ACCENT)
    fill = height * thrust_level
    glBegin(GL_QUADS)
    glColor4f(0.2, 0.5, 1.0, 0.95)
    glVertex2f(x, y); glVertex2f(x + width, y)
    glColor4f(0.2 + 0.8 * thrust_level, 1.0 - 0.6 * thrust_level, 0.3, 0.95)
    glVertex2f(x + width, y + fill); glVertex2f(x, y + fill)
    glEnd()
    glColor4f(1, 1, 1, 0.35)
    glLineWidth(1.0)
    glBegin(GL_LINES)
    for i in range(11):
        ty = y + i * height / 10
        glVertex2f(x + width, ty); glVertex2f(x + width + (8 if i % 5 == 0 else 4), ty)
    glEnd()
    glColor4f(1, 1, 1, 0.9)
    glBegin(GL_TRIANGLES)
    glVertex2f(x - 9, y + fill - 6); glVertex2f(x - 1, y + fill); glVertex2f(x - 9, y + fill + 6)
    glEnd()


def draw_circle(cx, cy, radius, segments=48, filled=False):
    glBegin(GL_TRIANGLE_FAN if filled else GL_LINE_LOOP)
    for i in range(segments):
        a = 2 * math.pi * i / segments
        glVertex2f(cx + math.cos(a) * radius, cy + math.sin(a) * radius)
    glEnd()


def draw_reticle(cx, cy, color=(0.3, 1.0, 0.5, 0.9)):
    glColor4f(*color)
    glLineWidth(2.0)
    draw_circle(cx, cy, 14, 32)
    glBegin(GL_LINES)
    for dx, dy in [(-24, 0), (-14, 0), (14, 0), (24, 0), (0, -24), (0, -14), (0, 14), (0, 24)]:
        glVertex2f(cx + dx, cy + dy)
    glEnd()
    glPointSize(3)
    glBegin(GL_POINTS)
    glVertex2f(cx, cy)
    glEnd()


# ---------------------------------------------------------------- 3D primitives
def draw_cylinder(radius=0.5, length=0.2, slices=24):
    """Cylinder along the Z axis with smooth side normals."""
    glBegin(GL_QUAD_STRIP)
    for i in range(slices + 1):
        theta = 2.0 * math.pi * i / slices
        glNormal3f(math.cos(theta), math.sin(theta), 0)
        glVertex3f(radius * math.cos(theta), radius * math.sin(theta), -length / 2)
        glVertex3f(radius * math.cos(theta), radius * math.sin(theta), length / 2)
    glEnd()
    for z, nz in [(-length / 2, -1), (length / 2, 1)]:
        glBegin(GL_POLYGON)
        glNormal3f(0, 0, nz)
        for i in range(slices):
            theta = 2.0 * math.pi * i / slices
            glVertex3f(radius * math.cos(theta), radius * math.sin(theta), z)
        glEnd()


_CUBE_FACES = [
    ((0, 0, 1), [(-.5, -.5, .5), (.5, -.5, .5), (.5, .5, .5), (-.5, .5, .5)]),
    ((0, 0, -1), [(-.5, -.5, -.5), (-.5, .5, -.5), (.5, .5, -.5), (.5, -.5, -.5)]),
    ((0, 1, 0), [(-.5, .5, -.5), (-.5, .5, .5), (.5, .5, .5), (.5, .5, -.5)]),
    ((0, -1, 0), [(-.5, -.5, -.5), (.5, -.5, -.5), (.5, -.5, .5), (-.5, -.5, .5)]),
    ((1, 0, 0), [(.5, -.5, -.5), (.5, .5, -.5), (.5, .5, .5), (.5, -.5, .5)]),
    ((-1, 0, 0), [(-.5, -.5, -.5), (-.5, -.5, .5), (-.5, .5, .5), (-.5, .5, -.5)]),
]


def draw_cube():
    glBegin(GL_QUADS)
    for normal, verts in _CUBE_FACES:
        glNormal3f(*normal)
        for v in verts:
            glVertex3f(*v)
    glEnd()
