#!/usr/bin/env python3
"""
Stickman Neon Duel v12 — 2-Minute Continuous Story-Driven Multi-Faction Melee
Full State-Machine AI (Walk, Jump, Block, Light -1HP, Heavy -2HP, Parry)
60fps 1080p/4K Renderer + Quarter-Res Bloom + Synthesized Stereo Audio
"""
import argparse
import math
import os
import subprocess
import wave
from dataclasses import dataclass, field
from typing import List, Tuple, Optional

import cv2
import numpy as np


# ---------------------------------------------------------------------------
# Color Palette (BGR) — Clean Cyber-Navy & High-Contrast Factions (No Purple)
# ---------------------------------------------------------------------------
BG_TOP = (20, 11, 7)
BG_BOT = (36, 22, 14)
FLOOR_LINE = (225, 195, 60)

HERO_CYAN = (255, 240, 0)       # Faction 0: Hero
PARRY_GOLD = (0, 215, 255)
PARRY_WHITE = (255, 255, 255)
LIGHTNING_GOLD = (120, 235, 255)

RED_SCOUT = (76, 46, 255)       # Faction 1: Syndicate
RED_ASSASSIN = (170, 220, 40)   # Emerald-teal assassin (visual variety, Faction 1)
BRUTE_LAVA = (29, 59, 255)
BRUTE_CORE = (60, 180, 255)

AMB_ARCHER = (26, 140, 255)     # Faction 2: Mercenary Guild
AMB_VANGUARD = (60, 200, 255)   # Gold-amber spear-shield vanguard

BOSS_CRIMSON = (60, 20, 255)    # Final Boss: Crimson Blade Master
BOSS_GOLD = (90, 210, 255)


@dataclass
class Spark:
    x: float
    y: float
    vx: float
    vy: float
    color: Tuple[int, int, int]
    life: float


@dataclass
class SlashLine:
    x1: float
    y1: float
    x2: float
    y2: float
    color: Tuple[int, int, int]
    life: float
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
    width: int = 3


@dataclass
class Arrow:
    x: float
    y: float
    vx: float
    vy: float
    faction: int
    dmg: int
    color: Tuple[int, int, int]
    active: bool = True


@dataclass
class FloatText:
    x: float
    y: float
    text: str
    color: Tuple[int, int, int]
    life: float


