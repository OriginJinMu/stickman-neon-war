import math
import random
from dataclasses import dataclass, field
from typing import List, Dict, Tuple, Optional

# World coordinate space: 3840 x 2160 native 4K logical coordinates
# Arena spans wider than one screen so camera can pan & zoom smoothly!
WORLD_W = 5400.0
WORLD_H = 2160.0
GROUND_Y = 1840.0
GRAVITY = 2850.0
FPS = 30
DT = 1.0 / FPS
TOTAL_SECONDS = 120
TOTAL_FRAMES = TOTAL_SECONDS * FPS  # 3600 frames

# Colors in BGR (for OpenCV)
def rgb_to_bgr(r, g, b):
    return (b, g, r)

# Structurally grounded platforms (x1, x2, y, style)
# Well-spaced, symmetrical + tiered architectural catwalks with support pillars/thrusters
PLATFORMS = [
    # Left lower catwalk
    {"x1": 620.0,  "x2": 1520.0, "y": 1460.0, "type": "bridge", "pillars": [740.0, 1400.0]},
    # Center-left high deck
    {"x1": 1680.0, "x2": 2480.0, "y": 1180.0, "type": "hover",  "pillars": []},
    # Center-right high deck
    {"x1": 2920.0, "x2": 3720.0, "y": 1180.0, "type": "hover",  "pillars": []},
    # Right lower catwalk
    {"x1": 3880.0, "x2": 4780.0, "y": 1460.0, "type": "bridge", "pillars": [4000.0, 4660.0]},
    # Central mid bridge
    {"x1": 2250.0, "x2": 3150.0, "y": 1520.0, "type": "bridge", "pillars": [2400.0, 3000.0]},
]

def solve_ik_2bone(root_x, root_y, target_x, target_y, l1, l2, bend_dir=1):
    dx = target_x - root_x
    dy = target_y - root_y
    dist = math.hypot(dx, dy)
    max_d = max(1e-4, l1 + l2 - 0.5)
    min_d = abs(l1 - l2) + 0.5
    if dist < 1e-4:
        dist = 1e-4
    d = max(min_d, min(max_d, dist))
    cos_a = (l1 * l1 + d * d - l2 * l2) / (2.0 * l1 * d)
    cos_a = max(-1.0, min(1.0, cos_a))
    angle_a = math.acos(cos_a)
    base_angle = math.atan2(dy, dx)
    joint_angle = base_angle + bend_dir * angle_a
    jx = root_x + math.cos(joint_angle) * l1
    jy = root_y + math.sin(joint_angle) * l1
    ex = root_x + (dx / dist) * d
    ey = root_y + (dy / dist) * d
    return (jx, jy), (ex, ey)

class VerletChain:
    def __init__(self, x, y, n=6, seg_len=28.0):
        self.n = n
        self.seg_len = seg_len
        self.pts = [[x - i * seg_len * 0.5, y + i * 5.0] for i in range(n)]
        self.old = [p[:] for p in self.pts]

    def update(self, anchor_x, anchor_y, wind_x=0.0, grav_y=600.0, dt=DT):
        self.pts[0][0] = anchor_x
        self.pts[0][1] = anchor_y
        for i in range(1, self.n):
            vx = (self.pts[i][0] - self.old[i][0]) * 0.88
            vy = (self.pts[i][1] - self.old[i][1]) * 0.88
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
    kind: str  # shuriken, arrow, charged_arrow, crescent, feather, laser_beam, shockwave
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
    kind: str  # arc, alpha_line, x_mark, ring, pillar, heal_aura, guard_hex, shadow_burst, clash_spark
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
    kind: str = "spark"  # spark, feather, dust, heal, ember, blood_neon

@dataclass
class ShadowClone:
    owner_id: int
    x: float
    y: float
    facing: int
    life: float
    max_life: float
    action: str = "idle"
    action_t: float = 0.0

