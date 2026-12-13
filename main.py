import json
import math
import queue
import random
import socket
import sys
import threading
import time

import pygame
from pygame.locals import *
from OpenGL.GL import *
from OpenGL.GLU import *

import sound
from camera import Camera
from environment import Environment, RUNWAY_Y
from plane import Plane, Drone, GROUND_LEVEL, HIT_RADIUS
from skybox import Skybox, HORIZON_COLOR
from utils import (ACCENT, BAD, GOOD, TEXT, TEXT_ACCENT, TEXT_DIM, WARN, begin_2d, draw_bar, draw_circle, draw_cube,
                   draw_health_bar, draw_reticle, draw_rounded_box, draw_text, draw_throttle, end_2d,
                   health_color, lerp_angle, text_width, world_to_screen)

WIDTH, HEIGHT = 1200, 800
SERVER_PORT = 50007

PLANE_OPTIONS = [
    {'name': 'Cessna 172', 'max_speed': 140, 'max_altitude': 14000, 'firepower': 1, 'color': (0.92, 0.92, 0.95)},
    {'name': 'F-16', 'max_speed': 1500, 'max_altitude': 50000, 'firepower': 5, 'color': (0.55, 0.62, 0.74)},
    {'name': 'Cyberpink', 'max_speed': 800, 'max_altitude': 30000, 'firepower': 3, 'color': (1.0, 0.36, 0.7)},
]

STATE_MENU, STATE_PLAYING, STATE_PAUSED = 0, 1, 2
RADAR_RANGE = 450.0


class NoKeys:
    def __getitem__(self, _):
        return False


class Network:
    """TCP client. Messages are newline-delimited JSON. All parsing happens on a worker thread;
    the game thread only ever touches the thread-safe queues."""

    def __init__(self):
        self.status = 'Offline'
        self.running = False
        self.thread = None
        self.outgoing = queue.Queue()
        self.incoming = queue.Queue()

    @property
    def connected(self):
        return self.status == 'Online'

    def start(self, host, snapshot_fn):
        self.stop()
        self.running = True
        self.status = 'Connecting...'
        self.thread = threading.Thread(target=self._loop, args=(host, snapshot_fn), daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=1.5)
        self.thread = None
        self.status = 'Offline'
        for q in (self.outgoing, self.incoming):
            while not q.empty():
                try:
                    q.get_nowait()
                except queue.Empty:
                    break

    def send(self, msg):
        if self.connected:
            self.outgoing.put(msg)

    def _loop(self, host, snapshot_fn):
        try:
            sock = socket.create_connection((host, SERVER_PORT), timeout=3)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError as e:
            if self.running:
                self.status = f'No server at {host} (solo mode)'
            print(f"Could not connect to server: {e}")
            self.running = False
            return
        self.status = 'Online'
        buffer = b''
        last_state = 0.0
        try:
            while self.running:
                now = time.time()
                if now - last_state >= 0.05:
                    self._send(sock, snapshot_fn())
                    last_state = now
                while not self.outgoing.empty():
                    self._send(sock, self.outgoing.get_nowait())
                sock.settimeout(0.03)
                try:
                    data = sock.recv(8192)
                    if not data:
                        break
                    buffer += data
                except socket.timeout:
                    continue
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    try:
                        self.incoming.put(json.loads(line))
                    except ValueError:
                        pass
        except OSError as e:
            print(f"Network error: {e}")
        finally:
            sock.close()
            if self.running:
                self.status = 'Connection lost (solo mode)'
            self.running = False

    @staticmethod
    def _send(sock, msg):
        sock.sendall(json.dumps(msg).encode() + b'\n')