@dataclass
class Fighter:
    fid: str
    role: str           # hero, scout, assassin, archer, vanguard, brute, boss
    faction: int        # 0=hero, 1=syndicate, 2=mercenary, 3=boss
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    facing: int = 1
    hp: int = 2
    max_hp: int = 2
    scale: float = 1.0
    alive: bool = True
    on_ground: bool = True
    state: str = "walk"     # walk, jump, block, light_windup, light_active, heavy_windup, heavy_active, parry, hurt, dash
    state_t: float = 0.0
    state_dur: float = 0.0
    cd: float = 0.0
    hit_dealt: bool = False
    flash: float = 0.0
    walk_phase: float = 0.0
    scarf_pts: List[Tuple[float, float]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Procedural Audio Engine (44.1 kHz Stereo)
# ---------------------------------------------------------------------------
class AudioBuilder:
    def __init__(self, duration: float, sr: int = 44100):
        self.sr = sr
        self.n = int(duration * sr)
        self.buf = np.zeros((self.n, 2), dtype=np.float32)

    def add_cyber_beat(self, bpm: float = 140.0):
        step = 60.0 / bpm
        t = 0.0
        beat_idx = 0
        while t < self.n / self.sr - 0.25:
            idx = int(t * self.sr)
            dur = min(int(0.16 * self.sr), self.n - idx)
            tt = np.arange(dur) / self.sr
            freq = 92.0 * np.exp(-tt * 18.0) + 42.0
            env = np.exp(-tt * 14.0) * 0.18
            kick = np.sin(2 * np.pi * np.cumsum(freq) / self.sr) * env
            self.buf[idx:idx + dur, 0] += kick
            self.buf[idx:idx + dur, 1] += kick
            # Subtle bass arp every beat
            root = [55.0, 55.0, 65.4, 73.4][(beat_idx // 4) % 4]
            bass = np.sin(2 * np.pi * root * tt) * np.exp(-tt * 6.0) * 0.08
            self.buf[idx:idx + dur, 0] += bass
            self.buf[idx:idx + dur, 1] += bass
            # Off-beat hat
            h_idx = int((t + step * 0.5) * self.sr)
            h_dur = int(0.035 * self.sr)
            if h_idx + h_dur < self.n:
                htt = np.arange(h_dur) / self.sr
                noise = np.random.randn(h_dur) * np.exp(-htt * 70.0) * 0.04
                self.buf[h_idx:h_idx + h_dur, 0] += noise
                self.buf[h_idx:h_idx + h_dur, 1] += noise
            t += step
            beat_idx += 1

    def _add(self, t: float, sig: np.ndarray, pan: float = 0.0):
        idx = int(t * self.sr)
        if idx < 0 or idx >= self.n:
            return
        end = min(self.n, idx + len(sig))
        s = sig[:end - idx]
        l_g = math.sqrt(0.5 * (1.0 - pan))
        r_g = math.sqrt(0.5 * (1.0 + pan))
        self.buf[idx:end, 0] += s * l_g
        self.buf[idx:end, 1] += s * r_g

    def add_parry(self, t: float):
        tt = np.arange(int(0.32 * self.sr)) / self.sr
        sig = (
            np.sin(2 * np.pi * 1520 * tt) * np.exp(-tt * 14.0) * 0.38
            + np.sin(2 * np.pi * 3040 * tt) * np.exp(-tt * 20.0) * 0.24
            + np.random.randn(len(tt)) * np.exp(-tt * 85.0) * 0.20
        )
        self._add(t, sig)

    def add_block(self, t: float):
        tt = np.arange(int(0.14 * self.sr)) / self.sr
        sig = np.sin(2 * np.pi * 620 * tt) * np.exp(-tt * 28.0) * 0.25 + np.random.randn(len(tt)) * np.exp(-tt * 60.0) * 0.14
        self._add(t, sig)

    def add_light_hit(self, t: float):
        tt = np.arange(int(0.16 * self.sr)) / self.sr
        sig = np.sin(2 * np.pi * (950 * np.exp(-tt * 16.0) + 160) * tt) * np.exp(-tt * 22.0) * 0.26
        self._add(t, sig)

    def add_heavy_hit(self, t: float):
        tt = np.arange(int(0.36 * self.sr)) / self.sr
        boom = np.sin(2 * np.pi * (135 * np.exp(-tt * 10.0) + 38) * tt) * np.exp(-tt * 8.0) * 0.50
        crunch = np.random.randn(len(tt)) * np.exp(-tt * 24.0) * 0.24
        self._add(t, boom + crunch)

    def add_bow(self, t: float):
        tt = np.arange(int(0.14 * self.sr)) / self.sr
        sig = np.sin(2 * np.pi * (440 + 160 * np.exp(-tt * 22.0)) * tt) * np.exp(-tt * 24.0) * 0.20
        self._add(t, sig)

    def save_wav(self, path: str):
        clipped = np.clip(self.buf, -0.95, 0.95)
        pcm = (clipped * 32767.0).astype(np.int16)
        with wave.open(path, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(self.sr)
            wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Articulated Stickman & Weapon Drawing
# ---------------------------------------------------------------------------
def compute_joints(f: Fighter) -> dict:
    s = f.scale
    cx, cy = f.x, f.y
    d = f.facing
    st = f.state
    u = min(1.0, f.state_t / max(0.05, f.state_dur)) if f.state_dur > 0 else 0.0

    lean = 8 * d * s
    hip_y = cy - 66 * s
    sh_y = cy - 120 * s
    head_y = cy - 145 * s

    if not f.on_ground or st == "jump":
        lean = 18 * d * s
        hip_y = cy - 60 * s
        sh_y = cy - 110 * s
        head_y = cy - 134 * s
        l_knee = (cx - 18 * d * s, hip_y + 18 * s)
        l_foot = (cx - 28 * d * s, hip_y + 38 * s)
        r_knee = (cx + 22 * d * s, hip_y + 14 * s)
        r_foot = (cx + 18 * d * s, hip_y + 36 * s)
    elif st == "walk" and abs(f.vx) > 25:
        stride = math.sin(f.walk_phase) * 26 * s
        lift_l = max(0.0, math.cos(f.walk_phase)) * 12 * s
        lift_r = max(0.0, -math.cos(f.walk_phase)) * 12 * s
        l_foot = (cx - stride, cy - lift_l)
        r_foot = (cx + stride, cy - lift_r)
        l_knee = (cx - stride * 0.45 + 6 * d * s, cy - 33 * s - lift_l * 0.5)
        r_knee = (cx + stride * 0.45 + 6 * d * s, cy - 33 * s - lift_r * 0.5)
        lean = 14 * d * s
    else:
        l_knee = (cx - 18 * d * s, cy - 33 * s)
        r_knee = (cx + 22 * d * s, cy - 33 * s)
        l_foot = (cx - 25 * d * s, cy)
        r_foot = (cx + 27 * d * s, cy)

    l_elbow = (cx - 12 * d * s, sh_y + 20 * s)
    l_hand = (cx + 12 * d * s, sh_y + 16 * s)
    r_elbow = (cx + 24 * d * s, sh_y + 14 * s)
    r_hand = (cx + 46 * d * s, sh_y + 6 * s)

    if st == "block" or st == "parry":
        lean = -8 * d * s
        r_elbow = (cx + 22 * d * s, sh_y - 2 * s)
        r_hand = (cx + 38 * d * s, sh_y - 22 * s)
        l_elbow = (cx + 18 * d * s, sh_y + 8 * s)
        l_hand = (cx + 34 * d * s, sh_y - 6 * s)
    elif st in ("light_windup", "heavy_windup"):
        lean = (-16 if st == "heavy_windup" else -8) * d * s
        if f.role == "archer":
            l_elbow = (cx + 26 * d * s, sh_y + 2 * s)
            l_hand = (cx + 52 * d * s, sh_y)
            r_elbow = (cx - 18 * d * s, sh_y - 4 * s)
            r_hand = (cx + (24 - 22 * u) * d * s, sh_y)
        else:
            r_elbow = (cx - 16 * d * s, sh_y - 24 * s)
            r_hand = (cx - 32 * d * s, sh_y - 40 * s)
            l_elbow = (cx - 6 * d * s, sh_y - 16 * s)
            l_hand = (cx - 20 * d * s, sh_y - 30 * s)
    elif st in ("light_active", "heavy_active"):
        lean = (28 if st == "heavy_active" else 20) * d * s
        ang = -1.2 + 2.4 * u
        r_elbow = (cx + lean + math.cos(ang) * 26 * d * s, sh_y + math.sin(ang) * 26 * s)
        r_hand = (cx + lean + math.cos(ang) * 52 * d * s, sh_y + math.sin(ang) * 52 * s)
        if f.role == "brute":
            l_elbow = (cx + lean + math.cos(ang) * 20 * d * s, sh_y + math.sin(ang) * 20 * s)
            l_hand = (cx + lean + math.cos(ang) * 42 * d * s, sh_y + math.sin(ang) * 42 * s)
    elif st == "dash":
        lean = 32 * d * s
        r_elbow = (cx - 10 * d * s, sh_y + 12 * s)
        r_hand = (cx - 34 * d * s, sh_y + 18 * s)

    return {
        "head": (cx + lean * 1.15, head_y),
        "sh": (cx + lean, sh_y),
        "hip": (cx, hip_y),
        "l_knee": l_knee, "l_foot": l_foot,
        "r_knee": r_knee, "r_foot": r_foot,
        "l_elbow": l_elbow, "l_hand": l_hand,
        "r_elbow": r_elbow, "r_hand": r_hand,
        "scale": s, "facing": d, "u": u,
    }


def draw_neon_line(img, p1, p2, col, thick):
    a, b = (int(p1[0]), int(p1[1])), (int(p2[0]), int(p2[1]))
    cv2.line(img, a, b, col, thick, cv2.LINE_AA)
    cv2.line(img, a, b, (255, 255, 255), max(1, thick // 3), cv2.LINE_AA)


def role_color(role: str) -> Tuple[int, int, int]:
    return {
        "hero": HERO_CYAN,
        "scout": RED_SCOUT,
        "assassin": RED_ASSASSIN,
        "archer": AMB_ARCHER,
        "vanguard": AMB_VANGUARD,
        "brute": BRUTE_LAVA,
        "boss": BOSS_CRIMSON,
    }[role]


def draw_weapon(img, f: Fighter, j: dict, cam_x: float):
    s = j["scale"]
    d = j["facing"]
    col = role_color(f.role)
    # Shift all coords by -cam_x
    def sx(pt):
        return (pt[0] - cam_x, pt[1])

    hx, hy = sx(j["r_hand"])
    lhx, lhy = sx(j["l_hand"])

    if f.role in ("hero", "scout", "assassin", "boss"):
        if f.state == "dash":
            ang = math.radians(165 if d == 1 else 15)
        elif f.state in ("block", "parry"):
            ang = math.radians(-68 if d == 1 else -112)
        elif f.state in ("light_windup", "heavy_windup"):
            ang = math.radians(-145 if d == 1 else -35)
        elif f.state in ("light_active", "heavy_active"):
            ang = (-1.1 + 2.3 * j["u"]) if d == 1 else (math.pi + 1.1 - 2.3 * j["u"])
        else:
            ang = math.radians(-25 if d == 1 else 205)

        blen = (94 if f.role in ("hero", "boss") else 78) * s
        tip = (hx + math.cos(ang) * blen, hy + math.sin(ang) * blen)
        wcol = PARRY_GOLD if f.state == "heavy_windup" else col
        draw_neon_line(img, (hx, hy), tip, wcol, max(2, int(4 * s)))

        if f.role in ("assassin", "boss"):
            lang = math.radians(-150 if d == 1 else -30)
            ltip = (lhx + math.cos(lang) * 62 * s, lhy + math.sin(lang) * 62 * s)
            draw_neon_line(img, (lhx, lhy), ltip, BOSS_GOLD if f.role == "boss" else col, max(2, int(3 * s)))

    elif f.role == "archer":
        gx, gy = lhx, lhy
        bow_h = 44 * s
        up = np.array([[gx, gy - 8 * s], [gx + 8 * d * s, gy - 22 * s], [gx - 4 * d * s, gy - 36 * s], [gx - 12 * d * s, gy - bow_h]], dtype=np.int32)
        lo = np.array([[gx, gy + 8 * s], [gx + 8 * d * s, gy + 22 * s], [gx - 4 * d * s, gy + 36 * s], [gx - 12 * d * s, gy + bow_h]], dtype=np.int32)
        cv2.line(img, (int(gx), int(gy - 9 * s)), (int(gx), int(gy + 9 * s)), (220, 230, 255), max(2, int(4 * s)), cv2.LINE_AA)
        cv2.polylines(img, [up], False, col, max(2, int(3.5 * s)), cv2.LINE_AA)
        cv2.polylines(img, [lo], False, col, max(2, int(3.5 * s)), cv2.LINE_AA)
        dp = (int(hx), int(hy))
        cv2.line(img, tuple(up[-1]), dp, (255, 240, 200), 1, cv2.LINE_AA)
        cv2.line(img, dp, tuple(lo[-1]), (255, 240, 200), 1, cv2.LINE_AA)
        if f.state in ("light_windup", "heavy_windup"):
            atip = (int(gx + 22 * d * s), int(gy))
            acol = PARRY_GOLD if f.state == "heavy_windup" else col
            cv2.line(img, dp, atip, (255, 255, 255), 2, cv2.LINE_AA)
            cv2.circle(img, atip, 4, acol, -1)

    elif f.role == "vanguard":
        # Energy Shield on l_hand + Long Spear on r_hand
        ang = math.radians(-10 if d == 1 else 190) if f.state not in ("heavy_windup",) else math.radians(-140 if d == 1 else -40)
        tip = (hx + math.cos(ang) * 112 * s, hy + math.sin(ang) * 112 * s)
        tail = (hx - math.cos(ang) * 32 * s, hy - math.sin(ang) * 32 * s)
        draw_neon_line(img, tail, tip, PARRY_GOLD if f.state == "heavy_windup" else col, max(2, int(4 * s)))
        # Shield arc
        sh_x = int(lhx + 12 * d * s)
        cv2.line(img, (sh_x, int(lhy - 28 * s)), (sh_x, int(lhy + 28 * s)), col, max(4, int(6 * s)), cv2.LINE_AA)
        cv2.line(img, (sh_x, int(lhy - 26 * s)), (sh_x, int(lhy + 26 * s)), (255, 255, 255), 2, cv2.LINE_AA)

    elif f.role == "brute":
        if f.state == "heavy_windup":
            ang = math.radians(-135 if d == 1 else -45)
        elif f.state in ("heavy_active", "light_active"):
            ang = math.radians(30 if d == 1 else 150)
        elif f.state == "block":
            ang = math.radians(-85 if d == 1 else -95)
        else:
            ang = math.radians(-55 if d == 1 else -125)
        head_c = (hx + math.cos(ang) * 110 * s, hy + math.sin(ang) * 110 * s)
        cv2.line(img, (int(lhx), int(lhy)), (int(head_c[0]), int(head_c[1])), (185, 195, 215), max(3, int(5 * s)), cv2.LINE_AA)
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
        cv2.polylines(img, [poly], True, PARRY_GOLD if f.state == "heavy_windup" else BRUTE_LAVA, max(2, int(3.5 * s)), cv2.LINE_AA)
        cv2.circle(img, (int(head_c[0]), int(head_c[1])), int(7 * s), BRUTE_CORE, -1, cv2.LINE_AA)


def draw_hp_pips(img, f: Fighter, head_pt: Tuple[float, float], cam_x: float):
    hx = int(head_pt[0] - cam_x)
    hy = int(head_pt[1] - 34 * f.scale)
    n = f.max_hp
    gap = 16 if n >= 5 else 19
    w = 11 if n >= 5 else 13
    start_x = hx - ((n - 1) * gap) // 2
    col = role_color(f.role)
    for i in range(n):
        cx = start_x + i * gap
        pts = np.array([[cx, hy - w // 2], [cx + w // 2, hy], [cx, hy + w // 2], [cx - w // 2, hy]], dtype=np.int32)
        if i < f.hp:
            cv2.fillPoly(img, [pts], col)
            cv2.polylines(img, [pts], True, (255, 255, 255), 1, cv2.LINE_AA)
        else:
            cv2.polylines(img, [pts], True, (80, 88, 105), 1, cv2.LINE_AA)


def draw_stickman(img, f: Fighter, j: dict, cam_x: float, draw_ui: bool = True):
    s = j["scale"]
    thick = max(3, int(6 * s))
    col = (255, 255, 255) if f.flash > 0 else role_color(f.role)

    def sx(pt):
        return (pt[0] - cam_x, pt[1])

    if f.role in ("hero", "boss") and len(f.scarf_pts) >= 2:
        pts = np.array([[int(px - cam_x), int(py)] for px, py in f.scarf_pts], dtype=np.int32)
        cv2.polylines(img, [pts], False, col, max(3, int(5 * s)), cv2.LINE_AA)

    for a, b in [
        ("hip", "l_knee"), ("l_knee", "l_foot"),
        ("hip", "r_knee"), ("r_knee", "r_foot"),
        ("hip", "sh"),
        ("sh", "l_elbow"), ("l_elbow", "l_hand"),
        ("sh", "r_elbow"), ("r_elbow", "r_hand"),
    ]:
        draw_neon_line(img, sx(j[a]), sx(j[b]), col, thick)

    hx, hy = int(j["head"][0] - cam_x), int(j["head"][1])
    hr = int(15 * s)
    cv2.circle(img, (hx, hy), hr, col, -1, cv2.LINE_AA)
    cv2.circle(img, (hx, hy), hr, (255, 255, 255), max(1, int(2 * s)), cv2.LINE_AA)

    draw_weapon(img, f, j, cam_x)
    if draw_ui:
        draw_hp_pips(img, f, j["head"], cam_x)


def make_bolt_pts(p1, p2, jitter=22, segs=6, rng=None):
    if rng is None:
        rng = np.random.default_rng()
    pts = []
    for i in range(segs + 1):
        u = i / segs
        x = p1[0] + (p2[0] - p1[0]) * u + (float(rng.uniform(-jitter, jitter)) if 0 < i < segs else 0.0)
        y = p1[1] + (p2[1] - p1[1]) * u + (float(rng.uniform(-jitter, jitter)) if 0 < i < segs else 0.0)
        pts.append((int(x), int(y)))
    return pts


# ---------------------------------------------------------------------------
# Continuous 120s Simulation & Renderer
# ---------------------------------------------------------------------------
def render_video(out_path: str, width: int = 1920, height: int = 1080, fps: int = 60):
    duration = 120.0
    total_frames = int(duration * fps)
    rng = np.random.default_rng(12)

    VW, VH = 1920, 1080
    WORLD_W = 4800
    GROUND_Y = 840.0

    # Platforms across the 4800px cyber-city
    PLATFORMS = [
        (520, 760, 630),
        (1100, 1360, 610),
        (1720, 2060, 620),
        (2320, 2660, 590),
        (2920, 3260, 620),
        (3620, 3920, 610),
    ]

    # Pre-render 4800px parallax-ready background (zero purple!)
    sky = np.zeros((VH, VW, 3), dtype=np.uint8)
    for y in range(VH):
        a = y / VH
        sky[y, :] = [int(BG_TOP[c] * (1 - a) + BG_BOT[c] * a) for c in range(3)]
    cv2.circle(sky, (960, 260), 140, (56, 40, 22), -1, cv2.LINE_AA)
    cv2.circle(sky, (960, 260), 142, (110, 88, 45), 2, cv2.LINE_AA)

    city_layer = np.zeros((VH, WORLD_W, 3), dtype=np.uint8)
    bx = 0
    while bx < WORLD_W:
        bw = int(rng.integers(60, 140))
        bh = int(rng.integers(150, 440))
        cv2.rectangle(city_layer, (bx, int(GROUND_Y) - bh), (bx + bw - 5, int(GROUND_Y)), (30, 19, 12), -1)
        for wy in range(int(GROUND_Y) - bh + 24, int(GROUND_Y) - 24, 30):
            if rng.random() < 0.4:
                cv2.line(city_layer, (bx + 12, wy), (bx + bw - 18, wy), (85, 65, 28), 2)
        bx += bw

    audio = AudioBuilder(duration)
    audio.add_cyber_beat(140.0)

    # Hero (6 HP)
    hero = Fighter("hero", "hero", 0, 260.0, GROUND_Y, facing=1, hp=6, max_hp=6, scale=1.02)
    hero.scarf_pts = [(hero.x, hero.y - 120)] * 6

    # Continuous Wave Spawner (Triggers seamlessly as Hero advances or time progresses)
    def mk_wave(idx, hx):
        cx = max(500.0, min(WORLD_W - 600.0, hx))
        if idx == 0:
            return [
                Fighter("s1", "scout", 1, cx + 480, GROUND_Y, -1, 2, 2),
                Fighter("s2", "scout", 1, cx + 680, GROUND_Y, -1, 2, 2),
                Fighter("a1", "archer", 2, 640, 630, 1, 2, 2),
            ]
        elif idx == 1:
            return [
                Fighter("s3", "scout", 1, cx + 420, GROUND_Y, -1, 2, 2),
                Fighter("as1", "assassin", 1, cx - 380, GROUND_Y, 1, 3, 3),
                Fighter("a2", "archer", 2, cx + 520, GROUND_Y, -1, 2, 2),
            ]
        elif idx == 2:
            return [
                Fighter("v1", "vanguard", 2, cx + 380, GROUND_Y, -1, 4, 4, scale=1.06),
                Fighter("a3", "archer", 2, cx - 320, GROUND_Y, 1, 3, 3),
                Fighter("s4", "scout", 1, cx + 540, GROUND_Y, -1, 2, 2),
                Fighter("as2", "assassin", 1, cx + 660, GROUND_Y, -1, 3, 3),
                Fighter("b1", "brute", 1, cx + 760, GROUND_Y, -1, 5, 5, scale=1.22),
            ]
        elif idx == 3:
            return [
                Fighter("v2", "vanguard", 2, cx - 350, GROUND_Y, 1, 4, 4, scale=1.06),
                Fighter("a4", "archer", 2, cx + 420, GROUND_Y, -1, 3, 3),
                Fighter("b2", "brute", 1, cx + 560, GROUND_Y, -1, 5, 5, scale=1.22),
                Fighter("as3", "assassin", 1, cx - 480, GROUND_Y, 1, 3, 3),
            ]
        elif idx == 4:
            return [
                Fighter("b3", "brute", 1, cx + 460, GROUND_Y, -1, 5, 5, scale=1.24),
                Fighter("b4", "brute", 1, cx - 440, GROUND_Y, 1, 5, 5, scale=1.22),
                Fighter("v3", "vanguard", 2, cx + 620, GROUND_Y, -1, 4, 4, scale=1.06),
                Fighter("as4", "assassin", 1, cx + 320, GROUND_Y, -1, 3, 3),
            ]
        elif idx == 5:
            return [
                Fighter("b5", "brute", 1, cx + 480, GROUND_Y, -1, 6, 6, scale=1.24),
                Fighter("v4", "vanguard", 2, cx - 380, GROUND_Y, 1, 5, 5, scale=1.08),
                Fighter("a5", "archer", 2, cx + 620, GROUND_Y, -1, 3, 3),
                Fighter("as5", "assassin", 1, cx - 520, GROUND_Y, 1, 3, 3),
            ]
        else:
            return [
                Fighter("g_boss1", "scout", 1, cx - 340, GROUND_Y, 1, 3, 3),
                Fighter("g_boss2", "vanguard", 2, cx + 360, GROUND_Y, -1, 4, 4, scale=1.06),
                Fighter("boss", "boss", 3, cx + 520, GROUND_Y, -1, 6, 6, scale=1.12),
            ]
    wave_idx = 0
    next_wave_t = 0.4
    boss_spawned = False
    waves_spawned = set()

    fighters: List[Fighter] = [hero]
    sparks: List[Spark] = []
    slashes: List[SlashLine] = []
    rings: List[ShockRing] = []
    bolts: List[LightningBolt] = []
    arrows: List[Arrow] = []
    floats: List[FloatText] = []

    hitstop = 0
    shake = 0.0
    flash = 0.0
    cam_x = 0.0

    def spawn_sparks(x, y, col, n=18, spd=450.0):
        for _ in range(n):
            a = float(rng.uniform(0, 2 * math.pi))
            v = float(rng.uniform(spd * 0.35, spd))
            sparks.append(Spark(x, y, math.cos(a) * v, math.sin(a) * v - 80, col, 0.32))

    def apply_hit(attacker: Fighter, target: Fighter, dmg: int, is_heavy: bool, t_sec: float):
        nonlocal hitstop, shake, flash
        # Check Parry / Block
        if target.state == "parry" or (target.role == "hero" and target.cd <= 0.15 and rng.random() < 0.36):
            target.state = "parry"
            target.state_t = 0.0
            target.state_dur = 0.28
            px, py = (attacker.x + target.x) * 0.5, target.y - 95 * target.scale
            rings.append(ShockRing(px, py, 14, 145, PARRY_GOLD, 0.25, 0.25, is_parry=True))
            spawn_sparks(px, py, PARRY_GOLD, 22, 620.0)
            floats.append(FloatText(target.x, target.y - 175, "PARRY!", PARRY_GOLD, 0.55))
            hitstop = 3
            shake = 12.0
            audio.add_parry(t_sec)
            # Counter-damage on parry!
            attacker.hp = max(0, attacker.hp - 1)
            attacker.flash = 0.12
            attacker.state = "hurt"
            attacker.state_t = 0.0
            attacker.state_dur = 0.28
            attacker.vx = -280 * attacker.facing
            if attacker.hp <= 0:
                attacker.alive = False
                spawn_sparks(attacker.x, attacker.y - 80, role_color(attacker.role), 34, 650.0)
            return

        if target.state == "block" and not is_heavy:
            px, py = (attacker.x + target.x) * 0.5, target.y - 95 * target.scale
            rings.append(ShockRing(px, py, 10, 85, (200, 220, 255), 0.18, 0.18))
            spawn_sparks(px, py, (220, 235, 255), 12, 360.0)
            floats.append(FloatText(target.x, target.y - 170, "BLOCK", (220, 230, 255), 0.45))
            audio.add_block(t_sec)
            return

        # Hit connects!
        target.hp = max(1 if target.role == "hero" else 0, target.hp - dmg)
        target.flash = 0.12
        target.state = "hurt"
        target.state_t = 0.0
        target.state_dur = 0.22 if not is_heavy else 0.34
        target.vx = attacker.facing * (380 if is_heavy else 200)
        tx, ty = target.x, target.y - 85 * target.scale
        slashes.append(SlashLine(tx - 110, ty - 70, tx + 110, ty + 70, role_color(attacker.role), 0.20, 7 if is_heavy else 4))
        spawn_sparks(tx, ty, role_color(attacker.role), 24 if is_heavy else 14, 580.0 if is_heavy else 400.0)
        floats.append(FloatText(tx, ty - 85, f"-{dmg}", PARRY_GOLD if is_heavy else (255, 255, 255), 0.6))

        if is_heavy:
            hitstop = 4
            shake = 15.0
            flash = 0.45
            rings.append(ShockRing(tx, ty, 12, 135, PARRY_GOLD, 0.24, 0.24))
            audio.add_heavy_hit(t_sec)
        else:
            hitstop = 2 if attacker.role == "hero" else 0
            shake = 6.0
            audio.add_light_hit(t_sec)

        if target.hp <= 0:
            target.alive = False
            spawn_sparks(tx, ty, role_color(target.role), 36, 680.0)
            if attacker.role == "hero" and target.role != "hero":
                # Hero regains 1 HP on kill (up to 6) to sustain 2-min gauntlet!
                hero.hp = min(hero.max_hp, hero.hp + 1)
                bolts.append(LightningBolt(make_bolt_pts((hero.x, hero.y - 80), (tx, ty), 28, 7, rng), HERO_CYAN, 0.22, 4))

    dt = 1.0 / fps
    temp_vid = os.path.join(os.path.dirname(out_path) or ".", "_temp_v12.mp4")
    temp_wav = os.path.join(os.path.dirname(out_path) or ".", "_temp_v12.wav")

    ff_cmd = [
        "ffmpeg", "-y", "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{width}x{height}", "-pix_fmt", "bgr24", "-r", str(fps),
        "-i", "-", "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-pix_fmt", "yuv420p", temp_vid
    ]
    proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    for fidx in range(total_frames):
        t = fidx / fps

        # Dynamic continuous wave director: never leave >1.5s of empty walking!
        live_enemies = [f for f in fighters if f.alive and f.faction != 0]
        if t >= next_wave_t and len(live_enemies) <= 1 and t < 112.0:
            if t >= 94.0 and not boss_spawned:
                boss_spawned = True
                w_list = mk_wave(6, hero.x)
            else:
                w_list = mk_wave(wave_idx % 6, hero.x)
                wave_idx += 1
            for nf in w_list:
                nf.fid = f"{nf.fid}_{wave_idx}"
                if nf.role == "boss":
                    nf.scarf_pts = [(nf.x, nf.y - 120)] * 6
                fighters.append(nf)
            next_wave_t = t + 3.0

        if hitstop > 0:
            hitstop -= 1
        else:
            # --- Update All Fighters (Real State-Machine AI) ---
            live_fighters = [f for f in fighters if f.alive]
            for f in live_fighters:
                f.state_t += dt
                if f.cd > 0:
                    f.cd -= dt
                if f.flash > 0:
                    f.flash = max(0.0, f.flash - dt)

                # Pick nearest opposing target (Multi-faction: everyone fights other factions!)
                enemies = [o for o in live_fighters if o.faction != f.faction]
                if not enemies:
                    # Hero advances rightward through the story!
                    if f.role == "hero" and f.x < 4050 and t < 114.0:
                        f.state = "walk"
                        f.facing = 1
                        f.vx = 290.0
                    else:
                        f.state = "idle"
                        f.vx *= 0.8
                else:
                    tgt = min(enemies, key=lambda o: abs(o.x - f.x) + abs(o.y - f.y) * 0.5)
                    dx = tgt.x - f.x
                    dy = tgt.y - f.y
                    dist = abs(dx)

                    if f.state in ("hurt", "parry", "block"):
                        f.vx *= 0.85
                        if f.state_t >= f.state_dur:
                            f.state = "walk"
                            f.state_t = 0.0
                    elif f.state in ("light_windup", "heavy_windup"):
                        f.vx *= 0.7
                        if f.state_t >= f.state_dur:
                            is_h = (f.state == "heavy_windup")
                            if f.role == "archer":
                                ang = math.atan2(dy - 20, dx)
                                spd = 1050.0 if is_h else 820.0
                                arrows.append(Arrow(f.x + 48 * f.facing, f.y - 118, math.cos(ang) * spd, math.sin(ang) * spd,
                                                    f.faction, 2 if is_h else 1, PARRY_GOLD if is_h else AMB_ARCHER))
                                audio.add_bow(t)
                                f.state = "walk"
                                f.cd = 1.4
                            else:
                                f.state = "heavy_active" if is_h else "light_active"
                                f.state_dur = 0.22 if is_h else 0.16
                                f.state_t = 0.0
                                f.hit_dealt = False
                                f.vx = f.facing * (360 if is_h else 210)
                    elif f.state in ("light_active", "heavy_active"):
                        is_h = (f.state == "heavy_active")
                        rng_reach = (155 if f.role == "brute" else 125) * f.scale
                        if not f.hit_dealt and dist < rng_reach and abs(dy) < 120:
                            f.hit_dealt = True
                            apply_hit(f, tgt, 2 if is_h else 1, is_h, t)
                        if f.state_t >= f.state_dur:
                            f.state = "walk"
                            f.cd = 0.55 if f.role in ("hero", "boss") else 0.95
                    else:
                        f.facing = 1 if dx >= 0 else -1
                        # Reactive block if enemy is winding up nearby
                        if tgt.state in ("light_windup", "heavy_windup") and dist < 175 and f.cd <= 0 and rng.random() < (0.45 if f.role != "hero" else 0.65):
                            f.state = "block"
                            f.state_t = 0.0
                            f.state_dur = 0.35
                        # Jump onto platform or jump-slash!
                        elif f.on_ground and ((dy < -110 and dist < 240) or (rng.random() < 0.008 and dist < 340)):
                            f.vy = -760.0
                            f.on_ground = False
                            f.state = "jump"
                            f.vx = f.facing * 260.0
                        # Hero Lightning Dash when closing big gap
                        elif f.role == "hero" and dist > 260 and f.cd <= 0 and rng.random() < 0.06:
                            nx = tgt.x - f.facing * 95
                            bolts.append(LightningBolt(make_bolt_pts((f.x, f.y - 80), (nx, tgt.y - 80), 28, 7, rng), HERO_CYAN, 0.22, 4))
                            f.x = nx
                            f.state = "heavy_windup"
                            f.state_dur = 0.18
                            f.state_t = 0.0
                        # Attack range
                        elif f.role == "archer" and 180 < dist < 640 and f.cd <= 0:
                            is_h = rng.random() < 0.35
                            f.state = "heavy_windup" if is_h else "light_windup"
                            f.state_dur = 0.55 if is_h else 0.38
                            f.state_t = 0.0
                        elif f.role != "archer" and dist < 128 * f.scale and f.cd <= 0:
                            is_h = rng.random() < (0.42 if f.role in ("brute", "boss", "hero") else 0.28)
                            f.state = "heavy_windup" if is_h else "light_windup"
                            f.state_dur = (0.36 if f.role == "hero" else 0.48) if is_h else 0.18
                            f.state_t = 0.0
                        else:
                            spd = 310.0 if f.role == "hero" else (270.0 if f.role in ("assassin", "boss") else (175.0 if f.role == "brute" else 220.0))
                            if f.role == "archer" and dist < 190:
                                f.vx = -f.facing * spd * 0.9
                            else:
                                f.vx = f.facing * spd
                            f.state = "walk"

                # Physics & Platform Collisions
                prev_y = f.y
                f.x = max(80.0, min(WORLD_W - 80.0, f.x + f.vx * dt))
                f.vy += 1850.0 * dt
                f.y += f.vy * dt
                f.walk_phase += abs(f.vx) * dt * 0.045

                landed = False
                if f.vy >= 0:
                    for px1, px2, py in PLATFORMS:
                        if px1 <= f.x <= px2 and prev_y <= py + 6 and f.y >= py:
                            f.y = py
                            f.vy = 0.0
                            landed = True
                            break
                if f.y >= GROUND_Y:
                    f.y = GROUND_Y
                    f.vy = 0.0
                    landed = True
                f.on_ground = landed
                if landed and f.state == "jump":
                    f.state = "walk"

                # Scarf update
                if f.scarf_pts:
                    f.scarf_pts[0] = (f.x - 4 * f.facing, f.y - 122 * f.scale)
                    for i in range(1, len(f.scarf_pts)):
                        px, py = f.scarf_pts[i]
                        tx, ty = f.scarf_pts[i - 1]
                        tx -= 16 * f.facing
                        ty += math.sin(t * 14.0 + i) * 3.0
                        f.scarf_pts[i] = (px + (tx - px) * 0.42, py + (ty - py) * 0.42)

            # Continuous Hero Lightning Aura
            if fidx % 4 == 0 and hero.alive:
                pb = (hero.x + rng.uniform(-22, 22), hero.y - rng.uniform(30, 145))
                pe = (pb[0] + rng.uniform(-50, 50), pb[1] + rng.uniform(-50, 50))
                bolts.append(LightningBolt(make_bolt_pts(pb, pe, 12, 4, rng), LIGHTNING_GOLD if t > 60 else HERO_CYAN, 0.14, 2))

            # Update Arrows
            for ar in arrows:
                if not ar.active:
                    continue
                ar.x += ar.vx * dt
                ar.y += ar.vy * dt
                ar.vy += 120.0 * dt
                if ar.y > GROUND_Y or ar.x < 0 or ar.x > WORLD_W:
                    ar.active = False
                    continue
                for f in live_fighters:
                    if f.faction != ar.faction and abs(f.x - ar.x) < 34 and (f.y - 150) < ar.y < f.y:
                        if f.role == "hero" or f.state == "block":
                            ar.vx = -ar.vx * 1.2
                            ar.faction = f.faction
                            ar.color = HERO_CYAN
                            rings.append(ShockRing(ar.x, ar.y, 10, 90, PARRY_GOLD, 0.20, 0.20, is_parry=True))
                            audio.add_parry(t)
                        else:
                            ar.active = False
                            apply_hit(Fighter("arr", "archer", ar.faction, ar.x, ar.y, 1 if ar.vx > 0 else -1), f, ar.dmg, ar.dmg >= 2, t)
                        break
            arrows = [a for a in arrows if a.active]

            # Decay VFX
            sparks = [s for s in sparks if s.life > dt]
            for s in sparks:
                s.x += s.vx * dt
                s.y += s.vy * dt
                s.vy += 920.0 * dt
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
            floats = [fl for fl in floats if fl.life > dt]
            for fl in floats:
                fl.y -= 45.0 * dt
                fl.life -= dt

            shake *= 0.82
            flash *= 0.85

            # Smooth Camera Tracking
            target_cam = max(0.0, min(WORLD_W - VW, hero.x - VW * 0.42))
            cam_x += (target_cam - cam_x) * 0.08

        # --- Render Frame ---
        sx_off = float(rng.uniform(-shake, shake))
        sy_off = float(rng.uniform(-shake, shake))
        cx_int = int(max(0, min(WORLD_W - VW, cam_x + sx_off)))

        frame = sky.copy()
        # Parallax city slice
        frame = cv2.addWeighted(frame, 1.0, city_layer[:, cx_int:cx_int + VW], 0.9, 0)
        # Floor & grid
        cv2.rectangle(frame, (0, int(GROUND_Y)), (VW, VH), (16, 11, 8), -1)
        cv2.line(frame, (0, int(GROUND_Y)), (VW, int(GROUND_Y)), FLOOR_LINE, 3, cv2.LINE_AA)
        for gx in range(-(cx_int % 140), VW + 140, 140):
            cv2.line(frame, (gx, int(GROUND_Y)), (960 + (gx - 960) * 2, VH), (45, 34, 18), 1, cv2.LINE_AA)

        # Platforms
        for px1, px2, py in PLATFORMS:
            if px2 >= cx_int and px1 <= cx_int + VW:
                x1, x2 = int(px1 - cx_int), int(px2 - cx_int)
                cv2.rectangle(frame, (x1, py), (x2, py + 12), (38, 30, 20), -1)
                cv2.line(frame, (x1, py), (x2, py), FLOOR_LINE, 3, cv2.LINE_AA)

        glow = np.zeros_like(frame)

        for f in fighters:
            if f.alive and (cx_int - 180) <= f.x <= (cx_int + VW + 180):
                j = compute_joints(f)
                draw_stickman(frame, f, j, cx_int, draw_ui=True)
                draw_stickman(glow, f, j, cx_int, draw_ui=False)

        for ar in arrows:
            ax, ay = int(ar.x - cx_int), int(ar.y)
            ang = math.atan2(ar.vy, ar.vx)
            tail = (int(ax - math.cos(ang) * 38), int(ay - math.sin(ang) * 38))
            cv2.line(frame, tail, (ax, ay), (255, 255, 255), 3, cv2.LINE_AA)
            cv2.line(glow, tail, (ax, ay), ar.color, 4, cv2.LINE_AA)

        for b in bolts:
            pts = np.array([[p[0] - cx_int, p[1]] for p in b.pts], dtype=np.int32)
            cv2.polylines(glow, [pts], False, b.color, b.width + 2, cv2.LINE_AA)
            cv2.polylines(frame, [pts], False, (255, 255, 255), max(1, b.width - 1), cv2.LINE_AA)

        for sl in slashes:
            p1, p2 = (int(sl.x1 - cx_int), int(sl.y1)), (int(sl.x2 - cx_int), int(sl.y2))
            cv2.line(glow, p1, p2, sl.color, sl.width + 4, cv2.LINE_AA)
            cv2.line(frame, p1, p2, (255, 255, 255), sl.width, cv2.LINE_AA)

        for r in rings:
            rx, ry = int(r.x - cx_int), int(r.y)
            th = max(2, int(5 * (r.life / r.max_life)))
            cv2.circle(glow, (rx, ry), int(r.r), r.color, th + 2, cv2.LINE_AA)
            cv2.circle(frame, (rx, ry), int(r.r), (255, 255, 255), max(1, th - 1), cv2.LINE_AA)
            if r.is_parry:
                rad = int(r.r * 1.15)
                cv2.line(frame, (rx - rad, ry), (rx + rad, ry), PARRY_WHITE, 2, cv2.LINE_AA)
                cv2.line(frame, (rx, ry - rad), (rx, ry + rad), PARRY_WHITE, 2, cv2.LINE_AA)

        for s in sparks:
            sx_p, sy_p = int(s.x - cx_int), int(s.y)
            cv2.circle(glow, (sx_p, sy_p), 3, s.color, -1)
            cv2.circle(frame, (sx_p, sy_p), 2, (255, 255, 255), -1)

        for fl in floats:
            cv2.putText(frame, fl.text, (int(fl.x - cx_int - 20), int(fl.y)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.75, fl.color, 2, cv2.LINE_AA)

        # Quarter-Res Neon Bloom (16x faster, crisp glow!)
        small = cv2.resize(glow, (480, 270), interpolation=cv2.INTER_LINEAR)
        blur = cv2.GaussianBlur(small, (0, 0), 3)
        up = cv2.resize(blur, (VW, VH), interpolation=cv2.INTER_LINEAR)
        frame = cv2.addWeighted(frame, 1.0, up, 0.85, 0)

        if flash > 0.05:
            ov = np.full_like(frame, (55, 38, 10))
            frame = cv2.addWeighted(frame, 1.0, ov, flash * 0.4, 0)

        # Hero HP HUD top-left
        for i in range(hero.max_hp):
            hx = 48 + i * 26
            col = HERO_CYAN if i < hero.hp else (65, 72, 88)
            cv2.rectangle(frame, (hx, 38), (hx + 18, 52), col, -1 if i < hero.hp else 2)

        if t >= 116.5:
            cv2.putText(frame, "STICKMAN NEON DUEL v12", (540, 220), cv2.FONT_HERSHEY_SIMPLEX, 1.8, HERO_CYAN, 3, cv2.LINE_AA)
            cv2.putText(frame, "2-MIN CONTINUOUS MULTI-FACTION MELEE", (580, 270), cv2.FONT_HERSHEY_SIMPLEX, 0.9, PARRY_WHITE, 2, cv2.LINE_AA)

        if width != VW or height != VH:
            frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_LINEAR)
        proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    proc.wait()

    audio.save_wav(temp_wav)
    subprocess.run([
        "ffmpeg", "-y", "-i", temp_vid, "-i", temp_wav,
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", out_path
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for tmp in (temp_vid, temp_wav):
        if os.path.exists(tmp):
            os.remove(tmp)
    print(f"Export complete: {out_path}")


def main():
    parser = argparse.ArgumentParser(description="Export Stickman Neon Duel v12 (120s Continuous Melee)")
    parser.add_argument("--res", choices=["1080p", "4k"], default="1080p")
    parser.add_argument("--fps", type=int, default=60)
    parser.add_argument("--out", default="火柴人霓虹混战_v12_2分钟连续剧情混战版.mp4")
    args = parser.parse_args()
    w, h = (3840, 2160) if args.res == "4k" else (1920, 1080)
    render_video(args.out, w, h, args.fps)


if __name__ == "__main__":
    main()