class Fighter:
    def __init__(self, fid, name, role, x, y, color, color2, team=0):
        self.fid = fid
        self.name = name
        self.role = role  # yi, zed, hammer, angel, funnel, archer
        self.x = x
        self.y = y
        self.vx = 0.0
        self.vy = 0.0
        self.facing = 1 if x < WORLD_W * 0.5 else -1
        self.color = color      # primary BGR
        self.color2 = color2    # secondary BGR
        self.team = team

        self.hp = 100.0
        self.max_hp = 100.0
        self.alive = True
        self.respawn_timer = 0.0

        self.on_ground = True
        self.jump_count = 0
        self.flying = False
        self.flight_y_target = 1150.0

        # Universal 8-action state machine + character-specific skills
        # Base states: idle, walk, run, dodge, dash, jump, light1, light2, light3, heavy, block, parry_counter, hitstun, knockdown
        # Skill states: skill1, skill2, skill3, ult
        self.state = "idle"
        self.state_t = 0.0
        self.state_dur = 0.3
        self.hit_done = False
        self.invuln_t = 0.0
        self.flash_t = 0.0
        self.combo_step = 0

        # Cooldowns
        self.cd = {"dodge": 0.0, "dash": 0.0, "block": 0.0, "heavy": 0.0,
                   "skill1": 0.0, "skill2": 0.0, "skill3": 0.0, "ult": 4.0}

        # Special character state
        self.highlander_t = 0.0  # Yi ult buff
        self.alpha_targets = []  # Yi alpha strike path
        self.death_mark_target = None
        self.death_mark_t = 0.0
        self.alpha_hidden = False
        self.wing_phase = random.uniform(0, 6.28)
        self.funnels = [[x + math.cos(i*1.05)*130, y - 160 + math.sin(i*1.05)*110, 0.0] for i in range(6)]
        self.afterimages = []  # list of (x, y, facing, state, state_t, alpha)

        # Articulated physics & scarf/cape
        self.walk_phase = random.uniform(0, 6.28)
        self.lean = 0.0
        self.squash = 1.0
        self.cape = VerletChain(x, y - 190, n=6, seg_len=34.0)
        self.headband = VerletChain(x, y - 245, n=5, seg_len=28.0)

        # AI target
        self.target_id = -1
        self.ai_think_t = random.uniform(0.05, 0.25)
        self.stats = {
            "walk": 0, "run": 0, "dodge": 0, "dash": 0, "jump": 0,
            "light": 0, "heavy": 0, "block": 0, "parry": 0,
            "skill1": 0, "skill2": 0, "skill3": 0, "ult": 0
        }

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
        """Compute articulated joint positions in world space using 2-bone analytical IK."""
        f = self.facing
        # Character proportions (~275 px tall in 4K — big, crisp, heroic!)
        hip_h = 132.0 * self.squash
        torso_len = 96.0 * self.squash
        head_r = 25.0
        thigh_l = 68.0
        shin_l = 66.0
        uarm_l = 56.0
        farm_l = 54.0

        # Dynamic body lean & crouch by state
        target_lean = 0.0
        crouch = 0.0
        if self.state == "walk":
            target_lean = 0.12 * f
        elif self.state == "run":
            target_lean = 0.36 * f
            crouch = 12.0
        elif self.state == "dash":
            target_lean = 0.58 * f
            crouch = 26.0
        elif self.state == "dodge":
            target_lean = -0.45 * f
            crouch = 30.0
        elif self.state == "block":
            target_lean = -0.15 * f
            crouch = 18.0
        elif self.state == "skill2" and self.role == "yi":  # Meditate
            target_lean = 0.0
            crouch = 58.0
        elif self.state in ("heavy", "skill3", "ult"):
            p = min(1.0, self.state_t / max(0.01, self.state_dur))
            target_lean = (-0.28 + 0.78 * min(1.0, p * 2.2)) * f
            crouch = 18.0
        elif self.state.startswith("light"):
            p = min(1.0, self.state_t / max(0.01, self.state_dur))
            target_lean = (0.15 + 0.35 * math.sin(p * math.pi)) * f
            crouch = 10.0
        elif self.state == "hitstun":
            target_lean = -0.45 * f
        elif self.state == "knockdown":
            target_lean = -1.15 * f
            crouch = 85.0

        self.lean += (target_lean - self.lean) * 0.32

        hip_x = self.x
        hip_y = self.y - hip_h + crouch
        if self.state == "run":
            hip_y += abs(math.sin(self.walk_phase)) * -12.0
        elif self.state == "walk":
            hip_y += abs(math.sin(self.walk_phase)) * -5.0

        sh_x = hip_x + math.sin(self.lean) * torso_len
        sh_y = hip_y - math.cos(self.lean) * torso_len
        head_x = sh_x + math.sin(self.lean * 0.7) * 34.0
        head_y = sh_y - math.cos(self.lean * 0.7) * 34.0

        # Foot targets
        if not self.on_ground:
            # Dynamic air pose
            if self.flying:
                lf_x, lf_y = hip_x - 28 * f, hip_y + 115 + math.sin(self.wing_phase)*8
                rf_x, rf_y = hip_x + 22 * f, hip_y + 100 - math.sin(self.wing_phase)*8
            else:
                lf_x, lf_y = hip_x - 35 * f, hip_y + 92
                rf_x, rf_y = hip_x + 42 * f, hip_y + 78
        elif self.state == "run":
            s1 = math.sin(self.walk_phase)
            c1 = max(0.0, math.cos(self.walk_phase))
            s2 = math.sin(self.walk_phase + math.pi)
            c2 = max(0.0, math.cos(self.walk_phase + math.pi))
            lf_x, lf_y = self.x + s1 * 68 * f, self.y - c1 * 38
            rf_x, rf_y = self.x + s2 * 68 * f, self.y - c2 * 38
        elif self.state == "walk":
            s1 = math.sin(self.walk_phase)
            c1 = max(0.0, math.cos(self.walk_phase))
            s2 = math.sin(self.walk_phase + math.pi)
            c2 = max(0.0, math.cos(self.walk_phase + math.pi))
            lf_x, lf_y = self.x + s1 * 42 * f, self.y - c1 * 16
            rf_x, rf_y = self.x + s2 * 42 * f, self.y - c2 * 16
        elif self.state == "skill2" and self.role == "yi":
            # Cross-legged meditate
            lf_x, lf_y = self.x - 36, self.y - 6
            rf_x, rf_y = self.x + 36, self.y - 6
        elif self.state == "knockdown":
            lf_x, lf_y = self.x + 75 * f, self.y - 8
            rf_x, rf_y = self.x + 48 * f, self.y - 18
        elif self.state in ("heavy", "skill3", "ult", "light1", "light2", "light3", "dash", "block"):
            # Wide martial arts stance
            lf_x, lf_y = self.x - 52 * f, self.y
            rf_x, rf_y = self.x + 56 * f, self.y
        else:
            # Natural combat idle stance
            b = math.sin(self.walk_phase * 0.5) * 4.0
            lf_x, lf_y = self.x - 30 * f, self.y
            rf_x, rf_y = self.x + 34 * f, self.y + b * 0.0

        lknee, lfoot = solve_ik_2bone(hip_x, hip_y, lf_x, lf_y, thigh_l, shin_l, bend_dir=-f)
        rknee, rfoot = solve_ik_2bone(hip_x, hip_y, rf_x, rf_y, thigh_l, shin_l, bend_dir=-f)

        # Hand targets (natural low-held weapon at idle/walk/run, dynamic swing on attacks!)
        p = min(1.0, self.state_t / max(0.01, self.state_dur))
        weapon_angle = 0.0
        if self.state == "idle":
            sway = math.sin(self.walk_phase * 0.7) * 8.0
            lh_x, lh_y = sh_x - 28 * f, sh_y + 56 + sway
            rh_x, rh_y = sh_x + 36 * f, sh_y + 62 - sway  # Low-held resting weapon!
            weapon_angle = (0.45 if f > 0 else math.pi - 0.45)
        elif self.state == "walk":
            sw = math.sin(self.walk_phase) * 28.0
            lh_x, lh_y = sh_x - sw * f, sh_y + 62
            rh_x, rh_y = sh_x + sw * 0.7 * f + 18 * f, sh_y + 66
            weapon_angle = (0.55 if f > 0 else math.pi - 0.55)
        elif self.state == "run":
            sw = math.sin(self.walk_phase) * 35.0
            lh_x, lh_y = sh_x + (25 + sw) * f, sh_y + 38
            rh_x, rh_y = sh_x - 42 * f, sh_y + 45  # Trailing weapon back like an anime swordsman!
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
            # Weapon raised diagonally in front to guard
            lh_x, lh_y = sh_x + 50 * f, sh_y + 10
            rh_x, rh_y = sh_x + 56 * f, sh_y - 12
            weapon_angle = (-1.15 if f > 0 else math.pi + 1.15)
        elif self.state == "skill2" and self.role == "yi":
            # Meditate hands on sword/knees
            lh_x, lh_y = sh_x - 24 * f, sh_y + 52
            rh_x, rh_y = sh_x + 24 * f, sh_y + 52
            weapon_angle = -math.pi * 0.5
        elif self.state in ("light1", "light2", "light3"):
            ang = (-1.8 + 3.1 * p) if self.state != "light2" else (1.3 - 3.0 * p)
            if f < 0:
                ang = math.pi - ang
            rh_x = sh_x + math.cos(ang) * 95.0
            rh_y = sh_y + math.sin(ang) * 95.0
            lh_x = sh_x - 35 * f
            lh_y = sh_y + 38
            weapon_angle = ang
        elif self.state == "heavy":
            if self.role == "hammer":
                # Corrupted Knight drag-charge -> huge overhead slam!
                if p < 0.42:
                    # Sink & drag behind
                    ang = 2.5 if f > 0 else math.pi - 2.5
                else:
                    q = (p - 0.42) / 0.58
                    ang = (-2.3 + 3.1 * min(1.0, q * 1.4)) if f > 0 else (math.pi - (-2.3 + 3.1 * min(1.0, q * 1.4)))
                rh_x = sh_x + math.cos(ang) * 96.0
                rh_y = sh_y + math.sin(ang) * 96.0
                lh_x = sh_x + math.cos(ang) * 62.0
                lh_y = sh_y + math.sin(ang) * 62.0
                weapon_angle = ang
            else:
                if p < 0.35:
                    ang = -2.2 if f > 0 else math.pi + 2.2
                else:
                    q = (p - 0.35) / 0.65
                    ang = (-2.2 + 3.4 * min(1.0, q * 1.5)) if f > 0 else (math.pi - (-2.2 + 3.4 * min(1.0, q * 1.5)))
                rh_x = sh_x + math.cos(ang) * 98.0
                rh_y = sh_y + math.sin(ang) * 98.0
                lh_x = sh_x - 28 * f
                lh_y = sh_y + 24
                weapon_angle = ang
        elif self.state in ("skill1", "skill2", "skill3", "ult"):
            if self.role == "archer" and self.state in ("skill1", "skill2"):
                # Bow draw pose
                lh_x, lh_y = sh_x + 88 * f, sh_y - 8
                rh_x, rh_y = sh_x + 15 * f, sh_y - 6
                weapon_angle = 0.0 if f > 0 else math.pi
            else:
                ang = (-2.0 + 4.2 * p) if f > 0 else (math.pi - (-2.0 + 4.2 * p))
                rh_x = sh_x + math.cos(ang) * 96.0
                rh_y = sh_y + math.sin(ang) * 96.0
                lh_x = sh_x + math.cos(ang + 0.9 * f) * 75.0
                lh_y = sh_y + math.sin(ang + 0.9 * f) * 75.0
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
            "lean": round(self.lean, 3),
        }

