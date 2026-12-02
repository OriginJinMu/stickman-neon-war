#!/usr/bin/env python3
import argparse
import os
import sys
import math
import time
import wave
import random
import subprocess
import multiprocessing as mp
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sim_engine import (
    CombatSimulator, PLATFORMS, WORLD_W, WORLD_H, GROUND_Y, FPS, DT, TOTAL_FRAMES
)

OUT_W, OUT_H = 3840, 2160
BW, BH = 640, 360  # 1/6 res bloom buffer for fast, ultra-smooth 60fps 4K rendering

def blend_color(c1, c2, t):
    return (
        int(c1[0] * (1 - t) + c2[0] * t),
        int(c1[1] * (1 - t) + c2[1] * t),
        int(c1[2] * (1 - t) + c2[2] * t),
    )

def scale_color(c, s):
    return (min(255, int(c[0] * s)), min(255, int(c[1] * s)), min(255, int(c[2] * s)))

def build_biome_tile(act: int):
    """Build a seamless loopable 3840x2160 panoramic biome layer for smooth continuous scrolling."""
    bg_w, bg_h = OUT_W, OUT_H
    rng = random.Random(200 + act * 91)

    y_norm = np.linspace(0.0, 1.0, bg_h, dtype=np.float32)[:, None]
    if act == 0:
        top_c = np.array([26, 12, 8], dtype=np.float32)
        mid_c = np.array([48, 26, 14], dtype=np.float32)
        bot_c = np.array([32, 22, 16], dtype=np.float32)
        moon_c, accent_c, accent2_c = (255, 220, 160), (240, 185, 60), (180, 90, 255)
    elif act == 1:
        top_c = np.array([22, 10, 22], dtype=np.float32)
        mid_c = np.array([36, 18, 56], dtype=np.float32)
        bot_c = np.array([26, 14, 34], dtype=np.float32)
        moon_c, accent_c, accent2_c = (95, 110, 255), (75, 105, 255), (110, 210, 255)
    else:
        top_c = np.array([28, 10, 18], dtype=np.float32)
        mid_c = np.array([62, 24, 42], dtype=np.float32)
        bot_c = np.array([38, 18, 26], dtype=np.float32)
        moon_c, accent_c, accent2_c = (255, 175, 115), (255, 160, 50), (210, 80, 255)

    t1 = np.clip(y_norm / 0.65, 0, 1)
    t2 = np.clip((y_norm - 0.65) / 0.35, 0, 1)
    grad = np.where((y_norm < 0.65)[:, :, None], top_c * (1 - t1[:, :, None]) + mid_c * t1[:, :, None],
                    mid_c * (1 - t2[:, :, None]) + bot_c * t2[:, :, None])
    bg = np.repeat(grad.astype(np.uint8), bg_w, axis=1)

    for _ in range(150):
        sx, sy = rng.randint(0, bg_w - 1), rng.randint(30, int(bg_h * 0.55))
        br = rng.randint(90, 190)
        cv2.circle(bg, (sx, sy), rng.choice([1, 2]), (br, br, br), -1, cv2.LINE_AA)

    # Atmospheric Mega-Moon
    mx, my, mr = int(bg_w * 0.62), int(bg_h * 0.28), 260
    moon_layer = np.zeros_like(bg)
    cv2.circle(moon_layer, (mx, my), mr + 85, scale_color(moon_c, 0.22), -1, cv2.LINE_AA)
    cv2.circle(moon_layer, (mx, my), mr, scale_color(moon_c, 0.50), -1, cv2.LINE_AA)
    cv2.circle(moon_layer, (mx, my), int(mr * 0.88), scale_color(moon_c, 0.70), -1, cv2.LINE_AA)
    cv2.ellipse(moon_layer, (mx, my), (mr + 110, int(mr * 0.30)), -12, 0, 360, scale_color(accent_c, 0.42), 4, cv2.LINE_AA)
    moon_layer = cv2.GaussianBlur(moon_layer, (41, 41), 0)
    cv2.add(bg, moon_layer, dst=bg)
    cv2.circle(bg, (mx, my), mr, scale_color(moon_c, 0.55), 3, cv2.LINE_AA)

    # Sweeping Volumetric Sky Beams
    beam_layer = np.zeros_like(bg)
    for bx in range(300, bg_w, 850):
        tilt = rng.randint(-380, 380)
        pts = np.array([[bx, bg_h], [bx + 110, bg_h], [bx + 330 + tilt, 0], [bx + 130 + tilt, 0]], np.int32)
        cv2.fillPoly(beam_layer, [pts], scale_color(accent_c, 0.09))
    beam_layer = cv2.GaussianBlur(beam_layer, (51, 51), 0)
    cv2.add(bg, beam_layer, dst=bg)

    # Seamless loopable skyline (same building heights wrap at 0 and bg_w)
    x = 0
    while x < bg_w:
        bw = min(rng.randint(130, 270), bg_w - x)
        bh = rng.randint(460, 1020)
        by = bg_h - 260 - bh
        b_col = (22, 16, 14) if act == 0 else ((24, 14, 24) if act == 1 else (26, 15, 22))
        cv2.rectangle(bg, (x, by), (x + bw, bg_h), b_col, -1)
        if bw > 80:
            cv2.line(bg, (x + 6, by + 6), (x + bw - 6, by + 6), scale_color(accent_c, 0.35), 3, cv2.LINE_AA)
            win_col = scale_color(accent_c, 0.32) if rng.random() < 0.65 else scale_color(accent2_c, 0.28)
            for wy in range(by + 38, bg_h - 360, 40):
                if rng.random() < 0.72:
                    for wx in range(x + 22, x + bw - 26, 32):
                        if rng.random() < 0.48:
                            cv2.rectangle(bg, (wx, wy), (wx + 12, wy + 18), win_col, -1)
        x += bw + rng.randint(20, 60)

    # Midground steel arch viaduct
    arch_y = bg_h - 520
    arch_col = (18, 14, 16)
    cv2.rectangle(bg, (0, arch_y), (bg_w, arch_y + 30), arch_col, -1)
    cv2.line(bg, (0, arch_y + 4), (bg_w, arch_y + 4), scale_color(accent_c, 0.30), 3, cv2.LINE_AA)
    for ax in range(240, bg_w, 640):
        cv2.line(bg, (ax, arch_y + 30), (ax - 115, bg_h), arch_col, 22, cv2.LINE_AA)
        cv2.line(bg, (ax, arch_y + 30), (ax + 115, bg_h), arch_col, 22, cv2.LINE_AA)
        cv2.ellipse(bg, (ax + 320, arch_y + 185), (215, 150), 0, 180, 360, arch_col, 18, cv2.LINE_AA)

    mist = np.zeros_like(bg)
    cv2.rectangle(mist, (0, bg_h - 540), (bg_w, bg_h - 240), scale_color(accent_c, 0.13), -1)
    mist = cv2.GaussianBlur(mist, (99, 99), 0)
    cv2.add(bg, mist, dst=bg)
    return bg

def get_scrolling_bg(bg_cache, cam_x, t):
    """Render seamless horizontal parallax + slow crossfade between 3 biomes (no abrupt cuts!)."""
    # Slow biome blend across 90s: 0-30s Act0, 30-60s Act1, 60-90s Act2, with 8s smooth crossfades
    if t < 26.0:
        a_idx, b_idx, blend = 0, 0, 0.0
    elif t < 34.0:
        a_idx, b_idx, blend = 0, 1, (t - 26.0) / 8.0
    elif t < 56.0:
        a_idx, b_idx, blend = 1, 1, 0.0
    elif t < 64.0:
        a_idx, b_idx, blend = 1, 2, (t - 56.0) / 8.0
    else:
        a_idx, b_idx, blend = 2, 2, 0.0

    shift = int(cam_x * 0.25) % OUT_W
    if blend <= 0.001:
        return np.roll(bg_cache[a_idx], -shift, axis=1)
    fa = np.roll(bg_cache[a_idx], -shift, axis=1)
    fb = np.roll(bg_cache[b_idx], -shift, axis=1)
    return cv2.addWeighted(fa, 1.0 - blend, fb, blend, 0)

