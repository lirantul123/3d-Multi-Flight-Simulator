# Multiplayer Flight Simulator

A simple, fun, multiplayer flight simulator built with Python, PyOpenGL, and Pygame. Features:
- Take off from a runway, fly over snow-capped mountains and forests
- Multiplayer dogfights over TCP (or play solo, no server needed)
- Three planes with different speed, ceiling and firepower
- Patrolling target drones and a faster "bandit" to shoot down
- Radar, nameplates, health bars, chat and scoreboard

## How to Run

### 1. Install Dependencies
Python 3.10+ is recommended.
```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. (Optional) Start the Server
Only needed for multiplayer. Run it on the machine that hosts the game:
```bash
python3 server.py
```
It listens on port 50007. For internet play, forward that port.

### 3. Run the Game
Each player runs:
```bash
python3 main.py
```
- Enter a callsign, choose an aircraft, and press **Start Flight** (keyboard or mouse).
- Server IP: enter the host's address for multiplayer, or clear the field to play solo.
  If the server can't be reached the game simply continues in solo mode.

## Flying
1. Hold **W** to open the throttle and roll down the runway.
2. Once you have speed, pull back with the **Down arrow** to take off.
3. Keep your speed up: climbing bleeds speed, and below stall speed the nose drops.

## Controls
- **W / S**: Throttle up / down
- **Up / Down arrows**: Pitch (Down = nose up)
- **Left / Right arrows**: Bank and turn (steer on the ground)
- **SPACE**: Fire
- **C**: Cycle camera (chase, cockpit, tail)
- **T**: Chat (ENTER sends, ESC cancels)
- **TAB (hold)**: Scoreboard
- **ESC**: Pause menu (resume, restart, return to hangar)
