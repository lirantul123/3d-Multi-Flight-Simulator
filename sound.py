import os

import numpy as np
import pygame

sounds = {}
channels = {}


def _synth_shoot():
    """Short gun burst: decaying noise plus a low thump (used when sounds/shoot.wav is missing)."""
    rate = pygame.mixer.get_init()[0]
    n = int(rate * 0.14)
    t = np.arange(n) / rate
    rng = np.random.default_rng(7)
    wave = rng.uniform(-1, 1, n) * np.exp(-t * 38) * 0.6 + np.sin(2 * np.pi * 110 * t) * np.exp(-t * 30) * 0.5
    samples = (np.clip(wave, -1, 1) * 32767 * 0.5).astype(np.int16)
    channels_n = pygame.mixer.get_init()[2]
    if channels_n == 2:
        samples = np.column_stack([samples, samples])
    return pygame.mixer.Sound(buffer=np.ascontiguousarray(samples))


def load_sounds():
    global sounds, channels
    try:
        pygame.mixer.pre_init(44100, -16, 2, 2048)
        pygame.mixer.init()
    except pygame.error as e:
        print(f"Audio disabled: {e}")
        return

    sound_files = {
        'engine': 'sounds/engine.wav',
        'wind': 'sounds/wind.wav',
        'shoot': 'sounds/shoot.wav',
        'stall': 'sounds/stall_warning.mp3',
        'crash': 'sounds/crash.wav'
    }

    for name, path in sound_files.items():
        try:
            if name == 'shoot' and not os.path.exists(path):
                sounds[name] = _synth_shoot()
                sounds[name].set_volume(0.35)
            else:
                sounds[name] = pygame.mixer.Sound(path)
        except (pygame.error, FileNotFoundError) as e:
            print(f"Warning: Could not load sound '{name}' from {path}. Error: {e}")
            sounds[name] = None

    channels['engine'] = pygame.mixer.Channel(0) if sounds.get('engine') else None
    channels['wind'] = pygame.mixer.Channel(1) if sounds.get('wind') else None


def play_engine(volume=0.15):
    if channels.get('engine') and sounds.get('engine'):
        channels['engine'].play(sounds['engine'], loops=-1)
        channels['engine'].set_volume(volume)


def stop_engine():
    if channels.get('engine'):
        channels['engine'].stop()


def set_engine_volume(volume):
    if channels.get('engine'):
        channels['engine'].set_volume(max(0.0, min(0.3, volume)))


def play_wind(volume=0.0):
    if channels.get('wind') and sounds.get('wind') and not channels['wind'].get_busy():
        channels['wind'].play(sounds['wind'], loops=-1)
        channels['wind'].set_volume(volume)


def stop_wind():
    if channels.get('wind'):
        channels['wind'].stop()


def set_wind_volume(volume):
    if channels.get('wind'):
        channels['wind'].set_volume(max(0.0, min(1.0, volume)))


def play_stall_warning():
    if sounds.get('stall'):
        sounds['stall'].play()


def play_crash():
    if sounds.get('crash'):
        sounds['crash'].play()


def play_shoot():
    if sounds.get('shoot'):
        sounds['shoot'].play()


def stop_all_looping():
    stop_engine()
    stop_wind()


def stop_all_sounds():
    if pygame.mixer.get_init():
        pygame.mixer.stop()