class CombatSimulator:
    def __init__(self, seed=2026):
        self.rng = random.Random(seed)
        self.fighters: List[Fighter] = [
            # Spotlight #1: 剑圣 (Master Yi) - Emerald & Lime Neon
            Fighter(0, "剑圣", "yi",     1500.0, GROUND_Y, rgb_to_bgr(0, 255, 165),   rgb_to_bgr(175, 255, 90),  team=0),
            # Spotlight #2: 劫 (Zed) - Crimson & Shadow Violet Neon
            Fighter(1, "劫",   "zed",    3900.0, GROUND_Y, rgb_to_bgr(255, 42, 85),   rgb_to_bgr(210, 56, 255),  team=1),
            # 腐败战锤骑士 (Corrupted Hammer Knight) - Cyan & Crimson Core
            Fighter(2, "战锤", "hammer", 2150.0, GROUND_Y, rgb_to_bgr(0, 240, 255),   rgb_to_bgr(255, 55, 95),   team=2),
            # 炽翼天使 (Seraphim Angel Lancer) - Rose-Pink & Gold
            Fighter(3, "炽翼", "angel",  3250.0, 1180.0,   rgb_to_bgr(255, 78, 196),  rgb_to_bgr(255, 215, 105), team=3),
            # 浮游炮机甲师 (Funnel Striker) - Electric Ice-Blue & White
            Fighter(4, "浮游", "funnel", 1100.0, 1460.0,   rgb_to_bgr(85, 200, 255),  rgb_to_bgr(235, 250, 255), team=4),
            # 双刃猎弓手 (Twin-Blade Ranger) - Amber Orange & Gold
            Fighter(5, "猎弓", "archer", 4300.0, 1460.0,   rgb_to_bgr(255, 158, 10),  rgb_to_bgr(255, 232, 110), team=5),
        ]
        self.projectiles: List[Projectile] = []
        self.slashes: List[SlashEffect] = []
        self.particles: List[Particle] = []
        self.clones: List[ShadowClone] = []
        self.audio_events: List[Tuple[float, str, float]] = []  # (time_s, sound_type, vol)

        # Camera state (center x, center y, zoom)
        self.cam_x = WORLD_W * 0.5
        self.cam_y = 1320.0
        self.cam_zoom = 1.0
        self.shake = 0.0
        self.hitstop = 0

        self.total_clashes = 0
        self.total_blocks = 0
        self.total_hits = 0

    def add_sound(self, frame_idx, stype, vol=0.8):
        self.audio_events.append((frame_idx * DT, stype, vol))

    def spawn_particles(self, x, y, color, count=14, speed=520.0, kind="spark", spread=6.28, base_ang=0.0):
        for _ in range(count):
            a = base_ang + self.rng.uniform(-spread * 0.5, spread * 0.5)
            sp = self.rng.uniform(speed * 0.3, speed * 1.15)
            self.particles.append(Particle(
                x=x + self.rng.uniform(-14, 14),
                y=y + self.rng.uniform(-14, 14),
                vx=math.cos(a) * sp,
                vy=math.sin(a) * sp - (120.0 if kind in ("spark", "blood_neon") else 0.0),
                color=color,
                life=self.rng.uniform(0.22, 0.55),
                max_life=0.55,
                size=self.rng.uniform(4.0, 11.0),
                kind=kind
            ))

    def get_act(self, t):
        # 3 visual & choreography acts across 120s:
        # Act 0 (0-42s): Neon Rain Overpass - 6-way free-for-all showcase of full movement & skills
        # Act 1 (42-86s): Crimson Moon Rooftop - Escalating team/aerial/platform clashes & ults
        # Act 2 (86-120s): Storm Core Citadel - Spotlight showdown! 剑圣 & 劫 center-stage high-tempo duel + final clash
        if t < 42.0:
            return 0
        elif t < 86.0:
            return 1
        return 2

    def pick_target(self, f: Fighter, act: int) -> Optional[Fighter]:
        alive_others = [o for o in self.fighters if o.fid != f.fid and o.alive]
        if not alive_others:
            return None
        # In Act 2 (last 34s), bias 剑圣 (0) and 劫 (1) to duel each other dramatically!
        if act == 2:
            if f.fid == 0:
                z = self.fighters[1]
                if z.alive:
                    return z
            elif f.fid == 1:
                y = self.fighters[0]
                if y.alive:
                    return y
        # Otherwise pick closest with slight bias toward action center
        return min(alive_others, key=lambda o: math.hypot(o.x - f.x, (o.y - f.y) * 1.4))

    def deal_damage(self, attacker: Fighter, target: Fighter, dmg: float, kb_x: float, kb_y: float, frame_idx: int, heavy=False):
        if not target.alive or target.invuln_t > 0.0 or target.alpha_hidden:
            return False

        # Weapon clash check if both attacking face-to-face!
        if target.state in ("light1", "light2", "light3", "heavy") and target.state_t < target.state_dur * 0.65 and not heavy:
            if (attacker.x < target.x and attacker.facing > 0 and target.facing < 0) or \
               (attacker.x > target.x and attacker.facing < 0 and target.facing > 0):
                cx = (attacker.x + target.x) * 0.5
                cy = (attacker.y + target.y) * 0.5 - 140.0
                self.slashes.append(SlashEffect("clash_spark", cx, cy, (255, 255, 255), attacker.color, 0.24, 0.24, radius=130.0))
                self.spawn_particles(cx, cy, (230, 255, 255), count=22, speed=780.0)
                attacker.vx = -attacker.facing * 420.0
                target.vx = -target.facing * 420.0
                self.shake = max(self.shake, 14.0)
                self.hitstop = 2
                self.total_clashes += 1
                self.add_sound(frame_idx, "clash", 0.9)
                return False

        # Block / Parry check!
        if target.state == "block":
            # Successful block!
            self.total_blocks += 1
            target.stats["parry"] += 1
            bx = target.x + target.facing * 55.0
            by = target.y - 145.0
            self.slashes.append(SlashEffect("guard_hex", bx, by, target.color, (255, 255, 255), 0.28, 0.28, radius=115.0, facing=target.facing))
            self.spawn_particles(bx, by, target.color, count=18, speed=620.0)
            target.vx = kb_x * 0.25
            target.hp = max(12.0, target.hp - dmg * 0.15)
            self.shake = max(self.shake, 10.0)
            self.add_sound(frame_idx, "block", 0.85)
            # Counter-dash opportunity!
            if target.cd["dash"] <= 0.0 and self.rng.random() < 0.65:
                target.facing = 1 if attacker.x > target.x else -1
                target.set_state("dash", 0.24)
                target.vx = target.facing * 1280.0
                target.cd["dash"] = 1.2
            return False

        # Hit lands!
        self.total_hits += 1
        dmg_mult = 0.55 if (target.role == "yi" and target.state == "skill2") else 1.0
        target.hp -= dmg * dmg_mult
        target.flash_t = 0.16
        hit_x = target.x
        hit_y = target.y - 140.0
        # Color-matched hit burst (attacker + defender neon drop-blood particles)
        self.spawn_particles(hit_x, hit_y, target.color, count=16 if not heavy else 28, speed=640.0 if not heavy else 920.0, kind="blood_neon")
        self.spawn_particles(hit_x, hit_y, attacker.color, count=10 if not heavy else 18, speed=540.0, kind="spark")
        self.slashes.append(SlashEffect("ring", hit_x, hit_y, attacker.color, target.color, 0.15, 0.15, radius=95.0 if not heavy else 165.0))

        if heavy or dmg >= 14.0:
            target.vx = kb_x
            target.vy = kb_y
            target.on_ground = False
            target.set_state("knockdown" if heavy and self.rng.random() < 0.45 else "hitstun", 0.38 if heavy else 0.24)
            self.shake = max(self.shake, 22.0 if heavy else 12.0)
            self.hitstop = 2 if heavy else 1
            self.add_sound(frame_idx, "heavy_hit" if heavy else "hit", 0.95 if heavy else 0.75)
        else:
            target.vx = kb_x * 0.5
            if target.state not in ("heavy", "skill3", "ult") and not (target.role == "yi" and target.state == "skill2"):
                target.set_state("hitstun", 0.16)
            self.shake = max(self.shake, 7.0)
            self.add_sound(frame_idx, "hit", 0.65)

        # Keep fight alive & high-energy: quick heroic resurgence instead of leaving empty arena!
        if target.hp <= 0.0:
            target.hp = target.max_hp
            target.invuln_t = 0.8
            target.set_state("dodge", 0.30)
            target.vx = -target.facing * 980.0
            target.vy = -520.0
            target.on_ground = False
            self.slashes.append(SlashEffect("ring", target.x, target.y - 140.0, target.color, (255, 255, 255), 0.35, 0.35, radius=240.0))
            self.spawn_particles(target.x, target.y - 140.0, target.color, count=30, speed=850.0)
            self.add_sound(frame_idx, "burst", 0.9)
        return True

    def trigger_skill(self, f: Fighter, target: Fighter, skill_slot: str, frame_idx: int):
        f.facing = 1 if target.x >= f.x else -1
        if f.role == "yi":
            if skill_slot == "skill1":
                # 阿尔法突袭 (Alpha Strike): multi-target lightning zig-zag!
                f.set_state("skill1", 0.58)
                f.cd["skill1"] = 4.2
                f.invuln_t = 0.62
                f.alpha_hidden = True
                others = [o for o in self.fighters if o.fid != f.fid and o.alive]
                others.sort(key=lambda o: math.hypot(o.x - f.x, o.y - f.y))
                picks = others[:3]
                prev_x, prev_y = f.x, f.y - 140.0
                for o in picks:
                    nx, ny = o.x, o.y - 140.0
                    self.slashes.append(SlashEffect("alpha_line", prev_x, prev_y, f.color, f.color2, 0.45, 0.45, x2=nx, y2=ny, thickness=16))
                    self.deal_damage(f, o, 13.0, f.facing * 420.0, -320.0, frame_idx, heavy=False)
                    prev_x, prev_y = nx, ny
                # Reappear right behind primary target
                f.x = max(250.0, min(WORLD_W - 250.0, target.x - f.facing * 120.0))
                f.y = target.y
                self.add_sound(frame_idx, "alpha", 0.95)
            elif skill_slot == "skill2":
                # 冥想回血 (Meditate)
                f.set_state("skill2", 0.85)
                f.cd["skill2"] = 9.0
                f.vx *= 0.1
                f.hp = min(f.max_hp, f.hp + 26.0)
                self.slashes.append(SlashEffect("heal_aura", f.x, f.y - 110.0, f.color, f.color2, 0.85, 0.85, radius=155.0))
                self.spawn_particles(f.x, f.y - 100.0, f.color2, count=24, speed=320.0, kind="heal")
                self.add_sound(frame_idx, "heal", 0.75)
            elif skill_slot == "skill3":
                # 弧月斩 (Crescent Moon Slash)
                f.set_state("skill3", 0.48)
                f.cd["skill3"] = 3.8
                f.vy = -560.0
                f.vx = f.facing * 420.0
                f.on_ground = False
                self.projectiles.append(Projectile(
                    "crescent", f.fid, f.x + f.facing * 80.0, f.y - 150.0,
                    f.facing * 1650.0, 0.0, f.color, f.color2, 0.75, 0.75, 115.0, 14.0,
                    angle=0.0 if f.facing > 0 else math.pi
                ))
                self.slashes.append(SlashEffect("arc", f.x, f.y - 150.0, f.color, f.color2, 0.32, 0.32, radius=195.0, angle1=-1.5, angle2=1.4, facing=f.facing, thickness=18))
                self.add_sound(frame_idx, "slash_heavy", 0.9)
            elif skill_slot == "ult":
                # 高原血统·狂斩 (Highlander Frenzy)
                f.set_state("ult", 0.72)
                f.cd["ult"] = 9.5
                f.highlander_t = 5.5
                f.vx = f.facing * 1250.0
                self.slashes.append(SlashEffect("ring", f.x, f.y - 140.0, f.color, f.color2, 0.45, 0.45, radius=260.0))
                self.slashes.append(SlashEffect("arc", f.x + f.facing * 90.0, f.y - 145.0, f.color, (255, 255, 255), 0.40, 0.40, radius=240.0, angle1=-2.2, angle2=2.0, facing=f.facing, thickness=22))
                self.add_sound(frame_idx, "ult", 1.0)

        elif f.role == "zed":
            if skill_slot == "skill1":
                # 影奥义·诸刃 (Triple Razor Shurikens)
                f.set_state("skill1", 0.36)
                f.cd["skill1"] = 2.6
                for dy_ang in (-0.16, 0.0, 0.16):
                    ang = (0.0 if f.facing > 0 else math.pi) + dy_ang
                    self.projectiles.append(Projectile(
                        "shuriken", f.fid, f.x + f.facing * 65.0, f.y - 155.0,
                        math.cos(ang) * 1850.0, math.sin(ang) * 1850.0,
                        f.color, f.color2, 0.85, 0.85, 34.0, 9.0, spin=24.0
                    ))
                # Existing shadow clones also mirror shuriken!
                for c in self.clones:
                    if c.owner_id == f.fid:
                        ang = math.atan2((target.y - 140.0) - (c.y - 140.0), target.x - c.x)
                        self.projectiles.append(Projectile(
                            "shuriken", f.fid, c.x, c.y - 150.0,
                            math.cos(ang) * 1850.0, math.sin(ang) * 1850.0,
                            f.color2, f.color, 0.8, 0.8, 34.0, 8.0, spin=24.0
                        ))
                self.add_sound(frame_idx, "shuriken", 0.85)
            elif skill_slot == "skill2":
                # 影奥义·分身 (Living Shadow Clone)
                f.set_state("skill2", 0.34)
                f.cd["skill2"] = 4.5
                cx = max(280.0, min(WORLD_W - 280.0, target.x + f.facing * 140.0))
                cy = target.y
                self.clones.append(ShadowClone(f.fid, cx, cy, -f.facing, 3.4, 3.4, action="light1"))
                self.slashes.append(SlashEffect("shadow_burst", cx, cy - 130.0, f.color2, f.color, 0.35, 0.35, radius=150.0))
                self.spawn_particles(cx, cy - 130.0, f.color2, count=20, speed=480.0)
                self.add_sound(frame_idx, "shadow", 0.85)
            elif skill_slot == "skill3":
                # 影奥义·鬼斩 (360 Shadow Slash - Zed + Clones!)
                f.set_state("skill3", 0.38)
                f.cd["skill3"] = 3.2
                self.slashes.append(SlashEffect("ring", f.x, f.y - 140.0, f.color, f.color2, 0.30, 0.30, radius=210.0, thickness=18))
                for o in self.fighters:
                    if o.fid != f.fid and o.alive and math.hypot(o.x - f.x, o.y - f.y) < 250.0:
                        self.deal_damage(f, o, 12.0, f.facing * 520.0, -280.0, frame_idx)
                for c in self.clones:
                    if c.owner_id == f.fid:
                        self.slashes.append(SlashEffect("ring", c.x, c.y - 140.0, f.color2, f.color, 0.30, 0.30, radius=200.0, thickness=16))
                        for o in self.fighters:
                            if o.fid != f.fid and o.alive and math.hypot(o.x - c.x, o.y - c.y) < 235.0:
                                self.deal_damage(f, o, 10.0, c.facing * 450.0, -240.0, frame_idx)
                self.add_sound(frame_idx, "slash_heavy", 0.9)
            elif skill_slot == "ult":
                # 禁奥义·瞬狱影杀阵 (Death Mark X-Slash!)
                f.set_state("ult", 0.65)
                f.cd["ult"] = 9.0
                f.invuln_t = 0.55
                tx, ty = target.x, target.y - 140.0
                # 3 converging shadow lines forming X-mark
                self.slashes.append(SlashEffect("alpha_line", f.x, f.y - 140.0, f.color, f.color2, 0.5, 0.5, x2=tx, y2=ty, thickness=18))
                self.slashes.append(SlashEffect("x_mark", tx, ty, f.color, f.color2, 0.85, 0.85, radius=185.0, thickness=16))
                self.clones.append(ShadowClone(f.fid, max(260.0, min(WORLD_W - 260.0, target.x - 160.0)), target.y, 1, 2.5, 2.5))
                f.x = max(260.0, min(WORLD_W - 260.0, target.x + 150.0))
                f.y = target.y
                f.facing = -1
                self.deal_damage(f, target, 20.0, -560.0, -480.0, frame_idx, heavy=True)
                self.add_sound(frame_idx, "ult", 1.0)

        elif f.role == "hammer":
            if skill_slot in ("skill1", "ult"):
                # 腐败骑士蓄力裂地重砸
                f.set_state("heavy" if skill_slot == "skill1" else "ult", 0.72)
                f.cd[skill_slot] = 4.0 if skill_slot == "skill1" else 8.5
                f.vx = f.facing * 480.0
                f.vy = -520.0 if skill_slot == "ult" else 0.0
                if skill_slot == "ult":
                    f.on_ground = False
                self.add_sound(frame_idx, "charge", 0.85)
            else:
                # 旋风战锤冲锋
                f.set_state("skill2", 0.52)
                f.cd["skill2"] = 3.8
                f.vx = f.facing * 1050.0
                self.slashes.append(SlashEffect("arc", f.x, f.y - 140.0, f.color, f.color2, 0.38, 0.38, radius=210.0, angle1=-2.4, angle2=2.2, facing=f.facing, thickness=20))
                self.add_sound(frame_idx, "slash_heavy", 0.9)

        elif f.role == "angel":
            if skill_slot in ("skill1", "skill2"):
                # 羽刃风暴 (Feather Blades)
                f.set_state("skill1", 0.42)
                f.cd["skill1"] = 3.0
                base = math.atan2((target.y - 140.0) - (f.y - 150.0), target.x - f.x)
                for off in (-0.22, -0.07, 0.07, 0.22):
                    a = base + off
                    self.projectiles.append(Projectile(
                        "feather", f.fid, f.x + math.cos(a)*60, f.y - 150.0 + math.sin(a)*60,
                        math.cos(a)*1550.0, math.sin(a)*1550.0, f.color, f.color2, 0.9, 0.9, 28.0, 8.0, angle=a
                    ))
                self.spawn_particles(f.x, f.y - 170.0, f.color2, count=14, speed=260.0, kind="feather")
                self.add_sound(frame_idx, "shuriken", 0.8)
            else:
                # 圣翼俯冲裁决 (Diving Lance)
                f.set_state("ult", 0.62)
                f.cd["ult"] = 7.5
                ang = math.atan2((target.y - 120.0) - (f.y - 140.0), target.x - f.x)
                f.vx = math.cos(ang) * 1480.0
                f.vy = math.sin(ang) * 1480.0
                f.on_ground = False
                self.slashes.append(SlashEffect("alpha_line", f.x, f.y - 140.0, f.color, f.color2, 0.45, 0.45, x2=target.x, y2=target.y - 120.0, thickness=22))
                self.add_sound(frame_idx, "ult", 0.95)

        elif f.role == "funnel":
            if skill_slot in ("skill1", "ult"):
                # 六浮游炮齐射聚焦激光!
                f.set_state("skill1" if skill_slot == "skill1" else "ult", 0.55)
                f.cd[skill_slot] = 3.4 if skill_slot == "skill1" else 7.5
                tx, ty = target.x, target.y - 140.0
                for fn in f.funnels:
                    self.projectiles.append(Projectile(
                        "laser_beam", f.fid, fn[0], fn[1], 0.0, 0.0,
                        f.color, f.color2, 0.28, 0.28, 22.0, 4.5, tx=tx, ty=ty
                    ))
                self.deal_damage(f, target, 12.0 if skill_slot == "skill1" else 17.0, f.facing * 450.0, -260.0, frame_idx, heavy=(skill_slot == "ult"))
                self.add_sound(frame_idx, "laser", 0.9)
            else:
                # 六边形能量护盾震退
                f.set_state("skill2", 0.42)
                f.cd["skill2"] = 4.2
                self.slashes.append(SlashEffect("guard_hex", f.x, f.y - 140.0, f.color, f.color2, 0.42, 0.42, radius=190.0, facing=f.facing))
                for o in self.fighters:
                    if o.fid != f.fid and o.alive and math.hypot(o.x - f.x, o.y - f.y) < 260.0:
                        d_dir = 1 if o.x >= f.x else -1
                        self.deal_damage(f, o, 9.0, d_dir * 720.0, -340.0, frame_idx)
                self.add_sound(frame_idx, "block", 0.85)

        elif f.role == "archer":
            dist = math.hypot(target.x - f.x, target.y - f.y)
            if dist < 290.0:
                # 近身双刃弓回旋双斩 + 后翻拉开距离!
                f.set_state("skill3", 0.44)
                f.cd["skill3"] = 3.0
                self.slashes.append(SlashEffect("arc", f.x, f.y - 140.0, f.color, f.color2, 0.30, 0.30, radius=185.0, angle1=-1.8, angle2=1.8, facing=f.facing, thickness=16))
                self.deal_damage(f, target, 12.0, f.facing * 520.0, -280.0, frame_idx)
                f.vx = -f.facing * 760.0
                f.vy = -480.0
                f.on_ground = False
                self.add_sound(frame_idx, "slash_heavy", 0.85)
            elif skill_slot == "ult":
                # 蓄力贯穿光箭
                f.set_state("ult", 0.56)
                f.cd["ult"] = 7.5
                ang = math.atan2((target.y - 140.0) - (f.y - 155.0), target.x - f.x)
                self.projectiles.append(Projectile(
                    "charged_arrow", f.fid, f.x + f.facing * 70.0, f.y - 155.0,
                    math.cos(ang)*2250.0, math.sin(ang)*2250.0, f.color, f.color2, 0.9, 0.9, 44.0, 18.0, angle=ang
                ))
                self.add_sound(frame_idx, "laser", 0.9)
            else:
                # 箭雨三连射
                f.set_state("skill1", 0.40)
                f.cd["skill1"] = 2.6
                base = math.atan2((target.y - 140.0) - (f.y - 155.0), target.x - f.x)
                for off in (-0.12, 0.0, 0.12):
                    a = base + off
                    self.projectiles.append(Projectile(
                        "arrow", f.fid, f.x + f.facing * 65.0, f.y - 155.0,
                        math.cos(a)*1850.0, math.sin(a)*1850.0, f.color, f.color2, 0.95, 0.95, 24.0, 8.5, angle=a
                    ))
                self.add_sound(frame_idx, "shuriken", 0.8)

    def update_ai(self, f: Fighter, act: int, frame_idx: int):
        target = self.pick_target(f, act)
        if target is None:
            return
        dx = target.x - f.x
        dy = target.y - f.y
        dist = math.hypot(dx, dy)
        f.facing = 1 if dx >= 0 else -1

        # Angel flight management
        if f.role == "angel":
            f.flying = (act == 1 or (frame_idx // 90) % 2 == 0)
            if f.flying:
                f.flight_y_target = 1120.0 + math.sin(frame_idx * 0.04) * 160.0

        # Check incoming threat for reactive Block or Dodge!
        threat_near = False
        for p in self.projectiles:
            if p.owner_id != f.fid and math.hypot(p.x - f.x, p.y - (f.y - 140.0)) < 260.0:
                threat_near = True
                break
        if not threat_near and target.state in ("light1", "light2", "light3", "heavy", "skill3", "ult") and dist < 260.0:
            threat_near = True

        if threat_near:
            r = self.rng.random()
            if f.cd["block"] <= 0.0 and r < 0.42:
                f.set_state("block", 0.42)
                f.cd["block"] = 2.1
                f.vx *= 0.2
                return
            elif f.cd["dodge"] <= 0.0 and r < 0.78:
                f.set_state("dodge", 0.28)
                f.cd["dodge"] = 2.0
                f.invuln_t = 0.30
                # Phase-through dodge or backstep!
                dodge_dir = f.facing if self.rng.random() < 0.55 else -f.facing
                f.vx = dodge_dir * 1180.0
                self.spawn_particles(f.x, f.y - 120.0, f.color, count=10, speed=360.0, kind="dust")
                self.add_sound(frame_idx, "whoosh", 0.55)
                return

        # Ultimate & Signature Skills
        if f.cd["ult"] <= 0.0 and dist < (950.0 if f.role in ("yi", "zed", "angel", "funnel", "archer") else 460.0) and self.rng.random() < 0.35:
            self.trigger_skill(f, target, "ult", frame_idx)
            return

        if f.role == "yi" and f.hp < 65.0 and f.cd["skill2"] <= 0.0 and dist > 260.0:
            self.trigger_skill(f, target, "skill2", frame_idx)
            return

        for sk in ("skill1", "skill2", "skill3"):
            if f.cd[sk] <= 0.0 and self.rng.random() < 0.26:
                if f.role in ("archer", "funnel", "angel", "zed") and dist < 1100.0:
                    self.trigger_skill(f, target, sk, frame_idx)
                    return
                elif dist < 560.0:
                    self.trigger_skill(f, target, sk, frame_idx)
                    return

        # Close-range combat: Light 3-hit combo or Heavy attack
        if dist < 245.0 and abs(dy) < 170.0:
            if f.cd["heavy"] <= 0.0 and self.rng.random() < 0.30:
                f.set_state("heavy", 0.62 if f.role == "hammer" else 0.48)
                f.cd["heavy"] = 2.6
                f.vx = f.facing * 260.0
                self.add_sound(frame_idx, "charge", 0.6)
            else:
                f.combo_step = (f.combo_step % 3) + 1
                f.set_state(f"light{f.combo_step}", 0.24 if f.highlander_t <= 0 else 0.17)
                f.vx = f.facing * 320.0
                self.add_sound(frame_idx, "slash", 0.65)
            return

        # Platform traversal: Jump if target is higher or randomly vault onto platforms!
        if f.on_ground and ((dy < -160.0 and abs(dx) < 620.0) or (self.rng.random() < 0.12)):
            f.vy = -1260.0
            f.on_ground = False
            f.set_state("jump", 0.35)
            f.vx = f.facing * 520.0
            self.spawn_particles(f.x, f.y, (190, 220, 255), count=8, speed=260.0, kind="dust")
            self.add_sound(frame_idx, "whoosh", 0.45)
            return

        # Dash to close mid-distance fast!
        if 340.0 < dist < 900.0 and f.cd["dash"] <= 0.0 and self.rng.random() < 0.34:
            f.set_state("dash", 0.26)
            f.cd["dash"] = 1.9
            f.vx = f.facing * (1450.0 if f.highlander_t > 0 else 1220.0)
            self.slashes.append(SlashEffect("ring", f.x - f.facing * 30.0, f.y - 130.0, f.color, (255, 255, 255), 0.22, 0.22, radius=95.0))
            self.add_sound(frame_idx, "whoosh", 0.6)
            return

        # Walk (tactical spacing) vs Run (pursuit)
        if 240.0 < dist < 440.0 and self.rng.random() < 0.38:
            f.set_state("walk", 0.38)
            f.vx = f.facing * 260.0
        else:
            f.set_state("run", 0.34)
            spd = 720.0 if f.role in ("yi", "zed") else 620.0
            if f.highlander_t > 0:
                spd *= 1.32
            # Archer/Funnel sometimes kite backward
            if f.role in ("archer", "funnel") and dist < 420.0 and self.rng.random() < 0.45:
                f.vx = -f.facing * (spd * 0.8)
            else:
                f.vx = f.facing * spd

    def step(self, frame_idx: int):
        t = frame_idx * DT
        act = self.get_act(t)

        if self.hitstop > 0:
            self.hitstop -= 1
            self.shake *= 0.85
            return self.capture_frame(frame_idx, act)

        # Update fighters
        for f in self.fighters:
            for k in f.cd:
                if f.cd[k] > 0.0:
                    f.cd[k] = max(0.0, f.cd[k] - DT)
            if f.invuln_t > 0.0:
                f.invuln_t = max(0.0, f.invuln_t - DT)
            if f.flash_t > 0.0:
                f.flash_t = max(0.0, f.flash_t - DT)
            if f.highlander_t > 0.0:
                f.highlander_t = max(0.0, f.highlander_t - DT)

            f.state_t += DT
            f.squash += (1.0 - f.squash) * 0.25
            f.wing_phase += DT * (11.0 if f.flying else 4.5)

            if f.state == "walk":
                f.walk_phase += DT * 9.0
            elif f.state == "run":
                f.walk_phase += DT * 17.5
            else:
                f.walk_phase += DT * 4.5

            # Leave crisp afterimages during dash, dodge, highlander, or ult!
            if f.state in ("dash", "dodge", "ult", "skill1") or f.highlander_t > 0:
                if frame_idx % 2 == 0 and not f.alpha_hidden:
                    f.afterimages.append([f.x, f.y, f.facing, f.get_pose(), 0.55])
            f.afterimages = [[a[0], a[1], a[2], a[3], a[4] - DT * 2.2] for a in f.afterimages if a[4] - DT * 2.2 > 0.05]

            # Attack hitboxes at active frames
            p = f.state_t / max(0.01, f.state_dur)
            if not f.hit_done:
                if f.state in ("light1", "light2", "light3") and p >= 0.42:
                    f.hit_done = True
                    self.slashes.append(SlashEffect(
                        "arc", f.x + f.facing * 55.0, f.y - 145.0, f.color, f.color2, 0.22, 0.22,
                        radius=165.0 if f.role != "hammer" else 195.0,
                        angle1=-1.5 if f.state != "light2" else 1.2,
                        angle2=1.4 if f.state != "light2" else -1.5,
                        facing=f.facing, thickness=14
                    ))
                    for o in self.fighters:
                        if o.fid != f.fid and o.alive:
                            if abs(o.x - (f.x + f.facing * 120.0)) < 165.0 and abs(o.y - f.y) < 160.0:
                                self.deal_damage(f, o, 7.5 if f.highlander_t <= 0 else 10.5, f.facing * 360.0, -180.0, frame_idx)
                elif f.state == "heavy" and p >= 0.52:
                    f.hit_done = True
                    if f.role == "hammer":
                        # Massive Corrupted Knight ground eruption!
                        sx = f.x + f.facing * 165.0
                        sy = f.y
                        self.slashes.append(SlashEffect("pillar", sx, sy, f.color, f.color2, 0.55, 0.55, radius=240.0, thickness=28))
                        self.slashes.append(SlashEffect("ring", sx, sy - 40.0, f.color2, f.color, 0.42, 0.42, radius=270.0, thickness=18))
                        self.spawn_particles(sx, sy - 30.0, f.color, count=30, speed=880.0)
                        self.spawn_particles(sx, sy - 30.0, f.color2, count=22, speed=760.0)
                        self.shake = max(self.shake, 26.0)
                        self.add_sound(frame_idx, "hammer_slam", 1.0)
                        for o in self.fighters:
                            if o.fid != f.fid and o.alive and math.hypot(o.x - sx, o.y - sy) < 310.0:
                                d_dir = 1 if o.x >= f.x else -1
                                self.deal_damage(f, o, 18.0, d_dir * 780.0, -560.0, frame_idx, heavy=True)
                    else:
                        self.slashes.append(SlashEffect("arc", f.x + f.facing * 75.0, f.y - 145.0, f.color, (255, 255, 255), 0.30, 0.30, radius=215.0, angle1=-2.0, angle2=1.9, facing=f.facing, thickness=20))
                        for o in self.fighters:
                            if o.fid != f.fid and o.alive:
                                if abs(o.x - (f.x + f.facing * 145.0)) < 195.0 and abs(o.y - f.y) < 175.0:
                                    self.deal_damage(f, o, 15.0, f.facing * 680.0, -420.0, frame_idx, heavy=True)
                elif f.state == "ult" and f.role == "yi" and p >= 0.45:
                    f.hit_done = True
                    for o in self.fighters:
                        if o.fid != f.fid and o.alive and math.hypot(o.x - f.x, o.y - f.y) < 320.0:
                            self.deal_damage(f, o, 18.0, f.facing * 720.0, -450.0, frame_idx, heavy=True)
                elif f.state == "ult" and f.role == "hammer" and p >= 0.60:
                    f.hit_done = True
                    sx, sy = f.x + f.facing * 170.0, f.y
                    self.slashes.append(SlashEffect("pillar", sx, sy, f.color, f.color2, 0.65, 0.65, radius=310.0, thickness=34))
                    self.shake = max(self.shake, 30.0)
                    self.add_sound(frame_idx, "hammer_slam", 1.0)
                    for o in self.fighters:
                        if o.fid != f.fid and o.alive and math.hypot(o.x - sx, o.y - sy) < 370.0:
                            d_dir = 1 if o.x >= f.x else -1
                            self.deal_damage(f, o, 22.0, d_dir * 860.0, -640.0, frame_idx, heavy=True)
                elif f.state == "ult" and f.role == "angel" and p >= 0.50:
                    f.hit_done = True
                    self.slashes.append(SlashEffect("ring", f.x, f.y - 120.0, f.color, f.color2, 0.45, 0.45, radius=260.0, thickness=18))
                    for o in self.fighters:
                        if o.fid != f.fid and o.alive and math.hypot(o.x - f.x, o.y - f.y) < 280.0:
                            self.deal_damage(f, o, 18.0, f.facing * 650.0, -460.0, frame_idx, heavy=True)

            # End of state transition
            if f.state_t >= f.state_dur:
                f.alpha_hidden = False
                f.state = "idle"
                f.state_t = 0.0
                f.state_dur = 0.15
                self.update_ai(f, act, frame_idx)
            elif f.state in ("idle", "walk", "run"):
                f.ai_think_t -= DT
                if f.ai_think_t <= 0.0:
                    f.ai_think_t = self.rng.uniform(0.14, 0.28)
                    self.update_ai(f, act, frame_idx)

            # Physics integration
            prev_y = f.y
            if f.flying and f.state not in ("hitstun", "knockdown"):
                # Smooth aerial hover for Angel
                f.vy += (f.flight_y_target - f.y) * 5.0 * DT
                f.vy *= 0.88
                f.on_ground = False
                if frame_idx % 12 == 0:
                    self.spawn_particles(f.x, f.y - 170.0, f.color2, count=1, speed=100.0, kind="feather")
            else:
                f.vy += GRAVITY * DT

            f.x += f.vx * DT
            f.y += f.vy * DT

            # Friction
            if f.on_ground and f.state not in ("walk", "run", "dash", "dodge", "skill2"):
                f.vx *= 0.78
            elif not f.on_ground:
                f.vx *= 0.985

            # Arena boundaries (keep characters cleanly inside action stage)
            margin_l, margin_r = (1150.0, 4250.0) if act == 2 else (420.0, WORLD_W - 420.0)
            if f.x < margin_l:
                f.x = margin_l
                f.vx = abs(f.vx) * 0.5
            elif f.x > margin_r:
                f.x = margin_r
                f.vx = -abs(f.vx) * 0.5

            # Platform one-way landing collision
            landed = False
            if f.vy >= 0.0 and not f.flying:
                for plat in PLATFORMS:
                    if plat["x1"] <= f.x <= plat["x2"]:
                        if prev_y <= plat["y"] + 12.0 and f.y >= plat["y"]:
                            f.y = plat["y"]
                            if f.vy > 480.0:
                                f.squash = 0.84
                                self.spawn_particles(f.x, f.y, (190, 220, 255), count=6, speed=220.0, kind="dust")
                            f.vy = 0.0
                            f.on_ground = True
                            landed = True
                            break
            if not landed:
                if f.y >= GROUND_Y:
                    f.y = GROUND_Y
                    if f.vy > 520.0:
                        f.squash = 0.82
                        self.spawn_particles(f.x, f.y, (190, 220, 255), count=8, speed=250.0, kind="dust")
                    f.vy = 0.0
                    f.on_ground = True
                else:
                    f.on_ground = False

            # Update Verlet cape / headband
            wind_x = -f.vx * 1.4 - f.facing * 220.0
            f.cape.update(f.x - f.facing * 12.0, f.y - 205.0, wind_x=wind_x, grav_y=520.0)
            f.headband.update(f.x - f.facing * 18.0, f.y - 252.0, wind_x=wind_x * 1.3, grav_y=280.0)

            # Update Funnels orbit smoothly
            if f.role == "funnel":
                for i, fn in enumerate(f.funnels):
                    ang = frame_idx * 0.055 + i * (2.0 * math.pi / 6.0)
                    tx = f.x + math.cos(ang) * 165.0
                    ty = f.y - 170.0 + math.sin(ang) * 115.0
                    fn[0] += (tx - fn[0]) * 0.18
                    fn[1] += (ty - fn[1]) * 0.18
                    fn[2] = ang

        # Solid entity separation (NO overlapping! Only dodge/invuln can phase through!)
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

        # Update projectiles
        new_projs = []
        for p in self.projectiles:
            p.life -= DT
            if p.life <= 0.0:
                continue
            if p.kind != "laser_beam":
                p.x += p.vx * DT
                p.y += p.vy * DT
                p.angle += p.spin * DT
                hit_any = False
                owner = self.fighters[p.owner_id]
                for o in self.fighters:
                    if o.fid != p.owner_id and o.alive:
                        if math.hypot(o.x - p.x, (o.y - 140.0) - p.y) < p.radius + 58.0:
                            kb_dir = 1 if p.vx >= 0 else -1
                            self.deal_damage(owner, o, p.damage, kb_dir * 420.0, -240.0, frame_idx, heavy=(p.kind in ("charged_arrow", "crescent")))
                            if p.kind not in ("crescent", "charged_arrow"):
                                hit_any = True
                                break
                if hit_any:
                    continue
            new_projs.append(p)
        self.projectiles = new_projs

        # Update slashes, particles, clones
        self.slashes = [s for s in self.slashes if (setattr(s, 'life', s.life - DT) or True) and s.life > 0.0]
        self.clones = [c for c in self.clones if (setattr(c, 'life', c.life - DT) or True) and c.life > 0.0]

        new_parts = []
        for pt in self.particles:
            pt.life -= DT
            if pt.life <= 0.0:
                continue
            pt.x += pt.vx * DT
            pt.y += pt.vy * DT
            if pt.kind == "feather":
                pt.vy += 120.0 * DT
                pt.vx *= 0.96
            elif pt.kind == "heal":
                pt.vy -= 220.0 * DT
                pt.vx *= 0.94
            else:
                pt.vy += 980.0 * DT
                pt.vx *= 0.95
            new_parts.append(pt)
        self.particles = new_parts

        # Dynamic cinematic camera tracking!
        if act == 2:
            # Focus tightly on 剑圣 & 劫 showdown!
            focus = [self.fighters[0], self.fighters[1]]
        else:
            focus = self.fighters
        xs = [f.x for f in focus]
        ys = [f.y - 140.0 for f in focus]
        cx_t = sum(xs) / len(xs)
        cy_t = sum(ys) / len(ys) - 210.0
        span_x = max(xs) - min(xs) + 1100.0
        target_zoom = max(0.82, min(1.32, 3840.0 / max(2400.0, span_x)))
        if act == 2:
            target_zoom = max(1.05, min(1.42, 3840.0 / max(1950.0, span_x)))

        self.cam_x += (cx_t - self.cam_x) * 0.07
        self.cam_y += (cy_t - self.cam_y) * 0.07
        self.cam_zoom += (target_zoom - self.cam_zoom) * 0.05
        self.shake *= 0.82

        return self.capture_frame(frame_idx, act)

    def capture_frame(self, frame_idx: int, act: int):
        sx = self.rng.uniform(-self.shake, self.shake) if self.shake > 0.5 else 0.0
        sy = self.rng.uniform(-self.shake, self.shake) if self.shake > 0.5 else 0.0
        fighters_snap = []
        for f in self.fighters:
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
            "act": act,
            "cam": (round(self.cam_x + sx, 1), round(self.cam_y + sy, 1), round(self.cam_zoom, 4)),
            "fighters": fighters_snap,
            "clones": [(c.x, c.y, c.facing, round(c.life / c.max_life, 2)) for c in self.clones],
            "projs": [(p.kind, round(p.x,1), round(p.y,1), p.color, p.color2, round(p.angle,2), round(p.radius,1), round(p.tx,1), round(p.ty,1), round(p.life/p.max_life,2)) for p in self.projectiles],
            "slashes": [(s.kind, round(s.x,1), round(s.y,1), s.color, s.color2, round(s.life/s.max_life,2), round(s.radius,1), round(s.angle1,2), round(s.angle2,2), round(s.x2,1), round(s.y2,1), s.facing, s.thickness) for s in self.slashes],
            "parts": [(round(pt.x,1), round(pt.y,1), pt.color, round(pt.size,1), round(pt.life/pt.max_life,2), pt.kind) for pt in self.particles],
        }

    def run_all(self):
        frames = []
        for i in range(TOTAL_FRAMES):
            frames.append(self.step(i))
        return frames

if __name__ == "__main__":
    import time
    t0 = time.time()
    sim = CombatSimulator(seed=2026)
    frames = sim.run_all()
    dt = time.time() - t0
    print(f"Simulated {len(frames)} frames ({TOTAL_SECONDS}s) in {dt:.2f}s")
    print(f"Total hits={sim.total_hits}, blocks={sim.total_blocks}, clashes={sim.total_clashes}, audio_events={len(sim.audio_events)}")
    for f in sim.fighters:
        print(f"  {f.name} ({f.role}): {f.stats}")
