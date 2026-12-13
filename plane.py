from OpenGL.GL import *
import math
from utils import draw_cube, draw_cylinder
import pygame
import sound
import time

GROUND_LEVEL = 1.05      # plane centre height when the wheels touch the runway
HIT_RADIUS = 3.2
TURN_RATE = 0.45         # degrees of yaw per frame per unit speed at 90 degrees of bank (lower = calmer turns)
GROUND_TURN_RATE = 0.7
PITCH_RATE = 0.35


class Plane:
    def __init__(self, x, y, z, plane_id=0):
        self.initial_pos = (x, max(y, GROUND_LEVEL), z)
        self.x, self.y, self.z = self.initial_pos
        self.pitch = 0.0
        self.roll = 0.0
        self.yaw = 0.0
        self.velocity = 0.0
        self.thrust_level = 0.0

        self.pitch_rate = 0.0
        self.target_roll_angle = 0.0

        self.is_airborne = False
        self.is_stalling = False
        self.propeller_angle = 0
        self.wheel_angle = 0.0

        self.max_thrust = 0.013
        self.gravity = 0.005

        self.aileron_angle = 0
        self.elevator_angle = 0

        self.vertical_speed = 0
        self.last_y = self.y

        self.fuel = 100.0
        self.fuel_consumption = 0.005
        self.ground_turn_rate = 0

        self.bullets = []
        self.last_shot_time = 0
        self.shot_cooldown = 0.15
        self.player_id = plane_id
        self.health = 100
        self.explosion_timer = 0
        self.smoke_timer = 0
        self.respawn_timer = 0
        self.color = (0.8, 0.8, 0.8)

        self.max_speed_knots = 140
        self.max_altitude_ft = 14000
        self.firepower = 1

        self.deaths = 0
        self._apply_performance()

    # ------------------------------------------------------------ performance model
    def _apply_performance(self):
        """Derive physics from the selected plane's stats so faster planes really are faster."""
        self.v_max = 1.2 + 1.2 * (self.max_speed_knots - 140) / (1500 - 140)
        self.takeoff_speed = 0.45 * self.v_max
        self.stall_speed = 0.36 * self.v_max
        self.air_drag_linear = 0.0008
        self.air_drag_quad = (self.max_thrust - self.air_drag_linear * self.v_max) / (self.v_max ** 2)
        self.ceiling = self.max_altitude_ft / 100.0

    def set_properties_from_selection(self, plane_stats):
        self.max_speed_knots = plane_stats['max_speed']
        self.max_altitude_ft = plane_stats['max_altitude']
        self.firepower = plane_stats['firepower']
        self.color = plane_stats['color']
        self._apply_performance()

    @property
    def airspeed_knots(self):
        return self.velocity / self.v_max * self.max_speed_knots

    @property
    def altitude_ft(self):
        return max(0.0, self.y - GROUND_LEVEL) * 100.0

    # ------------------------------------------------------------ simulation
    def update(self, other_planes=None):
        if self.health <= 0:
            self.update_destroyed()
            return

        # Orientation. On the ground the airframe stays level and only steers.
        self.pitch += self.pitch_rate
        target_roll = self.target_roll_angle if self.is_airborne else 0.0
        self.roll += (target_roll - self.roll) * 0.05
        if self.is_airborne:
            self.yaw -= math.sin(math.radians(self.roll)) * max(self.velocity, 0.3) * TURN_RATE
        else:
            self.yaw -= self.ground_turn_rate * GROUND_TURN_RATE * self.velocity
            self.pitch = 0.0 if self.velocity < self.takeoff_speed else max(0.0, self.pitch)

        self.roll = max(-65.0, min(65.0, self.roll))
        self.pitch = max(-55.0, min(55.0, self.pitch))

        # Speed
        pitch_rad = math.radians(self.pitch)
        drag = self.air_drag_quad * self.velocity ** 2 + self.air_drag_linear * self.velocity
        if not self.is_airborne:
            drag += 0.002 * self.velocity
        self.velocity += self.thrust_level * self.max_thrust - drag
        if self.is_airborne:
            self.velocity -= math.sin(pitch_rad) * 0.006   # climbing bleeds speed, diving gains it
        self.velocity = max(0.0, self.velocity)

        # Rotation at speed leaves the ground
        if not self.is_airborne and self.velocity > self.takeoff_speed and self.pitch > 2:
            self.is_airborne = True
            self.y += 0.1
            sound.play_wind()

        # Movement
        yaw_rad = math.radians(self.yaw)
        self.x += self.velocity * math.sin(yaw_rad) * math.cos(pitch_rad)
        self.z -= self.velocity * math.cos(yaw_rad) * math.cos(pitch_rad)
        if self.is_airborne:
            self.y += self.velocity * math.sin(pitch_rad) - self.gravity

        # Stall: nose drops and the plane sinks until speed recovers
        was_stalling = self.is_stalling
        self.is_stalling = self.is_airborne and self.velocity < self.stall_speed
        if self.is_stalling:
            self.y -= 0.03
            self.pitch = max(-55.0, self.pitch - 0.4)
            if not was_stalling:
                sound.play_stall_warning()

        if self.y > self.ceiling + GROUND_LEVEL:
            self.y = self.ceiling + GROUND_LEVEL

        self.vertical_speed = (self.y - self.last_y) * 60.0
        self.last_y = self.y

        # Touchdown
        if self.y <= GROUND_LEVEL:
            if self.is_airborne and self.vertical_speed < -8:
                self.health -= 60
            self.y = GROUND_LEVEL
            if self.is_airborne:
                self.pitch = 0.0
            self.is_airborne = False
            self.roll = 0.0
            self.is_stalling = False

        if self.thrust_level > 0:
            self.fuel -= self.fuel_consumption * self.thrust_level
            if self.fuel <= 0:
                self.fuel = 0
                self.thrust_level = 0

        self.propeller_angle = (self.propeller_angle + 20 + self.thrust_level * 100) % 360.0
        if not self.is_airborne:
            self.wheel_angle = (self.wheel_angle + self.velocity * 60) % 360.0

        self._update_bullets(other_planes)

    def _update_bullets(self, other_planes):
        live = []
        for bullet in self.bullets:
            yaw_rad = math.radians(bullet['yaw'])
            pitch_rad = math.radians(bullet['pitch'])
            bullet['x'] += bullet['speed'] * math.sin(yaw_rad) * math.cos(pitch_rad)
            bullet['y'] += bullet['speed'] * math.sin(pitch_rad)
            bullet['z'] -= bullet['speed'] * math.cos(yaw_rad) * math.cos(pitch_rad)
            bullet['life'] -= 1
            for plane in other_planes or []:
                if plane.player_id != bullet['player_id'] and plane.health > 0:
                    if math.dist((bullet['x'], bullet['y'], bullet['z']), (plane.x, plane.y, plane.z)) < HIT_RADIUS:
                        plane.health -= bullet.get('damage', 20)
                        bullet['life'] = 0
                        break
            if bullet['life'] > 0:
                live.append(bullet)
        self.bullets = live

    def update_destroyed(self):
        if self.explosion_timer == 0 and self.smoke_timer == 0:
            self.explosion_timer = 40
            self.smoke_timer = 120
            self.respawn_timer = 120
        if self.explosion_timer > 0:
            self.explosion_timer -= 1
        elif self.smoke_timer > 0:
            self.smoke_timer -= 1
        if self.respawn_timer > 0:
            self.respawn_timer -= 1
        else:
            self.respawn()

    # ------------------------------------------------------------ drawing
    def draw(self):
        if self.health <= 0 and self.explosion_timer == 0 and self.smoke_timer == 0:
            return
        glPushMatrix()
        glTranslatef(self.x, self.y, self.z)
        glRotatef(-self.yaw, 0, 1, 0)
        glRotatef(self.roll, 0, 0, 1)
        glRotatef(self.pitch, 1, 0, 0)

        if self.health > 0:
            self._draw_airframe()
        else:
            self.draw_explosion_and_smoke()
        glPopMatrix()
        self.draw_bullets()

    def _part(self, color, translate, scale, rotate=None):
        glPushMatrix()
        glColor3f(*color)
        glTranslatef(*translate)
        if rotate:
            glRotatef(*rotate)
        glScalef(*scale)
        draw_cube()
        glPopMatrix()

    def _draw_airframe(self):
        c = self.color
        dark = tuple(v * 0.65 for v in c)
        accent = tuple(min(1.0, v * 0.5 + 0.35) for v in c)
        self._part(c, (0, 0, 0), (1.0, 0.45, 5.0))                           # fuselage
        self._part(dark, (0, -0.05, 0.4), (0.8, 0.5, 2.2))                   # belly
        self._part(c, (0, 0, -2.4), (0.8, 0.5, 0.6))                         # cowling
        self._part(dark, (0, 0.05, -1.0), (7.0, 0.12, 1.5))                  # main wing
        self._part(accent, (-3.4, 0.05, -1.0), (0.2, 0.14, 1.5))             # wing tips
        self._part(accent, (3.4, 0.05, -1.0), (0.2, 0.14, 1.5))
        self._part((0.5, 0.5, 0.55), (-2.4, 0.05, -0.15), (2.0, 0.1, 0.45), (self.aileron_angle, 1, 0, 0))
        self._part((0.5, 0.5, 0.55), (2.4, 0.05, -0.15), (2.0, 0.1, 0.45), (-self.aileron_angle, 1, 0, 0))
        self._part(accent, (0, 0.8, 2.1), (0.12, 1.3, 1.1))                  # fin
        self._part(dark, (0, 0.2, 2.2), (2.8, 0.1, 0.9), (self.elevator_angle, 1, 0, 0))  # tailplane
        self._part((0.15, 0.3, 0.55), (0, 0.38, -0.9), (0.7, 0.4, 1.1))      # canopy

        glPushMatrix()                                                       # propeller
        glColor3f(0.1, 0.1, 0.1)
        glTranslatef(0, 0, -2.8)
        glRotatef(self.propeller_angle, 0, 0, 1)
        glScalef(0.12, 2.0, 0.08)
        draw_cube()
        glPopMatrix()
        self._part((0.15, 0.15, 0.15), (0, 0, -2.78), (0.25, 0.25, 0.2))     # spinner

        self.draw_wheels()

    def draw_wheels(self):
        glColor3f(0.12, 0.12, 0.12)
        for sx in (-1.1, 1.1):
            self._part((0.2, 0.2, 0.2), (sx, -0.3, -1.0), (0.12, 0.7, 0.12))
            glPushMatrix()
            glTranslatef(sx, -0.62, -1.0)
            glRotatef(90, 0, 1, 0)
            glRotatef(self.wheel_angle, 0, 0, 1)
            glColor3f(0.08, 0.08, 0.08)
            draw_cylinder(radius=0.26, length=0.16, slices=16)
            glPopMatrix()
        glPushMatrix()
        glTranslatef(0, -0.35, 2.3)
        glRotatef(90, 0, 1, 0)
        glColor3f(0.08, 0.08, 0.08)
        draw_cylinder(radius=0.12, length=0.08, slices=12)
        glPopMatrix()

    def draw_bullets(self):
        """Tracers are drawn in world space (not inside the plane's rotated frame)."""
        if not self.bullets:
            return
        glDisable(GL_LIGHTING)
        glColor3f(1.0, 0.9, 0.3)
        for b in self.bullets:
            glPushMatrix()
            glTranslatef(b['x'], b['y'], b['z'])
            glRotatef(-b['yaw'], 0, 1, 0)
            glRotatef(b['pitch'], 1, 0, 0)
            glScalef(0.12, 0.12, 2.2)
            draw_cube()
            glPopMatrix()
        glEnable(GL_LIGHTING)

    def draw_explosion_and_smoke(self):
        glDisable(GL_LIGHTING)
        if self.explosion_timer > 0:
            t = self.explosion_timer / 40.0
            for i in range(20):
                glPushMatrix()
                glColor3f(1.0, 0.35 + 0.5 * (i % 2), 0.0)
                angle = math.radians(i * 18)
                dist = (1.0 - t) * 5 + 0.5
                glTranslatef(math.cos(angle) * dist, math.sin(angle) * dist * 0.8, math.sin(angle * 3) * dist)
                s = 0.4 + 1.2 * t
                glScalef(s, s, s)
                draw_cube()
                glPopMatrix()
        if self.smoke_timer > 0:
            for i in range(8):
                glPushMatrix()
                glColor3f(0.25, 0.25, 0.25)
                angle = math.radians(i * 45)
                glTranslatef(math.cos(angle) * 1.2, 0.2 * (120 - self.smoke_timer) / 4 + math.sin(angle) * 0.8, 0)
                glScalef(0.7, 0.7, 0.7)
                draw_cube()
                glPopMatrix()
        glEnable(GL_LIGHTING)

    # ------------------------------------------------------------ input
    def handle_input(self, keys):
        if self.health <= 0 and self.respawn_timer > 0:
            return
        if keys[pygame.K_w]:
            self.thrust_level += 0.01
        if keys[pygame.K_s]:
            self.thrust_level -= 0.01
        self.thrust_level = max(0.0, min(1.0, self.thrust_level))

        self.ground_turn_rate = 0
        if keys[pygame.K_LEFT]:
            self.ground_turn_rate = 1.0
        if keys[pygame.K_RIGHT]:
            self.ground_turn_rate = -1.0

        if keys[pygame.K_UP]:
            self.pitch_rate = -PITCH_RATE
            self.elevator_angle = -20.0
        elif keys[pygame.K_DOWN]:
            self.pitch_rate = PITCH_RATE
            self.elevator_angle = 20.0
        else:
            self.pitch_rate = 0.0
            self.elevator_angle = 0.0

        # Positive roll banks left (see Camera / draw rotation conventions)
        if keys[pygame.K_LEFT]:
            self.target_roll_angle = 30.0
            self.aileron_angle = 20.0
        elif keys[pygame.K_RIGHT]:
            self.target_roll_angle = -30.0
            self.aileron_angle = -20.0
        else:
            self.target_roll_angle = 0.0
            self.aileron_angle = 0.0

        if keys[pygame.K_SPACE]:
            self.fire()

    def fire(self):
        now = time.time()
        if now - self.last_shot_time <= self.shot_cooldown:
            return
        yaw_rad = math.radians(self.yaw)
        pitch_rad = math.radians(self.pitch)
        nose = 3.0
        self.bullets.append({
            'x': self.x + math.sin(yaw_rad) * math.cos(pitch_rad) * nose,
            'y': self.y + math.sin(pitch_rad) * nose,
            'z': self.z - math.cos(yaw_rad) * math.cos(pitch_rad) * nose,
            'yaw': self.yaw, 'pitch': self.pitch,
            'speed': 5.0, 'life': 60,
            'player_id': self.player_id,
            'damage': self.firepower * 10,
            'just_fired': True,
        })
        self.last_shot_time = now
        sound.play_shoot()

    # ------------------------------------------------------------ lifecycle
    def reset(self):
        self.x, self.y, self.z = self.initial_pos
        self.pitch = self.roll = self.yaw = 0.0
        self.velocity = 0.0
        self.thrust_level = 0.0
        self.pitch_rate = 0.0
        self.target_roll_angle = 0.0
        self.is_airborne = False
        self.is_stalling = False
        self.propeller_angle = 0
        self.aileron_angle = 0
        self.elevator_angle = 0
        self.ground_turn_rate = 0
        self.vertical_speed = 0
        self.last_y = self.y
        self.fuel = 100.0
        self.health = 100
        self.explosion_timer = 0
        self.smoke_timer = 0
        self.respawn_timer = 0
        self.bullets = []
        self.last_shot_time = 0

    def respawn(self):
        self.deaths += 1
        self.reset()


