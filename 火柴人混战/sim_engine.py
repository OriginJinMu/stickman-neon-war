import math
import random
from dataclasses import dataclass
from typing import List, Tuple, Optional

# Native 4K 60fps continuous side-scrolling world!
WORLD_W = 19200.0
WORLD_H = 2160.0
GROUND_Y = 1840.0
GRAVITY = 2900.0
FPS = 60
DT = 1.0 / FPS
TOTAL_SECONDS = 90
TOTAL_FRAMES = TOTAL_SECONDS * FPS  # 5400 frames at buttery-smooth 60fps!

def rgb_to_bgr(r, g, b):
    return (b, g, r)

# Procedurally spaced architectural platforms along the 19,200px cyber highway
def build_platforms():
    plats = []
    x = 700.0
    idx = 0
    while x < WORLD_W - 900.0:
        w = 780.0 + (idx % 3) * 160.0
        if idx % 3 == 0:
            plats.append({"x1": x, "x2": x + w, "y": 1460.0, "type": "bridge", "pillars": [x + 120.0, x + w - 120.0]})
        elif idx % 3 == 1:
            plats.append({"x1": x, "x2": x + w, "y": 1220.0, "type": "hover", "pillars": []})
        else:
            plats.append({"x1": x, "x2": x + w, "y": 1380.0, "type": "bridge", "pillars": [x + 130.0, x + w - 130.0]})
        x += w + 380.0 + (idx % 2) * 180.0
        idx += 1
    return plats

PLATFORMS = build_platforms()

def solve_ik_2bone(root_x, root_y, target_x, target_y, l1, l2, bend_dir=1):
    dx = target_x - root_x
    dy = target_y - root_y
    dist = math.hypot(dx, dy)
    max_d = max(1e-4, l1 + l2 - 0.5)
    min_d = abs(l1 - l2) + 0.5
    if dist < 1e-4:
        dist = 1e-4
    d = max(min_d, min(max_d, dist))
    cos_a = max(-1.0, min(1.0, (l1 * l1 + d * d - l2 * l2) / (2.0 * l1 * d)))
    angle_a = math.acos(cos_a)
    base_angle = math.atan2(dy, dx)
    joint_angle = base_angle + bend_dir * angle_a
    jx = root_x + math.cos(joint_angle) * l1
    jy = root_y + math.sin(joint_angle) * l1
    ex = root_x + (dx / dist) * d
    ey = root_y + (dy / dist) * d
    return (jx, jy), (ex, ey)

class VerletChain:
    def __init__(self, x, y, n=6, seg_len=30.0):
        self.n = n
        self.seg_len = seg_len
        self.pts = [[x - i * seg_len * 0.5, y + i * 4.0] for i in range(n)]
        self.old = [p[:] for p in self.pts]

    def update(self, anchor_x, anchor_y, wind_x=0.0, grav_y=520.0, dt=DT):
        self.pts[0][0] = anchor_x
        self.pts[0][1] = anchor_y
        for i in range(1, self.n):
            vx = (self.pts[i][0] - self.old[i][0]) * 0.90
            vy = (self.pts[i][1] - self.old[i][1]) * 0.90
            self.old[i][0] = self.pts[i][0]
            self.old[i][1] = self.pts[i][1]
            self.pts[i][0] += vx + wind_x * dt * dt
            self.pts[i][1] += vy + grav_y * dt * dt
        for _ in range(3):
            self.pts[0][0] = anchor_x
            self.pts[0][1] = anchor_y
            for i in range(1, self.n):
                dx = self.pts[i][0] - self.pts[i-1][0]
                dy = self.pts[i][1] - self.pts[i-1][1]
                d = math.hypot(dx, dy) + 1e-6
                diff = (d - self.seg_len) / d
                self.pts[i][0] -= dx * diff
                self.pts[i][1] -= dy * diff

    def snapshot(self):
        return [(round(p[0], 1), round(p[1], 1)) for p in self.pts]

@dataclass
class Projectile:
    kind: str
    owner_id: int
    x: float
    y: float
    vx: float
    vy: float
    color: Tuple[int, int, int]
    color2: Tuple[int, int, int]
    life: float
    max_life: float
    radius: float
    damage: float
    angle: float = 0.0
    spin: float = 0.0
    tx: float = 0.0
    ty: float = 0.0

@dataclass
class SlashEffect:
    kind: str
    x: float
    y: float
    color: Tuple[int, int, int]
    color2: Tuple[int, int, int]
    life: float
    max_life: float
    radius: float = 120.0
    angle1: float = 0.0
    angle2: float = 0.0
    x2: float = 0.0
    y2: float = 0.0
    facing: int = 1
    thickness: int = 10

@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    color: Tuple[int, int, int]
    life: float
    max_life: float
    size: float
    kind: str = "spark"

@dataclass
class ShadowClone:
    owner_id: int
    x: float
    y: float
    facing: int
    life: float
    max_life: float