def world_to_screen(wx, wy, cam_x, cam_y, zoom):
    return int(round((wx - cam_x) * zoom + OUT_W * 0.5)), int(round((wy - cam_y) * zoom + OUT_H * 0.5))

def draw_architectural_stage(frame, glow, cam_x, cam_y, zoom, t, frame_idx):
    accent = (240, 190, 55) if t < 30.0 else ((85, 115, 255) if t < 60.0 else (255, 165, 60))
    accent_dim = scale_color(accent, 0.45)

    _, gy = world_to_screen(cam_x, GROUND_Y, cam_x, cam_y, zoom)
    if gy < OUT_H:
        cv2.rectangle(frame, (0, gy), (OUT_W, OUT_H), (15, 14, 18), -1)
        # Scrolling perspective floor grid!
        start_gx = int(math.floor((cam_x - 2400) / 360.0) * 360)
        end_gx = int(cam_x + 2400)
        for wx in range(start_gx, end_gx, 360):
            px, _ = world_to_screen(wx, GROUND_Y, cam_x, cam_y, zoom)
            px_b, _ = world_to_screen(wx + (wx - cam_x) * 0.45, GROUND_Y + 380, cam_x, cam_y, zoom)
            cv2.line(frame, (px, gy + 8), (px_b, OUT_H), (34, 32, 44), 2, cv2.LINE_AA)
        cv2.rectangle(frame, (0, gy + 14), (OUT_W, gy + 24), (28, 34, 48), -1)
        cv2.line(frame, (0, gy), (OUT_W, gy), accent, max(4, int(5 * zoom)), cv2.LINE_AA)
        cv2.line(frame, (0, gy + 2), (OUT_W, gy + 2), (245, 250, 255), max(2, int(2 * zoom)), cv2.LINE_AA)
        cv2.line(glow, (0, gy // 6), (BW, gy // 6), scale_color(accent, 0.8), 2, cv2.LINE_AA)

    for plat in PLATFORMS:
        x1, y1 = world_to_screen(plat["x1"], plat["y"], cam_x, cam_y, zoom)
        x2, _ = world_to_screen(plat["x2"], plat["y"], cam_x, cam_y, zoom)
        if x2 < -120 or x1 > OUT_W + 120:
            continue
        deck_h = max(18, int(30 * zoom))
        bevel = max(12, int(24 * zoom))

        if plat["type"] == "bridge":
            _, gnd_sy = world_to_screen(plat["x1"], GROUND_Y, cam_x, cam_y, zoom)
            for px_w in plat["pillars"]:
                px, _ = world_to_screen(px_w, plat["y"], cam_x, cam_y, zoom)
                pw = max(10, int(18 * zoom))
                cv2.rectangle(frame, (px - pw, y1 + deck_h), (px + pw, gnd_sy), (20, 22, 32), -1)
                cv2.rectangle(frame, (px - pw, y1 + deck_h), (px + pw, gnd_sy), (44, 52, 72), 2, cv2.LINE_AA)
                br = max(24, int(52 * zoom))
                cv2.line(frame, (px - pw, y1 + deck_h + br), (px - pw - br, y1 + deck_h), (38, 46, 66), max(4, int(6 * zoom)), cv2.LINE_AA)
                cv2.line(frame, (px + pw, y1 + deck_h + br), (px + pw + br, y1 + deck_h), (38, 46, 66), max(4, int(6 * zoom)), cv2.LINE_AA)
                cv2.line(frame, (px, y1 + deck_h + 10), (px, gnd_sy - 10), accent_dim, 2, cv2.LINE_AA)
        else:
            pulse = 0.78 + 0.22 * math.sin(frame_idx * 0.09 + plat["x1"] * 0.01)
            for frac in (0.18, 0.82):
                tx = int(x1 + (x2 - x1) * frac)
                pod_w = max(20, int(36 * zoom))
                pod_h = max(10, int(18 * zoom))
                cone_h = max(40, int(95 * zoom * pulse))
                cone_pts = np.array([
                    [(tx - pod_w // 2) // 6, (y1 + deck_h) // 6],
                    [(tx + pod_w // 2) // 6, (y1 + deck_h) // 6],
                    [(tx + int(pod_w * 0.9)) // 6, (y1 + deck_h + cone_h) // 6],
                    [(tx - int(pod_w * 0.9)) // 6, (y1 + deck_h + cone_h) // 6],
                ], np.int32)
                cv2.fillPoly(glow, [cone_pts], scale_color(accent, 0.45 * pulse))
                cv2.rectangle(frame, (tx - pod_w // 2, y1 + deck_h - 2), (tx + pod_w // 2, y1 + deck_h + pod_h), (28, 34, 48), -1)
                cv2.line(frame, (tx - pod_w // 2 + 4, y1 + deck_h + pod_h), (tx + pod_w // 2 - 4, y1 + deck_h + pod_h), accent, max(3, int(4 * zoom)), cv2.LINE_AA)

        poly = np.array([[x1, y1], [x2, y1], [x2 - bevel, y1 + deck_h], [x1 + bevel, y1 + deck_h]], np.int32)
        cv2.fillPoly(frame, [poly], (22, 26, 38))
        cv2.polylines(frame, [poly], True, (56, 68, 92), max(2, int(3 * zoom)), cv2.LINE_AA)
        cv2.line(frame, (x1 + 4, y1 + 2), (x2 - 4, y1 + 2), accent, max(4, int(5 * zoom)), cv2.LINE_AA)
        cv2.line(frame, (x1 + 12, y1 + 2), (x2 - 12, y1 + 2), (245, 250, 255), max(1, int(2 * zoom)), cv2.LINE_AA)
        cv2.line(glow, (x1 // 6, y1 // 6), (x2 // 6, y1 // 6), scale_color(accent, 0.75), 2, cv2.LINE_AA)

def draw_tapered_limb(frame, p1, p2, r1, r2, fill_c, edge_c, edge_w):
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    d = math.hypot(dx, dy)
    if d < 1e-3:
        return
    nx, ny = -dy / d, dx / d
    o1, o2 = r1 + edge_w * 0.7, r2 + edge_w * 0.7
    pts_o = np.array([
        [int(p1[0] + nx * o1), int(p1[1] + ny * o1)],
        [int(p2[0] + nx * o2), int(p2[1] + ny * o2)],
        [int(p2[0] - nx * o2), int(p2[1] - ny * o2)],
        [int(p1[0] - nx * o1), int(p1[1] - ny * o1)],
    ], np.int32)
    cv2.fillPoly(frame, [pts_o], edge_c, cv2.LINE_AA)
    cv2.circle(frame, p1, max(2, int(o1)), edge_c, -1, cv2.LINE_AA)
    cv2.circle(frame, p2, max(2, int(o2)), edge_c, -1, cv2.LINE_AA)
    pts_i = np.array([
        [int(p1[0] + nx * r1), int(p1[1] + ny * r1)],
        [int(p2[0] + nx * r2), int(p2[1] + ny * r2)],
        [int(p2[0] - nx * r2), int(p2[1] - ny * r2)],
        [int(p1[0] - nx * r1), int(p1[1] - ny * r1)],
    ], np.int32)
    cv2.fillPoly(frame, [pts_i], fill_c, cv2.LINE_AA)
    cv2.circle(frame, p1, max(1, int(r1)), fill_c, -1, cv2.LINE_AA)
    cv2.circle(frame, p2, max(1, int(r2)), fill_c, -1, cv2.LINE_AA)

def draw_anime_weapon(frame, glow, role, f, z, sh, lelbow, lhand, relbow, rhand, wang, c1, c2, is_clone, state):
    """Intricate multi-part Anime & 《火柴人联盟》 style weapons!"""
    dx_w, dy_w = math.cos(wang), math.sin(wang)
    nx_w, ny_w = -dy_w, dx_w

    if role == "yi":
        # 无极光刃太刀 (Wuju Plasma Katana: curved blade + ring tsuba + rune fuller + twin pommel tassels!)
        blen = 195.0 * z
        hilt = (int(rhand[0] - dx_w * 42 * z), int(rhand[1] - dy_w * 42 * z))
        # Twin glowing pommel tassels trailing off hilt
        for s in (-1, 1):
            t_end = (int(hilt[0] - dx_w * 28 * z + nx_w * 14 * s * z), int(hilt[1] - dy_w * 28 * z + ny_w * 14 * s * z))
            cv2.line(frame, hilt, t_end, c2, max(2, int(3 * z)), cv2.LINE_AA)
        cv2.line(frame, hilt, rhand, c2, max(5, int(7 * z)), cv2.LINE_AA)
        # Ornate ring Tsuba handguard
        cv2.circle(frame, rhand, max(7, int(13 * z)), c2, max(2, int(3.5 * z)), cv2.LINE_AA)
        # Curved katana spine & razor edge
        pts_blade = []
        pts_back = []
        for u in (0.0, 0.25, 0.55, 0.82, 1.0):
            curve = (u * u) * 18.0 * z * (-1 if f > 0 else 1)
            bx = rhand[0] + dx_w * (blen * u) + nx_w * curve
            by = rhand[1] + dy_w * (blen * u) + ny_w * curve
            thick = (11.0 - u * 6.0) * z if u < 1.0 else 0.0
            pts_blade.append([int(bx + nx_w * thick), int(by + ny_w * thick)])
            pts_back.insert(0, [int(bx - nx_w * thick * 0.45), int(by - ny_w * thick * 0.45)])
        poly = np.array(pts_blade + pts_back, np.int32)
        cv2.fillPoly(frame, [poly], (16, 36, 28), cv2.LINE_AA)
        cv2.polylines(frame, [poly], True, c1, max(3, int(4 * z)), cv2.LINE_AA)
        # White-hot energy fuller spine
        tip = (int(rhand[0] + dx_w * blen), int(rhand[1] + dy_w * blen))
        cv2.line(frame, rhand, tip, (245, 255, 250), max(2, int(2.5 * z)), cv2.LINE_AA)
        cv2.line(glow, (rhand[0] // 6, rhand[1] // 6), (tip[0] // 6, tip[1] // 6), scale_color(c1, 0.95), 2, cv2.LINE_AA)

    elif role == "zed":
        # 影流双腕刃 (Triple-Pronged Serrated Shinobi Gauntlet Blades!)
        col = c1 if not is_clone else c2
        for (elb, hnd) in [(relbow, rhand), (lelbow, lhand)]:
            ba = math.atan2(hnd[1] - elb[1], hnd[0] - elb[0])
            bdx, bdy = math.cos(ba), math.sin(ba)
            bnx, bny = -bdy, bdx
            # Forearm gauntlet cuff
            cuff = (int(hnd[0] - bdx * 26 * z), int(hnd[1] - bdy * 26 * z))
            cv2.line(frame, cuff, hnd, col, max(7, int(11 * z)), cv2.LINE_AA)
            # Main long serrated blade + 2 side prongs!
            tip1 = (int(hnd[0] + bdx * 108 * z), int(hnd[1] + bdy * 108 * z))
            tip2 = (int(hnd[0] + bdx * 74 * z + bnx * 20 * z), int(hnd[1] + bdy * 74 * z + bny * 20 * z))
            tip3 = (int(hnd[0] + bdx * 62 * z - bnx * 18 * z), int(hnd[1] + bdy * 62 * z - bny * 18 * z))
            bpoly = np.array([
                [int(hnd[0] + bnx * 14 * z), int(hnd[1] + bny * 14 * z)],
                tip2, tip1, tip3,
                [int(hnd[0] - bnx * 10 * z), int(hnd[1] - bny * 10 * z)],
            ], np.int32)
            cv2.fillPoly(frame, [bpoly], (24, 10, 18), cv2.LINE_AA)
            cv2.polylines(frame, [bpoly], True, col, max(2, int(3.5 * z)), cv2.LINE_AA)
            cv2.line(frame, hnd, tip1, (255, 235, 245), max(1, int(2 * z)), cv2.LINE_AA)
            cv2.line(glow, (hnd[0] // 6, hnd[1] // 6), (tip1[0] // 6, tip1[1] // 6), scale_color(col, 0.9), 2, cv2.LINE_AA)

    elif role == "hammer":
        # 裂地符文巨锤 (Abyssal Rune Warhammer with spiked beak & dual reactor chamber!)
        hlen = 185.0 * z
        htip = (int(rhand[0] + dx_w * hlen), int(rhand[1] + dy_w * hlen))
        hbot = (int(rhand[0] - dx_w * 65 * z), int(rhand[1] - dy_w * 65 * z))
        cv2.line(frame, hbot, htip, (175, 205, 220), max(6, int(9 * z)), cv2.LINE_AA)
        cv2.line(frame, hbot, htip, c1, max(2, int(3 * z)), cv2.LINE_AA)
        hw, hh = 42 * z, 58 * z
        # Asymmetrical beveled hammer head + rear piercing spike!
        hpoly = np.array([
            [int(htip[0] - dx_w * hw * 0.9 + nx_w * hh), int(htip[1] - dy_w * hw * 0.9 + ny_w * hh)],
            [int(htip[0] + dx_w * hw * 1.1 + nx_w * hh * 0.85), int(htip[1] + dy_w * hw * 1.1 + ny_w * hh * 0.85)],
            [int(htip[0] + dx_w * hw * 1.3), int(htip[1] + dy_w * hw * 1.3)],
            [int(htip[0] + dx_w * hw * 1.1 - nx_w * hh * 0.85), int(htip[1] + dy_w * hw * 1.1 - ny_w * hh * 0.85)],
            [int(htip[0] - dx_w * hw * 0.9 - nx_w * hh * 1.25), int(htip[1] - dy_w * hw * 0.9 - ny_w * hh * 1.25)],  # Spiked beak
        ], np.int32)
        cv2.fillPoly(frame, [hpoly], (16, 22, 34), cv2.LINE_AA)
        cv2.polylines(frame, [hpoly], True, c1, max(4, int(5 * z)), cv2.LINE_AA)
        cv2.circle(frame, htip, max(6, int(15 * z)), c2, -1, cv2.LINE_AA)
        cv2.circle(frame, htip, max(3, int(7 * z)), (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(glow, (htip[0] // 6, htip[1] // 6), max(6, int(16 * z)), scale_color(c1, 0.95), -1, cv2.LINE_AA)

    elif role == "angel":
        # 圣裁羽翼长枪 (Seraphic Cruciform Winged Lance!)
        llen = 210.0 * z
        ltip = (int(rhand[0] + dx_w * llen), int(rhand[1] + dy_w * llen))
        lbot = (int(rhand[0] - dx_w * 72 * z), int(rhand[1] - dy_w * 72 * z))
        cv2.line(frame, lbot, ltip, c2, max(4, int(6 * z)), cv2.LINE_AA)
        # Winged crossguard
        guard_c = (int(rhand[0] + dx_w * llen * 0.56), int(rhand[1] + dy_w * llen * 0.56))
        for s in (-1, 1):
            w_tip = (int(guard_c[0] + nx_w * 32 * s * z - dx_w * 18 * z), int(guard_c[1] + ny_w * 32 * s * z - dy_w * 18 * z))
            cv2.line(frame, guard_c, w_tip, c2, max(3, int(5 * z)), cv2.LINE_AA)
        lpoly = np.array([
            [int(rhand[0] + dx_w * llen * 0.58 + nx_w * 17 * z), int(rhand[1] + dy_w * llen * 0.58 + ny_w * 17 * z)],
            ltip,
            [int(rhand[0] + dx_w * llen * 0.58 - nx_w * 17 * z), int(rhand[1] + dy_w * llen * 0.58 - ny_w * 17 * z)],
        ], np.int32)
        cv2.fillPoly(frame, [lpoly], (28, 14, 28), cv2.LINE_AA)
        cv2.polylines(frame, [lpoly], True, c1, max(3, int(4 * z)), cv2.LINE_AA)
        cv2.line(glow, (rhand[0] // 6, rhand[1] // 6), (ltip[0] // 6, ltip[1] // 6), scale_color(c1, 0.9), 2, cv2.LINE_AA)

    elif role == "funnel":
        # 量子磁轨步枪 (Cyber Rail-Carbine in hand alongside 6 Fin-Funnel Wing Blades!)
        glen = 115.0 * z
        gtip = (int(rhand[0] + dx_w * glen), int(rhand[1] + dy_w * glen))
        gbot = (int(rhand[0] - dx_w * 28 * z), int(rhand[1] - dy_w * 28 * z))
        cv2.line(frame, gbot, gtip, (20, 32, 48), max(8, int(13 * z)), cv2.LINE_AA)
        cv2.line(frame, gbot, gtip, c1, max(3, int(4 * z)), cv2.LINE_AA)
        cv2.line(frame, rhand, gtip, c2, max(1, int(2 * z)), cv2.LINE_AA)
        cv2.line(glow, (rhand[0] // 6, rhand[1] // 6), (gtip[0] // 6, gtip[1] // 6), scale_color(c1, 0.85), 2, cv2.LINE_AA)

    elif role == "archer":
        # 双刃猎魔反曲弓 (Twin-Scythe Plasma Recurve Bow!)
        bow_c = lhand if state in ("skill1", "skill2", "ult") else rhand
        b_rad = int(88 * z)
        top_tip = (int(bow_c[0] - 28 * z * f), int(bow_c[1] - b_rad))
        bot_tip = (int(bow_c[0] - 28 * z * f), int(bow_c[1] + b_rad))
        mid_out = (int(bow_c[0] + 36 * z * f), bow_c[1])
        cv2.line(frame, top_tip, bot_tip, (240, 245, 255), max(1, int(2 * z)), cv2.LINE_AA)
        # Upper & lower scythe-blade wings
        for sy_dir in (-1, 1):
            tip = top_tip if sy_dir < 0 else bot_tip
            hook = (int(tip[0] + 42 * z * f), int(tip[1] + sy_dir * 26 * z))
            scy = np.array([
                [int(bow_c[0] + 24 * z * f), int(bow_c[1] + sy_dir * b_rad * 0.45)],
                tip, hook,
                [int(bow_c[0] + 10 * z * f), int(bow_c[1] + sy_dir * b_rad * 0.72)],
            ], np.int32)
            cv2.fillPoly(frame, [scy], (32, 18, 12), cv2.LINE_AA)
            cv2.polylines(frame, [scy], True, c1, max(3, int(4 * z)), cv2.LINE_AA)
        bpts = np.array([top_tip, (int(bow_c[0] + 24 * z * f), int(bow_c[1] - b_rad * 0.45)), mid_out,
                         (int(bow_c[0] + 24 * z * f), int(bow_c[1] + b_rad * 0.45)), bot_tip], np.int32)
        cv2.polylines(frame, [bpts], False, c2, max(3, int(4 * z)), cv2.LINE_AA)
        cv2.polylines(glow, [bpts // 6], False, scale_color(c1, 0.85), 2, cv2.LINE_AA)

def draw_fighter_silhouette(frame, glow, fd, cam_x, cam_y, zoom, is_clone=False):
    if fd.get("hidden", False):
        return
    pose, role, f, c1, c2 = fd["pose"], fd["role"], fd["facing"], fd["color"], fd["color2"]
    flash = fd.get("flash", False)
    edge_c = (255, 255, 255) if flash else (c2 if is_clone else c1)
    fill_c = scale_color(c1, 0.45) if flash else ((24, 10, 28) if is_clone else (8, 9, 14))

    def pt(key):
        return world_to_screen(pose[key][0], pose[key][1], cam_x, cam_y, zoom)

    hip, sh, head = pt("hip"), pt("sh"), pt("head")
    lknee, lfoot = pt("lknee"), pt("lfoot")
    rknee, rfoot = pt("rknee"), pt("rfoot")
    lelbow, lhand = pt("lelbow"), pt("lhand")
    relbow, rhand = pt("relbow"), pt("rhand")
    ew, z = max(2, int(3.2 * zoom)), zoom

    # Angel Wings
    if role == "angel" and not is_clone:
        flap = math.sin(fd["wing_phase"]) * 0.24
        for side in (-1, 1):
            w_joint = (int(sh[0] + side * 62 * z), int(sh[1] - (52 + flap * 45) * z))
            cv2.line(frame, sh, w_joint, c2, max(3, int(4 * z)), cv2.LINE_AA)
            for fi in range(8):
                base_a = (-0.35 + fi * 0.19 - flap * 0.6)
                ang = (math.pi - base_a) if side < 0 else base_a
                flen = (185.0 - fi * 13.0) * z
                rx = int(sh[0] + (w_joint[0] - sh[0]) * (1.0 - fi * 0.09))
                ry = int(sh[1] + (w_joint[1] - sh[1]) * (1.0 - fi * 0.09))
                fx, fy = int(rx + math.cos(ang) * flen), int(ry + math.sin(ang) * flen)
                mx, my = int(rx + math.cos(ang - side * 0.10) * flen * 0.55), int(ry + math.sin(ang - side * 0.10) * flen * 0.55)
                fpoly = np.array([[rx, ry], [mx, my], [fx, fy],
                                  [int(rx + math.cos(ang + side * 0.08) * flen * 0.45), int(ry + math.sin(ang + side * 0.08) * flen * 0.45)]], np.int32)
                fc = blend_color(c1, c2, fi / 7.0)
                cv2.fillPoly(frame, [fpoly], (18, 12, 24), cv2.LINE_AA)
                cv2.polylines(frame, [fpoly], True, fc, max(2, int(2.5 * z)), cv2.LINE_AA)
                cv2.line(glow, (rx // 6, ry // 6), (fx // 6, fy // 6), scale_color(fc, 0.55), 2, cv2.LINE_AA)

    # Verlet Cape / Headband
    if not is_clone:
        if role in ("hammer", "zed", "archer"):
            cape_pts = [world_to_screen(p[0], p[1], cam_x, cam_y, zoom) for p in fd["cape"]]
            for i in range(len(cape_pts) - 1):
                w1, w2 = max(2, int((19 - i * 2.4) * z)), max(2, int((16 - i * 2.4) * z))
                draw_tapered_limb(frame, cape_pts[i], cape_pts[i+1], w1 * 0.5, w2 * 0.5, (14, 12, 20), c2 if role == "hammer" else c1, max(1, int(2 * z)))
        if role == "yi":
            hb_pts = [world_to_screen(p[0], p[1], cam_x, cam_y, zoom) for p in fd["headband"]]
            arr = np.array(hb_pts, np.int32)
            cv2.polylines(frame, [arr], False, c1, max(4, int(7 * z)), cv2.LINE_AA)
            cv2.polylines(frame, [arr], False, (240, 255, 245), max(1, int(2 * z)), cv2.LINE_AA)
            cv2.polylines(glow, [arr // 6], False, scale_color(c1, 0.85), 2, cv2.LINE_AA)

    draw_tapered_limb(frame, sh, lelbow, 11 * z, 9 * z, fill_c, edge_c, ew)
    draw_tapered_limb(frame, lelbow, lhand, 9 * z, 7 * z, fill_c, edge_c, ew)
    draw_tapered_limb(frame, hip, lknee, 15 * z, 11 * z, fill_c, edge_c, ew)
    draw_tapered_limb(frame, lknee, lfoot, 11 * z, 8 * z, fill_c, edge_c, ew)
    draw_tapered_limb(frame, hip, rknee, 15 * z, 11 * z, fill_c, edge_c, ew)
    draw_tapered_limb(frame, rknee, rfoot, 11 * z, 8 * z, fill_c, edge_c, ew)
    draw_tapered_limb(frame, hip, sh, 17 * z, 24 * z, fill_c, edge_c, ew)
    cv2.circle(frame, ((hip[0] + sh[0]) // 2, (hip[1] + sh[1]) // 2), max(3, int(6 * z)), c2, -1, cv2.LINE_AA)

    hr = max(12, int(pose["head_r"] * z))
    cv2.circle(frame, head, hr, fill_c, -1, cv2.LINE_AA)
    cv2.circle(frame, head, hr, edge_c, ew, cv2.LINE_AA)

    if role == "yi":
        gx, gy = head[0] + int(hr * 0.42 * f), head[1] - int(hr * 0.12)
        for ox, oy in [(-4, -9), (4, -9), (-7, -1), (0, -2), (7, -1), (-3, 7), (4, 7)]:
            lx, ly = gx + int(ox * z * 0.9), gy + int(oy * z * 0.9)
            cv2.circle(frame, (lx, ly), max(2, int(3.8 * z)), c2, -1, cv2.LINE_AA)
            cv2.circle(frame, (lx, ly), max(1, int(1.8 * z)), (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(glow, (gx // 6, gy // 6), max(3, int(6 * z)), scale_color(c2, 0.95), -1, cv2.LINE_AA)
    elif role == "zed":
        h_pts = np.array([
            [head[0] - int(hr * 0.5 * f), head[1] - hr],
            [head[0] - int(hr * 1.15 * f), head[1] - int(hr * 1.85)],
            [head[0] + int(hr * 0.25 * f), head[1] - int(hr * 0.95)],
        ], np.int32)
        cv2.fillPoly(frame, [h_pts], fill_c, cv2.LINE_AA)
        cv2.polylines(frame, [h_pts], True, edge_c, ew, cv2.LINE_AA)
        ex1, ex2, ey = head[0] + int(hr * 0.15 * f), head[0] + int(hr * 0.85 * f), head[1] - int(hr * 0.15)
        cv2.line(frame, (ex1, ey), (ex2, ey - int(4 * z)), c1, max(3, int(6 * z)), cv2.LINE_AA)
        cv2.line(frame, (ex1, ey), (ex2, ey - int(4 * z)), (255, 255, 255), max(1, int(2.5 * z)), cv2.LINE_AA)
        cv2.circle(glow, (ex2 // 6, ey // 6), max(3, int(5 * z)), scale_color(c1, 0.95), -1, cv2.LINE_AA)
    elif role == "hammer":
        for s in (-1, 1):
            cv2.line(frame, (head[0] + int(s * hr * 0.6), head[1] - int(hr * 0.7)),
                     (head[0] + int(s * hr * 1.4), head[1] - int(hr * 1.8)), c1, max(3, int(5 * z)), cv2.LINE_AA)
        cv2.line(frame, (head[0], head[1] - int(2 * z)), (head[0] + int(hr * 0.8 * f), head[1] - int(2 * z)), c2, max(3, int(5 * z)), cv2.LINE_AA)
    elif role == "angel":
        hy = head[1] - int(hr * 1.65)
        cv2.ellipse(frame, (head[0], hy), (int(hr * 1.15), int(hr * 0.36)), 0, 0, 360, c2, max(3, int(4 * z)), cv2.LINE_AA)
    elif role == "funnel":
        cv2.line(frame, (head[0] - int(hr * 0.1 * f), head[1] - int(3 * z)), (head[0] + int(hr * 0.9 * f), head[1] - int(3 * z)), c2, max(4, int(6 * z)), cv2.LINE_AA)

    draw_tapered_limb(frame, sh, relbow, 11 * z, 9 * z, fill_c, edge_c, ew)
    draw_tapered_limb(frame, relbow, rhand, 9 * z, 7 * z, fill_c, edge_c, ew)
    draw_anime_weapon(frame, glow, role, f, z, sh, lelbow, lhand, relbow, rhand, pose["w_ang"], c1, c2, is_clone, fd["state"])

    # 6 Nu-Gundam style Fin-Funnels
    if role == "funnel" and fd.get("funnels") and not is_clone:
        for (fx_w, fy_w, _) in fd["funnels"]:
            fx, fy = world_to_screen(fx_w, fy_w, cam_x, cam_y, zoom)
            r_fn = max(8, int(20 * z))
            d_pts = np.array([
                [fx + int(r_fn * 1.5 * f), fy],
                [fx - int(r_fn * 0.4 * f), fy - r_fn],
                [fx - int(r_fn * 1.3 * f), fy - int(r_fn * 0.4)],
                [fx - int(r_fn * 1.3 * f), fy + int(r_fn * 0.4)],
                [fx - int(r_fn * 0.4 * f), fy + r_fn],
            ], np.int32)
            cv2.fillPoly(frame, [d_pts], (16, 24, 38), cv2.LINE_AA)
            cv2.polylines(frame, [d_pts], True, c1, max(2, int(3 * z)), cv2.LINE_AA)
            cv2.circle(frame, (fx, fy), max(3, int(5 * z)), c2, -1, cv2.LINE_AA)
            cv2.circle(glow, (fx // 6, fy // 6), max(3, int(6 * z)), scale_color(c1, 0.75), -1, cv2.LINE_AA)

    if fd["state"] == "block" and not is_clone:
        bx, by, sr = head[0] + int(70 * z * f), (sh[1] + hip[1]) // 2, int(78 * z)
        pts = np.array([[int(bx + math.cos(a) * sr * 0.55), int(by + math.sin(a) * sr)] for a in np.linspace(0, 2*math.pi, 7)[:-1]], np.int32)
        cv2.polylines(frame, [pts], True, c1, max(4, int(6 * z)), cv2.LINE_AA)
        cv2.polylines(frame, [pts], True, (255, 255, 255), max(1, int(2 * z)), cv2.LINE_AA)
        cv2.polylines(glow, [pts // 6], True, scale_color(c1, 0.9), 2, cv2.LINE_AA)

    cv2.line(glow, (hip[0] // 6, hip[1] // 6), (sh[0] // 6, sh[1] // 6), scale_color(edge_c, 0.50), max(2, int(3 * z)), cv2.LINE_AA)

def draw_afterimage(frame, a_pose, color, cam_x, cam_y, zoom, alpha):
    c = scale_color(color, alpha * 0.7)
    def pt(k):
        return world_to_screen(a_pose[k][0], a_pose[k][1], cam_x, cam_y, zoom)
    w = max(2, int(4 * zoom))
    for k1, k2 in [("hip", "sh"), ("hip", "lknee"), ("lknee", "lfoot"), ("hip", "rknee"), ("rknee", "rfoot"), ("sh", "relbow"), ("relbow", "rhand")]:
        cv2.line(frame, pt(k1), pt(k2), c, w, cv2.LINE_AA)
    cv2.circle(frame, pt("head"), max(8, int(a_pose["head_r"] * zoom)), c, max(2, int(3 * zoom)), cv2.LINE_AA)

def draw_effects(frame, glow, snap, cam_x, cam_y, zoom):
    z = zoom
    for s in snap["slashes"]:
        kind, wx, wy, c1, c2, ratio, rad, a1, a2, x2, y2, facing, thick = s
        sx, sy = world_to_screen(wx, wy, cam_x, cam_y, zoom)
        r = max(10, int(rad * z))
        al = max(0.0, min(1.0, ratio))
        col1, col2 = scale_color(c1, al), scale_color(c2, al)

        if kind == "arc":
            ang_start = a1 if facing > 0 else (math.pi - a1)
            ang_end = a2 if facing > 0 else (math.pi - a2)
            pts_o, pts_i = [], []
            for i in range(15):
                u = i / 14.0
                ang = ang_start + (ang_end - ang_start) * u
                w_arc = math.sin(u * math.pi) * (thick * 2.2 * z)
                pts_o.append([int(sx + math.cos(ang) * (r + w_arc * 0.5)), int(sy + math.sin(ang) * (r + w_arc * 0.5))])
                pts_i.append([int(sx + math.cos(ang) * (r - w_arc * 0.8)), int(sy + math.sin(ang) * (r - w_arc * 0.8))])
            poly = np.array(pts_o + pts_i[::-1], np.int32)
            cv2.fillPoly(frame, [poly], col1, cv2.LINE_AA)
            cv2.polylines(frame, [np.array(pts_o, np.int32)], False, scale_color((255, 255, 255), al), max(2, int(4 * z)), cv2.LINE_AA)
            cv2.polylines(glow, [np.array(pts_o, np.int32) // 6], False, col1, max(2, int(4 * z)), cv2.LINE_AA)
        elif kind == "parry_burst":
            # Dramatic Golden-Cyan Perfect Parry Shockwave + Starburst!
            rr = int(r * (1.3 - 0.7 * al))
            cv2.circle(frame, (sx, sy), rr, col1, max(5, int(12 * z * al)), cv2.LINE_AA)
            cv2.circle(frame, (sx, sy), int(rr * 0.65), (255, 255, 255), max(3, int(6 * z * al)), cv2.LINE_AA)
            for k in range(12):
                ang = k * math.pi / 6.0
                ex, ey = int(sx + math.cos(ang) * rr * 1.25), int(sy + math.sin(ang) * rr * 1.25)
                cv2.line(frame, (sx, sy), (ex, ey), scale_color((255, 255, 255), al), max(2, int(5 * z * al)), cv2.LINE_AA)
            cv2.circle(glow, (sx // 6, sy // 6), max(6, rr // 6), col1, -1)
        elif kind == "alpha_line":
            ex, ey = world_to_screen(x2, y2, cam_x, cam_y, zoom)
            cv2.line(frame, (sx, sy), (ex, ey), col1, max(4, int(thick * z * al)), cv2.LINE_AA)
            cv2.line(frame, (sx, sy), (ex, ey), scale_color((255, 255, 255), al), max(2, int(thick * 0.4 * z * al)), cv2.LINE_AA)
            cv2.line(glow, (sx // 6, sy // 6), (ex // 6, ey // 6), col1, max(3, int(5 * z)), cv2.LINE_AA)
        elif kind == "x_mark":
            sz = int(r * (0.7 + 0.4 * (1.0 - al)))
            for d1, d2 in [((-sz, -sz), (sz, sz)), ((-sz, sz), (sz, -sz))]:
                p1, p2 = (sx + d1[0], sy + d1[1]), (sx + d2[0], sy + d2[1])
                cv2.line(frame, p1, p2, col1, max(5, int(14 * z * al)), cv2.LINE_AA)
                cv2.line(frame, p1, p2, scale_color((255, 255, 255), al), max(2, int(5 * z * al)), cv2.LINE_AA)
                cv2.line(glow, (p1[0] // 6, p1[1] // 6), (p2[0] // 6, p2[1] // 6), col1, max(3, int(5 * z)), cv2.LINE_AA)
        elif kind in ("ring", "shadow_burst"):
            rr = int(r * (1.25 - 0.65 * al))
            cv2.circle(frame, (sx, sy), rr, col1, max(3, int(8 * z * al)), cv2.LINE_AA)
            cv2.circle(glow, (sx // 6, sy // 6), max(3, rr // 6), col1, max(2, int(4 * z)), cv2.LINE_AA)
        elif kind == "pillar":
            pw, ph = max(10, int(r * 0.55 * al)), max(40, int(r * 2.3 * (1.15 - 0.25 * al)))
            spire = np.array([[sx - pw, sy], [sx - int(pw*0.35), sy - int(ph*0.72)], [sx, sy - ph],
                              [sx + int(pw*0.35), sy - int(ph*0.72)], [sx + pw, sy]], np.int32)
            core = np.array([[sx - pw//2, sy], [sx, sy - int(ph*0.92)], [sx + pw//2, sy]], np.int32)
            cv2.fillPoly(frame, [spire], col1, cv2.LINE_AA)
            cv2.fillPoly(frame, [core], scale_color((255, 255, 255), al), cv2.LINE_AA)
            cv2.fillPoly(glow, [spire // 6], col2, cv2.LINE_AA)
            cv2.ellipse(frame, (sx, sy), (int(r * 1.15), int(r * 0.20)), 0, 0, 360, col2, max(4, int(6 * z)), cv2.LINE_AA)
        elif kind == "heal_aura":
            cv2.circle(frame, (sx, sy), r, col1, max(3, int(5 * z)), cv2.LINE_AA)
            cv2.circle(frame, (sx, sy), int(r * 0.78), col2, max(2, int(3 * z)), cv2.LINE_AA)
        elif kind == "guard_hex":
            pts = np.array([[int(sx + math.cos(a) * r), int(sy + math.sin(a) * r)] for a in np.linspace(0, 2*math.pi, 7)[:-1]], np.int32)
            cv2.polylines(frame, [pts], True, col1, max(4, int(7 * z * al)), cv2.LINE_AA)
        elif kind == "clash_spark":
            for k in range(8):
                ang = k * math.pi / 4.0 + 0.2
                cv2.line(frame, (sx, sy), (int(sx + math.cos(ang)*r), int(sy + math.sin(ang)*r)), scale_color((255, 255, 255), al), max(3, int(6*z*al)), cv2.LINE_AA)
            cv2.circle(glow, (sx // 6, sy // 6), max(5, r // 6), col2, -1)

    for p in snap["projs"]:
        kind, wx, wy, c1, c2, ang, rad, tx, ty, al = p
        sx, sy = world_to_screen(wx, wy, cam_x, cam_y, zoom)
        if kind == "laser_beam":
            ex, ey = world_to_screen(tx, ty, cam_x, cam_y, zoom)
            cv2.line(frame, (sx, sy), (ex, ey), c1, max(6, int(14 * z * al)), cv2.LINE_AA)
            cv2.line(frame, (sx, sy), (ex, ey), (255, 255, 255), max(2, int(5 * z * al)), cv2.LINE_AA)
            cv2.line(glow, (sx // 6, sy // 6), (ex // 6, ey // 6), c1, max(3, int(5 * z)), cv2.LINE_AA)
        elif kind == "shuriken":
            sr = max(12, int(rad * z))
            for k in range(4):
                a = ang + k * (math.pi * 0.5)
                cv2.line(frame, (sx, sy), (int(sx + math.cos(a)*sr), int(sy + math.sin(a)*sr)), c1, max(4, int(6 * z)), cv2.LINE_AA)
            cv2.circle(frame, (sx, sy), max(4, int(6 * z)), (15, 10, 18), -1, cv2.LINE_AA)
        elif kind == "crescent":
            cr = max(30, int(rad * z))
            pts = [[int(sx + math.cos(ang + u) * cr), int(sy + math.sin(ang + u) * cr)] for u in np.linspace(-1.1, 1.1, 11)]
            arr = np.array(pts, np.int32)
            cv2.polylines(frame, [arr], False, c1, max(8, int(16 * z)), cv2.LINE_AA)
            cv2.polylines(frame, [arr], False, (240, 255, 245), max(3, int(6 * z)), cv2.LINE_AA)
        elif kind in ("arrow", "charged_arrow", "feather"):
            ln = (120 if kind == "charged_arrow" else 56) * z
            tx2, ty2 = int(sx - math.cos(ang) * ln), int(sy - math.sin(ang) * ln)
            w = max(5, int((11 if kind == "charged_arrow" else 5) * z))
            cv2.line(frame, (tx2, ty2), (sx, sy), c1, w, cv2.LINE_AA)
            cv2.line(frame, (tx2, ty2), (sx, sy), (255, 255, 255), max(1, w // 3), cv2.LINE_AA)

    for pt in snap["parts"]:
        wx, wy, col, sz, al, kind = pt
        sx, sy = world_to_screen(wx, wy, cam_x, cam_y, zoom)
        if 0 <= sx < OUT_W and 0 <= sy < OUT_H:
            r = max(2, int(sz * z * al))
            c = scale_color(col, min(1.0, al * 1.25))
            if kind == "feather":
                cv2.ellipse(frame, (sx, sy), (r * 2, max(2, r // 2)), 35, 0, 360, c, -1, cv2.LINE_AA)
            else:
                cv2.circle(frame, (sx, sy), r, c, -1, cv2.LINE_AA)
                if r >= 4:
                    cv2.circle(glow, (sx // 6, sy // 6), max(2, r // 3), scale_color(c, 0.55), -1)

def draw_kill_cam_fx(frame, frame_idx):
    """Anime finisher radial speed-lines around screen edges during Kill Close-up!"""
    rng = random.Random(frame_idx * 17)
    cx, cy = OUT_W // 2, OUT_H // 2
    for _ in range(36):
        ang = rng.uniform(0, 6.28)
        r1 = rng.uniform(1100, 1500)
        r2 = r1 + rng.uniform(450, 900)
        p1 = (int(cx + math.cos(ang) * r1), int(cy + math.sin(ang) * r1))
        p2 = (int(cx + math.cos(ang) * r2), int(cy + math.sin(ang) * r2))
        cv2.line(frame, p1, p2, (235, 245, 255), rng.randint(2, 5), cv2.LINE_AA)

def render_single_frame(snap, bg_cache):
    cam_x, cam_y, zoom = snap["cam"]
    frame = get_scrolling_bg(bg_cache, cam_x, snap["t"])
    glow = np.zeros((BH, BW, 3), dtype=np.uint8)

    draw_architectural_stage(frame, glow, cam_x, cam_y, zoom, snap["t"], snap["f"])

    if snap["fighters"]:
        zed_cand = [f for f in snap["fighters"] if f["role"] == "zed"]
        if zed_cand:
            zed_fd = zed_cand[0]
            for (cx, cy, cfacing, _) in snap["clones"]:
                clone_fd = dict(zed_fd)
                dx, dy = cx - zed_fd["x"], cy - zed_fd["y"]
                clone_fd["pose"] = {k: (v[0] + dx, v[1] + dy) if isinstance(v, tuple) else v for k, v in zed_fd["pose"].items()}
                clone_fd["x"], clone_fd["y"], clone_fd["facing"], clone_fd["hidden"] = cx, cy, cfacing, False
                draw_fighter_silhouette(frame, glow, clone_fd, cam_x, cam_y, zoom, is_clone=True)

    for fd in snap["fighters"]:
        for (_, _, _, apose, aalpha) in fd["afterimages"]:
            draw_afterimage(frame, apose, fd["color"], cam_x, cam_y, zoom, aalpha)
    for fd in snap["fighters"]:
        draw_fighter_silhouette(frame, glow, fd, cam_x, cam_y, zoom, is_clone=False)

    draw_effects(frame, glow, snap, cam_x, cam_y, zoom)

    glow_blur = cv2.GaussianBlur(glow, (19, 19), 0)
    glow_up = cv2.resize(glow_blur, (OUT_W, OUT_H), interpolation=cv2.INTER_LINEAR)
    cv2.addWeighted(frame, 1.0, glow_up, 0.62, 0, dst=frame)

    if snap.get("kill_cam", False):
        draw_kill_cam_fx(frame, snap["f"])
    return frame

def synthesize_audio(audio_events, duration_s, wav_path):
    """Rich 138 BPM Cyber-Action OST (Pad + Arpeggio + Drum Groove + Sub-Bass) + Layered Anime SFX!"""
    sr = 44100
    n_samples = int(duration_s * sr)
    buf = np.zeros((n_samples, 2), dtype=np.float32)
    t = np.arange(n_samples, dtype=np.float32) / sr

    bpm = 138.0
    bps = bpm / 60.0
    beat = (t * bps) % 1.0
    step16 = ((t * bps * 4.0).astype(np.int32))
    bar = ((t * bps / 4.0).astype(np.int32))

    # 1. Driving Kick + Crisp Snare (beats 1 & 3 / 2 & 4) + 16th Hi-Hat
    kick = np.sin(2.0 * np.pi * (48.0 + 85.0 * np.exp(-beat * 32.0)) * t) * np.exp(-beat * 15.0) * 0.16
    snare_beat = ((t * bps * 0.5 + 0.5) % 1.0)
    rng = np.random.default_rng(77)
    snare_n = rng.standard_normal(n_samples).astype(np.float32)
    snare = (snare_n * 0.5 + np.sin(2.0 * np.pi * 185.0 * t) * 0.5) * np.exp(-snare_beat * 24.0) * 0.11
    hat_beat = (t * bps * 4.0) % 1.0
    hihat = snare_n * np.exp(-hat_beat * 55.0) * 0.035

    # 2. Chord Progression (Am - F - C - G) Sub-Bass + Lush Synth Pad + 16th Arpeggiator!
    roots = np.array([55.0, 43.65, 65.41, 49.0], dtype=np.float32)  # A1, F1, C2, G1
    chords = np.array([
        [220.0, 261.63, 329.63, 440.0],  # Am
        [174.61, 220.0, 261.63, 349.23], # F
        [261.63, 329.63, 392.0, 523.25], # C
        [196.0, 246.94, 293.66, 392.0],  # G
    ], dtype=np.float32)
    c_idx = bar % 4
    root_f = roots[c_idx]
    sidechain = np.clip(beat * 3.5, 0.2, 1.0)
    bass = np.tanh(np.sin(2.0 * np.pi * root_f * t) * 2.4) * sidechain * 0.11

    pad = (np.sin(2.0 * np.pi * chords[c_idx, 0] * t) +
           0.7 * np.sin(2.0 * np.pi * chords[c_idx, 1] * t) +
           0.6 * np.sin(2.0 * np.pi * chords[c_idx, 2] * t)) * 0.032 * sidechain

    arp_f = chords[c_idx, step16 % 4] * 2.0
    arp_env = np.exp(-hat_beat * 10.0)
    arp_l = np.sin(2.0 * np.pi * arp_f * t) * arp_env * 0.045
    arp_r = np.sin(2.0 * np.pi * arp_f * 1.003 * t) * arp_env * 0.045

    buf[:, 0] += kick + snare + hihat + bass + pad + arp_l
    buf[:, 1] += kick + snare + hihat + bass + pad + arp_r

    # 3. Layered Anime Combat SFX Templates
    def make_sfx(stype):
        if stype == "parry":
            # Iconic ringing anime sword-parry bell clang!
            L = int(0.45 * sr)
            tt = np.linspace(0, 0.45, L, dtype=np.float32)
            ring = (np.sin(2*np.pi*2880*tt) + 0.8*np.sin(2*np.pi*4120*tt) + 0.5*np.sin(2*np.pi*5940*tt)) * np.exp(-tt * 9.0)
            impact = np.sin(2*np.pi*180*np.exp(-tt*20)*tt) * np.exp(-tt * 22.0)
            return (ring * 0.45 + impact * 0.55) * 0.65
        elif stype == "kill_boom":
            # Cinematic Finisher Sub-Drop + Time-Warp Whoosh!
            L = int(0.65 * sr)
            tt = np.linspace(0, 0.65, L, dtype=np.float32)
            sub = np.sin(2*np.pi*(120*np.exp(-tt*5.0) + 32)*tt) * np.exp(-tt * 4.5)
            crack = rng.standard_normal(L).astype(np.float32) * np.exp(-tt * 14.0) * 0.45
            return (sub * 0.9 + crack) * 0.85
        elif stype in ("slash", "slash_heavy", "alpha"):
            dur = 0.24 if stype != "slash" else 0.13
            L = int(dur * sr)
            tt = np.linspace(0, dur, L, dtype=np.float32)
            sw = np.sin(2*np.pi*(2400*np.exp(-tt*9.0) + 280)*tt)
            ns = rng.standard_normal(L).astype(np.float32)
            return (sw * 0.6 + ns * 0.35) * np.exp(-tt * (14.0 if dur > 0.2 else 26.0)) * 0.48
        elif stype in ("clash", "block"):
            L = int(0.24 * sr)
            tt = np.linspace(0, 0.24, L, dtype=np.float32)
            ring = np.sin(2*np.pi*2450*tt) + 0.6*np.sin(2*np.pi*3720*tt)
            return ring * np.exp(-tt * 16.0) * 0.36
        elif stype == "hammer_slam":
            L = int(0.48 * sr)
            tt = np.linspace(0, 0.48, L, dtype=np.float32)
            sub = np.sin(2*np.pi*(105*np.exp(-tt*7.0) + 30)*tt)
            rumble = rng.standard_normal(L).astype(np.float32) * np.exp(-tt * 7.5) * 0.55
            return (sub * 0.95 + rumble) * np.exp(-tt * 6.0) * 0.78
        elif stype in ("hit", "heavy_hit"):
            dur = 0.22 if stype == "heavy_hit" else 0.12
            L = int(dur * sr)
            tt = np.linspace(0, dur, L, dtype=np.float32)
            thump = np.sin(2*np.pi*(160*np.exp(-tt*18.0))*tt)
            crack = rng.standard_normal(L).astype(np.float32) * np.exp(-tt*42.0)
            return (thump*0.8 + crack*0.45) * np.exp(-tt*15.0) * (0.68 if stype=="heavy_hit" else 0.42)
        else:
            L = int(0.22 * sr)
            tt = np.linspace(0, 0.22, L, dtype=np.float32)
            return np.sin(2*np.pi*(1100*np.exp(-tt*6.0) + 240)*tt) * np.exp(-tt*11.0) * 0.32

    templates = {k: make_sfx(k) for k in ("parry", "kill_boom", "slash", "slash_heavy", "alpha", "clash", "block", "hammer_slam", "hit", "heavy_hit", "laser", "shuriken", "whoosh", "shadow", "ult", "heal", "charge")}
    for (ts, stype, vol) in audio_events:
        tpl = templates.get(stype, templates["slash"])
        idx = int(ts * sr)
        if 0 <= idx < n_samples:
            end = min(n_samples, idx + len(tpl))
            seg = tpl[:end - idx] * vol
            buf[idx:end, 0] += seg
            buf[idx:end, 1] += seg

    buf = np.tanh(buf * 0.92)
    pcm = (np.clip(buf, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

def worker_render_chunk(args):
    chunk_id, snaps, out_part, crf = args
    bg_cache = {0: build_biome_tile(0), 1: build_biome_tile(1), 2: build_biome_tile(2)}
    cmd = [
        "ffmpeg", "-y", "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{OUT_W}x{OUT_H}", "-pix_fmt", "bgr24", "-r", str(FPS), "-i", "-",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
        "-profile:v", "high", "-level:v", "5.1",
        "-pix_fmt", "yuv420p", out_part
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    for idx, snap in enumerate(snaps):
        frame = render_single_frame(snap, bg_cache)
        proc.stdin.write(frame.tobytes())
        if (idx + 1) % 450 == 0:
            el = time.time() - t0
            print(f"[Worker {chunk_id}] {idx+1}/{len(snaps)} frames ({(idx+1)/el:.2f} fps)", flush=True)
    proc.stdin.close()
    proc.wait()
    el = time.time() - t0
    print(f"[Worker {chunk_id}] DONE {len(snaps)} frames in {el:.1f}s ({len(snaps)/el:.2f} fps)", flush=True)
    return out_part

def render_preview_contact_sheet(frames, out_png):
    bg_cache = {0: build_biome_tile(0), 1: build_biome_tile(1), 2: build_biome_tile(2)}
    # Pick moments: early Yi vs Zed, mid side-scrolling, and a kill_cam frame if available!
    kill_idxs = [s["f"] for s in frames if s.get("kill_cam")]
    k1 = kill_idxs[0] if kill_idxs else 1800
    k2 = kill_idxs[len(kill_idxs)//2] if len(kill_idxs) > 1 else 3600
    sample_indices = [180, 960, k1, 2400, k2, 4800]
    thumbs = []
    for idx in sample_indices:
        fr = render_single_frame(frames[idx], bg_cache)
        th = cv2.resize(fr, (960, 540), interpolation=cv2.INTER_AREA)
        tag = " [KILL-CAM]" if frames[idx].get("kill_cam") else ""
        cv2.putText(th, f"4K60 F{idx} ({idx/FPS:.1f}s){tag}", (20, 44), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2, cv2.LINE_AA)
        thumbs.append(th)
    cv2.imwrite(out_png, np.vstack([np.hstack(thumbs[:3]), np.hstack(thumbs[3:])]))
    print(f"Saved preview: {out_png}")


def main():
    parser = argparse.ArgumentParser(description="Neon Stickman Melee v10 — 4K 60fps Side-Scrolling Exporter")
    parser.add_argument("--preview", action="store_true", help="Render 6-frame QA contact sheet PNG")
    parser.add_argument("--output", default="neon_stickman_melee_v10_4K_60fps.mp4", help="Output MP4 filename")
    parser.add_argument("--crf", type=int, default=19, help="H.264 CRF quality (default: 19)")
    parser.add_argument("--workers", type=int, default=max(1, min(4, os.cpu_count() or 2)), help="Parallel workers")
    parser.add_argument("--seed", type=int, default=2026, help="Random seed")
    args = parser.parse_args()

    sim = CombatSimulator(seed=args.seed)
    frames = sim.run_all()
    if args.preview:
        render_preview_contact_sheet(frames, "preview_v10.png")
        return

    os.makedirs("build_tmp", exist_ok=True)
    wav_path = os.path.join("build_tmp", "audio.wav")
    synthesize_audio(sim.audio_events, TOTAL_FRAMES / FPS, wav_path)

    n_workers = max(1, args.workers)
    chunk_size = (len(frames) + n_workers - 1) // n_workers
    tasks, part_files = [], []
    for i in range(n_workers):
        chunk = frames[i * chunk_size:(i + 1) * chunk_size]
        if not chunk:
            continue
        pfile = os.path.join("build_tmp", f"part_{i}.mp4")
        part_files.append(pfile)
        tasks.append((i, chunk, pfile, args.crf))

    with mp.Pool(len(tasks)) as pool:
        pool.map(worker_render_chunk, tasks)

    concat_txt = os.path.join("build_tmp", "concat.txt")
    with open(concat_txt, "w") as f:
        for pf in part_files:
            f.write(f"file '{os.path.abspath(pf)}'\n")

    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt,
        "-i", wav_path, "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", "-shortest", args.output
    ], check=True)
    print(f"Exported: {args.output}")

if __name__ == "__main__":
    main()