class Drone(Plane):
    """Target plane that flies a fixed circular patrol and can be shot down."""

    def __init__(self, cx, cz, radius, altitude, speed, phase, color, plane_id, clockwise=True):
        self.center = (cx, cz)
        self.radius = radius
        self.altitude = altitude
        self.direction = 1 if clockwise else -1
        self.angular = speed / radius * self.direction
        self.start_phase = phase
        super().__init__(cx + radius * math.cos(phase), altitude, cz + radius * math.sin(phase), plane_id)
        self.color = color
        self.is_airborne = True
        self.velocity = speed
        self.thrust_level = 0.6
        self.phase = phase
        self._place()

    def _place(self):
        self.x = self.center[0] + self.radius * math.cos(self.phase)
        self.z = self.center[1] + self.radius * math.sin(self.phase)
        self.y = self.altitude + 3 * math.sin(self.phase * 3)
        self.yaw = math.degrees(self.phase) + (180 if self.direction > 0 else 0)
        self.roll = -25.0 * self.direction

    def update(self, other_planes=None):
        if self.health <= 0:
            self.y -= 0.15
            self.update_destroyed()
            return
        self.phase += self.angular
        self._place()
        self.propeller_angle = (self.propeller_angle + 60) % 360

    def reset(self):
        super().reset()
        self.is_airborne = True
        self.velocity = abs(self.angular) * self.radius
        self.phase = self.start_phase
        self._place()

    def respawn(self):
        self.reset()