class Fighter:
    def __init__(self, fid, name, role, x, y, color, color2, enter_time=0.0):
        self.fid = fid
        self.name = name
        self.role = role
        self.x = x
        self.y = y
        self.vx = 0.0
        self.vy = 0.0
        self.target_vx = 0.0
        self.facing = 1
        self.color = color
        self.color2 = color2

        self.enter_time = enter_time
        self.active = (enter_time <= 0.0)
        self.hp = 100.0
        self.max_hp = 100.0
        self.alive = self.active
        self.respawn_t = 0.0

        self.on_ground = True
        self.flying = False
        self.flight_y_target = 1160.0

        # Universal 8 actions: idle, walk, run, dodge, dash, jump, light1/2/3, heavy, block, parry_counter + skills
        self.state = "run"
        self.state_t = 0.0
        self.state_dur = 0.3
        self.hit_done = False
        self.invuln_t = 0.0
        self.flash_t = 0.0
        self.combo_step = 0

        self.cd = {"dodge": 0.0, "dash": 0.0, "block": 0.0, "heavy": 0.0,
                   "skill1": 0.0, "skill2": 0.0, "skill3": 0.0, "ult": 3.5}

        self.highlander_t = 0.0
        self.alpha_hidden = False
        self.wing_phase = random.uniform(0, 6.28)
        self.funnels = [[x + math.cos(i*1.05)*130, y - 160 + math.sin(i*1.05)*110, 0.0] for i in range(6)]
        self.afterimages = []

        self.walk_phase = random.uniform(0, 6.28)
        self.lean = 0.0
        self.squash = 1.0
        self.cape = VerletChain(x, y - 190, n=6, seg_len=34.0)
        self.headband = VerletChain(x, y - 245, n=5, seg_len=28.0)
        self.ai_think_t = random.uniform(0.05, 0.2)

        self.stats = {"walk": 0, "run": 0, "dodge": 0, "dash": 0, "jump": 0,
                      "light": 0, "heavy": 0, "block": 0, "parry": 0,
                      "skill1": 0, "skill2": 0, "skill3": 0, "ult": 0}

    def set_state(self, st, dur):
        self.state = st
        self.state_t = 0.0
        self.state_dur = dur
        self.hit_done = False
        if st in self.stats:
            self.stats[st] += 1
        elif st.startswith("light"):
            self.stats["light"] += 1

    def get_pose(self):
        f = self.facing
        hip_h = 132.0 * self.squash
        torso_len = 96.0 * self.squash
        head_r = 25.0
        thigh_l, shin_l = 68.0, 66.0
        uarm_l, farm_l = 56.0, 54.0

        target_lean = 0.0
        crouch = 0.0
        if self.state == "walk":
            target_lean = 0.14 * f
        elif self.state == "run":
            target_lean = 0.34 * f
            crouch = 10.0
        elif self.state == "dash":
            target_lean = 0.56 * f
            crouch = 24.0
        elif self.state == "dodge":
            target_lean = -0.42 * f
            crouch = 28.0
        elif self.state == "block":
            target_lean = -0.14 * f
            crouch = 16.0
        elif self.state == "parry_counter":
            target_lean = 0.48 * f
            crouch = 18.0
        elif self.state == "skill2" and self.role == "yi":
            target_lean = 0.0
            crouch = 56.0
        elif self.state in ("heavy", "skill3", "ult"):
            p = min(1.0, self.state_t / max(0.01, self.state_dur))
            target_lean = (-0.25 + 0.72 * min(1.0, p * 2.2)) * f
            crouch = 16.0
        elif self.state.startswith("light"):
            p = min(1.0, self.state_t / max(0.01, self.state_dur))
            target_lean = (0.16 + 0.34 * math.sin(p * math.pi)) * f
            crouch = 10.0
        elif self.state == "hitstun":
            target_lean = -0.42 * f
        elif self.state == "knockdown":
            target_lean = -1.10 * f
            crouch = 82.0

        self.lean += (target_lean - self.lean) * 0.24

        hip_x = self.x
        hip_y = self.y - hip_h + crouch
        if self.state == "run":
            hip_y += abs(math.sin(self.walk_phase)) * -11.0
        elif self.state == "walk":
            hip_y += abs(math.sin(self.walk_phase)) * -4.0

        sh_x = hip_x + math.sin(self.lean) * torso_len
        sh_y = hip_y - math.cos(self.lean) * torso_len
        head_x = sh_x + math.sin(self.lean * 0.7) * 34.0
        head_y = sh_y - math.cos(self.lean * 0.7) * 34.0

        if not self.on_ground:
            if self.flying:
                lf_x, lf_y = hip_x - 28 * f, hip_y + 115 + math.sin(self.wing_phase)*8
                rf_x, rf_y = hip_x + 22 * f, hip_y + 100 - math.sin(self.wing_phase)*8
            else:
                lf_x, lf_y = hip_x - 36 * f, hip_y + 92
                rf_x, rf_y = hip_x + 42 * f, hip_y + 78
        elif self.state == "run":
            s1, c1 = math.sin(self.walk_phase), max(0.0, math.cos(self.walk_phase))
            s2, c2 = math.sin(self.walk_phase + math.pi), max(0.0, math.cos(self.walk_phase + math.pi))
            lf_x, lf_y = self.x + s1 * 68 * f, self.y - c1 * 38
            rf_x, rf_y = self.x + s2 * 68 * f, self.y - c2 * 38
        elif self.state == "walk":
            s1, c1 = math.sin(self.walk_phase), max(0.0, math.cos(self.walk_phase))
            s2, c2 = math.sin(self.walk_phase + math.pi), max(0.0, math.cos(self.walk_phase + math.pi))
            lf_x, lf_y = self.x + s1 * 42 * f, self.y - c1 * 16
            rf_x, rf_y = self.x + s2 * 42 * f, self.y - c2 * 16
        elif self.state == "skill2" and self.role == "yi":
            lf_x, lf_y = self.x - 36, self.y - 6
            rf_x, rf_y = self.x + 36, self.y - 6
        elif self.state == "knockdown":
            lf_x, lf_y = self.x + 75 * f, self.y - 8
            rf_x, rf_y = self.x + 48 * f, self.y - 18
        elif self.state in ("heavy", "skill3", "ult", "light1", "light2", "light3", "dash", "block", "parry_counter"):
            lf_x, lf_y = self.x - 50 * f, self.y
            rf_x, rf_y = self.x + 54 * f, self.y
        else:
            lf_x, lf_y = self.x - 30 * f, self.y
            rf_x, rf_y = self.x + 34 * f, self.y

        lknee, lfoot = solve_ik_2bone(hip_x, hip_y, lf_x, lf_y, thigh_l, shin_l, bend_dir=-f)
        rknee, rfoot = solve_ik_2bone(hip_x, hip_y, rf_x, rf_y, thigh_l, shin_l, bend_dir=-f)

        p = min(1.0, self.state_t / max(0.01, self.state_dur))
        weapon_angle = 0.45 if f > 0 else math.pi - 0.45
        if self.state == "idle":
            sway = math.sin(self.walk_phase * 0.7) * 8.0
            lh_x, lh_y = sh_x - 28 * f, sh_y + 56 + sway
            rh_x, rh_y = sh_x + 36 * f, sh_y + 62 - sway
        elif self.state == "walk":
            sw = math.sin(self.walk_phase) * 28.0
            lh_x, lh_y = sh_x - sw * f, sh_y + 62
            rh_x, rh_y = sh_x + sw * 0.7 * f + 18 * f, sh_y + 66
            weapon_angle = (0.55 if f > 0 else math.pi - 0.55)
        elif self.state == "run":
            sw = math.sin(self.walk_phase) * 34.0
            lh_x, lh_y = sh_x + (24 + sw) * f, sh_y + 38
            rh_x, rh_y = sh_x - 42 * f, sh_y + 45
            weapon_angle = (2.45 if f > 0 else math.pi - 2.45)
        elif self.state == "dash":
            lh_x, lh_y = sh_x + 58 * f, sh_y + 18
            rh_x, rh_y = sh_x - 58 * f, sh_y + 35
            weapon_angle = (2.75 if f > 0 else math.pi - 2.75)
        elif self.state == "dodge":
            lh_x, lh_y = sh_x + 34 * f, sh_y + 22
            rh_x, rh_y = sh_x - 36 * f, sh_y + 44
            weapon_angle = (2.2 if f > 0 else math.pi - 2.2)
        elif self.state == "block":
            lh_x, lh_y = sh_x + 52 * f, sh_y + 8
            rh_x, rh_y = sh_x + 58 * f, sh_y - 14
            weapon_angle = (-1.15 if f > 0 else math.pi + 1.15)
        elif self.state == "parry_counter":
            ang = (-2.2 + 3.6 * p) if f > 0 else (math.pi - (-2.2 + 3.6 * p))
            rh_x, rh_y = sh_x + math.cos(ang) * 98.0, sh_y + math.sin(ang) * 98.0
            lh_x, lh_y = sh_x - 32 * f, sh_y + 28
            weapon_angle = ang
        elif self.state == "skill2" and self.role == "yi":
            lh_x, lh_y = sh_x - 24 * f, sh_y + 52
            rh_x, rh_y = sh_x + 24 * f, sh_y + 52
            weapon_angle = -math.pi * 0.5
        elif self.state in ("light1", "light2", "light3"):
            ang = (-1.8 + 3.1 * p) if self.state != "light2" else (1.3 - 3.0 * p)
            if f < 0:
                ang = math.pi - ang
            rh_x, rh_y = sh_x + math.cos(ang) * 95.0, sh_y + math.sin(ang) * 95.0
            lh_x, lh_y = sh_x - 35 * f, sh_y + 38
            weapon_angle = ang
        elif self.state == "heavy":
            if self.role == "hammer":
                ang = (2.5 if f > 0 else math.pi - 2.5) if p < 0.40 else (
                    (-2.3 + 3.1 * min(1.0, ((p - 0.40) / 0.60) * 1.4)) if f > 0 else (math.pi - (-2.3 + 3.1 * min(1.0, ((p - 0.40) / 0.60) * 1.4))))
                rh_x, rh_y = sh_x + math.cos(ang) * 96.0, sh_y + math.sin(ang) * 96.0
                lh_x, lh_y = sh_x + math.cos(ang) * 62.0, sh_y + math.sin(ang) * 62.0
                weapon_angle = ang
            else:
                ang = (-2.2 if f > 0 else math.pi + 2.2) if p < 0.35 else (
                    (-2.2 + 3.4 * min(1.0, ((p - 0.35) / 0.65) * 1.5)) if f > 0 else (math.pi - (-2.2 + 3.4 * min(1.0, ((p - 0.35) / 0.65) * 1.5))))
                rh_x, rh_y = sh_x + math.cos(ang) * 98.0, sh_y + math.sin(ang) * 98.0
                lh_x, lh_y = sh_x - 28 * f, sh_y + 24
                weapon_angle = ang
        elif self.state in ("skill1", "skill2", "skill3", "ult"):
            if self.role == "archer" and self.state in ("skill1", "skill2"):
                lh_x, lh_y = sh_x + 88 * f, sh_y - 8
                rh_x, rh_y = sh_x + 15 * f, sh_y - 6
                weapon_angle = 0.0 if f > 0 else math.pi
            else:
                ang = (-2.0 + 4.2 * p) if f > 0 else (math.pi - (-2.0 + 4.2 * p))
                rh_x, rh_y = sh_x + math.cos(ang) * 96.0, sh_y + math.sin(ang) * 96.0
                lh_x, lh_y = sh_x + math.cos(ang + 0.9 * f) * 75.0, sh_y + math.sin(ang + 0.9 * f) * 75.0
                weapon_angle = ang
        else:
            lh_x, lh_y = sh_x - 36 * f, sh_y + 20
            rh_x, rh_y = sh_x + 36 * f, sh_y + 28
            weapon_angle = 0.8 if f > 0 else math.pi - 0.8

        lelbow, lhand = solve_ik_2bone(sh_x, sh_y, lh_x, lh_y, uarm_l, farm_l, bend_dir=f)
        relbow, rhand = solve_ik_2bone(sh_x, sh_y, rh_x, rh_y, uarm_l, farm_l, bend_dir=f)

        return {
            "hip": (round(hip_x, 1), round(hip_y, 1)),
            "sh": (round(sh_x, 1), round(sh_y, 1)),
            "head": (round(head_x, 1), round(head_y, 1)),
            "lknee": (round(lknee[0], 1), round(lknee[1], 1)),
            "lfoot": (round(lfoot[0], 1), round(lfoot[1], 1)),
            "rknee": (round(rknee[0], 1), round(rknee[1], 1)),
            "rfoot": (round(rfoot[0], 1), round(rfoot[1], 1)),
            "lelbow": (round(lelbow[0], 1), round(lelbow[1], 1)),
            "lhand": (round(lhand[0], 1), round(lhand[1], 1)),
            "relbow": (round(relbow[0], 1), round(relbow[1], 1)),
            "rhand": (round(rhand[0], 1), round(rhand[1], 1)),
            "w_ang": round(weapon_angle, 3),
            "head_r": head_r,
        }

