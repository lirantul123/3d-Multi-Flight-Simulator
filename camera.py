import math
from OpenGL.GL import *
from OpenGL.GLU import *
from utils import lerp_angle


class Camera:
    def __init__(self, plane):
        self.plane = plane
        self.modes = ['chase', 'cockpit', 'tail']
        self.mode_index = 0
        self.smooth_yaw = plane.yaw
        self.smooth_pitch = 0.0

    def cycle_mode(self):
        self.mode_index = (self.mode_index + 1) % len(self.modes)

    def get_mode(self):
        return self.modes[self.mode_index]

    def snap(self):
        self.smooth_yaw = self.plane.yaw
        self.smooth_pitch = 0.0

    def update(self):
        self.smooth_yaw = lerp_angle(self.smooth_yaw, self.plane.yaw, 0.08)
        self.smooth_pitch += (self.plane.pitch - self.smooth_pitch) * 0.08

    def apply(self):
        player = self.plane
        mode = self.get_mode()

        if mode == 'chase':
            yaw = math.radians(self.smooth_yaw)
            pitch = math.radians(self.smooth_pitch * 0.5)
            dist, height = 14.0, 4.0
            cx = player.x - dist * math.sin(yaw) * math.cos(pitch)
            cy = player.y + height + dist * math.sin(pitch)
            cz = player.z + dist * math.cos(yaw) * math.cos(pitch)
            tx = player.x + 6 * math.sin(yaw)
            tz = player.z - 6 * math.cos(yaw)
            gluLookAt(cx, cy, cz, tx, player.y + 0.5, tz, 0, 1, 0)
        elif mode == 'cockpit':
            glRotatef(-player.pitch, 1, 0, 0)
            glRotatef(-player.roll, 0, 0, 1)
            glRotatef(player.yaw, 0, 1, 0)
            glTranslatef(-player.x, -player.y - 0.6, -player.z)
        else:  # tail: rigid view locked to the airframe, close behind
            glTranslatef(0, -1.6, -7.5)
            glRotatef(-player.pitch, 1, 0, 0)
            glRotatef(-player.roll, 0, 0, 1)
            glRotatef(player.yaw, 0, 1, 0)
            glTranslatef(-player.x, -player.y, -player.z)

    def apply_orbit(self, target, t, radius=16.0, height=4.5):
        """Slow cinematic orbit around a point, used behind the menu."""
        a = t * 0.25
        gluLookAt(target[0] + radius * math.cos(a), target[1] + height, target[2] + radius * math.sin(a),
                  target[0], target[1] + 0.8, target[2], 0, 1, 0)
