import math
import random
from OpenGL.GL import *
from OpenGL.GLU import *
from utils import draw_cube

TILE = 30.0
GRID = 15  # tiles each side of the player (patch is 2*GRID tiles wide)
RUNWAY_Y = 0.06


def _normal(a, b, c):
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    n = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
    length = math.sqrt(sum(v * v for v in n)) or 1.0
    return tuple(v / length for v in n)


class Environment:
    def __init__(self):
        self.mountains = []
        self.trees = []
        self.runways = []
        self.clouds = []
        self.generation_radius = 220
        self.culling_radius = 320
        self.last_player_pos = [0, 0, 0]

        self._quadric = gluNewQuadric()
        gluQuadricNormals(self._quadric, GLU_SMOOTH)
        self._ground_list = self._build_ground()
        self._mountain_list = self._build_mountain()
        self._tree_list = self._build_tree()
        self._cloud_list = self._build_cloud()

    # ------------------------------------------------------------ display lists
    def _build_ground(self):
        lst = glGenLists(1)
        glNewList(lst, GL_COMPILE)
        glBegin(GL_QUADS)
        glNormal3f(0, 1, 0)
        for i in range(-GRID, GRID):
            for j in range(-GRID, GRID):
                if (i + j) % 2 == 0:
                    glColor3f(0.31, 0.56, 0.23)
                else:
                    glColor3f(0.27, 0.51, 0.20)
                glVertex3f(i * TILE, 0, j * TILE)
                glVertex3f(i * TILE, 0, (j + 1) * TILE)
                glVertex3f((i + 1) * TILE, 0, (j + 1) * TILE)
                glVertex3f((i + 1) * TILE, 0, j * TILE)
        glEnd()
        glEndList()
        return lst

    def _build_mountain(self):
        """Unit hexagonal pyramid (radius 1, height 1) with a snow cap above 70% height."""
        sides, cap = 6, 0.7
        base = [(math.cos(2 * math.pi * i / sides), 0.0, math.sin(2 * math.pi * i / sides)) for i in range(sides)]
        apex = (0.0, 1.0, 0.0)
        lst = glGenLists(1)
        glNewList(lst, GL_COMPILE)
        glBegin(GL_TRIANGLES)
        for i in range(sides):
            a, b = base[i], base[(i + 1) % sides]
            shade = 0.9 + 0.1 * math.sin(i * 2.1)
            la = (a[0] * (1 - cap), cap, a[2] * (1 - cap))
            lb = (b[0] * (1 - cap), cap, b[2] * (1 - cap))
            glNormal3f(*_normal(b, a, apex))
            glColor3f(0.55 * shade, 0.49 * shade, 0.43 * shade)
            for v in (a, b, lb, a, lb, la):
                glVertex3f(*v)
            glColor3f(0.96, 0.97, 1.0)
            for v in (la, lb, apex):
                glVertex3f(*v)
        glEnd()
        glEndList()
        return lst

    def _build_tree(self):
        lst = glGenLists(1)
        glNewList(lst, GL_COMPILE)
        glColor3f(0.36, 0.24, 0.14)
        glPushMatrix()
        glTranslatef(0, 0.9, 0)
        glScalef(0.5, 1.8, 0.5)
        draw_cube()
        glPopMatrix()
        for base_y, radius, height, shade in [(1.4, 1.9, 3.2, 0.0), (3.2, 1.45, 2.8, 0.06), (4.8, 0.95, 2.4, 0.12)]:
            glColor3f(0.10 + shade, 0.38 + shade, 0.14)
            glPushMatrix()
            glTranslatef(0, base_y, 0)
            glRotatef(-90, 1, 0, 0)
            gluCylinder(self._quadric, radius, 0, height, 10, 1)
            glPopMatrix()
        glEndList()
        return lst

    def _build_cloud(self):
        lst = glGenLists(1)
        glNewList(lst, GL_COMPILE)
        glColor3f(1.0, 1.0, 1.0)
        for ox, oy, oz, s in [(0, 0, 0, 1.0), (0.9, -0.1, 0.2, 0.75), (-0.95, -0.1, -0.1, 0.8), (0.3, 0.35, -0.4, 0.7), (-0.35, 0.3, 0.45, 0.65)]:
            glPushMatrix()
            glTranslatef(ox, oy, oz)
            glScalef(s, s * 0.55, s)
            gluSphere(self._quadric, 1.0, 12, 8)
            glPopMatrix()
        glEndList()
        return lst

    # ------------------------------------------------------------ world generation
    def _on_runway(self, x, z, margin=0.0):
        for r_pos, r_size, r_angle in self.runways:
            a = math.radians(-r_angle)
            dx, dz = x - r_pos[0], z - r_pos[2]
            lx = dx * math.cos(a) + dz * math.sin(a)
            lz = -dx * math.sin(a) + dz * math.cos(a)
            if abs(lx) < r_size[0] / 2 + margin and abs(lz) < r_size[1] / 2 + margin:
                return True
        return False

    def update(self, player_pos):
        if math.dist(player_pos, self.last_player_pos) > 80:
            self.last_player_pos = list(player_pos)
            self.generate_scenery(player_pos, mountain_count=6, tree_count=70)
            self.cull_scenery(player_pos)

    def generate_scenery(self, center_pos, mountain_count=14, tree_count=260, runway_chance=0.2):
        for _ in range(mountain_count):
            x = random.uniform(-self.generation_radius, self.generation_radius) + center_pos[0]
            z = random.uniform(-self.generation_radius, self.generation_radius) + center_pos[2]
            if self._on_runway(x, z, 60):
                continue
            if any(math.dist([x, z], [m['pos'][0], m['pos'][2]]) < 50 for m in self.mountains):
                continue
            self.mountains.append({'pos': [x, 0, z], 'height': random.uniform(25, 85), 'base': random.uniform(22, 55)})

        for _ in range(tree_count):
            x = random.uniform(-self.generation_radius, self.generation_radius) + center_pos[0]
            z = random.uniform(-self.generation_radius, self.generation_radius) + center_pos[2]
            if self._on_runway(x, z, 12):
                continue
            if any(math.dist([x, z], [m['pos'][0], m['pos'][2]]) < m['base'] * 0.9 for m in self.mountains):
                continue
            self.trees.append([x, 0, z, random.uniform(0.8, 1.5)])

        if random.random() < runway_chance:
            ang = random.uniform(-1, 1) * math.pi
            x = center_pos[0] + math.cos(ang) * random.uniform(150, 260)
            z = center_pos[2] + math.sin(ang) * random.uniform(150, 260)
            if all(math.dist([x, z], [r[0][0], r[0][2]]) > 300 for r in self.runways) and \
                    not any(math.dist([x, z], [m['pos'][0], m['pos'][2]]) < m['base'] + 60 for m in self.mountains):
                self.runways.append(([x, RUNWAY_Y, z], [14, 300], random.choice([0, 90, 180, 270])))

        for _ in range(4):
            self.clouds.append({
                'pos': [random.uniform(-1, 1) * self.generation_radius + center_pos[0],
                        random.uniform(70, 140),
                        random.uniform(-1, 1) * self.generation_radius + center_pos[2]],
                'size': random.uniform(14, 30),
            })

    def cull_scenery(self, center_pos):
        r = self.culling_radius
        near = lambda x, z: math.hypot(x - center_pos[0], z - center_pos[2]) < r
        self.mountains = [m for m in self.mountains if near(m['pos'][0], m['pos'][2])]
        self.trees = [t for t in self.trees if near(t[0], t[2])]
        self.clouds = [c for c in self.clouds if near(c['pos'][0], c['pos'][2])]
        self.runways = [rw for rw in self.runways if near(rw[0][0], rw[0][2])]

    def collides(self, x, y, z):
        """True if a point is inside a mountain or tree."""
        for m in self.mountains:
            if y < m['height']:
                radius = m['base'] * 0.85 * (1 - y / m['height'])
                if math.hypot(x - m['pos'][0], z - m['pos'][2]) < radius:
                    return True
        if y < 7:
            for t in self.trees:
                if abs(t[0] - x) < 1.2 and abs(t[2] - z) < 1.2:
                    return True
        return False

    # ------------------------------------------------------------ drawing
    def draw_ground(self, center_pos):
        snap = TILE * 2
        gx = round(center_pos[0] / snap) * snap
        gz = round(center_pos[2] / snap) * snap
        glPushMatrix()
        glTranslatef(gx, 0, gz)
        glCallList(self._ground_list)
        glPopMatrix()

    def draw_runway(self, position, size, angle):
        x, y, z = position
        width, length = size
        glPushMatrix()
        glTranslatef(x, y, z)
        glRotatef(angle, 0, 1, 0)
        glNormal3f(0, 1, 0)

        def quad(x0, x1, z0, z1, h):
            glVertex3f(x0, h, z0); glVertex3f(x0, h, z1); glVertex3f(x1, h, z1); glVertex3f(x1, h, z0)

        glBegin(GL_QUADS)
        glColor3f(0.20, 0.20, 0.22)
        quad(-width / 2 - 1, width / 2 + 1, -length / 2 - 2, length / 2 + 2, 0)
        glColor3f(0.95, 0.95, 0.9)
        edge = 0.35
        quad(-width / 2 + 0.3, -width / 2 + 0.3 + edge, -length / 2, length / 2, 0.04)
        quad(width / 2 - 0.3 - edge, width / 2 - 0.3, -length / 2, length / 2, 0.04)
        dash_len, gap = 12, 10
        z0 = -length / 2 + 20
        while z0 + dash_len < length / 2 - 20:
            quad(-0.3, 0.3, z0, z0 + dash_len, 0.04)
            z0 += dash_len + gap
        for end in (-1, 1):
            base = end * (length / 2 - 3)
            for k in range(-4, 5):
                if k == 0:
                    continue
                kx = k * (width / 9.5)
                z_a, z_b = (base, base - end * 10) if end > 0 else (base, base + 10)
                quad(kx - 0.45, kx + 0.45, min(z_a, z_b), max(z_a, z_b), 0.04)
        glEnd()
        glPopMatrix()

    def draw(self, player_pos):
        glLightfv(GL_LIGHT0, GL_POSITION, [0.45, 0.85, 0.3, 0.0])
        glLightfv(GL_LIGHT0, GL_AMBIENT, [0.56, 0.58, 0.63, 1.0])
        glLightfv(GL_LIGHT0, GL_DIFFUSE, [0.95, 0.92, 0.82, 1.0])

        self.draw_ground(player_pos)
        for r_pos, r_size, r_angle in self.runways:
            self.draw_runway(r_pos, r_size, r_angle)

        for m in self.mountains:
            glPushMatrix()
            glTranslatef(*m['pos'])
            glScalef(m['base'], m['height'], m['base'])
            glCallList(self._mountain_list)
            glPopMatrix()

        for t in self.trees:
            glPushMatrix()
            glTranslatef(t[0], 0, t[2])
            glScalef(t[3], t[3], t[3])
            glCallList(self._tree_list)
            glPopMatrix()

        for c in self.clouds:
            glPushMatrix()
            glTranslatef(*c['pos'])
            glScalef(c['size'], c['size'], c['size'])
            glCallList(self._cloud_list)
            glPopMatrix()

    def reset(self):
        self.mountains, self.trees, self.runways, self.clouds = [], [], [], []
        self.last_player_pos = [0, 0, 0]
