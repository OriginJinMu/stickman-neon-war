#!/usr/bin/env python3
"""
Stickman Neon Duel v11 — Lightning Execution & Parry Edition
Procedural 60fps Renderer + Post-Processing + Synthesized SFX Audio Exporter
"""
import argparse
import math
import os
import subprocess
import sys
import wave
from dataclasses import dataclass, field
from typing import List, Tuple

import cv2
import numpy as np


# ---------------------------------------------------------------------------
# Color Palette (BGR for OpenCV) — Zero muddy purple!
# ---------------------------------------------------------------------------
BG_TOP = (20, 11, 7)          # #070B14 deep midnight navy
BG_BOT = (38, 22, 14)         # #0E1626 steel slate
CITY_DARK = (32, 20, 14)
CITY_MID = (45, 28, 18)
FLOOR_LINE = (220, 190, 60)   # subtle cyan-steel horizon

HERO_CYAN = (255, 240, 0)     # #00F0FF
HERO_CORE = (255, 255, 245)   # pure white-cyan core
LIGHTNING_GOLD = (120, 235, 255)
PARRY_GOLD = (0, 215, 255)    # #FFD700
PARRY_WHITE = (255, 255, 255)

ENEMY_RED = (76, 46, 255)     # #FF2E4C crimson
ENEMY_ORANGE = (26, 140, 255) # #FF8C1A amber archer
BRUTE_LAVA = (29, 59, 255)    # #FF3B1D molten brute
BRUTE_CORE = (60, 180, 255)
BOSS_CRIMSON = (86, 30, 255)
BOSS_GOLD = (102, 209, 255)


@dataclass
class Spark:
    x: float
    y: float
    vx: float
    vy: float
    color: Tuple[int, int, int]
    life: float
    max_life: float
    size: int = 2


@dataclass
class SlashLine:
    x1: float
    y1: float
    x2: float
    y2: float
    color: Tuple[int, int, int]
    life: float
    max_life: float
    width: int = 6


@dataclass
class ShockRing:
    x: float
    y: float
    r: float
    max_r: float
    color: Tuple[int, int, int]
    life: float
    max_life: float
    is_parry: bool = False


@dataclass
class LightningBolt:
    pts: List[Tuple[int, int]]
    color: Tuple[int, int, int]
    life: float
    max_life: float
    width: int = 3


@dataclass
class Arrow:
    x: float
    y: float
    vx: float
    vy: float
    deflected: bool = False
    active: bool = True


@dataclass
class AfterImage:
    joints: dict
    color: Tuple[int, int, int]
    alpha: float