class Game:
    def __init__(self):
        pygame.init()
        sound.load_sounds()
        try:
            pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLEBUFFERS, 1)
            pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLESAMPLES, 4)
            pygame.display.set_mode((WIDTH, HEIGHT), DOUBLEBUF | OPENGL)
        except pygame.error:
            pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLEBUFFERS, 0)
            pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLESAMPLES, 0)
            pygame.display.set_mode((WIDTH, HEIGHT), DOUBLEBUF | OPENGL)
        pygame.display.set_caption("Multiplayer Flight Simulator")
        self.setup_gl()

        self.clock = pygame.time.Clock()
        self.net = Network()
        self.state = STATE_MENU
        self.running = True

        self.settings = {'callsign': f"Pilot{random.randint(100, 999)}", 'server_ip': '127.0.0.1', 'plane_idx': 0}
        self.focus = 0
        self.menu_error = ''
        self.pause_focus = 0
        self.hit_rects = {}

        self.player = Plane(0, GROUND_LEVEL, 120)
        self.player_name = ''
        self.player_id = 0
        self.drones = self.make_drones()
        self.remote = {}
        self.remote_bullets = []
        self.score = 0
        self.chat = []
        self.chat_input = ''
        self.chat_active = False
        self.events = []
        self.last_attacker = (None, 0.0)
        self.has_flown = False

        self.env = Environment()
        self.env.runways.append(([0, RUNWAY_Y, 0], [14, 300], 0))
        self.env.generate_scenery([0, 0, 0])
        self.skybox = Skybox()
        self.camera = Camera(self.player)

        sound.play_engine(volume=0.1)
        sound.play_wind(volume=0.0)
        sound.stop_wind()

    # ------------------------------------------------------------------ setup
    def setup_gl(self):
        glClearColor(*HORIZON_COLOR, 1.0)
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_LIGHTING)
        glEnable(GL_LIGHT0)
        glEnable(GL_COLOR_MATERIAL)
        glColorMaterial(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE)
        glLightModeli(GL_LIGHT_MODEL_TWO_SIDE, GL_TRUE)
        glEnable(GL_NORMALIZE)
        glShadeModel(GL_SMOOTH)
        glEnable(GL_FOG)
        glFogi(GL_FOG_MODE, GL_LINEAR)
        glFogfv(GL_FOG_COLOR, (*HORIZON_COLOR, 1.0))
        glFogf(GL_FOG_START, 170.0)
        glFogf(GL_FOG_END, 440.0)
        glEnable(GL_LINE_SMOOTH)
        glHint(GL_LINE_SMOOTH_HINT, GL_NICEST)

    def make_drones(self):
        specs = [
            dict(cx=0, cz=-260, radius=80, altitude=45, speed=0.9, phase=0.0, color=(0.3, 0.6, 1.0), pid=1, cw=True, reward=1),
            dict(cx=0, cz=-260, radius=130, altitude=70, speed=1.0, phase=2.1, color=(0.3, 0.85, 1.0), pid=2, cw=False, reward=1),
            dict(cx=70, cz=-420, radius=60, altitude=35, speed=0.8, phase=4.0, color=(0.45, 0.55, 1.0), pid=3, cw=True, reward=1),
            dict(cx=0, cz=-150, radius=190, altitude=60, speed=1.6, phase=1.0, color=(1.0, 0.25, 0.25), pid=99, cw=True, reward=2),
        ]
        drones = []
        for s in specs:
            d = Drone(s['cx'], s['cz'], s['radius'], s['altitude'], s['speed'], s['phase'], s['color'], s['pid'], s['cw'])
            d.reward = s['reward']
            drones.append(d)
        return drones

    # ------------------------------------------------------------------ session control
    def start_game(self):
        name = self.settings['callsign'].strip()
        if not name:
            self.menu_error = 'Enter a callsign.'
            self.focus = 0
            return
        self.menu_error = ''
        self.player_name = name
        self.player_id = random.randint(1000, 9999)
        self.player.player_id = self.player_id
        self.player.initial_pos = (random.uniform(-3, 3), GROUND_LEVEL, 120)
        self.player.set_properties_from_selection(PLANE_OPTIONS[self.settings['plane_idx']])
        self.reset_session()
        self.state = STATE_PLAYING

        host = self.settings['server_ip'].strip()
        if host:
            self.net.start(host, self.snapshot)
        else:
            self.net.status = 'Offline'

    def reset_session(self):
        self.player.reset()
        self.player.deaths = 0
        for d in self.drones:
            d.reset()
        self.score = 0
        self.events.clear()
        self.remote_bullets.clear()
        self.has_flown = False
        self.camera.snap()

    def return_to_menu(self):
        self.net.stop()
        self.remote.clear()
        self.state = STATE_MENU
        self.chat_active = False
        self.player.reset()
        self.camera.snap()

    # ------------------------------------------------------------------ networking helpers
    def snapshot(self):
        p = self.player
        return {
            'type': 'state', 'player_id': self.player_id, 'name': self.player_name,
            'x': p.x, 'y': p.y, 'z': p.z, 'yaw': p.yaw, 'pitch': p.pitch, 'roll': p.roll,
            'health': p.health, 'color': list(p.color), 'score': self.score, 'deaths': p.deaths,
            'thrust': p.thrust_level,
        }

    def add_event(self, text):
        self.events.append((text, time.time()))
        self.events = self.events[-6:]

    def add_chat(self, name, text):
        self.chat.append({'name': name, 'text': text, 't': time.time()})
        self.chat = self.chat[-30:]

    def process_network(self):
        now = time.time()
        while True:
            try:
                msg = self.net.incoming.get_nowait()
            except queue.Empty:
                break
            kind = msg.get('type')
            pid = msg.get('player_id')
            if kind == 'state' and pid != self.player_id:
                rp = self.remote.get(pid)
                if rp is None:
                    ghost = Plane(msg['x'], msg['y'], msg['z'], plane_id=pid)
                    ghost.x, ghost.y, ghost.z = msg['x'], msg['y'], msg['z']
                    rp = self.remote[pid] = {'plane': ghost}
                    self.add_event(f"{msg.get('name', 'Pilot')} joined")
                rp.update(msg=msg, seen=now, name=msg.get('name', 'Pilot'))
                ghost = rp['plane']
                ghost.color = tuple(msg.get('color', (0.3, 1.0, 0.3)))
                ghost.health = msg.get('health', 100)
                ghost.thrust_level = msg.get('thrust', 0.5)
                ghost.is_airborne = True
            elif kind == 'bullet' and pid != self.player_id:
                msg['life'] = 60
                msg['speed'] = 5.0
                self.remote_bullets.append(msg)
            elif kind == 'chat' and msg.get('name') != self.player_name:
                self.add_chat(msg.get('name', '?'), msg.get('text', ''))
            elif kind == 'hit' and msg.get('target_id') == self.player_id and self.player.health > 0:
                self.player.health -= msg.get('damage', 10)
                self.last_attacker = (msg.get('attacker_name'), now)
            elif kind == 'kill':
                self.add_event(f"{msg.get('killer_name')} shot down {msg.get('victim_name')}")
                if msg.get('killer_name') == self.player_name:
                    self.score += 10
            elif kind == 'event':
                self.add_event(msg.get('text', ''))

    def update_remote(self):
        now = time.time()
        for pid in list(self.remote):
            rp = self.remote[pid]
            if now - rp['seen'] > 4:
                self.add_event(f"{rp['name']} left")
                del self.remote[pid]
                continue
            g, m = rp['plane'], rp['msg']
            for axis in 'xyz':
                setattr(g, axis, getattr(g, axis) + (m[axis] - getattr(g, axis)) * 0.35)
            g.yaw = lerp_angle(g.yaw, m['yaw'], 0.35)
            g.pitch += (m['pitch'] - g.pitch) * 0.35
            g.roll += (m['roll'] - g.roll) * 0.35
            g.propeller_angle = (g.propeller_angle + 30) % 360

        live = []
        for b in self.remote_bullets:
            yaw, pitch = math.radians(b['yaw']), math.radians(b['pitch'])
            b['x'] += b['speed'] * math.sin(yaw) * math.cos(pitch)
            b['y'] += b['speed'] * math.sin(pitch)
            b['z'] -= b['speed'] * math.cos(yaw) * math.cos(pitch)
            b['life'] -= 1
            if b['life'] > 0:
                live.append(b)
        self.remote_bullets = live

    # ------------------------------------------------------------------ events
    def handle_events(self):
        for event in pygame.event.get():
            if event.type == QUIT:
                self.running = False
            elif event.type == MOUSEBUTTONDOWN and event.button == 1:
                self.on_click(event.pos[0], HEIGHT - event.pos[1])
            elif event.type == KEYDOWN:
                if self.state == STATE_MENU:
                    self.menu_key(event)
                elif self.state == STATE_PAUSED:
                    self.pause_key(event)
                else:
                    self.play_key(event)

    def on_click(self, x, y):
        for name, (rx, ry, rw, rh) in self.hit_rects.items():
            if rx <= x <= rx + rw and ry <= y <= ry + rh:
                self.activate(name)
                return

    def activate(self, name):
        if self.state == STATE_MENU:
            if name == 'callsign':
                self.focus = 0
            elif name == 'server':
                self.focus = 1
            elif name.startswith('plane'):
                self.settings['plane_idx'] = int(name[5:])
                self.focus = 2
            elif name == 'start':
                self.start_game()
        elif self.state == STATE_PAUSED and name.startswith('pause'):
            self.pause_focus = int(name[5:])
            self.pause_select()

    def menu_key(self, event):
        key = event.key
        if key == K_TAB:
            self.focus = (self.focus + (-1 if event.mod & KMOD_SHIFT else 1)) % 4
        elif key == K_UP:
            self.focus = (self.focus - 1) % 4
        elif key == K_DOWN:
            self.focus = (self.focus + 1) % 4
        elif key in (K_LEFT, K_RIGHT) and self.focus == 2:
            step = 1 if key == K_RIGHT else -1
            self.settings['plane_idx'] = (self.settings['plane_idx'] + step) % len(PLANE_OPTIONS)
        elif key in (K_RETURN, K_KP_ENTER):
            if self.focus == 3:
                self.start_game()
            else:
                self.focus = (self.focus + 1) % 4
        elif key == K_BACKSPACE:
            field = 'callsign' if self.focus == 0 else 'server_ip' if self.focus == 1 else None
            if field:
                self.settings[field] = self.settings[field][:-1]
        elif event.unicode and event.unicode.isprintable():
            if self.focus == 0 and len(self.settings['callsign']) < 16:
                self.settings['callsign'] += event.unicode
            elif self.focus == 1 and len(self.settings['server_ip']) < 40:
                self.settings['server_ip'] += event.unicode

    def pause_key(self, event):
        if event.key == K_ESCAPE:
            self.state = STATE_PLAYING
        elif event.key == K_DOWN:
            self.pause_focus = (self.pause_focus + 1) % 3
        elif event.key == K_UP:
            self.pause_focus = (self.pause_focus - 1) % 3
        elif event.key in (K_RETURN, K_KP_ENTER):
            self.pause_select()

    def pause_select(self):
        if self.pause_focus == 0:
            self.state = STATE_PLAYING
        elif self.pause_focus == 1:
            self.reset_session()
            self.state = STATE_PLAYING
        else:
            self.return_to_menu()

    def play_key(self, event):
        if self.chat_active:
            if event.key in (K_RETURN, K_KP_ENTER):
                text = self.chat_input.strip()
                if text:
                    self.add_chat(self.player_name, text)
                    self.net.send({'type': 'chat', 'name': self.player_name, 'text': text})
                self.chat_input = ''
                self.chat_active = False
            elif event.key == K_ESCAPE:
                self.chat_input = ''
                self.chat_active = False
            elif event.key == K_BACKSPACE:
                self.chat_input = self.chat_input[:-1]
            elif event.unicode and event.unicode.isprintable() and len(self.chat_input) < 60:
                self.chat_input += event.unicode
            return
        if event.key == K_ESCAPE:
            self.state = STATE_PAUSED
            self.pause_focus = 0
        elif event.key == K_t:
            self.chat_active = True
            self.chat_input = ''
        elif event.key == K_c:
            self.camera.cycle_mode()

    # ------------------------------------------------------------------ simulation
    def update(self):
        keys = pygame.key.get_pressed()
        p = self.player

        if self.state == STATE_MENU:
            p.propeller_angle = (p.propeller_angle + 8) % 360
            p.color = PLANE_OPTIONS[self.settings['plane_idx']]['color']
            for d in self.drones:
                d.update()
            sound.set_engine_volume(0.06)
            return
        if self.state != STATE_PLAYING:
            return

        self.process_network()
        was_alive = p.health > 0
        drone_health = [d.health for d in self.drones]

        p.handle_input(NoKeys() if self.chat_active else keys)
        self.env.update([p.x, p.y, p.z])
        p.update(self.drones)
        for d, before in zip(self.drones, drone_health):
            d.update()
            if before > 0 and d.health <= 0:
                self.score += d.reward
                self.add_event(f"{self.player_name} shot down a {'bandit' if d.reward > 1 else 'target'}")

        self.check_remote_hits()

        if p.health > 0 and self.env.collides(p.x, p.y, p.z):
            p.health = 0
        if was_alive and p.health <= 0:
            self.on_player_death()

        for b in p.bullets:
            if b.pop('just_fired', False):
                self.net.send({'type': 'bullet', 'player_id': self.player_id, 'x': b['x'], 'y': b['y'], 'z': b['z'],
                               'yaw': b['yaw'], 'pitch': b['pitch']})
        self.update_remote()
        if p.is_airborne:
            self.has_flown = True

        self.camera.update()
        sound.set_engine_volume(0.12 + 0.18 * p.thrust_level)
        if p.is_airborne:
            sound.play_wind(0.0)
            sound.set_wind_volume(min(1.0, p.velocity / p.v_max) * 0.8)
        else:
            sound.stop_wind()

    def check_remote_hits(self):
        p = self.player
        for rp in self.remote.values():
            g = rp['plane']
            if g.health <= 0:
                continue
            for b in p.bullets:
                if b['life'] > 0 and math.dist((b['x'], b['y'], b['z']), (g.x, g.y, g.z)) < HIT_RADIUS + 0.5:
                    b['life'] = 0
                    g.health -= b['damage']
                    self.net.send({'type': 'hit', 'target_id': g.player_id, 'damage': b['damage'],
                                   'attacker_name': self.player_name})
        p.bullets = [b for b in p.bullets if b['life'] > 0]

    def on_player_death(self):
        sound.play_crash()
        attacker, when = self.last_attacker
        if attacker and time.time() - when < 8:
            self.add_event(f"{attacker} shot down {self.player_name}")
            self.net.send({'type': 'kill', 'killer_name': attacker, 'victim_name': self.player_name})
        else:
            text = f"{self.player_name} crashed"
            self.add_event(text)
            self.net.send({'type': 'event', 'text': text})
        self.last_attacker = (None, 0.0)

    # ------------------------------------------------------------------ 3D rendering
    def render_world(self):
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        gluPerspective(60, WIDTH / HEIGHT, 0.3, 600.0)
        glMatrixMode(GL_MODELVIEW)
        glLoadIdentity()

        p = self.player
        if self.state == STATE_MENU:
            self.camera.apply_orbit((p.x, p.y, p.z), time.time())
        else:
            self.camera.apply()

        glEnable(GL_DEPTH_TEST)
        self.skybox.draw([p.x, p.y, p.z])
        self.env.draw([p.x, p.y, p.z])

        if self.state == STATE_MENU or self.camera.get_mode() != 'cockpit':
            p.draw()
        else:
            p.draw_bullets()
        for d in self.drones:
            d.draw()
        for rp in self.remote.values():
            rp['plane'].draw()

        glDisable(GL_LIGHTING)
        glColor3f(1.0, 0.75, 0.25)
        for b in self.remote_bullets:
            glPushMatrix()
            glTranslatef(b['x'], b['y'], b['z'])
            glRotatef(-b['yaw'], 0, 1, 0)
            glRotatef(b['pitch'], 1, 0, 0)
            glScalef(0.12, 0.12, 2.2)
            draw_cube()
            glPopMatrix()
        glEnable(GL_LIGHTING)

    def collect_labels(self):
        """Project nameplates/health bars while the 3D matrices are still active."""
        labels = []
        p = self.player
        for d in self.drones:
            if d.health > 0:
                labels.append(('drone', d, d.x, d.y + 4.5, d.z))
        for rp in self.remote.values():
            g = rp['plane']
            if g.health > 0:
                labels.append(('pilot', rp, g.x, g.y + 4.5, g.z))
        out = []
        for kind, obj, x, y, z in labels:
            dist = math.dist((p.x, p.y, p.z), (x, y, z))
            if dist > 420:
                continue
            pos = world_to_screen(x, y, z)
            if pos:
                out.append((kind, obj, pos, dist))
        yaw, pitch = math.radians(p.yaw), math.radians(p.pitch)
        ahead = world_to_screen(p.x + 150 * math.sin(yaw) * math.cos(pitch), p.y + 150 * math.sin(pitch),
                                p.z - 150 * math.cos(yaw) * math.cos(pitch))
        return out, ahead

    # ------------------------------------------------------------------ 2D rendering
    def draw_gradient(self):
        glBegin(GL_QUADS)
        glColor4f(0.02, 0.04, 0.08, 0.80); glVertex2f(0, HEIGHT); glVertex2f(WIDTH, HEIGHT)
        glColor4f(0.02, 0.04, 0.08, 0.15); glVertex2f(WIDTH, HEIGHT * 0.45); glVertex2f(0, HEIGHT * 0.45)
        glColor4f(0.02, 0.04, 0.08, 0.15); glVertex2f(0, HEIGHT * 0.45); glVertex2f(WIDTH, HEIGHT * 0.45)
        glColor4f(0.02, 0.04, 0.08, 0.85); glVertex2f(WIDTH, 0); glVertex2f(0, 0)
        glEnd()

    def draw_menu(self):
        self.hit_rects = {}
        self.draw_gradient()
        cx = WIDTH / 2
        draw_text(cx, 672, "MULTIPLAYER FLIGHT SIMULATOR", 70, color=(255, 255, 255), anchor='center', bold=True)
        draw_text(cx, 636, "Take off, dogfight your friends, shoot down the targets", 26, color=TEXT_ACCENT, anchor='center')

        px, py, pw, ph = 250, 168, 700, 440
        draw_rounded_box(px, py, pw, ph, radius=18, color=(0.03, 0.06, 0.1, 0.80))

        def field(name, label, value, fx, fy, fw, focused, placeholder=''):
            draw_text(fx, fy + 48, label, 19, color=TEXT_DIM)
            draw_rounded_box(fx, fy, fw, 42, radius=8, color=(1, 1, 1, 0.07 if not focused else 0.12),
                             border=(*ACCENT, 0.95) if focused else (1, 1, 1, 0.15))
            caret = '|' if focused and int(time.time() * 2) % 2 == 0 else ''
            if value or focused:
                draw_text(fx + 14, fy + 12, value + caret, 26)
            else:
                draw_text(fx + 14, fy + 12, placeholder, 26, color=TEXT_DIM)
            self.hit_rects[name] = (fx, fy, fw, 42)

        field('callsign', 'CALLSIGN', self.settings['callsign'], px + 30, py + ph - 90, 300, self.focus == 0)
        field('server', 'SERVER IP  (leave blank to play solo)', self.settings['server_ip'], px + 370, py + ph - 90, 300,
              self.focus == 1, 'solo play')

        draw_text(px + 30, py + ph - 138, 'AIRCRAFT', 19, color=TEXT_DIM)
        cw, ch, gap = 200, 168, 20
        for i, opt in enumerate(PLANE_OPTIONS):
            x = px + 30 + i * (cw + gap)
            y = py + ph - 148 - ch
            selected = i == self.settings['plane_idx']
            border = (*ACCENT, 1.0) if selected else (1, 1, 1, 0.15)
            fill = (0.1, 0.25, 0.35, 0.65) if selected else (1, 1, 1, 0.05)
            draw_rounded_box(x, y, cw, ch, radius=12, color=fill, border=border)
            if selected and self.focus == 2:
                draw_rounded_box(x - 3, y - 3, cw + 6, ch + 6, radius=14, color=(0, 0, 0, 0), border=(*ACCENT, 0.5))
            c = opt['color']
            draw_rounded_box(x + 14, y + ch - 44, 22, 22, radius=6, color=(*c, 1.0), border=None)
            draw_text(x + 46, y + ch - 41, opt['name'], 30, bold=True)
            for row, (label, ratio) in enumerate([('SPEED', opt['max_speed'] / 1500), ('CEILING', opt['max_altitude'] / 50000),
                                                  ('FIREPOWER', opt['firepower'] / 5)]):
                ry = y + ch - 76 - row * 34
                draw_text(x + 14, ry + 8, label, 17, color=TEXT_DIM)
                draw_bar(x + 14, ry, cw - 28, 7, ratio, ACCENT if selected else (0.55, 0.65, 0.75))
            self.hit_rects[f'plane{i}'] = (x, y, cw, ch)

        bw, bh = 280, 54
        bx, by = WIDTH / 2 - bw / 2, py + 52
        focused = self.focus == 3
        draw_rounded_box(bx, by, bw, bh, radius=12, color=(0.1, 0.55, 0.85, 0.95) if focused else (0.08, 0.38, 0.6, 0.85),
                         border=(1, 1, 1, 0.5) if focused else (1, 1, 1, 0.2))
        draw_text(WIDTH / 2, by + 17, "START FLIGHT", 32, anchor='center', bold=True)
        self.hit_rects['start'] = (bx, by, bw, bh)

        if self.menu_error:
            draw_text(WIDTH / 2, by + bh + 12, self.menu_error, 22, color=BAD, anchor='center')
        draw_text(WIDTH / 2, py + 20, "TAB / Up / Down: change field     Left / Right: choose aircraft     ENTER: continue",
                  18, color=TEXT_DIM, anchor='center')

        draw_text(WIDTH / 2, 84, "W / S  throttle      Up / Down  pitch      Left / Right  bank and steer      SPACE  fire",
                  21, color=TEXT, anchor='center')
        draw_text(WIDTH / 2, 56, "C  camera      T  chat      TAB  scoreboard      ESC  pause",
                  21, color=TEXT, anchor='center')
        draw_text(WIDTH / 2, 28, "Take off: full throttle (W), then pull back (Down arrow) once you pick up speed.",
                  19, color=TEXT_DIM, anchor='center')

    def draw_radar(self):
        p = self.player
        R = 82
        cx, cy = WIDTH - 118, 128
        draw_rounded_box(cx - R - 14, cy - R - 14, 2 * R + 28, 2 * R + 28, radius=18)
        glColor4f(0.05, 0.16, 0.12, 0.85)
        draw_circle(cx, cy, R, 64, filled=True)
        glColor4f(0.3, 0.85, 0.5, 0.35)
        glLineWidth(1.2)
        for f in (0.33, 0.66, 1.0):
            draw_circle(cx, cy, R * f, 48)
        glBegin(GL_LINES)
        glVertex2f(cx - R, cy); glVertex2f(cx + R, cy)
        glVertex2f(cx, cy - R); glVertex2f(cx, cy + R)
        glEnd()

        yaw = math.radians(p.yaw)
        fx, fz = math.sin(yaw), -math.cos(yaw)
        rx, rz = math.cos(yaw), math.sin(yaw)

        def blip(wx, wz, color, size):
            dx, dz = wx - p.x, wz - p.z
            sx, sy = (dx * rx + dz * rz), (dx * fx + dz * fz)
            dist = math.hypot(sx, sy)
            edge = dist > RADAR_RANGE
            k = R / max(dist, 1e-6) if edge else R / RADAR_RANGE
            glColor4f(*color[:3], 0.45 if edge else 1.0)
            glPointSize(size - (2 if edge else 0))
            glBegin(GL_POINTS)
            glVertex2f(cx + sx * k, cy + sy * k)
            glEnd()

        glEnable(GL_POINT_SMOOTH)
        for r in self.env.runways:
            blip(r[0][0], r[0][2], (0.7, 0.7, 0.75), 6)
        for d in self.drones:
            if d.health > 0:
                blip(d.x, d.z, (1.0, 0.3, 0.3) if d.reward > 1 else (0.3, 0.65, 1.0), 8)
        for rp in self.remote.values():
            if rp['plane'].health > 0:
                blip(rp['plane'].x, rp['plane'].z, (0.3, 1.0, 0.5), 9)

        glColor3f(1.0, 0.95, 0.3)
        glBegin(GL_TRIANGLES)
        glVertex2f(cx, cy + 9); glVertex2f(cx - 6, cy - 6); glVertex2f(cx + 6, cy - 6)
        glEnd()
        nx, ny = -math.sin(yaw), math.cos(yaw)
        draw_text(cx + nx * (R - 10), cy + ny * (R - 10), 'N', 18, color=(255, 120, 120), anchor='center', valign='middle')

    def draw_hud(self, labels, ahead):
        p = self.player
        t = time.time()

        for kind, obj, (sx, sy), dist in labels:
            alpha = max(0.25, 1.0 - dist / 500)
            if kind == 'drone':
                draw_health_bar(sx - 26, sy, 52, 6, obj.health)
                draw_text(sx, sy + 9, 'BANDIT' if obj.reward > 1 else 'TARGET', 15,
                          color=(255, 110, 110) if obj.reward > 1 else (140, 190, 255), anchor='center', alpha=alpha)
            else:
                plane = obj['plane']
                draw_health_bar(sx - 30, sy, 60, 6, plane.health)
                draw_text(sx, sy + 9, obj['name'], 20, color=(120, 255, 160), anchor='center', alpha=alpha)

        if ahead and p.health > 0:
            draw_reticle(*ahead)

        # pilot card
        draw_rounded_box(20, HEIGHT - 94, 270, 74)
        draw_text(36, HEIGHT - 52, self.player_name, 26, bold=True)
        draw_text(36, HEIGHT - 72, 'HULL', 15, color=TEXT_DIM)
        draw_health_bar(76, HEIGHT - 70, 196, 10, p.health)
        draw_text(274, HEIGHT - 52, f"{max(0, int(p.health))}", 22, color=health_color(p.health / 100), anchor='right')

        # score
        draw_rounded_box(WIDTH / 2 - 75, HEIGHT - 70, 150, 50, radius=14)
        draw_text(WIDTH / 2, HEIGHT - 38, f"{self.score}", 36, anchor='center', bold=True)
        draw_text(WIDTH / 2, HEIGHT - 58, 'SCORE', 15, color=TEXT_DIM, anchor='center')

        # network + view
        draw_rounded_box(WIDTH - 250, HEIGHT - 76, 230, 56)
        online = self.net.connected
        glColor4f(*(GOOD if online else WARN), 1.0)
        draw_circle(WIDTH - 232, HEIGHT - 40, 5, 16, filled=True)
        status = f"ONLINE  -  {len(self.remote) + 1} pilot{'s' if self.remote else ''}" if online else self.net.status
        draw_text(WIDTH - 218, HEIGHT - 46, status[:30], 17, color=TEXT)
        draw_text(WIDTH - 232, HEIGHT - 66, f"{int(self.clock.get_fps())} FPS   -   {self.camera.get_mode().title()} view", 16, color=TEXT_DIM)

        # event feed
        y = HEIGHT - 108
        for text, born in reversed(self.events):
            age = t - born
            if age > 7:
                continue
            draw_text(WIDTH - 24, y, text, 21, anchor='right', alpha=max(0.0, min(1.0, 7 - age)))
            y -= 24

        # flight data
        draw_rounded_box(20, 20, 330, 132)
        draw_text(38, 126, 'AIRSPEED', 15, color=TEXT_DIM)
        draw_text(38, 94, f"{int(p.airspeed_knots)}", 44, bold=True)
        draw_text(38 + text_width(f"{int(p.airspeed_knots)}", 44, True) + 6, 98, 'KT', 18, color=TEXT_DIM)
        draw_text(196, 126, 'ALTITUDE', 15, color=TEXT_DIM)
        draw_text(196, 94, f"{int(p.altitude_ft):,}", 44, bold=True)
        draw_text(196 + text_width(f"{int(p.altitude_ft):,}", 44, True) + 6, 98, 'FT', 18, color=TEXT_DIM)
        draw_text(38, 62, f"HDG {int(p.yaw % 360):03d}", 20, color=TEXT_ACCENT)
        draw_text(196, 62, self.plane_name(), 20, color=TEXT_ACCENT)
        draw_text(38, 34, 'FUEL', 15, color=TEXT_DIM)
        draw_bar(80, 32, 252, 9, p.fuel / 100, (*health_color(p.fuel / 100), 0.95))

        # throttle
        draw_rounded_box(WIDTH - 308, 40, 74, 180)
        draw_text(WIDTH - 271, 198, f"{int(p.thrust_level * 100)}%", 18, anchor='center')
        draw_throttle(WIDTH - 284, 56, 24, 130, p.thrust_level)
        draw_text(WIDTH - 271, 46, 'THR', 14, color=TEXT_DIM, anchor='center')

        self.draw_radar()
        self.draw_chat()

        # warnings and hints
        pulse = abs(math.sin(t * 5))
        if p.health > 0 and p.is_stalling:
            draw_text(WIDTH / 2, HEIGHT * 0.66, 'STALL', 54, color=BAD, anchor='center', alpha=0.4 + 0.6 * pulse, bold=True)
        if p.fuel < 20 and p.fuel > 0:
            draw_text(WIDTH / 2, HEIGHT * 0.66 - 40, 'LOW FUEL', 28, color=WARN, anchor='center', alpha=0.4 + 0.6 * pulse)
        elif p.fuel <= 0:
            draw_text(WIDTH / 2, HEIGHT * 0.66 - 40, 'OUT OF FUEL', 28, color=BAD, anchor='center')
        if p.health <= 0:
            draw_text(WIDTH / 2, HEIGHT * 0.58, 'AIRCRAFT DESTROYED', 46, color=BAD, anchor='center', bold=True)
            draw_text(WIDTH / 2, HEIGHT * 0.58 - 34, 'Respawning...', 24, color=TEXT, anchor='center')
        elif not self.has_flown and not self.chat_active:
            if p.thrust_level < 0.5:
                msg = 'Hold W to open the throttle'
            elif p.velocity < p.takeoff_speed:
                msg = 'Build up speed, then pull back with the Down arrow'
            else:
                msg = 'Pull back (Down arrow) to take off!'
            hint_w = text_width(msg, 24) + 40
            draw_rounded_box(WIDTH / 2 - hint_w / 2, 160, hint_w, 40, radius=12)
            draw_text(WIDTH / 2, 172, msg, 24, color=TEXT_ACCENT, anchor='center')

    def plane_name(self):
        return PLANE_OPTIONS[self.settings['plane_idx']]['name']

    def draw_chat(self):
        now = time.time()
        lines = [m for m in self.chat if self.chat_active or now - m['t'] < 12][-7:]
        if not lines and not self.chat_active:
            return
        x, y0 = 20, 170
        h = 14 + 24 * len(lines)
        draw_rounded_box(x, y0, 400, max(h, 30), color=(0.04, 0.07, 0.11, 0.55 if not self.chat_active else 0.8))
        for i, m in enumerate(lines):
            ly = y0 + 12 + (len(lines) - 1 - i) * 24
            name_col = (255, 200, 90) if m['name'] == 'System' else TEXT_ACCENT
            draw_text(x + 12, ly, f"{m['name']}:", 19, color=name_col)
            draw_text(x + 18 + text_width(f"{m['name']}:", 19), ly, m['text'], 19)
        if self.chat_active:
            draw_rounded_box(x, y0 - 46, 400, 38, radius=10, color=(0.1, 0.14, 0.2, 0.92), border=(*ACCENT, 0.9))
            caret = '|' if int(now * 2) % 2 == 0 else ''
            draw_text(x + 12, y0 - 36, f"> {self.chat_input}{caret}", 22)

    def draw_pause(self):
        self.hit_rects = {}
        glColor4f(0.02, 0.04, 0.08, 0.6)
        glBegin(GL_QUADS)
        glVertex2f(0, 0); glVertex2f(WIDTH, 0); glVertex2f(WIDTH, HEIGHT); glVertex2f(0, HEIGHT)
        glEnd()
        bw, bh = 440, 360
        bx, by = WIDTH / 2 - bw / 2, HEIGHT / 2 - bh / 2
        draw_rounded_box(bx, by, bw, bh, radius=18, color=(0.03, 0.06, 0.1, 0.92))
        draw_text(WIDTH / 2, by + bh - 70, 'PAUSED', 56, anchor='center', bold=True)
        for i, label in enumerate(['Resume', 'Restart Mission', 'Return to Hangar']):
            y = by + bh - 150 - i * 62
            focused = i == self.pause_focus
            draw_rounded_box(bx + 50, y, bw - 100, 48, radius=10,
                             color=(0.1, 0.5, 0.8, 0.9) if focused else (1, 1, 1, 0.07),
                             border=(1, 1, 1, 0.45) if focused else (1, 1, 1, 0.12))
            draw_text(WIDTH / 2, y + 15, label, 28, anchor='center')
            self.hit_rects[f'pause{i}'] = (bx + 50, y, bw - 100, 48)
        draw_text(WIDTH / 2, by + 24, 'Up / Down to choose, ENTER to confirm, ESC to resume', 17, color=TEXT_DIM, anchor='center')

    def draw_scoreboard(self):
        rows = [(self.player_name, self.score, self.player.deaths, True)]
        rows += [(rp['name'], rp['msg'].get('score', 0), rp['msg'].get('deaths', 0), False) for rp in self.remote.values()]
        rows.sort(key=lambda r: -r[1])
        bw = 520
        bh = 110 + 34 * len(rows)
        bx, by = WIDTH / 2 - bw / 2, HEIGHT / 2 - bh / 2 + 40
        draw_rounded_box(bx, by, bw, bh, radius=16, color=(0.03, 0.06, 0.1, 0.88))
        draw_text(bx + 28, by + bh - 50, 'SCOREBOARD', 32, bold=True)
        top = by + bh - 84
        draw_text(bx + 28, top, 'PILOT', 17, color=TEXT_DIM)
        draw_text(bx + 360, top, 'SCORE', 17, color=TEXT_DIM, anchor='right')
        draw_text(bx + 470, top, 'DEATHS', 17, color=TEXT_DIM, anchor='right')
        for i, (name, sc, deaths, me) in enumerate(rows):
            y = top - 34 - i * 34
            if me:
                draw_rounded_box(bx + 14, y - 8, bw - 28, 32, radius=8, color=(*ACCENT, 0.15), border=None)
            draw_text(bx + 28, y, name, 24, color=TEXT_ACCENT if me else TEXT)
            draw_text(bx + 360, y, str(sc), 24, anchor='right')
            draw_text(bx + 470, y, str(deaths), 24, anchor='right')

    # ------------------------------------------------------------------ main loop
    def render(self):
        self.render_world()
        labels, ahead = ([], None)
        if self.state != STATE_MENU:
            labels, ahead = self.collect_labels()
        begin_2d(WIDTH, HEIGHT)
        if self.state == STATE_MENU:
            self.draw_menu()
        else:
            self.draw_hud(labels, ahead)
            if pygame.key.get_pressed()[K_TAB]:
                self.draw_scoreboard()
            if self.state == STATE_PAUSED:
                self.draw_pause()
        end_2d()
        pygame.display.flip()

    def run(self):
        while self.running:
            self.handle_events()
            self.update()
            self.render()
            self.clock.tick(60)
        self.net.stop()
        sound.stop_all_sounds()
        pygame.quit()


def main():
    Game().run()


if __name__ == '__main__':
    main()