class CombatSimulator:
    def __init__(self, seed=2026):
        self.rng = random.Random(seed)
        # Staggered character entrances along the continuous 19,200px side-scrolling highway!
        self.fighters: List[Fighter] = [
            Fighter(0, "剑圣", "yi",     1100.0, GROUND_Y, rgb_to_bgr(0, 255, 165),   rgb_to_bgr(175, 255, 90),  enter_time=0.0),
            Fighter(1, "劫",   "zed",    1850.0, GROUND_Y, rgb_to_bgr(255, 42, 85),   rgb_to_bgr(210, 56, 255),  enter_time=0.0),
            Fighter(2, "猎弓", "archer", 4200.0, 1460.0,   rgb_to_bgr(255, 158, 10),  rgb_to_bgr(255, 232, 110), enter_time=12.0),
            Fighter(3, "战锤", "hammer", 6400.0, 900.0,    rgb_to_bgr(0, 240, 255),   rgb_to_bgr(255, 55, 95),   enter_time=24.0),
            Fighter(4, "炽翼", "angel",  8600.0, 600.0,    rgb_to_bgr(255, 78, 196),  rgb_to_bgr(255, 215, 105), enter_time=36.0),
            Fighter(5, "浮游", "funnel", 10800.0, 1220.0,  rgb_to_bgr(85, 200, 255),  rgb_to_bgr(235, 250, 255), enter_time=48.0),
        ]
        self.projectiles: List[Projectile] = []
        self.slashes: List[SlashEffect] = []
        self.particles: List[Particle] = []
        self.clones: List[ShadowClone] = []
        self.audio_events: List[Tuple[float, str, float]] = []

        # Continuous side-scrolling anchor!
        self.scroll_x = 1480.0
        self.cam_x = 1480.0
        self.cam_y = 1380.0
        self.cam_zoom = 1.08
        self.shake = 0.0

        # Smooth time dilation (NO frame freezes!) & Kill-Cam Close-Up state!
        self.time_scale = 1.0
        self.slow_t = 0.0
        self.kill_cam_t = 0.0
        self.kill_focus = (1480.0, 1500.0)
        self.sim_time = 0.0

        self.total_clashes = 0
        self.total_blocks = 0
        self.total_parries = 0
        self.total_kills = 0
        self.total_hits = 0

    def add_sound(self, frame_idx, stype, vol=0.8):
        self.audio_events.append((frame_idx * DT, stype, vol))

    def spawn_particles(self, x, y, color, count=14, speed=520.0, kind="spark", spread=6.28, base_ang=0.0):
        for _ in range(count):
            a = base_ang + self.rng.uniform(-spread * 0.5, spread * 0.5)
            sp = self.rng.uniform(speed * 0.3, speed * 1.2)
            self.particles.append(Particle(
                x=x + self.rng.uniform(-12, 12),
                y=y + self.rng.uniform(-12, 12),
                vx=math.cos(a) * sp,
                vy=math.sin(a) * sp - (110.0 if kind in ("spark", "blood_neon") else 0.0),
                color=color,
                life=self.rng.uniform(0.24, 0.58),
                max_life=0.58,
                size=self.rng.uniform(4.5, 12.0),
                kind=kind
            ))

    def pick_target(self, f: Fighter) -> Optional[Fighter]:
        alive_others = [o for o in self.fighters if o.fid != f.fid and o.alive]
        if not alive_others:
            return None
        # Keep 剑圣 & 劫 naturally drawn to duel each other in final act (>65s)
        if self.sim_time > 65.0:
            if f.fid == 0 and self.fighters[1].alive:
                return self.fighters[1]
            if f.fid == 1 and self.fighters[0].alive:
                return self.fighters[0]
        return min(alive_others, key=lambda o: math.hypot(o.x - f.x, (o.y - f.y) * 1.3))

    def deal_damage(self, attacker: Fighter, target: Fighter, dmg: float, kb_x: float, kb_y: float, frame_idx: int, heavy=False):
        if not target.alive or target.invuln_t > 0.0 or target.alpha_hidden:
            return False

        # Weapon clash
        if target.state in ("light1", "light2", "light3", "heavy") and target.state_t < target.state_dur * 0.65 and not heavy:
            if (attacker.x < target.x and attacker.facing > 0 and target.facing < 0) or \
               (attacker.x > target.x and attacker.facing < 0 and target.facing > 0):
                cx, cy = (attacker.x + target.x) * 0.5, (attacker.y + target.y) * 0.5 - 140.0
                self.slashes.append(SlashEffect("clash_spark", cx, cy, (255, 255, 255), attacker.color, 0.25, 0.25, radius=145.0))
                self.spawn_particles(cx, cy, (240, 255, 255), count=24, speed=820.0)
                attacker.vx = -attacker.facing * 420.0
                target.vx = -target.facing * 420.0
                self.shake = max(self.shake, 14.0)
                self.time_scale = 0.35
                self.slow_t = 0.12
                self.total_clashes += 1
                self.add_sound(frame_idx, "clash", 0.9)
                return False

        # Block & Perfect Parry (弹反)!
        if target.state == "block":
            self.total_blocks += 1
            bx = target.x + target.facing * 58.0
            by = target.y - 145.0
            # Early block window = Perfect Parry!
            is_parry = (target.state_t < 0.28) or (self.rng.random() < 0.55)
            if is_parry:
                self.total_parries += 1
                target.stats["parry"] += 1
                # Dramatic golden-white Parry Shockwave + Counter-Slash!
                self.slashes.append(SlashEffect("parry_burst", bx, by, (110, 235, 255), (255, 255, 255), 0.36, 0.36, radius=210.0, facing=target.facing))
                self.slashes.append(SlashEffect("guard_hex", bx, by, target.color, (255, 255, 255), 0.32, 0.32, radius=135.0, facing=target.facing))
                self.spawn_particles(bx, by, (140, 240, 255), count=30, speed=900.0, spread=2.2, base_ang=0.0 if target.facing > 0 else math.pi)
                # Stagger attacker backward & launch parry counter!
                attacker.vx = -attacker.facing * 620.0
                attacker.set_state("hitstun", 0.32)
                target.facing = 1 if attacker.x >= target.x else -1
                target.invuln_t = 0.35
                target.set_state("parry_counter", 0.28)
                target.target_vx = target.facing * 1150.0
                target.vx = target.facing * 950.0
                self.time_scale = 0.28
                self.slow_t = 0.16
                self.shake = max(self.shake, 18.0)
                self.add_sound(frame_idx, "parry", 1.0)
            else:
                self.slashes.append(SlashEffect("guard_hex", bx, by, target.color, (255, 255, 255), 0.28, 0.28, radius=115.0, facing=target.facing))
                self.spawn_particles(bx, by, target.color, count=16, speed=620.0)
                target.vx = kb_x * 0.25
                target.hp = max(10.0, target.hp - dmg * 0.15)
                self.shake = max(self.shake, 9.0)
                self.add_sound(frame_idx, "block", 0.85)
            return False

        # Hit lands!
        self.total_hits += 1
        dmg_mult = 0.55 if (target.role == "yi" and target.state == "skill2") else 1.0
        target.hp -= dmg * dmg_mult
        target.flash_t = 0.16
        hit_x, hit_y = target.x, target.y - 140.0

        # Deepened hand/impact neon burst
        self.spawn_particles(hit_x, hit_y, target.color, count=20 if not heavy else 34, speed=700.0 if not heavy else 980.0, kind="blood_neon")
        self.spawn_particles(hit_x, hit_y, attacker.color, count=14 if not heavy else 24, speed=620.0, kind="spark")
        self.slashes.append(SlashEffect("ring", hit_x, hit_y, attacker.color, target.color, 0.18, 0.18, radius=105.0 if not heavy else 175.0))

        # Check Kill Close-up (击杀特写)!
        if target.hp <= 0.0:
            self.total_kills += 1
            target.hp = 0.0
            target.alive = False
            target.respawn_t = 3.2
            self.kill_cam_t = 0.72
            self.kill_focus = ((attacker.x + target.x) * 0.5, (attacker.y + target.y) * 0.5 - 150.0)
            self.time_scale = 0.30
            self.slow_t = 0.45
            self.shake = max(self.shake, 28.0)
            self.slashes.append(SlashEffect("x_mark", hit_x, hit_y, attacker.color, (255, 255, 255), 0.75, 0.75, radius=230.0, thickness=18))
            self.slashes.append(SlashEffect("ring", hit_x, hit_y, target.color, (255, 255, 255), 0.55, 0.55, radius=290.0))
            self.spawn_particles(hit_x, hit_y, target.color, count=48, speed=1100.0, kind="blood_neon")
            self.spawn_particles(hit_x, hit_y, attacker.color2, count=28, speed=950.0, kind="spark")
            self.add_sound(frame_idx, "kill_boom", 1.0)
            return True

        if heavy or dmg >= 14.0:
            target.vx = kb_x
            target.vy = kb_y
            target.on_ground = False
            target.set_state("knockdown" if heavy and self.rng.random() < 0.4 else "hitstun", 0.36 if heavy else 0.24)
            self.shake = max(self.shake, 20.0 if heavy else 11.0)
            self.time_scale = 0.42 if heavy else 1.0
            self.slow_t = 0.09 if heavy else 0.0
            self.add_sound(frame_idx, "heavy_hit" if heavy else "hit", 0.95 if heavy else 0.75)
        else:
            target.vx = kb_x * 0.5
            if target.state not in ("heavy", "skill3", "ult") and not (target.role == "yi" and target.state == "skill2"):
                target.set_state("hitstun", 0.16)
            self.shake = max(self.shake, 7.0)
            self.add_sound(frame_idx, "hit", 0.65)
        return True

    def trigger_skill(self, f: Fighter, target: Fighter, skill_slot: str, frame_idx: int):
        f.facing = 1 if target.x >= f.x else -1
        if f.role == "yi":
            if skill_slot == "skill1":
                f.set_state("skill1", 0.54)
                f.cd["skill1"] = 4.0
                f.invuln_t = 0.58
                f.alpha_hidden = True
                others = sorted([o for o in self.fighters if o.fid != f.fid and o.alive], key=lambda o: math.hypot(o.x - f.x, o.y - f.y))
                prev_x, prev_y = f.x, f.y - 140.0
                for o in others[:3]:
                    nx, ny = o.x, o.y - 140.0
                    self.slashes.append(SlashEffect("alpha_line", prev_x, prev_y, f.color, f.color2, 0.42, 0.42, x2=nx, y2=ny, thickness=16))
                    self.deal_damage(f, o, 14.0, f.facing * 420.0, -320.0, frame_idx)
                    prev_x, prev_y = nx, ny
                f.x = max(self.scroll_x - 1100, min(self.scroll_x + 1100, target.x - f.facing * 120.0))
                f.y = target.y
                self.add_sound(frame_idx, "alpha", 0.95)
            elif skill_slot == "skill2":
                f.set_state("skill2", 0.75)
                f.cd["skill2"] = 8.5
                f.target_vx = 120.0
                f.hp = min(f.max_hp, f.hp + 26.0)
                self.slashes.append(SlashEffect("heal_aura", f.x, f.y - 110.0, f.color, f.color2, 0.75, 0.75, radius=155.0))
                self.spawn_particles(f.x, f.y - 100.0, f.color2, count=24, speed=320.0, kind="heal")
                self.add_sound(frame_idx, "heal", 0.75)
            elif skill_slot == "skill3":
                f.set_state("skill3", 0.46)
                f.cd["skill3"] = 3.5
                f.vy = -540.0
                f.target_vx = f.facing * 480.0
                f.on_ground = False
                self.projectiles.append(Projectile("crescent", f.fid, f.x + f.facing * 80.0, f.y - 150.0,
                    f.facing * 1700.0, 0.0, f.color, f.color2, 0.75, 0.75, 115.0, 15.0, angle=0.0 if f.facing > 0 else math.pi))
                self.slashes.append(SlashEffect("arc", f.x, f.y - 150.0, f.color, f.color2, 0.30, 0.30, radius=195.0, angle1=-1.5, angle2=1.4, facing=f.facing, thickness=18))
                self.add_sound(frame_idx, "slash_heavy", 0.9)
            elif skill_slot == "ult":
                f.set_state("ult", 0.65)
                f.cd["ult"] = 9.0
                f.highlander_t = 5.5
                f.target_vx = f.facing * 1250.0
                self.slashes.append(SlashEffect("ring", f.x, f.y - 140.0, f.color, f.color2, 0.42, 0.42, radius=260.0))
                self.slashes.append(SlashEffect("arc", f.x + f.facing * 90.0, f.y - 145.0, f.color, (255, 255, 255), 0.38, 0.38, radius=240.0, angle1=-2.2, angle2=2.0, facing=f.facing, thickness=22))
                self.add_sound(frame_idx, "ult", 1.0)
        elif f.role == "zed":
            if skill_slot == "skill1":
                f.set_state("skill1", 0.34)
                f.cd["skill1"] = 2.5
                for dy_ang in (-0.15, 0.0, 0.15):
                    ang = (0.0 if f.facing > 0 else math.pi) + dy_ang
                    self.projectiles.append(Projectile("shuriken", f.fid, f.x + f.facing * 65.0, f.y - 155.0,
                        math.cos(ang) * 1850.0, math.sin(ang) * 1850.0, f.color, f.color2, 0.85, 0.85, 34.0, 9.5, spin=24.0))
                for c in self.clones:
                    if c.owner_id == f.fid:
                        ang = math.atan2((target.y - 140.0) - (c.y - 140.0), target.x - c.x)
                        self.projectiles.append(Projectile("shuriken", f.fid, c.x, c.y - 150.0,
                            math.cos(ang) * 1850.0, math.sin(ang) * 1850.0, f.color2, f.color, 0.8, 0.8, 34.0, 8.5, spin=24.0))
                self.add_sound(frame_idx, "shuriken", 0.85)
            elif skill_slot == "skill2":
                f.set_state("skill2", 0.32)
                f.cd["skill2"] = 4.2
                cx = max(self.scroll_x - 1000, min(self.scroll_x + 1000, target.x + f.facing * 140.0))
                self.clones.append(ShadowClone(f.fid, cx, target.y, -f.facing, 3.2, 3.2))
                self.slashes.append(SlashEffect("shadow_burst", cx, target.y - 130.0, f.color2, f.color, 0.35, 0.35, radius=150.0))
                self.spawn_particles(cx, target.y - 130.0, f.color2, count=20, speed=480.0)
                self.add_sound(frame_idx, "shadow", 0.85)
            elif skill_slot == "skill3":
                f.set_state("skill3", 0.36)
                f.cd["skill3"] = 3.0
                self.slashes.append(SlashEffect("ring", f.x, f.y - 140.0, f.color, f.color2, 0.28, 0.28, radius=210.0, thickness=18))
                for o in self.fighters:
                    if o.fid != f.fid and o.alive and math.hypot(o.x - f.x, o.y - f.y) < 250.0:
                        self.deal_damage(f, o, 13.0, f.facing * 520.0, -280.0, frame_idx)
                self.add_sound(frame_idx, "slash_heavy", 0.9)
            elif skill_slot == "ult":
                f.set_state("ult", 0.62)
                f.cd["ult"] = 8.5
                f.invuln_t = 0.55
                tx, ty = target.x, target.y - 140.0
                self.slashes.append(SlashEffect("alpha_line", f.x, f.y - 140.0, f.color, f.color2, 0.45, 0.45, x2=tx, y2=ty, thickness=18))
                self.slashes.append(SlashEffect("x_mark", tx, ty, f.color, f.color2, 0.78, 0.78, radius=185.0, thickness=16))
                f.x = max(self.scroll_x - 1000, min(self.scroll_x + 1000, target.x + 145.0))
                f.y = target.y
                f.facing = -1
                self.deal_damage(f, target, 24.0, -560.0, -480.0, frame_idx, heavy=True)
                self.add_sound(frame_idx, "ult", 1.0)
        elif f.role == "hammer":
            if skill_slot in ("skill1", "ult"):
                f.set_state("heavy" if skill_slot == "skill1" else "ult", 0.68)
                f.cd[skill_slot] = 3.8 if skill_slot == "skill1" else 8.0
                f.target_vx = f.facing * 520.0
                if skill_slot == "ult":
                    f.vy = -520.0
                    f.on_ground = False
                self.add_sound(frame_idx, "charge", 0.85)
            else:
                f.set_state("skill2", 0.48)
                f.cd["skill2"] = 3.6
                f.target_vx = f.facing * 1020.0
                self.slashes.append(SlashEffect("arc", f.x, f.y - 140.0, f.color, f.color2, 0.36, 0.36, radius=210.0, angle1=-2.4, angle2=2.2, facing=f.facing, thickness=20))
                self.add_sound(frame_idx, "slash_heavy", 0.9)
        elif f.role == "angel":
            if skill_slot in ("skill1", "skill2"):
                f.set_state("skill1", 0.40)
                f.cd["skill1"] = 2.8
                base = math.atan2((target.y - 140.0) - (f.y - 150.0), target.x - f.x)
                for off in (-0.20, -0.06, 0.06, 0.20):
                    a = base + off
                    self.projectiles.append(Projectile("feather", f.fid, f.x + math.cos(a)*60, f.y - 150.0 + math.sin(a)*60,
                        math.cos(a)*1600.0, math.sin(a)*1600.0, f.color, f.color2, 0.85, 0.85, 28.0, 9.0, angle=a))
                self.add_sound(frame_idx, "shuriken", 0.8)
            else:
                f.set_state("ult", 0.58)
                f.cd["ult"] = 7.0
                ang = math.atan2((target.y - 120.0) - (f.y - 140.0), target.x - f.x)
                f.vx = math.cos(ang) * 1450.0
                f.vy = math.sin(ang) * 1450.0
                f.target_vx = f.vx
                f.on_ground = False
                self.slashes.append(SlashEffect("alpha_line", f.x, f.y - 140.0, f.color, f.color2, 0.42, 0.42, x2=target.x, y2=target.y - 120.0, thickness=22))
                self.add_sound(frame_idx, "ult", 0.95)
        elif f.role == "funnel":
            if skill_slot in ("skill1", "ult"):
                f.set_state("skill1" if skill_slot == "skill1" else "ult", 0.52)
                f.cd[skill_slot] = 3.2 if skill_slot == "skill1" else 7.2
                tx, ty = target.x, target.y - 140.0
                for fn in f.funnels:
                    self.projectiles.append(Projectile("laser_beam", f.fid, fn[0], fn[1], 0.0, 0.0, f.color, f.color2, 0.26, 0.26, 22.0, 4.5, tx=tx, ty=ty))
                self.deal_damage(f, target, 13.0 if skill_slot == "skill1" else 19.0, f.facing * 450.0, -260.0, frame_idx, heavy=(skill_slot == "ult"))
                self.add_sound(frame_idx, "laser", 0.9)
            else:
                f.set_state("skill2", 0.40)
                f.cd["skill2"] = 4.0
                self.slashes.append(SlashEffect("guard_hex", f.x, f.y - 140.0, f.color, f.color2, 0.38, 0.38, radius=190.0, facing=f.facing))
                for o in self.fighters:
                    if o.fid != f.fid and o.alive and math.hypot(o.x - f.x, o.y - f.y) < 260.0:
                        self.deal_damage(f, o, 10.0, (1 if o.x >= f.x else -1) * 720.0, -340.0, frame_idx)
                self.add_sound(frame_idx, "block", 0.85)
        elif f.role == "archer":
            if math.hypot(target.x - f.x, target.y - f.y) < 290.0:
                f.set_state("skill3", 0.42)
                f.cd["skill3"] = 2.8
                self.slashes.append(SlashEffect("arc", f.x, f.y - 140.0, f.color, f.color2, 0.28, 0.28, radius=185.0, angle1=-1.8, angle2=1.8, facing=f.facing, thickness=16))
                self.deal_damage(f, target, 13.0, f.facing * 520.0, -280.0, frame_idx)
                f.target_vx = -f.facing * 680.0
                f.vy = -460.0
                f.on_ground = False
                self.add_sound(frame_idx, "slash_heavy", 0.85)
            elif skill_slot == "ult":
                f.set_state("ult", 0.52)
                f.cd["ult"] = 7.2
                ang = math.atan2((target.y - 140.0) - (f.y - 155.0), target.x - f.x)
                self.projectiles.append(Projectile("charged_arrow", f.fid, f.x + f.facing * 70.0, f.y - 155.0,
                    math.cos(ang)*2250.0, math.sin(ang)*2250.0, f.color, f.color2, 0.9, 0.9, 44.0, 20.0, angle=ang))
                self.add_sound(frame_idx, "laser", 0.9)
            else:
                f.set_state("skill1", 0.38)
                f.cd["skill1"] = 2.5
                base = math.atan2((target.y - 140.0) - (f.y - 155.0), target.x - f.x)
                for off in (-0.11, 0.0, 0.11):
                    a = base + off
                    self.projectiles.append(Projectile("arrow", f.fid, f.x + f.facing * 65.0, f.y - 155.0,
                        math.cos(a)*1850.0, math.sin(a)*1850.0, f.color, f.color2, 0.9, 0.9, 24.0, 9.0, angle=a))
                self.add_sound(frame_idx, "shuriken", 0.8)

    def update_ai(self, f: Fighter, frame_idx: int):
        # Continuous forward-running momentum! If falling behind scroll_x, run forward!
        if f.x < self.scroll_x - 1050.0:
            f.facing = 1
            f.set_state("run", 0.35)
            f.target_vx = 860.0
            if f.on_ground and self.rng.random() < 0.25:
                f.vy = -1240.0
                f.on_ground = False
                f.set_state("jump", 0.35)
            return

        target = self.pick_target(f)
        if target is None:
            f.facing = 1
            f.set_state("run", 0.35)
            f.target_vx = 540.0
            return

        dx = target.x - f.x
        dy = target.y - f.y
        dist = math.hypot(dx, dy)
        f.facing = 1 if dx >= 0 else -1

        if f.role == "angel":
            f.flying = True
            f.flight_y_target = 1140.0 + math.sin(self.sim_time * 1.8) * 150.0

        # Threat detection for reactive Block/Parry or Dodge!
        threat = any(p.owner_id != f.fid and math.hypot(p.x - f.x, p.y - (f.y - 140.0)) < 265.0 for p in self.projectiles)
        if not threat and target.state in ("light1", "light2", "light3", "heavy", "skill3", "ult") and dist < 265.0:
            threat = True

        if threat:
            r = self.rng.random()
            if f.cd["block"] <= 0.0 and r < 0.46:
                f.set_state("block", 0.42)
                f.cd["block"] = 1.9
                f.target_vx = 80.0
                return
            elif f.cd["dodge"] <= 0.0 and r < 0.80:
                f.set_state("dodge", 0.28)
                f.cd["dodge"] = 1.8
                f.invuln_t = 0.30
                f.target_vx = (f.facing if self.rng.random() < 0.55 else -f.facing) * 1140.0
                self.spawn_particles(f.x, f.y - 120.0, f.color, count=10, speed=360.0, kind="dust")
                self.add_sound(frame_idx, "whoosh", 0.55)
                return

        if f.cd["ult"] <= 0.0 and dist < 950.0 and self.rng.random() < 0.38:
            self.trigger_skill(f, target, "ult", frame_idx)
            return

        if f.role == "yi" and f.hp < 65.0 and f.cd["skill2"] <= 0.0 and dist > 260.0:
            self.trigger_skill(f, target, "skill2", frame_idx)
            return

        for sk in ("skill1", "skill2", "skill3"):
            if f.cd[sk] <= 0.0 and self.rng.random() < 0.28:
                if (f.role in ("archer", "funnel", "angel", "zed") and dist < 1100.0) or dist < 560.0:
                    self.trigger_skill(f, target, sk, frame_idx)
                    return

        if dist < 245.0 and abs(dy) < 170.0:
            if f.cd["heavy"] <= 0.0 and self.rng.random() < 0.32:
                f.set_state("heavy", 0.60 if f.role == "hammer" else 0.46)
                f.cd["heavy"] = 2.4
                f.target_vx = f.facing * 260.0
                self.add_sound(frame_idx, "charge", 0.6)
            else:
                f.combo_step = (f.combo_step % 3) + 1
                f.set_state(f"light{f.combo_step}", 0.23 if f.highlander_t <= 0 else 0.17)
                f.target_vx = f.facing * 320.0
                self.add_sound(frame_idx, "slash", 0.65)
            return

        if f.on_ground and ((dy < -160.0 and abs(dx) < 620.0) or (self.rng.random() < 0.14)):
            f.vy = -1260.0
            f.on_ground = False
            f.set_state("jump", 0.35)
            f.target_vx = f.facing * 560.0
            self.spawn_particles(f.x, f.y, (190, 220, 255), count=8, speed=260.0, kind="dust")
            self.add_sound(frame_idx, "whoosh", 0.45)
            return

        if 340.0 < dist < 900.0 and f.cd["dash"] <= 0.0 and self.rng.random() < 0.35:
            f.set_state("dash", 0.26)
            f.cd["dash"] = 1.8
            f.target_vx = f.facing * (1400.0 if f.highlander_t > 0 else 1180.0)
            self.slashes.append(SlashEffect("ring", f.x - f.facing * 30.0, f.y - 130.0, f.color, (255, 255, 255), 0.22, 0.22, radius=95.0))
            self.add_sound(frame_idx, "whoosh", 0.6)
            return

        if 240.0 < dist < 430.0 and self.rng.random() < 0.36:
            f.set_state("walk", 0.38)
            f.target_vx = f.facing * 300.0 + 90.0
        else:
            f.set_state("run", 0.34)
            spd = 740.0 if f.role in ("yi", "zed") else 640.0
            if f.highlander_t > 0:
                spd *= 1.30
            f.target_vx = (-f.facing * spd * 0.75) if (f.role in ("archer", "funnel") and dist < 400.0 and self.rng.random() < 0.4) else (f.facing * spd)

    def step(self, frame_idx: int):
        # Smooth time-scale recovery (zero frame freezes!)
        if self.slow_t > 0.0:
            self.slow_t = max(0.0, self.slow_t - DT)
            if self.slow_t <= 0.0:
                self.time_scale = 1.0
        dt = DT * self.time_scale
        self.sim_time += DT
        if self.kill_cam_t > 0.0:
            self.kill_cam_t = max(0.0, self.kill_cam_t - DT)

        # Continuous side-scrolling progress (~145 px/s baseline, slows smoothly during kill close-up)
        scroll_spd = 148.0 * (0.25 if self.kill_cam_t > 0.0 else self.time_scale)
        self.scroll_x = min(WORLD_W - 2100.0, self.scroll_x + scroll_spd * DT)

        # Staggered character entrances & ahead-of-camera respawns!
        for f in self.fighters:
            if not f.active and self.sim_time >= f.enter_time:
                f.active = True
                f.alive = True
                f.x = self.scroll_x + 1280.0
                f.y = 950.0 if f.role in ("angel", "hammer") else GROUND_Y
                f.facing = -1
                f.set_state("dash", 0.35)
                f.target_vx = -820.0
                self.slashes.append(SlashEffect("ring", f.x, f.y - 120.0, f.color, (255, 255, 255), 0.40, 0.40, radius=220.0))
                self.add_sound(frame_idx, "ult", 0.85)
            elif f.active and not f.alive:
                f.respawn_t -= DT
                if f.respawn_t <= 0.0:
                    f.alive = True
                    f.hp = f.max_hp
                    f.x = self.scroll_x + 1150.0
                    f.y = 950.0 if f.role == "angel" else GROUND_Y
                    f.facing = -1
                    f.invuln_t = 0.7
                    f.set_state("dash", 0.32)
                    f.target_vx = -760.0
                    self.slashes.append(SlashEffect("ring", f.x, f.y - 120.0, f.color, (255, 255, 255), 0.35, 0.35, radius=190.0))

        for f in self.fighters:
            if not f.alive:
                continue
            for k in f.cd:
                if f.cd[k] > 0.0:
                    f.cd[k] = max(0.0, f.cd[k] - dt)
            if f.invuln_t > 0.0:
                f.invuln_t = max(0.0, f.invuln_t - dt)
            if f.flash_t > 0.0:
                f.flash_t = max(0.0, f.flash_t - dt)
            if f.highlander_t > 0.0:
                f.highlander_t = max(0.0, f.highlander_t - dt)

            f.state_t += dt
            f.squash += (1.0 - f.squash) * 0.16
            f.wing_phase += dt * (11.0 if f.flying else 4.5)
            f.walk_phase += dt * (17.5 if f.state == "run" else (9.0 if f.state == "walk" else 4.5))

            # Smooth velocity easing (no jerky velocity snaps!)
            accel = 14.0 if f.on_ground else 7.0
            f.vx += (f.target_vx - f.vx) * min(1.0, accel * dt)

            # Deepened hand/weapon-tip particles during active swings & skills!
            if f.state in ("light1", "light2", "light3", "heavy", "parry_counter", "skill1", "skill3", "ult") and not f.alpha_hidden:
                if frame_idx % 2 == 0:
                    pose_now = f.get_pose()
                    rh = pose_now["rhand"]
                    self.spawn_particles(rh[0], rh[1], f.color2, count=2, speed=240.0, kind="spark")

            if f.state in ("dash", "dodge", "ult", "skill1", "parry_counter") or f.highlander_t > 0:
                if frame_idx % 3 == 0 and not f.alpha_hidden:
                    f.afterimages.append([f.x, f.y, f.facing, f.get_pose(), 0.55])
            f.afterimages = [[a[0], a[1], a[2], a[3], a[4] - dt * 2.2] for a in f.afterimages if a[4] - dt * 2.2 > 0.05]

            p = f.state_t / max(0.01, f.state_dur)
            if not f.hit_done:
                if f.state in ("light1", "light2", "light3", "parry_counter") and p >= 0.42:
                    f.hit_done = True
                    is_pc = (f.state == "parry_counter")
                    self.slashes.append(SlashEffect("arc", f.x + f.facing * 58.0, f.y - 145.0, f.color, f.color2, 0.22, 0.22,
                        radius=185.0 if is_pc else 165.0, angle1=-1.5 if f.state != "light2" else 1.2,
                        angle2=1.4 if f.state != "light2" else -1.5, facing=f.facing, thickness=16 if is_pc else 14))
                    for o in self.fighters:
                        if o.fid != f.fid and o.alive and abs(o.x - (f.x + f.facing * 125.0)) < 170.0 and abs(o.y - f.y) < 160.0:
                            self.deal_damage(f, o, 14.0 if is_pc else 8.0, f.facing * (540.0 if is_pc else 360.0), -220.0, frame_idx, heavy=is_pc)
                elif f.state == "heavy" and p >= 0.50:
                    f.hit_done = True
                    if f.role == "hammer":
                        sx, sy = f.x + f.facing * 165.0, f.y
                        self.slashes.append(SlashEffect("pillar", sx, sy, f.color, f.color2, 0.52, 0.52, radius=240.0, thickness=28))
                        self.slashes.append(SlashEffect("ring", sx, sy - 40.0, f.color2, f.color, 0.40, 0.40, radius=270.0, thickness=18))
                        self.spawn_particles(sx, sy - 30.0, f.color, count=30, speed=880.0)
                        self.shake = max(self.shake, 24.0)
                        self.add_sound(frame_idx, "hammer_slam", 1.0)
                        for o in self.fighters:
                            if o.fid != f.fid and o.alive and math.hypot(o.x - sx, o.y - sy) < 310.0:
                                self.deal_damage(f, o, 20.0, (1 if o.x >= f.x else -1) * 780.0, -560.0, frame_idx, heavy=True)
                    else:
                        self.slashes.append(SlashEffect("arc", f.x + f.facing * 75.0, f.y - 145.0, f.color, (255, 255, 255), 0.28, 0.28, radius=215.0, angle1=-2.0, angle2=1.9, facing=f.facing, thickness=20))
                        for o in self.fighters:
                            if o.fid != f.fid and o.alive and abs(o.x - (f.x + f.facing * 145.0)) < 195.0 and abs(o.y - f.y) < 175.0:
                                self.deal_damage(f, o, 16.0, f.facing * 680.0, -420.0, frame_idx, heavy=True)
                elif f.state == "ult" and f.role == "yi" and p >= 0.45:
                    f.hit_done = True
                    for o in self.fighters:
                        if o.fid != f.fid and o.alive and math.hypot(o.x - f.x, o.y - f.y) < 320.0:
                            self.deal_damage(f, o, 22.0, f.facing * 720.0, -450.0, frame_idx, heavy=True)
                elif f.state == "ult" and f.role == "hammer" and p >= 0.58:
                    f.hit_done = True
                    sx, sy = f.x + f.facing * 170.0, f.y
                    self.slashes.append(SlashEffect("pillar", sx, sy, f.color, f.color2, 0.62, 0.62, radius=310.0, thickness=34))
                    self.shake = max(self.shake, 28.0)
                    self.add_sound(frame_idx, "hammer_slam", 1.0)
                    for o in self.fighters:
                        if o.fid != f.fid and o.alive and math.hypot(o.x - sx, o.y - sy) < 370.0:
                            self.deal_damage(f, o, 24.0, (1 if o.x >= f.x else -1) * 860.0, -640.0, frame_idx, heavy=True)
                elif f.state == "ult" and f.role == "angel" and p >= 0.48:
                    f.hit_done = True
                    self.slashes.append(SlashEffect("ring", f.x, f.y - 120.0, f.color, f.color2, 0.42, 0.42, radius=260.0, thickness=18))
                    for o in self.fighters:
                        if o.fid != f.fid and o.alive and math.hypot(o.x - f.x, o.y - f.y) < 280.0:
                            self.deal_damage(f, o, 20.0, f.facing * 650.0, -460.0, frame_idx, heavy=True)

            if f.state_t >= f.state_dur:
                f.alpha_hidden = False
                f.state = "run"
                f.state_t = 0.0
                f.state_dur = 0.25
                self.update_ai(f, frame_idx)
            elif f.state in ("idle", "walk", "run"):
                f.ai_think_t -= dt
                if f.ai_think_t <= 0.0:
                    f.ai_think_t = self.rng.uniform(0.14, 0.28)
                    self.update_ai(f, frame_idx)

            prev_y = f.y
            if f.flying and f.state not in ("hitstun", "knockdown"):
                f.vy += (f.flight_y_target - f.y) * 5.0 * dt
                f.vy *= 0.88
                f.on_ground = False
                if frame_idx % 20 == 0:
                    self.spawn_particles(f.x, f.y - 170.0, f.color2, count=1, speed=100.0, kind="feather")
            else:
                f.vy += GRAVITY * dt

            f.x += f.vx * dt
            f.y += f.vy * dt

            # Keep fighters within moving camera window!
            win_l, win_r = self.scroll_x - 1480.0, self.scroll_x + 1480.0
            if f.x < win_l:
                f.x = win_l
                f.vx = max(f.vx, 420.0)
                f.target_vx = 680.0
            elif f.x > win_r:
                f.x = win_r
                f.vx = min(f.vx, -220.0)

            landed = False
            if f.vy >= 0.0 and not f.flying:
                for plat in PLATFORMS:
                    if plat["x1"] <= f.x <= plat["x2"] and prev_y <= plat["y"] + 12.0 and f.y >= plat["y"]:
                        f.y = plat["y"]
                        if f.vy > 480.0:
                            f.squash = 0.84
                        f.vy = 0.0
                        f.on_ground = True
                        landed = True
                        break
            if not landed:
                if f.y >= GROUND_Y:
                    f.y = GROUND_Y
                    if f.vy > 520.0:
                        f.squash = 0.82
                    f.vy = 0.0
                    f.on_ground = True
                else:
                    f.on_ground = False

            wind_x = -f.vx * 1.4 - f.facing * 220.0
            f.cape.update(f.x - f.facing * 12.0, f.y - 205.0, wind_x=wind_x, grav_y=520.0, dt=dt)
            f.headband.update(f.x - f.facing * 18.0, f.y - 252.0, wind_x=wind_x * 1.3, grav_y=280.0, dt=dt)

            if f.role == "funnel":
                for i, fn in enumerate(f.funnels):
                    ang = self.sim_time * 3.2 + i * (2.0 * math.pi / 6.0)
                    fn[0] += (f.x + math.cos(ang) * 165.0 - fn[0]) * 0.16
                    fn[1] += (f.y - 170.0 + math.sin(ang) * 115.0 - fn[1]) * 0.16
                    fn[2] = ang

        # Solid entity separation (except during dodge/dash/invuln!)
        min_sep = 108.0
        for i in range(len(self.fighters)):
            a = self.fighters[i]
            if not a.alive or a.invuln_t > 0.0 or a.state in ("dodge", "dash") or a.alpha_hidden:
                continue
            for j in range(i + 1, len(self.fighters)):
                b = self.fighters[j]
                if not b.alive or b.invuln_t > 0.0 or b.state in ("dodge", "dash") or b.alpha_hidden:
                    continue
                if abs(a.y - b.y) < 155.0:
                    dx = b.x - a.x
                    if abs(dx) < min_sep:
                        push = (min_sep - abs(dx)) * 0.5
                        sgn = 1.0 if dx >= 0 else -1.0
                        a.x -= sgn * push
                        b.x += sgn * push

        # Projectiles
        new_projs = []
        for p in self.projectiles:
            p.life -= dt
            if p.life <= 0.0:
                continue
            if p.kind != "laser_beam":
                p.x += p.vx * dt
                p.y += p.vy * dt
                p.angle += p.spin * dt
                hit_any = False
                owner = self.fighters[p.owner_id]
                for o in self.fighters:
                    if o.fid != p.owner_id and o.alive and math.hypot(o.x - p.x, (o.y - 140.0) - p.y) < p.radius + 58.0:
                        self.deal_damage(owner, o, p.damage, (1 if p.vx >= 0 else -1) * 420.0, -240.0, frame_idx, heavy=(p.kind in ("charged_arrow", "crescent")))
                        if p.kind not in ("crescent", "charged_arrow"):
                            hit_any = True
                            break
                if hit_any:
                    continue
            new_projs.append(p)
        self.projectiles = new_projs

        self.slashes = [s for s in self.slashes if (setattr(s, 'life', s.life - dt) or True) and s.life > 0.0]
        self.clones = [c for c in self.clones if (setattr(c, 'life', c.life - dt) or True) and c.life > 0.0]

        new_parts = []
        for pt in self.particles:
            pt.life -= dt
            if pt.life <= 0.0:
                continue
            pt.x += pt.vx * dt
            pt.y += pt.vy * dt
            pt.vy += (120.0 if pt.kind == "feather" else (-220.0 if pt.kind == "heal" else 980.0)) * dt
            pt.vx *= 0.96
            new_parts.append(pt)
        self.particles = new_parts

        # Buttery-smooth cinematic camera (tracks continuous scroll_x, zooms in during Kill Close-up!)
        if self.kill_cam_t > 0.0:
            tx, ty = self.kill_focus
            tz = 1.52
            ease = 0.16
        else:
            alive_f = [f for f in self.fighters if f.alive]
            if alive_f:
                avg_x = sum(f.x for f in alive_f) / len(alive_f)
                tx = self.scroll_x * 0.65 + avg_x * 0.35
                ty = 1350.0
            else:
                tx, ty = self.scroll_x, 1350.0
            tz = 1.06
            ease = 0.05

        self.cam_x += (tx - self.cam_x) * ease
        self.cam_y += (ty - self.cam_y) * ease
        self.cam_zoom += (tz - self.cam_zoom) * ease
        self.shake *= 0.86

        sx = self.rng.uniform(-self.shake, self.shake) if self.shake > 0.5 else 0.0
        sy = self.rng.uniform(-self.shake, self.shake) if self.shake > 0.5 else 0.0
        fighters_snap = []
        for f in self.fighters:
            if not f.alive:
                continue
            fighters_snap.append({
                "fid": f.fid, "role": f.role, "x": round(f.x, 1), "y": round(f.y, 1),
                "facing": f.facing, "color": f.color, "color2": f.color2,
                "hp": round(f.hp, 1), "state": f.state, "state_t": round(f.state_t, 3),
                "flash": f.flash_t > 0.0, "hidden": f.alpha_hidden,
                "highlander": f.highlander_t > 0.0, "wing_phase": round(f.wing_phase, 2),
                "pose": f.get_pose(),
                "cape": f.cape.snapshot(),
                "headband": f.headband.snapshot(),
                "funnels": [(round(fn[0], 1), round(fn[1], 1), round(fn[2], 2)) for fn in f.funnels] if f.role == "funnel" else None,
                "afterimages": [(a[0], a[1], a[2], a[3], round(a[4], 2)) for a in f.afterimages[-3:]],
            })
        return {
            "f": frame_idx,
            "t": round(self.sim_time, 3),
            "kill_cam": self.kill_cam_t > 0.0,
            "cam": (round(self.cam_x + sx, 1), round(self.cam_y + sy, 1), round(self.cam_zoom, 4)),
            "fighters": fighters_snap,
            "clones": [(c.x, c.y, c.facing, round(c.life / c.max_life, 2)) for c in self.clones],
            "projs": [(p.kind, round(p.x,1), round(p.y,1), p.color, p.color2, round(p.angle,2), round(p.radius,1), round(p.tx,1), round(p.ty,1), round(p.life/p.max_life,2)) for p in self.projectiles],
            "slashes": [(s.kind, round(s.x,1), round(s.y,1), s.color, s.color2, round(s.life/s.max_life,2), round(s.radius,1), round(s.angle1,2), round(s.angle2,2), round(s.x2,1), round(s.y2,1), s.facing, s.thickness) for s in self.slashes],
            "parts": [(round(pt.x,1), round(pt.y,1), pt.color, round(pt.size,1), round(pt.life/pt.max_life,2), pt.kind) for pt in self.particles],
        }

    def run_all(self):
        return [self.step(i) for i in range(TOTAL_FRAMES)]

if __name__ == "__main__":
    import time
    t0 = time.time()
    sim = CombatSimulator(seed=2026)
    frames = sim.run_all()
    print(f"Sim {len(frames)} frames ({TOTAL_SECONDS}s @ {FPS}fps) in {time.time()-t0:.2f}s | hits={sim.total_hits} blocks={sim.total_blocks} parries={sim.total_parries} kills={sim.total_kills} clashes={sim.total_clashes}")