@dataclass
class Fighter:
    fid: str
    role: str           # 'hero', 'grunt', 'archer', 'brute', 'boss'
    x: float
    y: float
    facing: int         # 1 right, -1 left
    hp: int
    max_hp: int
    scale: float = 1.0
    alive: bool = True
    flash: float = 0.0
    pose: str = "idle"
    pose_t: float = 0.0
    scarf_pts: List[Tuple[float, float]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Procedural Audio Engine (44.1 kHz Stereo WAV)
# ---------------------------------------------------------------------------
class AudioBuilder:
    def __init__(self, duration: float, sr: int = 44100):
        self.sr = sr
        self.n = int(duration * sr)
        self.buf = np.zeros((self.n, 2), dtype=np.float32)

    def add_sub_beat(self, bpm: float = 140.0):
        step = 60.0 / bpm
        t = 0.0
        while t < self.n / self.sr - 0.2:
            idx = int(t * self.sr)
            dur = int(0.18 * self.sr)
            end = min(self.n, idx + dur)
            tt = np.arange(end - idx) / self.sr
            freq = 95.0 * np.exp(-tt * 18.0) + 42.0
            env = np.exp(-tt * 14.0) * 0.22
            sig = np.sin(2 * np.pi * np.cumsum(freq) / self.sr) * env
            self.buf[idx:end, 0] += sig
            self.buf[idx:end, 1] += sig
            # Off-beat crisp hi-hat
            h_idx = int((t + step * 0.5) * self.sr)
            h_dur = int(0.04 * self.sr)
            if h_idx + h_dur < self.n:
                htt = np.arange(h_dur) / self.sr
                noise = np.random.randn(h_dur) * np.exp(-htt * 65.0) * 0.05
                self.buf[h_idx:h_idx + h_dur, 0] += noise
                self.buf[h_idx:h_idx + h_dur, 1] += noise
            t += step

    def add_parry(self, t: float):
        idx = int(t * self.sr)
        dur = int(0.38 * self.sr)
        end = min(self.n, idx + dur)
        if end <= idx:
            return
        tt = np.arange(end - idx) / self.sr
        # Metallic high-Q bell + bright transient
        sig = (
            np.sin(2 * np.pi * 1480 * tt) * np.exp(-tt * 12.0) * 0.45
            + np.sin(2 * np.pi * 2960 * tt) * np.exp(-tt * 18.0) * 0.30
            + np.sin(2 * np.pi * 4420 * tt) * np.exp(-tt * 25.0) * 0.18
            + np.random.randn(end - idx) * np.exp(-tt * 80.0) * 0.25
        )
        self.buf[idx:end, 0] += sig * 0.9
        self.buf[idx:end, 1] += sig * 0.9

    def add_lightning_slash(self, t: float):
        idx = int(t * self.sr)
        dur = int(0.28 * self.sr)
        end = min(self.n, idx + dur)
        if end <= idx:
            return
        tt = np.arange(end - idx) / self.sr
        chirp = np.sin(2 * np.pi * (2200 * np.exp(-tt * 14.0) + 180) * tt) * np.exp(-tt * 16.0)
        crackle = np.random.randn(end - idx) * np.exp(-tt * 22.0) * 0.32
        sig = chirp * 0.38 + crackle
        self.buf[idx:end, 0] += sig
        self.buf[idx:end, 1] += sig

    def add_hammer_slam(self, t: float):
        idx = int(t * self.sr)
        dur = int(0.45 * self.sr)
        end = min(self.n, idx + dur)
        if end <= idx:
            return
        tt = np.arange(end - idx) / self.sr
        boom = np.sin(2 * np.pi * (120 * np.exp(-tt * 10.0) + 35) * tt) * np.exp(-tt * 7.5) * 0.65
        crunch = np.random.randn(end - idx) * np.exp(-tt * 24.0) * 0.25
        sig = boom + crunch
        self.buf[idx:end, 0] += sig
        self.buf[idx:end, 1] += sig

    def add_bow_twang(self, t: float):
        idx = int(t * self.sr)
        dur = int(0.18 * self.sr)
        end = min(self.n, idx + dur)
        if end <= idx:
            return
        tt = np.arange(end - idx) / self.sr
        sig = np.sin(2 * np.pi * (420 + 180 * np.exp(-tt * 20.0)) * tt) * np.exp(-tt * 22.0) * 0.28
        self.buf[idx:end, 0] += sig
        self.buf[idx:end, 1] += sig

    def save_wav(self, path: str):
        clipped = np.clip(self.buf, -0.95, 0.95)
        pcm = (clipped * 32767.0).astype(np.int16)
        with wave.open(path, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(self.sr)
            wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Articulated Stickman + Weapon Geometry
# ---------------------------------------------------------------------------
def compute_joints(f: Fighter, time_s: float) -> dict:
    """Return world-space 2D joint dictionary for crisp animated poses."""
    s = f.scale
    cx, cy = f.x, f.y  # feet anchor (y = ground)
    d = f.facing
    p = f.pose
    pt = f.pose_t

    # Default combat-ready stance
    lean = 8 * d * s
    hip_y = cy - 68 * s
    sh_y = cy - 122 * s
    head_y = cy - 146 * s

    l_knee = (cx - 18 * d * s, cy - 34 * s)
    r_knee = (cx + 22 * d * s, cy - 34 * s)
    l_foot = (cx - 26 * d * s, cy)
    r_foot = (cx + 28 * d * s, cy)

    l_elbow = (cx - 14 * d * s, sh_y + 22 * s)
    l_hand = (cx + 10 * d * s, sh_y + 18 * s)
    r_elbow = (cx + 24 * d * s, sh_y + 16 * s)
    r_hand = (cx + 46 * d * s, sh_y + 6 * s)

    if p == "idle":
        bob = math.sin(time_s * 6.0) * 3.0 * s
        hip_y += bob * 0.6
        sh_y += bob
        head_y += bob
        r_hand = (cx + 42 * d * s, sh_y + 8 * s + bob)
    elif p == "dash":
        lean = 32 * d * s
        hip_y = cy - 58 * s
        sh_y = cy - 102 * s
        head_y = cy - 124 * s
        l_knee = (cx - 32 * d * s, cy - 30 * s)
        l_foot = (cx - 56 * d * s, cy - 6 * s)
        r_knee = (cx + 18 * d * s, cy - 28 * s)
        r_foot = (cx + 32 * d * s, cy - 2 * s)
        r_elbow = (cx - 10 * d * s, sh_y + 12 * s)
        r_hand = (cx - 36 * d * s, sh_y + 16 * s)  # blade trailing behind
        l_elbow = (cx + 22 * d * s, sh_y + 10 * s)
        l_hand = (cx + 44 * d * s, sh_y + 4 * s)
    elif p == "slash":
        lean = 26 * d * s
        hip_y = cy - 60 * s
        sh_y = cy - 108 * s
        head_y = cy - 130 * s
        l_knee = (cx - 28 * d * s, cy - 32 * s)
        l_foot = (cx - 46 * d * s, cy)
        r_knee = (cx + 26 * d * s, cy - 30 * s)
        r_foot = (cx + 44 * d * s, cy)
        swing = min(1.0, pt * 4.0)
        ang = (-1.1 + 2.3 * swing)
        r_elbow = (cx + lean + math.cos(ang) * 26 * d * s, sh_y + math.sin(ang) * 26 * s)
        r_hand = (cx + lean + math.cos(ang) * 52 * d * s, sh_y + math.sin(ang) * 52 * s)
    elif p == "parry":
        lean = -10 * d * s
        hip_y = cy - 62 * s
        sh_y = cy - 114 * s
        head_y = cy - 138 * s
        l_knee = (cx - 22 * d * s, cy - 32 * s)
        r_knee = (cx + 26 * d * s, cy - 32 * s)
        r_elbow = (cx + 22 * d * s, sh_y - 4 * s)
        r_hand = (cx + 38 * d * s, sh_y - 24 * s)
        l_elbow = (cx + 14 * d * s, sh_y + 6 * s)
        l_hand = (cx + 32 * d * s, sh_y - 10 * s)
    elif p == "bow_draw":
        lean = -4 * d * s
        # Extended front arm holding bow riser, rear arm pulling bowstring to cheek
        l_elbow = (cx + 26 * d * s, sh_y + 2 * s)
        l_hand = (cx + 52 * d * s, sh_y + 0 * s)
        pull = min(1.0, pt * 1.8)
        r_elbow = (cx - 18 * d * s, sh_y - 4 * s)
        r_hand = (cx + (28 - 26 * pull) * d * s, sh_y + 0 * s)
    elif p == "hammer_windup":
        lean = -18 * d * s
        hip_y = cy - 66 * s
        sh_y = cy - 118 * s
        head_y = cy - 142 * s
        r_elbow = (cx - 18 * d * s, sh_y - 28 * s)
        r_hand = (cx - 32 * d * s, sh_y - 44 * s)
        l_elbow = (cx - 8 * d * s, sh_y - 22 * s)
        l_hand = (cx - 22 * d * s, sh_y - 36 * s)
    elif p == "hammer_slam":
        lean = 28 * d * s
        hip_y = cy - 56 * s
        sh_y = cy - 102 * s
        head_y = cy - 124 * s
        l_knee = (cx - 28 * d * s, cy - 28 * s)
        r_knee = (cx + 28 * d * s, cy - 28 * s)
        r_elbow = (cx + lean + 24 * d * s, sh_y + 20 * s)
        r_hand = (cx + lean + 48 * d * s, sh_y + 38 * s)
        l_elbow = (cx + lean + 16 * d * s, sh_y + 18 * s)
        l_hand = (cx + lean + 40 * d * s, sh_y + 32 * s)

    hip = (cx, hip_y)
    sh = (cx + lean, sh_y)
    head = (cx + lean * 1.15, head_y)

    return {
        "head": head, "sh": sh, "hip": hip,
        "l_knee": l_knee, "l_foot": l_foot,
        "r_knee": r_knee, "r_foot": r_foot,
        "l_elbow": l_elbow, "l_hand": l_hand,
        "r_elbow": r_elbow, "r_hand": r_hand,
        "scale": s, "facing": d, "pose": p, "pose_t": pt
    }


def draw_neon_line(img, p1, p2, color, thickness):
    a = (int(p1[0]), int(p1[1]))
    b = (int(p2[0]), int(p2[1]))
    cv2.line(img, a, b, color, thickness, cv2.LINE_AA)
    cv2.line(img, a, b, (255, 255, 255), max(1, thickness // 3), cv2.LINE_AA)


def draw_weapon(img, f: Fighter, j: dict):
    s = j["scale"]
    d = j["facing"]
    if f.role in ("hero", "grunt", "boss"):
        # Sleek neon katana / twin-blade
        hx, hy = j["r_hand"]
        if f.pose == "dash":
            ang = math.radians(165 if d == 1 else 15)
        elif f.pose == "parry":
            ang = math.radians(-65 if d == 1 else -115)
        elif f.pose == "slash":
            swing = min(1.0, j["pose_t"] * 4.0)
            ang = (-1.1 + 2.3 * swing) if d == 1 else (math.pi + 1.1 - 2.3 * swing)
        else:
            ang = math.radians(-22 if d == 1 else 202)
        blen = (92 if f.role == "hero" else 82) * s
        tip = (hx + math.cos(ang) * blen, hy + math.sin(ang) * blen)
        col = HERO_CYAN if f.role == "hero" else (BOSS_GOLD if f.role == "boss" else ENEMY_RED)
        draw_neon_line(img, (hx, hy), tip, col, max(2, int(4 * s)))
        # Tsuba guard
        perp = (-math.sin(ang) * 9 * s, math.cos(ang) * 9 * s)
        g1 = (int(hx + math.cos(ang) * 14 * s + perp[0]), int(hy + math.sin(ang) * 14 * s + perp[1]))
        g2 = (int(hx + math.cos(ang) * 14 * s - perp[0]), int(hy + math.sin(ang) * 14 * s - perp[1]))
        cv2.line(img, g1, g2, (255, 255, 255), max(2, int(3 * s)), cv2.LINE_AA)

        if f.role == "boss":
            # Off-hand dagger/katana
            lhx, lhy = j["l_hand"]
            lang = math.radians(-145 if d == 1 else -35)
            ltip = (lhx + math.cos(lang) * 68 * s, lhy + math.sin(lang) * 68 * s)
            draw_neon_line(img, (lhx, lhy), ltip, BOSS_CRIMSON, max(2, int(3 * s)))

    elif f.role == "archer":
        # Properly structured Recurve Bow held in l_hand, string pulled by r_hand!
        grip = j["l_hand"]
        draw_pt = j["r_hand"]
        gx, gy = grip
        bow_h = 46 * s
        # S-curved upper & lower limbs
        upper_pts = np.array([
            [gx, gy - 8 * s],
            [gx + 8 * d * s, gy - 24 * s],
            [gx - 4 * d * s, gy - 38 * s],
            [gx - 12 * d * s, gy - bow_h],
        ], dtype=np.int32)
        lower_pts = np.array([
            [gx, gy + 8 * s],
            [gx + 8 * d * s, gy + 24 * s],
            [gx - 4 * d * s, gy + 38 * s],
            [gx - 12 * d * s, gy + bow_h],
        ], dtype=np.int32)
        # Riser
        cv2.line(img, (int(gx), int(gy - 9 * s)), (int(gx), int(gy + 9 * s)), (220, 230, 255), max(2, int(4 * s)), cv2.LINE_AA)
        cv2.polylines(img, [upper_pts], False, ENEMY_ORANGE, max(2, int(3.5 * s)), cv2.LINE_AA)
        cv2.polylines(img, [lower_pts], False, ENEMY_ORANGE, max(2, int(3.5 * s)), cv2.LINE_AA)
        # Bowstring from limb tips to drawing hand
        t_tip = tuple(upper_pts[-1])
        b_tip = tuple(lower_pts[-1])
        dp = (int(draw_pt[0]), int(draw_pt[1]))
        cv2.line(img, t_tip, dp, (255, 240, 200), 1, cv2.LINE_AA)
        cv2.line(img, dp, b_tip, (255, 240, 200), 1, cv2.LINE_AA)
        # Nocked arrow when drawing
        if f.pose == "bow_draw":
            a_tip = (int(gx + 22 * d * s), int(gy))
            cv2.line(img, dp, a_tip, (255, 255, 255), max(2, int(2.5 * s)), cv2.LINE_AA)
            head_poly = np.array([
                [a_tip[0] + 10 * d, a_tip[1]],
                [a_tip[0] - 4 * d, a_tip[1] - 5],
                [a_tip[0] - 4 * d, a_tip[1] + 5],
            ], dtype=np.int32)
            cv2.fillPoly(img, [head_poly], ENEMY_ORANGE)

    elif f.role == "brute":
        # Heavy War Hammer held by both hands (never a lollipop!)
        hx, hy = j["r_hand"]
        lhx, lhy = j["l_hand"]
        if f.pose == "hammer_windup":
            ang = math.radians(-135 if d == 1 else -45)
        elif f.pose == "hammer_slam":
            ang = math.radians(32 if d == 1 else 148)
        else:
            ang = math.radians(-55 if d == 1 else -125)
        shaft_len = 115 * s
        head_c = (hx + math.cos(ang) * shaft_len, hy + math.sin(ang) * shaft_len)
        # Shaft
        cv2.line(img, (int(lhx - math.cos(ang) * 18 * s), int(lhy - math.sin(ang) * 18 * s)),
                 (int(head_c[0]), int(head_c[1])), (180, 190, 210), max(3, int(5 * s)), cv2.LINE_AA)
        # Beveled hammerhead perpendicular to shaft
        px, py = -math.sin(ang), math.cos(ang)
        ux, uy = math.cos(ang), math.sin(ang)
        hw, hh = 34 * s, 20 * s
        poly = np.array([
            [head_c[0] - px * hw - ux * hh * 0.6, head_c[1] - py * hw - uy * hh * 0.6],
            [head_c[0] + px * hw * 0.9 - ux * hh * 0.8, head_c[1] + py * hw * 0.9 - uy * hh * 0.8],
            [head_c[0] + px * hw * 1.1 + ux * hh * 0.8, head_c[1] + py * hw * 1.1 + uy * hh * 0.8],
            [head_c[0] - px * hw + ux * hh * 0.6, head_c[1] - py * hw + uy * hh * 0.6],
        ], dtype=np.int32)
        cv2.fillPoly(img, [poly], (45, 50, 75))
        cv2.polylines(img, [poly], True, BRUTE_LAVA, max(2, int(3.5 * s)), cv2.LINE_AA)
        # Glowing energy core inside hammerhead
        cv2.circle(img, (int(head_c[0]), int(head_c[1])), int(7 * s), BRUTE_CORE, -1, cv2.LINE_AA)


def draw_hp_pips(img, f: Fighter, head_pt: Tuple[float, float]):
    if not f.alive or f.role == "hero":
        return
    hx, hy = int(head_pt[0]), int(head_pt[1] - 34 * f.scale)
    n = f.max_hp
    gap = 20
    w = 13
    start_x = hx - ((n - 1) * gap) // 2
    col = ENEMY_RED if n == 1 else (BRUTE_LAVA if f.role == "brute" else BOSS_GOLD)
    for i in range(n):
        cx = start_x + i * gap
        cy = hy
        pts = np.array([[cx, cy - w // 2], [cx + w // 2, cy], [cx, cy + w // 2], [cx - w // 2, cy]], dtype=np.int32)
        if i < f.hp:
            cv2.fillPoly(img, [pts], col)
            cv2.polylines(img, [pts], True, (255, 255, 255), 1, cv2.LINE_AA)
        else:
            cv2.polylines(img, [pts], True, (90, 95, 110), 1, cv2.LINE_AA)


def draw_stickman(img, f: Fighter, j: dict):
    if not f.alive:
        return
    s = j["scale"]
    thick = max(3, int(6 * s))
    col = {
        "hero": HERO_CYAN,
        "grunt": ENEMY_RED,
        "archer": ENEMY_ORANGE,
        "brute": BRUTE_LAVA,
        "boss": BOSS_CRIMSON,
    }[f.role]
    if f.flash > 0:
        col = (255, 255, 255)

    # Dynamic scarf for Hero
    if f.role == "hero" and len(f.scarf_pts) >= 2:
        pts = np.array([[int(px), int(py)] for px, py in f.scarf_pts], dtype=np.int32)
        cv2.polylines(img, [pts], False, HERO_CYAN, max(3, int(5 * s)), cv2.LINE_AA)
        cv2.polylines(img, [pts], False, (255, 255, 255), 1, cv2.LINE_AA)

    # Limbs
    for a, b in [
        ("hip", "l_knee"), ("l_knee", "l_foot"),
        ("hip", "r_knee"), ("r_knee", "r_foot"),
        ("hip", "sh"),
        ("sh", "l_elbow"), ("l_elbow", "l_hand"),
        ("sh", "r_elbow"), ("r_elbow", "r_hand"),
    ]:
        draw_neon_line(img, j[a], j[b], col, thick)

    # Head
    hx, hy = int(j["head"][0]), int(j["head"][1])
    hr = int(15 * s)
    cv2.circle(img, (hx, hy), hr, col, -1, cv2.LINE_AA)
    cv2.circle(img, (hx, hy), hr, (255, 255, 255), max(1, int(2 * s)), cv2.LINE_AA)

    draw_weapon(img, f, j)
    draw_hp_pips(img, f, j["head"])


def make_lightning_pts(p1, p2, jitter=26, segs=7, rng=None) -> List[Tuple[int, int]]:
    if rng is None:
        rng = np.random.default_rng()
    pts = []
    for i in range(segs + 1):
        t = i / segs
        x = p1[0] + (p2[0] - p1[0]) * t
        y = p1[1] + (p2[1] - p1[1]) * t
        if 0 < i < segs:
            x += float(rng.uniform(-jitter, jitter))
            y += float(rng.uniform(-jitter, jitter))
        pts.append((int(x), int(y)))
    return pts


# ---------------------------------------------------------------------------
# Main Choreography & Renderer
# ---------------------------------------------------------------------------
def render_video(out_path: str, width: int = 1920, height: int = 1080, fps: int = 60):
    duration = 36.0
    total_frames = int(duration * fps)
    rng = np.random.default_rng(42)

    # Virtual 1920x1080 coordinate space scaled cleanly to target resolution
    VW, VH = 1920, 1080
    GROUND_Y = 830.0
    PLAT_L = (380.0, 560.0, 610.0)   # x1, x2, y
    PLAT_R = (1320.0, 1580.0, 610.0)

    # Pre-generate clean cyber-city background (zero purple!)
    bg_base = np.zeros((VH, VW, 3), dtype=np.uint8)
    for y in range(VH):
        alpha = y / VH
        bg_base[y, :] = [
            int(BG_TOP[c] * (1 - alpha) + BG_BOT[c] * alpha) for c in range(3)
        ]
    # Distant moon/sun disc in steel-cyan
    cv2.circle(bg_base, (960, 290), 135, (62, 44, 24), -1, cv2.LINE_AA)
    cv2.circle(bg_base, (960, 290), 137, (120, 95, 50), 2, cv2.LINE_AA)
    # City skyline silhouettes
    bx = 0
    while bx < VW:
        bw = int(rng.integers(55, 130))
        bh = int(rng.integers(140, 420))
        cv2.rectangle(bg_base, (bx, int(GROUND_Y) - bh), (bx + bw - 4, int(GROUND_Y)), CITY_DARK, -1)
        # Subtle cyan window slits
        for wy in range(int(GROUND_Y) - bh + 20, int(GROUND_Y) - 20, 28):
            if rng.random() < 0.45:
                cv2.line(bg_base, (bx + 12, wy), (bx + bw - 18, wy), (90, 70, 30), 2)
        bx += bw

    # Floor & grid perspective
    cv2.rectangle(bg_base, (0, int(GROUND_Y)), (VW, VH), (18, 12, 8), -1)
    cv2.line(bg_base, (0, int(GROUND_Y)), (VW, int(GROUND_Y)), FLOOR_LINE, 3, cv2.LINE_AA)
    for gx in range(-600, VW + 600, 120):
        cv2.line(bg_base, (gx, int(GROUND_Y)), (960 + (gx - 960) * 2, VH), (48, 36, 20), 1, cv2.LINE_AA)
    # Platforms
    for px1, px2, py in (PLAT_L, PLAT_R):
        cv2.rectangle(bg_base, (int(px1), int(py)), (int(px2), int(py + 12)), (40, 32, 22), -1)
        cv2.line(bg_base, (int(px1), int(py)), (int(px2), int(py)), FLOOR_LINE, 3, cv2.LINE_AA)

    # Audio track
    audio = AudioBuilder(duration)
    audio.add_sub_beat(142.0)

    # Fighters
    hero = Fighter("hero", "hero", 960.0, 120.0, 1, 5, 5, scale=1.0)
    hero.scarf_pts = [(hero.x, hero.y - 120)] * 6

    g1 = Fighter("g1", "grunt", 1240.0, GROUND_Y, -1, 1, 1)
    g2 = Fighter("g2", "grunt", 650.0, GROUND_Y, 1, 1, 1)
    g3 = Fighter("g3", "grunt", 1420.0, GROUND_Y, -1, 1, 1)

    a1 = Fighter("a1", "archer", 490.0, PLAT_L[2], 1, 1, 1)
    a2 = Fighter("a2", "archer", 1450.0, PLAT_R[2], -1, 1, 1)

    brute = Fighter("brute", "brute", 1360.0, -100.0, -1, 3, 3, scale=1.22, alive=False)

    g4 = Fighter("g4", "grunt", 540.0, GROUND_Y, 1, 1, 1, alive=False)
    a3 = Fighter("a3", "archer", 1460.0, PLAT_R[2], -1, 1, 1, alive=False)
    boss = Fighter("boss", "boss", 1380.0, GROUND_Y, -1, 3, 3, scale=1.08, alive=False)

    all_fighters = [hero, g1, g2, g3, a1, a2, brute, g4, a3, boss]

    sparks: List[Spark] = []
    slashes: List[SlashLine] = []
    rings: List[ShockRing] = []
    bolts: List[LightningBolt] = []
    arrows: List[Arrow] = []
    afterimages: List[AfterImage] = []

    hitstop_frames = 0
    shake_mag = 0.0
    cam_zoom = 1.0
    cam_cx, cam_cy = 960.0, 580.0
    lightning_flash = 0.0

    # Scripted Combat Event Dispatcher (frame-exact, zero wasted walking!)
    events_fired = set()

    def fire(name: str):
        if name in events_fired:
            return False
        events_fired.add(name)
        return True

    def spawn_sparks(x, y, color, count=22, speed=480.0):
        for _ in range(count):
            ang = float(rng.uniform(0, 2 * math.pi))
            spd = float(rng.uniform(speed * 0.3, speed))
            sparks.append(Spark(x, y, math.cos(ang) * spd, math.sin(ang) * spd - 90, color, 0.35, 0.35, int(rng.integers(2, 5))))

    def do_parry(x, y, t_sec):
        nonlocal hitstop_frames, shake_mag, lightning_flash
        hitstop_frames = 4
        shake_mag = 14.0
        lightning_flash = 0.45
        rings.append(ShockRing(x, y, 16, 155, PARRY_GOLD, 0.28, 0.28, is_parry=True))
        spawn_sparks(x, y, PARRY_GOLD, 28, 680.0)
        spawn_sparks(x, y, PARRY_WHITE, 14, 520.0)
        audio.add_parry(t_sec)

    def do_execute(target: Fighter, t_sec, slash_dx=180, slash_dy=-90):
        nonlocal hitstop_frames, shake_mag, lightning_flash
        hitstop_frames = 5
        shake_mag = 18.0
        lightning_flash = 0.75
        tx, ty = target.x, target.y - 80 * target.scale
        slashes.append(SlashLine(tx - slash_dx, ty - slash_dy, tx + slash_dx, ty + slash_dy, HERO_CYAN, 0.24, 0.24, 8))
        slashes.append(SlashLine(tx - slash_dx * 0.8, ty - slash_dy * 0.8, tx + slash_dx * 0.8, ty + slash_dy * 0.8, PARRY_WHITE, 0.18, 0.18, 3))
        rings.append(ShockRing(tx, ty, 12, 130, HERO_CYAN, 0.25, 0.25))
        spawn_sparks(tx, ty, HERO_CYAN, 30, 620.0)
        spawn_sparks(tx, ty, PARRY_WHITE, 16, 480.0)
        target.hp -= 1
        target.flash = 0.14
        if target.hp <= 0:
            target.alive = False
            spawn_sparks(tx, ty, ENEMY_RED if target.role != "brute" else BRUTE_LAVA, 40, 720.0)
        audio.add_lightning_slash(t_sec)

    # Start FFmpeg pipe for crisp H.264 video
    temp_vid = os.path.join(os.path.dirname(out_path) or ".", "_temp_video.mp4")
    temp_wav = os.path.join(os.path.dirname(out_path) or ".", "_temp_audio.wav")

    ff_cmd = [
        "ffmpeg", "-y", "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{width}x{height}", "-pix_fmt", "bgr24", "-r", str(fps),
        "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "17",
        "-pix_fmt", "yuv420p", temp_vid
    ]
    proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    dt = 1.0 / fps
    for fidx in range(total_frames):
        t = fidx / fps

        # Hitstop freeze frames (world pauses, shockwaves/flash still pop!)
        if hitstop_frames > 0:
            hitstop_frames -= 1
        else:
            # --- Choreography Timeline (0s - 36s) ---
            # ACT 1: Thunder drop-in & 3x 1-HP Minion Chain Executions
            if t < 0.8:
                hero.y = 120 + (GROUND_Y - 120) * min(1.0, (t / 0.55) ** 2)
                hero.pose = "dash"
                if t >= 0.55 and fire("land1"):
                    hero.y = GROUND_Y
                    hero.pose = "idle"
                    shake_mag = 16.0
                    bolts.append(LightningBolt(make_lightning_pts((hero.x, 0), (hero.x, GROUND_Y), 32, 9, rng), HERO_CYAN, 0.25, 0.25, 5))
                    rings.append(ShockRing(hero.x, GROUND_Y, 15, 190, HERO_CYAN, 0.30, 0.30))
                    audio.add_lightning_slash(t)
            elif 0.8 <= t < 2.2:
                # g1 rushes in -> Hero Parries -> Instant 1-HP Execution!
                if g1.alive:
                    g1.x = max(1045.0, g1.x - 360 * dt)
                    g1.pose = "slash" if g1.x <= 1060 else "dash"
                if t >= 1.35 and fire("p_g1"):
                    hero.facing = 1
                    hero.pose = "parry"
                    do_parry(1010, GROUND_Y - 95, t)
                if t >= 1.65 and fire("exec_g1"):
                    bolts.append(LightningBolt(make_lightning_pts((hero.x, hero.y - 70), (g1.x + 70, g1.y - 70), 22, 6, rng), HERO_CYAN, 0.22, 0.22, 4))
                    hero.x = g1.x + 85
                    hero.facing = -1
                    hero.pose = "slash"
                    hero.pose_t = 0.0
                    do_execute(g1, t, 170, -100)
            elif 2.2 <= t < 4.5:
                # g2 dashes from left -> Hero lightning-blinks behind g2 -> Instant 1-HP kill!
                if g2.alive:
                    g2.x = min(900.0, g2.x + 300 * dt)
                    g2.pose = "dash"
                if t >= 3.0 and fire("exec_g2"):
                    bolts.append(LightningBolt(make_lightning_pts((hero.x, hero.y - 80), (g2.x - 80, GROUND_Y - 80), 28, 7, rng), LIGHTNING_GOLD, 0.24, 0.24, 4))
                    hero.x = g2.x - 85
                    hero.facing = 1
                    hero.pose = "slash"
                    hero.pose_t = 0.0
                    do_execute(g2, t, 190, 80)
            elif 4.5 <= t < 7.5:
                # g3 charges -> Parry + Lightning Execution!
                if g3.alive:
                    g3.x = max(980.0, g3.x - 360 * dt)
                    g3.pose = "slash" if g3.x <= 1010 else "dash"
                if t >= 5.5 and fire("p_g3"):
                    hero.facing = 1
                    hero.pose = "parry"
                    do_parry(945, GROUND_Y - 95, t)
                if t >= 5.95 and fire("exec_g3"):
                    bolts.append(LightningBolt(make_lightning_pts((hero.x, hero.y - 80), (g3.x + 90, GROUND_Y - 80), 28, 7, rng), HERO_CYAN, 0.24, 0.24, 4))
                    hero.x = g3.x + 90
                    hero.facing = -1
                    hero.pose = "slash"
                    hero.pose_t = 0.0
                    do_execute(g3, t, 190, -110)

            # ACT 2: Recurve Bow Archers + Arrow Deflect + War Hammer Brute (3 HP)
            elif 7.5 <= t < 15.0:
                if 7.5 <= t < 8.4:
                    a1.pose = "bow_draw"
                    a2.pose = "bow_draw"
                if t >= 8.35 and fire("shoot_a1"):
                    arrows.append(Arrow(a1.x + 55, a1.y - 120, 820.0, 220.0))
                    audio.add_bow_twang(t)
                if t >= 8.85 and fire("deflect_a1"):
                    hero.x = 860.0
                    hero.facing = -1
                    hero.pose = "parry"
                    do_parry(820, GROUND_Y - 100, t)
                    for ar in arrows:
                        ar.deflected = True
                        ar.vx = -1150.0
                        ar.vy = -380.0
                if t >= 9.25 and fire("kill_a1"):
                    arrows.clear()
                    do_execute(a1, t, 140, -60)
                if t >= 10.2 and fire("blink_a2"):
                    bolts.append(LightningBolt(make_lightning_pts((hero.x, hero.y - 80), (a2.x - 60, a2.y - 80), 30, 8, rng), HERO_CYAN, 0.26, 0.26, 5))
                    hero.x = a2.x - 75
                    hero.y = a2.y
                    hero.facing = 1
                    hero.pose = "slash"
                    hero.pose_t = 0.0
                    do_execute(a2, t, 170, 90)
                if 10.7 <= t < 11.4:
                    hero.y = min(GROUND_Y, hero.y + (GROUND_Y - PLAT_R[2]) * dt * 2.2)
                    hero.x += (880.0 - hero.x) * dt * 3.0
                    hero.pose = "dash" if hero.y < GROUND_Y else "idle"
                # Brute drops in at 11.4s!
                if t >= 11.4 and not brute.alive and brute.hp == 3:
                    brute.alive = True
                    brute.y = 100.0
                if brute.alive and t < 12.1:
                    brute.y = min(GROUND_Y, brute.y + 1350 * dt)
                    brute.pose = "hammer_slam"
                    if brute.y >= GROUND_Y and fire("brute_land"):
                        shake_mag = 20.0
                        rings.append(ShockRing(brute.x, GROUND_Y, 20, 210, BRUTE_LAVA, 0.35, 0.35))
                        audio.add_hammer_slam(t)
                if 12.1 <= t < 13.0:
                    brute.x = max(1060.0, brute.x - 320 * dt)
                    brute.pose = "hammer_windup"
                    hero.x = 920.0
                    hero.facing = 1
                if t >= 13.0 and fire("parry_brute1"):
                    brute.pose = "hammer_slam"
                    hero.pose = "parry"
                    do_parry(1000, GROUND_Y - 105, t)
                    do_execute(brute, t, 160, -80)  # 3 -> 2 HP
                if 13.6 <= t < 14.3:
                    brute.pose = "hammer_windup"
                if t >= 14.3 and fire("parry_brute2"):
                    brute.pose = "hammer_slam"
                    hero.pose = "parry"
                    do_parry(1000, GROUND_Y - 105, t)
                    do_execute(brute, t, 180, 90)   # 2 -> 1 HP

            # ACT 3: Brute Final Execution (15.0s) + 1v3 Overcharge Lightning Climax
            elif 15.0 <= t < 24.5:
                if t >= 15.2 and fire("exec_brute"):
                    bolts.append(LightningBolt(make_lightning_pts((hero.x, hero.y - 80), (brute.x + 120, GROUND_Y - 110), 32, 8, rng), LIGHTNING_GOLD, 0.28, 0.28, 5))
                    hero.x = brute.x + 115
                    hero.facing = -1
                    hero.pose = "slash"
                    hero.pose_t = 0.0
                    do_execute(brute, t, 220, -140)  # 1 -> 0 HP!
                if t >= 16.5 and fire("spawn_act3"):
                    g4.alive = True
                    a3.alive = True
                    boss.alive = True
                    hero.x = 840.0
                    hero.facing = 1
                    hero.pose = "idle"
                if 16.5 <= t < 19.0:
                    if g4.alive:
                        g4.x = min(740.0, g4.x + 280 * dt)
                        g4.pose = "dash"
                    if a3.alive:
                        a3.pose = "bow_draw"
                if t >= 18.2 and fire("shoot_a3"):
                    arrows.append(Arrow(a3.x - 55, a3.y - 120, -880.0, 210.0))
                    audio.add_bow_twang(t)
                if t >= 18.75 and fire("deflect_a3_g4"):
                    hero.facing = 1
                    hero.pose = "parry"
                    do_parry(890, GROUND_Y - 105, t)
                    for ar in arrows:
                        ar.deflected = True
                        ar.vx = -1250.0
                        ar.vy = 110.0
                if t >= 19.05 and fire("kill_g4_arrow"):
                    arrows.clear()
                    do_execute(g4, t, 150, 40)
                if t >= 20.0 and fire("blink_a3"):
                    bolts.append(LightningBolt(make_lightning_pts((hero.x, hero.y - 80), (a3.x - 65, a3.y - 80), 28, 7, rng), HERO_CYAN, 0.25, 0.25, 4))
                    hero.x = a3.x - 70
                    hero.y = a3.y
                    hero.facing = 1
                    hero.pose = "slash"
                    hero.pose_t = 0.0
                    do_execute(a3, t, 160, -80)
                if 20.6 <= t < 21.4:
                    hero.y = min(GROUND_Y, hero.y + (GROUND_Y - PLAT_R[2]) * dt * 2.4)
                    hero.x += (900.0 - hero.x) * dt * 3.0
                if 21.4 <= t < 24.5 and boss.alive:
                    boss.x = max(1060.0, boss.x - 320 * dt)
                    boss.pose = "slash" if boss.x <= 1080 else "dash"
                    if t >= 22.3 and fire("boss_p1"):
                        hero.facing = 1
                        hero.pose = "parry"
                        do_parry(990, GROUND_Y - 100, t)
                        do_execute(boss, t, 150, -70)  # 3 -> 2
                    if t >= 23.6 and fire("boss_p2"):
                        hero.facing = 1
                        hero.pose = "parry"
                        do_parry(990, GROUND_Y - 100, t)
                        do_execute(boss, t, 170, 90)   # 2 -> 1

            # ACT 4: Overcharge Lightning Omnislash Finisher (24.5s - 36.0s)
            else:
                if 24.5 <= t < 27.5:
                    # High-speed clash & Z-shaped lightning omnislash!
                    if t >= 25.2 and fire("omni1"):
                        bolts.append(LightningBolt(make_lightning_pts((hero.x, hero.y - 80), (boss.x + 120, GROUND_Y - 180), 26, 7, rng), HERO_CYAN, 0.25, 0.25, 4))
                        hero.x, hero.y = boss.x + 110, GROUND_Y - 100
                        hero.facing = -1
                        hero.pose = "slash"
                        do_parry(boss.x, GROUND_Y - 100, t)
                    if t >= 26.1 and fire("omni2"):
                        bolts.append(LightningBolt(make_lightning_pts((hero.x, hero.y - 80), (boss.x - 130, GROUND_Y), 30, 8, rng), LIGHTNING_GOLD, 0.3, 0.3, 5))
                        hero.x, hero.y = boss.x - 120, GROUND_Y
                        hero.facing = 1
                        hero.pose = "slash"
                        do_execute(boss, t, 240, -150)  # 1 -> 0!
                elif t >= 27.5:
                    hero.y = GROUND_Y
                    hero.pose = "idle"
                    hero.facing = 1
                    hero.x += (960.0 - hero.x) * dt * 2.0

            # Continuous hero electricity ("一个人，然后不断的冒出电")
            if fidx % 4 == 0:
                p_base = (hero.x + rng.uniform(-22, 22), hero.y - rng.uniform(30, 145))
                p_end = (p_base[0] + rng.uniform(-55, 55), p_base[1] + rng.uniform(-55, 55))
                b_col = LIGHTNING_GOLD if t > 18.0 else HERO_CYAN
                bolts.append(LightningBolt(make_lightning_pts(p_base, p_end, 14, 4, rng), b_col, 0.14, 0.14, 2))

            # Update Arrows
            for ar in arrows:
                if ar.active:
                    ar.x += ar.vx * dt
                    ar.y += ar.vy * dt

            # Update Fighters & Scarf Physics
            for f in all_fighters:
                f.pose_t += dt
                if f.flash > 0:
                    f.flash = max(0.0, f.flash - dt)
            if hero.scarf_pts:
                anchor = (hero.x - 4 * hero.facing, hero.y - 122)
                hero.scarf_pts[0] = anchor
                for i in range(1, len(hero.scarf_pts)):
                    px, py = hero.scarf_pts[i]
                    tx, ty = hero.scarf_pts[i - 1]
                    tx -= 16 * hero.facing
                    ty += math.sin(t * 14.0 + i) * 3.5
                    hero.scarf_pts[i] = (px + (tx - px) * 0.42, py + (ty - py) * 0.42)

            # Decay particles
            sparks = [s for s in sparks if s.life > dt]
            for s in sparks:
                s.x += s.vx * dt
                s.y += s.vy * dt
                s.vy += 980.0 * dt
                s.life -= dt
            slashes = [sl for sl in slashes if sl.life > dt]
            for sl in slashes:
                sl.life -= dt
            rings = [r for r in rings if r.life > dt]
            for r in rings:
                r.life -= dt
                r.r = r.max_r * (1.0 - (r.life / r.max_life) ** 2)
            bolts = [b for b in bolts if b.life > dt]
            for b in bolts:
                b.life -= dt
            afterimages = [a for a in afterimages if a.alpha > 0.08]
            for a in afterimages:
                a.alpha *= 0.84

            if hero.pose in ("dash", "slash") and fidx % 2 == 0:
                afterimages.append(AfterImage(compute_joints(hero, t), HERO_CYAN, 0.45))

            shake_mag *= 0.82
            lightning_flash *= 0.85

            # Dynamic smooth camera tracking
            target_zoom = 1.18 if (12.0 <= t <= 16.0 or 21.5 <= t <= 27.5) else 1.04
            cam_zoom += (target_zoom - cam_zoom) * 0.08
            cam_cx += (hero.x * 0.65 + 960 * 0.35 - cam_cx) * 0.08

        # --- Render Frame ---
        frame = bg_base.copy()
        glow_layer = np.zeros_like(frame)

        # Draw afterimages
        for a in afterimages:
            j = a.joints
            col = tuple(int(c * a.alpha) for c in a.color)
            for p_a, p_b in [("hip", "sh"), ("sh", "r_hand"), ("hip", "l_foot"), ("hip", "r_foot")]:
                cv2.line(glow_layer, (int(j[p_a][0]), int(j[p_a][1])), (int(j[p_b][0]), int(j[p_b][1])), col, 3, cv2.LINE_AA)

        # Draw fighters onto both frame & glow_layer
        for f in all_fighters:
            if f.alive:
                j = compute_joints(f, t)
                draw_stickman(frame, f, j)
                draw_stickman(glow_layer, f, j)

        # Draw flying arrows
        for ar in arrows:
            if ar.active:
                col = HERO_CYAN if ar.deflected else ENEMY_ORANGE
                ang = math.atan2(ar.vy, ar.vx)
                tail = (int(ar.x - math.cos(ang) * 42), int(ar.y - math.sin(ang) * 42))
                tip = (int(ar.x), int(ar.y))
                cv2.line(frame, tail, tip, (255, 255, 255), 3, cv2.LINE_AA)
                cv2.line(glow_layer, tail, tip, col, 4, cv2.LINE_AA)

        # Draw lightning bolts
        for b in bolts:
            pts = np.array(b.pts, dtype=np.int32)
            cv2.polylines(glow_layer, [pts], False, b.color, b.width + 2, cv2.LINE_AA)
            cv2.polylines(frame, [pts], False, (255, 255, 255), max(1, b.width - 1), cv2.LINE_AA)

        # Draw slash lines & parry rings
        for sl in slashes:
            p1, p2 = (int(sl.x1), int(sl.y1)), (int(sl.x2), int(sl.y2))
            cv2.line(glow_layer, p1, p2, sl.color, sl.width + 4, cv2.LINE_AA)
            cv2.line(frame, p1, p2, (255, 255, 255), sl.width, cv2.LINE_AA)

        for r in rings:
            thick = max(2, int(6 * (r.life / r.max_life)))
            cv2.circle(glow_layer, (int(r.x), int(r.y)), int(r.r), r.color, thick + 2, cv2.LINE_AA)
            cv2.circle(frame, (int(r.x), int(r.y)), int(r.r), (255, 255, 255), max(1, thick - 1), cv2.LINE_AA)
            if r.is_parry:
                # Crisp 4-point star flare (no messy green X-circle!)
                rad = int(r.r * 1.15)
                cv2.line(frame, (int(r.x - rad), int(r.y)), (int(r.x + rad), int(r.y)), PARRY_WHITE, 2, cv2.LINE_AA)
                cv2.line(frame, (int(r.x), int(r.y - rad)), (int(r.x), int(r.y + rad)), PARRY_WHITE, 2, cv2.LINE_AA)

        # Draw sparks
        for s in sparks:
            cv2.circle(glow_layer, (int(s.x), int(s.y)), s.size + 1, s.color, -1, cv2.LINE_AA)
            cv2.circle(frame, (int(s.x), int(s.y)), s.size, (255, 255, 255), -1, cv2.LINE_AA)

        # Neon Bloom Post-Processing (simulating shader.glsl)
        bloom = cv2.GaussianBlur(glow_layer, (0, 0), 9)
        frame = cv2.addWeighted(frame, 1.0, bloom, 0.85, 0)

        if lightning_flash > 0.05:
            flash_overlay = np.full_like(frame, (65, 45, 10))
            frame = cv2.addWeighted(frame, 1.0, flash_overlay, lightning_flash * 0.45, 0)

        # Camera crop + shake
        sx = float(rng.uniform(-shake_mag, shake_mag))
        sy = float(rng.uniform(-shake_mag, shake_mag))
        cw = VW / cam_zoom
        ch = VH / cam_zoom
        x0 = max(0.0, min(VW - cw, cam_cx - cw / 2 + sx))
        y0 = max(0.0, min(VH - ch, cam_cy - ch / 2 + sy))
        cropped = frame[int(y0):int(y0 + ch), int(x0):int(x0 + cw)]
        final_frame = cv2.resize(cropped, (width, height), interpolation=cv2.INTER_LINEAR)

        # Clean minimal HUD / Outro card
        if t >= 33.2:
            cv2.putText(final_frame, "STICKMAN NEON DUEL v11", (int(width * 0.28), int(height * 0.20)),
                        cv2.FONT_HERSHEY_SIMPLEX, width / 1100.0, (255, 240, 0), 3, cv2.LINE_AA)
            cv2.putText(final_frame, "LIGHTNING EXECUTION & PARRY EDITION", (int(width * 0.30), int(height * 0.25)),
                        cv2.FONT_HERSHEY_SIMPLEX, width / 2000.0, (255, 255, 255), 2, cv2.LINE_AA)

        proc.stdin.write(final_frame.tobytes())

    proc.stdin.close()
    proc.wait()

    audio.save_wav(temp_wav)
    mux_cmd = [
        "ffmpeg", "-y", "-i", temp_vid, "-i", temp_wav,
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", out_path
    ]
    subprocess.run(mux_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for tmp in (temp_vid, temp_wav):
        if os.path.exists(tmp):
            os.remove(tmp)
    print(f"Export complete: {out_path}")


def main():
    parser = argparse.ArgumentParser(description="Export Stickman Neon Duel v11 MP4")
    parser.add_argument("--res", choices=["1080p", "4k"], default="1080p", help="Output resolution")
    parser.add_argument("--fps", type=int, default=60, help="Frames per second")
    parser.add_argument("--out", default="火柴人霓虹混战_v11_闪电处决弹反版.mp4", help="Output MP4 path")
    args = parser.parse_args()
    w, h = (3840, 2160) if args.res == "4k" else (1920, 1080)
    render_video(args.out, w, h, args.fps)


if __name__ == "__main__":
    main()
