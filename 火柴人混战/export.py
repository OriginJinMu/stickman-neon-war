#!/usr/bin/env python3
import argparse
import os
import sys
import math
import time
import wave
import struct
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
BW, BH = 960, 540  # 1/4 res bloom buffer

def blend_color(c1, c2, t):
    return (
        int(c1[0] * (1 - t) + c2[0] * t),
        int(c1[1] * (1 - t) + c2[1] * t),
        int(c1[2] * (1 - t) + c2[2] * t),
    )

def scale_color(c, s):
    return (min(255, int(c[0] * s)), min(255, int(c[1] * s)), min(255, int(c[2] * s)))

def build_act_background(act: int):
    """Pre-render a rich, high-detail 4K parallax background canvas (4600 x 2160) for each act."""
    bg_w, bg_h = 4600, OUT_H
    rng = random.Random(100 + act * 77)

    # 1. Atmospheric Sky Gradient
    y_norm = np.linspace(0.0, 1.0, bg_h, dtype=np.float32)[:, None]
    if act == 0:
        # Neon Rain Overpass: deep midnight blue -> teal-indigo horizon
        top_c = np.array([26, 12, 8], dtype=np.float32)       # BGR
        mid_c = np.array([48, 26, 14], dtype=np.float32)
        bot_c = np.array([32, 22, 16], dtype=np.float32)
        moon_c = (255, 220, 160)
        accent_c = (240, 185, 60)
        accent2_c = (180, 90, 255)
    elif act == 1:
        # Crimson Moon Rooftop: deep plum -> dark crimson horizon
        top_c = np.array([22, 10, 22], dtype=np.float32)
        mid_c = np.array([34, 18, 52], dtype=np.float32)
        bot_c = np.array([26, 14, 34], dtype=np.float32)
        moon_c = (95, 110, 255)
        accent_c = (70, 95, 255)
        accent2_c = (110, 210, 255)
    else:
        # Storm Core Citadel: deep electric violet-navy -> charged cyan-violet horizon
        top_c = np.array([28, 10, 18], dtype=np.float32)
        mid_c = np.array([62, 24, 42], dtype=np.float32)
        bot_c = np.array([38, 18, 26], dtype=np.float32)
        moon_c = (255, 175, 115)
        accent_c = (255, 160, 50)
        accent2_c = (210, 80, 255)

    grad = np.zeros((bg_h, 1, 3), dtype=np.float32)
    mask1 = y_norm < 0.65
    t1 = np.clip(y_norm / 0.65, 0, 1)
    t2 = np.clip((y_norm - 0.65) / 0.35, 0, 1)
    grad = np.where(mask1[:, :, None], top_c * (1 - t1[:, :, None]) + mid_c * t1[:, :, None],
                    mid_c * (1 - t2[:, :, None]) + bot_c * t2[:, :, None])
    bg = np.repeat(grad.astype(np.uint8), bg_w, axis=1)

    # 2. Subtle Stars / High-altitude Cyber Dust
    for _ in range(180):
        sx = rng.randint(0, bg_w - 1)
        sy = rng.randint(40, int(bg_h * 0.55))
        br = rng.randint(90, 190)
        cv2.circle(bg, (sx, sy), rng.choice([1, 2, 2]), (br, br, br), -1, cv2.LINE_AA)

    # 3. Atmospheric Mega-Moon / Orbital Citadel Core (soft, atmospheric, non-distracting!)
    mx = int(bg_w * (0.64 if act == 0 else (0.50 if act == 1 else 0.50)))
    my = int(bg_h * (0.28 if act != 2 else 0.32))
    mr = 300 if act == 1 else 250
    moon_layer = np.zeros_like(bg)
    cv2.circle(moon_layer, (mx, my), mr + 90, scale_color(moon_c, 0.22), -1, cv2.LINE_AA)
    cv2.circle(moon_layer, (mx, my), mr, scale_color(moon_c, 0.50), -1, cv2.LINE_AA)
    cv2.circle(moon_layer, (mx, my), int(mr * 0.88), scale_color(moon_c, 0.72), -1, cv2.LINE_AA)
    # Subtle tech rings around moon
    cv2.ellipse(moon_layer, (mx, my), (mr + 120, int(mr * 0.32)), -14, 0, 360, scale_color(accent_c, 0.45), 4, cv2.LINE_AA)
    moon_layer = cv2.GaussianBlur(moon_layer, (41, 41), 0)
    cv2.add(bg, moon_layer, dst=bg)
    # Crisp thin inner moon rim
    cv2.circle(bg, (mx, my), mr, scale_color(moon_c, 0.55), 3, cv2.LINE_AA)

    # 4. Sweeping Volumetric Sky Light Beams
    beam_layer = np.zeros_like(bg)
    for bx in range(400, bg_w, 900):
        tilt = rng.randint(-420, 420)
        pts = np.array([[bx, bg_h], [bx + 120, bg_h], [bx + 360 + tilt, 0], [bx + 140 + tilt, 0]], np.int32)
        cv2.fillPoly(beam_layer, [pts], scale_color(accent_c, 0.10))
    beam_layer = cv2.GaussianBlur(beam_layer, (51, 51), 0)
    cv2.add(bg, beam_layer, dst=bg)

    # 5. Far Skyline Silhouette (Detailed Skyscrapers + Lit Windows + Spires)
    x = 0
    while x < bg_w:
        bw = rng.randint(120, 290)
        bh = rng.randint(480, 1060)
        by = bg_h - 260 - bh
        b_col = (22, 16, 14) if act == 0 else ((24, 14, 24) if act == 1 else (26, 15, 22))
        cv2.rectangle(bg, (x, by), (x + bw, bg_h), b_col, -1)
        # Beveled roof / spire
        if rng.random() < 0.45:
            cv2.line(bg, (x + bw // 2, by), (x + bw // 2, by - rng.randint(80, 210)), scale_color(accent_c, 0.4), 3, cv2.LINE_AA)
            cv2.circle(bg, (x + bw // 2, by - 20), 4, accent2_c, -1, cv2.LINE_AA)
        # Subtle neon cornice strip
        cv2.line(bg, (x + 6, by + 6), (x + bw - 6, by + 6), scale_color(accent_c, 0.38), 3, cv2.LINE_AA)
        # Illuminated window grid
        win_col = scale_color(accent_c, 0.34) if rng.random() < 0.65 else scale_color(accent2_c, 0.30)
        for wy in range(by + 36, bg_h - 360, 38):
            if rng.random() < 0.72:
                for wx in range(x + 22, x + bw - 26, 30):
                    if rng.random() < 0.48:
                        cv2.rectangle(bg, (wx, wy), (wx + 12, wy + 18), win_col, -1)
        x += bw + rng.randint(18, 65)

    # 6. Midground Cyber-Architectural Arches & Steel Bridge Trusses
    arch_y = bg_h - 520
    arch_col = (18, 14, 16)
    cv2.rectangle(bg, (0, arch_y), (bg_w, arch_y + 32), arch_col, -1)
    cv2.line(bg, (0, arch_y + 4), (bg_w, arch_y + 4), scale_color(accent_c, 0.32), 3, cv2.LINE_AA)
    for ax in range(260, bg_w, 640):
        # Diagonal steel truss legs
        cv2.line(bg, (ax, arch_y + 32), (ax - 120, bg_h), arch_col, 24, cv2.LINE_AA)
        cv2.line(bg, (ax, arch_y + 32), (ax + 120, bg_h), arch_col, 24, cv2.LINE_AA)
        cv2.ellipse(bg, (ax + 320, arch_y + 190), (220, 155), 0, 180, 360, arch_col, 20, cv2.LINE_AA)
        # Vertical holo-banner accent
        if rng.random() < 0.55:
            bx = ax + rng.randint(-60, 60)
            cv2.rectangle(bg, (bx, arch_y - 240), (bx + 44, arch_y - 20), (14, 18, 28), -1)
            cv2.rectangle(bg, (bx, arch_y - 240), (bx + 44, arch_y - 20), scale_color(accent2_c, 0.55), 2, cv2.LINE_AA)
            for ly in range(arch_y - 215, arch_y - 40, 26):
                cv2.line(bg, (bx + 10, ly), (bx + 34, ly), scale_color(accent2_c, 0.65), 3, cv2.LINE_AA)

    # 7. Subtle Horizon Mist Glow (separates background cleanly from foreground fighters!)
    mist = np.zeros_like(bg)
    cv2.rectangle(mist, (0, bg_h - 540), (bg_w, bg_h - 240), scale_color(accent_c, 0.14), -1)
    mist = cv2.GaussianBlur(mist, (99, 99), 0)
    cv2.add(bg, mist, dst=bg)

    return bg

def world_to_screen(wx, wy, cam_x, cam_y, zoom):
    sx = (wx - cam_x) * zoom + OUT_W * 0.5
    sy = (wy - cam_y) * zoom + OUT_H * 0.5
    return int(round(sx)), int(round(sy))

def draw_architectural_stage(frame, glow, cam_x, cam_y, zoom, act, frame_idx):
    """Draw the reflective cyber-steel ground deck & structurally grounded architectural platforms."""
    accent = (240, 190, 55) if act == 0 else ((85, 115, 255) if act == 1 else (255, 165, 60))
    accent_dim = scale_color(accent, 0.45)

    # 1. Ground Floor (Solid Cyber-Steel Deck with Bevel + Energy Conduit Grid)
    gx1, gy = world_to_screen(-400, GROUND_Y, cam_x, cam_y, zoom)
    gx2, _  = world_to_screen(WORLD_W + 400, GROUND_Y, cam_x, cam_y, zoom)
    gy_bot = OUT_H
    if gy < OUT_H:
        # Dark metallic floor body
        cv2.rectangle(frame, (0, gy), (OUT_W, gy_bot), (16, 14, 18), -1)
        # Subtle perspective grid lines on floor deck
        for wx in range(0, int(WORLD_W) + 400, 320):
            px, _ = world_to_screen(wx, GROUND_Y, cam_x, cam_y, zoom)
            px_b, _ = world_to_screen(wx + (wx - cam_x) * 0.45, GROUND_Y + 380, cam_x, cam_y, zoom)
            cv2.line(frame, (px, gy + 10), (px_b, gy_bot), (32, 30, 42), 2, cv2.LINE_AA)
        # Recessed underside energy strip
        cv2.rectangle(frame, (0, gy + 14), (OUT_W, gy + 24), (28, 34, 48), -1)
        # Razor-sharp top floor edge + bloom
        cv2.line(frame, (0, gy), (OUT_W, gy), accent, max(4, int(5 * zoom)), cv2.LINE_AA)
        cv2.line(frame, (0, gy + 2), (OUT_W, gy + 2), (245, 250, 255), max(2, int(2 * zoom)), cv2.LINE_AA)
        cv2.line(glow, (0, gy // 4), (BW, gy // 4), scale_color(accent, 0.8), 3, cv2.LINE_AA)

    # 2. Architectural Platforms (Structurally grounded bridges & hover decks!)
    for plat in PLATFORMS:
        x1, y1 = world_to_screen(plat["x1"], plat["y"], cam_x, cam_y, zoom)
        x2, _  = world_to_screen(plat["x2"], plat["y"], cam_x, cam_y, zoom)
        if x2 < -100 or x1 > OUT_W + 100:
            continue
        deck_h = max(18, int(30 * zoom))
        bevel = max(12, int(24 * zoom))

        # Support structures first (behind deck)
        if plat["type"] == "bridge":
            # Solid vertical architectural steel support pillars + cross-bracing down to GROUND_Y!
            _, gnd_sy = world_to_screen(plat["x1"], GROUND_Y, cam_x, cam_y, zoom)
            for px_w in plat["pillars"]:
                px, _ = world_to_screen(px_w, plat["y"], cam_x, cam_y, zoom)
                pw = max(10, int(18 * zoom))
                cv2.rectangle(frame, (px - pw, y1 + deck_h), (px + pw, gnd_sy), (20, 22, 32), -1)
                cv2.rectangle(frame, (px - pw, y1 + deck_h), (px + pw, gnd_sy), (44, 52, 72), 2, cv2.LINE_AA)
                # Diagonal reinforcement brackets under deck
                br = max(24, int(52 * zoom))
                cv2.line(frame, (px - pw, y1 + deck_h + br), (px - pw - br, y1 + deck_h), (38, 46, 66), max(4, int(6 * zoom)), cv2.LINE_AA)
                cv2.line(frame, (px + pw, y1 + deck_h + br), (px + pw + br, y1 + deck_h), (38, 46, 66), max(4, int(6 * zoom)), cv2.LINE_AA)
                # Subtle vertical neon conduit line inside pillar
                cv2.line(frame, (px, y1 + deck_h + 10), (px, gnd_sy - 10), accent_dim, 2, cv2.LINE_AA)
        else:
            # Hover deck: twin anti-grav thruster pods + soft downward thruster light cones!
            pulse = 0.78 + 0.22 * math.sin(frame_idx * 0.18 + plat["x1"] * 0.01)
            for frac in (0.18, 0.82):
                tx = int(x1 + (x2 - x1) * frac)
                pod_w = max(20, int(36 * zoom))
                pod_h = max(10, int(18 * zoom))
                cone_h = max(40, int(95 * zoom * pulse))
                # Thruster light cone on glow buffer
                cone_pts = np.array([
                    [(tx - pod_w // 2) // 4, (y1 + deck_h) // 4],
                    [(tx + pod_w // 2) // 4, (y1 + deck_h) // 4],
                    [(tx + int(pod_w * 0.9)) // 4, (y1 + deck_h + cone_h) // 4],
                    [(tx - int(pod_w * 0.9)) // 4, (y1 + deck_h + cone_h) // 4],
                ], np.int32)
                cv2.fillPoly(glow, [cone_pts], scale_color(accent, 0.45 * pulse))
                # Metallic thruster housing
                cv2.rectangle(frame, (tx - pod_w // 2, y1 + deck_h - 2), (tx + pod_w // 2, y1 + deck_h + pod_h), (28, 34, 48), -1)
                cv2.line(frame, (tx - pod_w // 2 + 4, y1 + deck_h + pod_h), (tx + pod_w // 2 - 4, y1 + deck_h + pod_h), accent, max(3, int(4 * zoom)), cv2.LINE_AA)

        # Solid beveled metallic platform deck polygon
        poly = np.array([
            [x1, y1],
            [x2, y1],
            [x2 - bevel, y1 + deck_h],
            [x1 + bevel, y1 + deck_h],
        ], np.int32)
        cv2.fillPoly(frame, [poly], (22, 26, 38))
        cv2.polylines(frame, [poly], True, (56, 68, 92), max(2, int(3 * zoom)), cv2.LINE_AA)

        # Underside structural truss segments
        step = max(40, int(90 * zoom))
        for tx in range(x1 + bevel + 10, x2 - bevel - 10, step):
            cv2.line(frame, (tx, y1 + 8), (tx + step // 2, y1 + deck_h - 3), (38, 46, 64), 2, cv2.LINE_AA)

        # Crisp glowing top landing rail (integrated into the solid deck, NOT a floating bare line!)
        cv2.line(frame, (x1 + 4, y1 + 2), (x2 - 4, y1 + 2), accent, max(4, int(5 * zoom)), cv2.LINE_AA)
        cv2.line(frame, (x1 + 12, y1 + 2), (x2 - 12, y1 + 2), (245, 250, 255), max(1, int(2 * zoom)), cv2.LINE_AA)
        cv2.line(glow, (x1 // 4, y1 // 4), (x2 // 4, y1 // 4), scale_color(accent, 0.75), 2, cv2.LINE_AA)

def draw_tapered_limb(frame, p1, p2, r1, r2, fill_c, edge_c, edge_w):
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    d = math.hypot(dx, dy)
    if d < 1e-3:
        return
    nx, ny = -dy / d, dx / d
    # Outer neon capsule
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
    # Inner solid black core (clean 《火柴人联盟》 silhouette!)
    pts_i = np.array([
        [int(p1[0] + nx * r1), int(p1[1] + ny * r1)],
        [int(p2[0] + nx * r2), int(p2[1] + ny * r2)],
        [int(p2[0] - nx * r2), int(p2[1] - ny * r2)],
        [int(p1[0] - nx * r1), int(p1[1] - ny * r1)],
    ], np.int32)
    cv2.fillPoly(frame, [pts_i], fill_c, cv2.LINE_AA)
    cv2.circle(frame, p1, max(1, int(r1)), fill_c, -1, cv2.LINE_AA)
    cv2.circle(frame, p2, max(1, int(r2)), fill_c, -1, cv2.LINE_AA)

def draw_fighter_silhouette(frame, glow, fd, cam_x, cam_y, zoom, is_clone=False, alpha_override=None):
    """Draw a 《火柴人联盟》-style razor-sharp black silhouette + neon-edged fighter with iconic gear & weapons."""
    if fd.get("hidden", False):
        return

    pose = fd["pose"]
    role = fd["role"]
    f = fd["facing"]
    c1 = fd["color"]
    c2 = fd["color2"]
    flash = fd.get("flash", False)

    if flash:
        edge_c = (255, 255, 255)
        fill_c = scale_color(c1, 0.45)
    elif is_clone:
        edge_c = c2
        fill_c = (24, 10, 28)
    else:
        edge_c = c1
        fill_c = (8, 9, 14)  # Pure 《火柴人联盟》 pitch-black solid core!

    def pt(key):
        return world_to_screen(pose[key][0], pose[key][1], cam_x, cam_y, zoom)

    hip = pt("hip")
    sh = pt("sh")
    head = pt("head")
    lknee, lfoot = pt("lknee"), pt("lfoot")
    rknee, rfoot = pt("rknee"), pt("rfoot")
    lelbow, lhand = pt("lelbow"), pt("lhand")
    relbow, rhand = pt("relbow"), pt("rhand")

    ew = max(2, int(3.2 * zoom))
    z = zoom

    # 0. Subtle wet-floor reflection when close to GROUND_Y
    if not is_clone and abs(fd["y"] - GROUND_Y) < 260.0:
        rx, ry = world_to_screen(fd["x"], GROUND_Y + 26, cam_x, cam_y, zoom)
        cv2.ellipse(glow, (rx // 4, ry // 4), (max(6, int(32 * z)), max(2, int(7 * z))), 0, 0, 360, scale_color(c1, 0.35), -1, cv2.LINE_AA)

    # 1. Angel Wings (behind torso!) — graceful arched 8-feather Seraphim wings!
    if role == "angel" and not is_clone:
        wp = fd["wing_phase"]
        flap = math.sin(wp) * 0.24
        for side in (-1, 1):
            # Wing arch joint curving up & out from shoulder
            w_joint = (int(sh[0] + side * 62 * z), int(sh[1] - (52 + flap * 45) * z))
            cv2.line(frame, sh, w_joint, c2, max(3, int(4 * z)), cv2.LINE_AA)
            for fi in range(8):
                # Sweep outward & gracefully downward like real angel wings!
                base_a = (-0.35 + fi * 0.19 - flap * 0.6)
                ang = (math.pi - base_a) if side < 0 else base_a
                flen = (185.0 - fi * 13.0) * z
                root_x = int(sh[0] + (w_joint[0] - sh[0]) * (1.0 - fi * 0.09))
                root_y = int(sh[1] + (w_joint[1] - sh[1]) * (1.0 - fi * 0.09))
                fx = int(root_x + math.cos(ang) * flen)
                fy = int(root_y + math.sin(ang) * flen)
                mx = int(root_x + math.cos(ang - side * 0.10) * flen * 0.55)
                my = int(root_y + math.sin(ang - side * 0.10) * flen * 0.55)
                fpoly = np.array([
                    [root_x, root_y],
                    [mx, my],
                    [fx, fy],
                    [int(root_x + math.cos(ang + side * 0.08) * flen * 0.45), int(root_y + math.sin(ang + side * 0.08) * flen * 0.45)]
                ], np.int32)
                fc = blend_color(c1, c2, fi / 7.0)
                cv2.fillPoly(frame, [fpoly], (18, 12, 24), cv2.LINE_AA)
                cv2.polylines(frame, [fpoly], True, fc, max(2, int(2.5 * z)), cv2.LINE_AA)
                cv2.line(glow, (root_x // 4, root_y // 4), (fx // 4, fy // 4), scale_color(fc, 0.55), 2, cv2.LINE_AA)

    # 2. Verlet Cape / Scarf / Headband (behind torso)
    if not is_clone:
        if role in ("hammer", "zed", "archer"):
            cape_pts = [world_to_screen(p[0], p[1], cam_x, cam_y, zoom) for p in fd["cape"]]
            for i in range(len(cape_pts) - 1):
                w1 = max(2, int((20 - i * 2.5) * z))
                w2 = max(2, int((17 - i * 2.5) * z))
                draw_tapered_limb(frame, cape_pts[i], cape_pts[i+1], w1 * 0.5, w2 * 0.5, (14, 12, 20), c2 if role == "hammer" else c1, max(1, int(2 * z)))
                cv2.line(glow, (cape_pts[i][0] // 4, cape_pts[i][1] // 4), (cape_pts[i+1][0] // 4, cape_pts[i+1][1] // 4), scale_color(c2, 0.45), 2, cv2.LINE_AA)
        if role == "yi":
            hb_pts = [world_to_screen(p[0], p[1], cam_x, cam_y, zoom) for p in fd["headband"]]
            arr = np.array(hb_pts, np.int32)
            cv2.polylines(frame, [arr], False, c1, max(4, int(7 * z)), cv2.LINE_AA)
            cv2.polylines(frame, [arr], False, (240, 255, 245), max(1, int(2 * z)), cv2.LINE_AA)
            cv2.polylines(glow, [arr // 4], False, scale_color(c1, 0.85), 2, cv2.LINE_AA)

    # 3. Back Arm & Legs (Tapered solid black silhouette + crisp neon rim)
    draw_tapered_limb(frame, sh, lelbow, 11 * z, 9 * z, fill_c, edge_c, ew)
    draw_tapered_limb(frame, lelbow, lhand, 9 * z, 7 * z, fill_c, edge_c, ew)

    draw_tapered_limb(frame, hip, lknee, 15 * z, 11 * z, fill_c, edge_c, ew)
    draw_tapered_limb(frame, lknee, lfoot, 11 * z, 8 * z, fill_c, edge_c, ew)
    draw_tapered_limb(frame, hip, rknee, 15 * z, 11 * z, fill_c, edge_c, ew)
    draw_tapered_limb(frame, rknee, rfoot, 11 * z, 8 * z, fill_c, edge_c, ew)

    # 4. Athletic Tapered Torso + Shoulder Pauldrons
    draw_tapered_limb(frame, hip, sh, 17 * z, 24 * z, fill_c, edge_c, ew)
    # Glowing core chest emblem
    cx, cy = (hip[0] + sh[0]) // 2, (hip[1] + sh[1]) // 2
    cv2.circle(frame, (cx, cy), max(3, int(6 * z)), c2, -1, cv2.LINE_AA)

    # Shoulder armor spikes for Yi, Zed, Hammer
    if role in ("yi", "zed", "hammer"):
        sp_pts = np.array([
            [sh[0] - int(22 * z * f), sh[1] - int(6 * z)],
            [sh[0] - int(36 * z * f), sh[1] - int(22 * z)],
            [sh[0] + int(18 * z * f), sh[1] - int(14 * z)],
            [sh[0] + int(12 * z * f), sh[1] + int(10 * z)],
        ], np.int32)
        cv2.fillPoly(frame, [sp_pts], fill_c, cv2.LINE_AA)
        cv2.polylines(frame, [sp_pts], True, edge_c, ew, cv2.LINE_AA)

    # 5. Head & Iconic 《火柴人联盟》 Helmets / Goggles / Halo!
    hr = max(12, int(pose["head_r"] * z))
    cv2.circle(frame, head, hr, fill_c, -1, cv2.LINE_AA)
    cv2.circle(frame, head, hr, edge_c, ew, cv2.LINE_AA)

    if role == "yi":
        # 剑圣 Iconic 7-lens glowing multi-eye emerald goggles!
        gx = head[0] + int(hr * 0.42 * f)
        gy = head[1] - int(hr * 0.12)
        lens_offsets = [(-4, -9), (4, -9), (-7, -1), (0, -2), (7, -1), (-3, 7), (4, 7)]
        for ox, oy in lens_offsets:
            lx = gx + int(ox * z * 0.9)
            ly = gy + int(oy * z * 0.9)
            cv2.circle(frame, (lx, ly), max(2, int(3.8 * z)), c2, -1, cv2.LINE_AA)
            cv2.circle(frame, (lx, ly), max(1, int(1.8 * z)), (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(glow, (gx // 4, gy // 4), max(4, int(9 * z)), scale_color(c2, 0.95), -1, cv2.LINE_AA)
    elif role == "zed":
        # 劫 Horned Shinobi Helmet + Glowing Crimson Visor Eyes!
        h_pts = np.array([
            [head[0] - int(hr * 0.5 * f), head[1] - hr],
            [head[0] - int(hr * 1.15 * f), head[1] - int(hr * 1.85)],
            [head[0] + int(hr * 0.25 * f), head[1] - int(hr * 0.95)],
        ], np.int32)
        cv2.fillPoly(frame, [h_pts], fill_c, cv2.LINE_AA)
        cv2.polylines(frame, [h_pts], True, edge_c, ew, cv2.LINE_AA)
        # Sharp glowing crimson eye slit
        ex1 = head[0] + int(hr * 0.15 * f)
        ex2 = head[0] + int(hr * 0.85 * f)
        ey = head[1] - int(hr * 0.15)
        cv2.line(frame, (ex1, ey), (ex2, ey - int(4 * z)), (255, 255, 255), max(2, int(4 * z)), cv2.LINE_AA)
        cv2.line(frame, (ex1, ey), (ex2, ey - int(4 * z)), c1, max(3, int(6 * z)), cv2.LINE_AA)
        cv2.circle(glow, (ex2 // 4, ey // 4), max(3, int(7 * z)), scale_color(c1, 0.95), -1, cv2.LINE_AA)
    elif role == "hammer":
        # Corrupted Knight Horned Crown
        for s in (-1, 1):
            p1 = (head[0] + int(s * hr * 0.6), head[1] - int(hr * 0.7))
            p2 = (head[0] + int(s * hr * 1.4), head[1] - int(hr * 1.8))
            cv2.line(frame, p1, p2, c1, max(3, int(5 * z)), cv2.LINE_AA)
        # Glowing visor slit
        cv2.line(frame, (head[0], head[1] - int(2 * z)), (head[0] + int(hr * 0.8 * f), head[1] - int(2 * z)), c2, max(3, int(5 * z)), cv2.LINE_AA)
    elif role == "angel":
        # Glowing Golden Angel Halo!
        hy = head[1] - int(hr * 1.65)
        cv2.ellipse(frame, (head[0], hy), (int(hr * 1.15), int(hr * 0.36)), 0, 0, 360, c2, max(3, int(4 * z)), cv2.LINE_AA)
        cv2.ellipse(glow, (head[0] // 4, hy // 4), (max(4, int(hr * 0.3)), max(2, int(hr * 0.1))), 0, 0, 360, scale_color(c2, 0.9), 2, cv2.LINE_AA)
    elif role == "funnel":
        # Sleek Cyber Visor
        cv2.line(frame, (head[0] - int(hr * 0.1 * f), head[1] - int(3 * z)), (head[0] + int(hr * 0.9 * f), head[1] - int(3 * z)), c2, max(4, int(6 * z)), cv2.LINE_AA)
    elif role == "archer":
        # Ranger Hood Point
        hood = np.array([
            [head[0] - int(hr * 1.2 * f), head[1] - int(hr * 0.3)],
            [head[0] - int(hr * 0.2 * f), head[1] - int(hr * 1.25)],
            [head[0] + int(hr * 0.9 * f), head[1] - int(hr * 0.5)],
        ], np.int32)
        cv2.polylines(frame, [hood], False, c1, ew, cv2.LINE_AA)

    # 6. Front Arm + Iconic Detailed Weapon!
    draw_tapered_limb(frame, sh, relbow, 11 * z, 9 * z, fill_c, edge_c, ew)
    draw_tapered_limb(frame, relbow, rhand, 9 * z, 7 * z, fill_c, edge_c, ew)

    wang = pose["w_ang"]
    dx_w, dy_w = math.cos(wang), math.sin(wang)
    nx_w, ny_w = -dy_w, dx_w

    if role == "yi":
        # Wide serrated neon Katana / Greatsword!
        blen = 175.0 * z
        tip = (int(rhand[0] + dx_w * blen), int(rhand[1] + dy_w * blen))
        hilt = (int(rhand[0] - dx_w * 34 * z), int(rhand[1] - dy_w * 34 * z))
        # Guard
        g1 = (int(rhand[0] + nx_w * 16 * z), int(rhand[1] + ny_w * 16 * z))
        g2 = (int(rhand[0] - nx_w * 16 * z), int(rhand[1] - ny_w * 16 * z))
        cv2.line(frame, hilt, rhand, c2, max(4, int(6 * z)), cv2.LINE_AA)
        cv2.line(frame, g1, g2, c2, max(4, int(6 * z)), cv2.LINE_AA)
        # Wide blade polygon
        b_poly = np.array([
            [int(rhand[0] + nx_w * 9 * z), int(rhand[1] + ny_w * 9 * z)],
            [int(rhand[0] + dx_w * blen * 0.82 + nx_w * 11 * z), int(rhand[1] + dy_w * blen * 0.82 + ny_w * 11 * z)],
            [tip[0], tip[1]],
            [int(rhand[0] + dx_w * blen * 0.86 - nx_w * 5 * z), int(rhand[1] + dy_w * blen * 0.86 - ny_w * 5 * z)],
            [int(rhand[0] - nx_w * 5 * z), int(rhand[1] - ny_w * 5 * z)],
        ], np.int32)
        cv2.fillPoly(frame, [b_poly], (18, 34, 26), cv2.LINE_AA)
        cv2.polylines(frame, [b_poly], True, c1, max(3, int(4 * z)), cv2.LINE_AA)
        cv2.line(frame, rhand, tip, (240, 255, 245), max(2, int(2.5 * z)), cv2.LINE_AA)
        cv2.line(glow, (rhand[0] // 4, rhand[1] // 4), (tip[0] // 4, tip[1] // 4), scale_color(c1, 0.9), 3, cv2.LINE_AA)

    elif role == "zed":
        # Twin Forearm Wrist-Blades (双腕刃)!
        for (elb, hnd) in [(relbow, rhand), (lelbow, lhand)]:
            ba = math.atan2(hnd[1] - elb[1], hnd[0] - elb[0])
            bdx, bdy = math.cos(ba), math.sin(ba)
            bnx, bny = -bdy, bdx
            btip = (int(hnd[0] + bdx * 92 * z), int(hnd[1] + bdy * 92 * z))
            bpoly = np.array([
                [int(hnd[0] + bnx * 12 * z), int(hnd[1] + bny * 12 * z)],
                [btip[0], btip[1]],
                [int(hnd[0] - bnx * 5 * z), int(hnd[1] - bny * 5 * z)],
            ], np.int32)
            cv2.fillPoly(frame, [bpoly], (24, 10, 18), cv2.LINE_AA)
            cv2.polylines(frame, [bpoly], True, c1 if not is_clone else c2, max(2, int(3.5 * z)), cv2.LINE_AA)
            cv2.line(frame, hnd, btip, (255, 235, 240), max(1, int(2 * z)), cv2.LINE_AA)
            cv2.line(glow, (hnd[0] // 4, hnd[1] // 4), (btip[0] // 4, btip[1] // 4), scale_color(c1 if not is_clone else c2, 0.85), 2, cv2.LINE_AA)

    elif role == "hammer":
        # Massive Runed Plasma Warhammer!
        hlen = 175.0 * z
        htip = (int(rhand[0] + dx_w * hlen), int(rhand[1] + dy_w * hlen))
        hbot = (int(rhand[0] - dx_w * 55 * z), int(rhand[1] - dy_w * 55 * z))
        cv2.line(frame, hbot, htip, (180, 210, 225), max(6, int(9 * z)), cv2.LINE_AA)
        cv2.line(frame, hbot, htip, c1, max(2, int(3 * z)), cv2.LINE_AA)
        # Heavy armored hammer head
        hw, hh = 36 * z, 54 * z
        hpoly = np.array([
            [int(htip[0] - dx_w * hw + nx_w * hh), int(htip[1] - dy_w * hw + ny_w * hh)],
            [int(htip[0] + dx_w * hw + nx_w * hh), int(htip[1] + dy_w * hw + ny_w * hh)],
            [int(htip[0] + dx_w * hw - nx_w * hh), int(htip[1] + dy_w * hw - ny_w * hh)],
            [int(htip[0] - dx_w * hw - nx_w * hh), int(htip[1] - dy_w * hw - ny_w * hh)],
        ], np.int32)
        cv2.fillPoly(frame, [hpoly], (16, 22, 32), cv2.LINE_AA)
        cv2.polylines(frame, [hpoly], True, c1, max(4, int(5 * z)), cv2.LINE_AA)
        # Crimson-cyan glowing core vents on hammer head
        cv2.circle(frame, htip, max(6, int(14 * z)), c2, -1, cv2.LINE_AA)
        cv2.circle(glow, (htip[0] // 4, htip[1] // 4), max(8, int(20 * z)), scale_color(c1, 0.9), -1, cv2.LINE_AA)

    elif role == "angel":
        # Ornate Winged Energy Lance!
        llen = 195.0 * z
        ltip = (int(rhand[0] + dx_w * llen), int(rhand[1] + dy_w * llen))
        lbot = (int(rhand[0] - dx_w * 65 * z), int(rhand[1] - dy_w * 65 * z))
        cv2.line(frame, lbot, ltip, c2, max(4, int(6 * z)), cv2.LINE_AA)
        # Lance tip cone
        lpoly = np.array([
            [int(rhand[0] + dx_w * llen * 0.65 + nx_w * 16 * z), int(rhand[1] + dy_w * llen * 0.65 + ny_w * 16 * z)],
            [ltip[0], ltip[1]],
            [int(rhand[0] + dx_w * llen * 0.65 - nx_w * 16 * z), int(rhand[1] + dy_w * llen * 0.65 - ny_w * 16 * z)],
        ], np.int32)
        cv2.fillPoly(frame, [lpoly], (28, 14, 28), cv2.LINE_AA)
        cv2.polylines(frame, [lpoly], True, c1, max(3, int(4 * z)), cv2.LINE_AA)
        cv2.line(glow, (rhand[0] // 4, rhand[1] // 4), (ltip[0] // 4, ltip[1] // 4), scale_color(c1, 0.85), 3, cv2.LINE_AA)

    elif role == "archer":
        # Dual-Bladed Recurve Energy Bow!
        bow_c = lhand if fd["state"] in ("skill1", "skill2", "ult") else rhand
        b_rad = int(84 * z)
        top_tip = (int(bow_c[0] - 24 * z * f), int(bow_c[1] - b_rad))
        bot_tip = (int(bow_c[0] - 24 * z * f), int(bow_c[1] + b_rad))
        mid_out = (int(bow_c[0] + 34 * z * f), bow_c[1])
        # Bowstring
        cv2.line(frame, top_tip, bot_tip, (240, 245, 255), max(1, int(2 * z)), cv2.LINE_AA)
        # Bladed recurve limbs
        bpts = np.array([top_tip, (int(bow_c[0] + 22 * z * f), int(bow_c[1] - b_rad * 0.5)), mid_out,
                         (int(bow_c[0] + 22 * z * f), int(bow_c[1] + b_rad * 0.5)), bot_tip], np.int32)
        cv2.polylines(frame, [bpts], False, c1, max(5, int(7 * z)), cv2.LINE_AA)
        cv2.polylines(frame, [bpts], False, c2, max(2, int(2.5 * z)), cv2.LINE_AA)
        cv2.polylines(glow, [bpts // 4], False, scale_color(c1, 0.85), 2, cv2.LINE_AA)

    # 7. Funnels (6 detailed winged Bit/Funnel drones with targeting rings!)
    if role == "funnel" and fd.get("funnels") and not is_clone:
        for (fx_w, fy_w, fang) in fd["funnels"]:
            fx, fy = world_to_screen(fx_w, fy_w, cam_x, cam_y, zoom)
            r_fn = max(8, int(18 * z))
            # Winged diamond drone body
            d_pts = np.array([
                [fx + int(r_fn * 1.4 * f), fy],
                [fx - int(r_fn * 0.5 * f), fy - r_fn],
                [fx - int(r_fn * 1.2 * f), fy],
                [fx - int(r_fn * 0.5 * f), fy + r_fn],
            ], np.int32)
            cv2.fillPoly(frame, [d_pts], (16, 24, 38), cv2.LINE_AA)
            cv2.polylines(frame, [d_pts], True, c1, max(2, int(3 * z)), cv2.LINE_AA)
            cv2.circle(frame, (fx, fy), max(3, int(5 * z)), c2, -1, cv2.LINE_AA)
            # Targeting ring
            cv2.circle(frame, (fx, fy), int(r_fn * 1.45), scale_color(c1, 0.55), 1, cv2.LINE_AA)
            cv2.circle(glow, (fx // 4, fy // 4), max(4, int(8 * z)), scale_color(c1, 0.75), -1, cv2.LINE_AA)

    # 8. Block Shield Hex & Highlander Aura
    if fd["state"] == "block" and not is_clone:
        bx = head[0] + int(70 * z * f)
        by = (sh[1] + hip[1]) // 2
        sr = int(78 * z)
        pts = np.array([[int(bx + math.cos(a) * sr * 0.55), int(by + math.sin(a) * sr)] for a in np.linspace(0, 2*math.pi, 7)[:-1]], np.int32)
        cv2.polylines(frame, [pts], True, c1, max(4, int(6 * z)), cv2.LINE_AA)
        cv2.polylines(frame, [pts], True, (255, 255, 255), max(1, int(2 * z)), cv2.LINE_AA)
        cv2.polylines(glow, [pts // 4], True, scale_color(c1, 0.9), 3, cv2.LINE_AA)

    if fd.get("highlander", False) and not is_clone:
        # 剑圣 Highlander golden-emerald speed aura!
        cv2.ellipse(glow, (hip[0] // 4, (hip[1] - int(25 * z)) // 4), (max(10, int(24 * z)), max(18, int(44 * z))), 0, 0, 360, scale_color(c2, 0.65), 2, cv2.LINE_AA)

    # Glow accent along main torso for readability
    cv2.line(glow, (hip[0] // 4, hip[1] // 4), (sh[0] // 4, sh[1] // 4), scale_color(edge_c, 0.55), max(2, int(4 * z)), cv2.LINE_AA)

def draw_afterimage(frame, glow, a_pose, color, cam_x, cam_y, zoom, alpha):
    c = scale_color(color, alpha * 0.75)
    def pt(k):
        return world_to_screen(a_pose[k][0], a_pose[k][1], cam_x, cam_y, zoom)
    w = max(2, int(4 * zoom))
    for k1, k2 in [("hip", "sh"), ("hip", "lknee"), ("lknee", "lfoot"), ("hip", "rknee"), ("rknee", "rfoot"), ("sh", "relbow"), ("relbow", "rhand")]:
        cv2.line(frame, pt(k1), pt(k2), c, w, cv2.LINE_AA)
    cv2.circle(frame, pt("head"), max(8, int(a_pose["head_r"] * zoom)), c, max(2, int(3 * zoom)), cv2.LINE_AA)

def draw_effects(frame, glow, snap, cam_x, cam_y, zoom):
    z = zoom
    # 1. Slashes & Special Skill VFX
    for s in snap["slashes"]:
        kind, wx, wy, c1, c2, ratio, rad, a1, a2, x2, y2, facing, thick = s
        sx, sy = world_to_screen(wx, wy, cam_x, cam_y, zoom)
        r = max(10, int(rad * z))
        al = max(0.0, min(1.0, ratio))
        col1 = scale_color(c1, al)
        col2 = scale_color(c2, al)

        if kind == "arc":
            # Crisp multi-layered crescent slash arc!
            n_seg = 16
            ang_start = a1 if facing > 0 else (math.pi - a1)
            ang_end = a2 if facing > 0 else (math.pi - a2)
            pts_o, pts_i = [], []
            for i in range(n_seg + 1):
                u = i / n_seg
                ang = ang_start + (ang_end - ang_start) * u
                w_arc = math.sin(u * math.pi) * (thick * 2.2 * z)
                pts_o.append([int(sx + math.cos(ang) * (r + w_arc * 0.5)), int(sy + math.sin(ang) * (r + w_arc * 0.5))])
                pts_i.append([int(sx + math.cos(ang) * (r - w_arc * 0.8)), int(sy + math.sin(ang) * (r - w_arc * 0.8))])
            poly = np.array(pts_o + pts_i[::-1], np.int32)
            cv2.fillPoly(frame, [poly], col1, cv2.LINE_AA)
            cv2.polylines(frame, [np.array(pts_o, np.int32)], False, scale_color((255, 255, 255), al), max(2, int(4 * z)), cv2.LINE_AA)
            cv2.polylines(glow, [np.array(pts_o, np.int32) // 4], False, col1, max(3, int(6 * z)), cv2.LINE_AA)

        elif kind == "alpha_line":
            ex, ey = world_to_screen(x2, y2, cam_x, cam_y, zoom)
            cv2.line(frame, (sx, sy), (ex, ey), col1, max(4, int(thick * z * al)), cv2.LINE_AA)
            cv2.line(frame, (sx, sy), (ex, ey), scale_color((255, 255, 255), al), max(2, int(thick * 0.4 * z * al)), cv2.LINE_AA)
            cv2.line(glow, (sx // 4, sy // 4), (ex // 4, ey // 4), col1, max(4, int(7 * z)), cv2.LINE_AA)

        elif kind == "x_mark":
            # 劫 Death Mark Crimson X-Sigil!
            sz = int(r * (0.7 + 0.4 * (1.0 - al)))
            for d1, d2 in [((-sz, -sz), (sz, sz)), ((-sz, sz), (sz, -sz))]:
                p1 = (sx + d1[0], sy + d1[1])
                p2 = (sx + d2[0], sy + d2[1])
                cv2.line(frame, p1, p2, col1, max(5, int(14 * z * al)), cv2.LINE_AA)
                cv2.line(frame, p1, p2, scale_color((255, 255, 255), al), max(2, int(5 * z * al)), cv2.LINE_AA)
                cv2.line(glow, (p1[0] // 4, p1[1] // 4), (p2[0] // 4, p2[1] // 4), col1, max(5, int(8 * z)), cv2.LINE_AA)
            cv2.circle(frame, (sx, sy), int(sz * 0.75), col2, max(2, int(4 * z)), cv2.LINE_AA)

        elif kind == "ring" or kind == "shadow_burst":
            rr = int(r * (1.25 - 0.65 * al))
            cv2.circle(frame, (sx, sy), rr, col1, max(3, int(8 * z * al)), cv2.LINE_AA)
            cv2.circle(frame, (sx, sy), int(rr * 0.72), col2, max(2, int(4 * z * al)), cv2.LINE_AA)
            cv2.circle(glow, (sx // 4, sy // 4), max(4, rr // 4), col1, max(3, int(5 * z)), cv2.LINE_AA)

        elif kind == "pillar":
            # Corrupted Hammer Ground Eruption: tapered energy fissure + side spikes!
            pw = max(10, int(r * 0.55 * al))
            ph = max(40, int(r * 2.3 * (1.15 - 0.25 * al)))
            spire = np.array([[sx - pw, sy], [sx - int(pw*0.35), sy - int(ph*0.72)], [sx, sy - ph],
                              [sx + int(pw*0.35), sy - int(ph*0.72)], [sx + pw, sy]], np.int32)
            core = np.array([[sx - pw//2, sy], [sx, sy - int(ph*0.92)], [sx + pw//2, sy]], np.int32)
            cv2.fillPoly(frame, [spire], col1, cv2.LINE_AA)
            cv2.fillPoly(frame, [core], scale_color((255, 255, 255), al), cv2.LINE_AA)
            cv2.fillPoly(glow, [spire // 4], col2, cv2.LINE_AA)
            for side in (-1, 1):
                sp2 = np.array([[sx + side*int(pw*0.9), sy], [sx + side*int(pw*2.1), sy - int(ph*0.48)], [sx + side*int(pw*1.5), sy]], np.int32)
                cv2.fillPoly(frame, [sp2], col2, cv2.LINE_AA)
            cv2.ellipse(frame, (sx, sy), (int(r * 1.15), int(r * 0.20)), 0, 0, 360, col2, max(4, int(6 * z)), cv2.LINE_AA)

        elif kind == "heal_aura":
            # 剑圣 Meditate Golden-Emerald Rune Halo!
            cv2.circle(frame, (sx, sy), r, col1, max(3, int(5 * z)), cv2.LINE_AA)
            cv2.circle(frame, (sx, sy), int(r * 0.78), col2, max(2, int(3 * z)), cv2.LINE_AA)
            cv2.ellipse(frame, (sx, sy + int(95 * z)), (int(r * 1.05), int(r * 0.25)), 0, 0, 360, col2, max(3, int(4 * z)), cv2.LINE_AA)
            cv2.circle(glow, (sx // 4, sy // 4), max(6, r // 4), scale_color(col1, 0.7), 3, cv2.LINE_AA)

        elif kind == "guard_hex":
            pts = np.array([[int(sx + math.cos(a) * r), int(sy + math.sin(a) * r)] for a in np.linspace(0, 2*math.pi, 7)[:-1]], np.int32)
            cv2.polylines(frame, [pts], True, col1, max(4, int(7 * z * al)), cv2.LINE_AA)
            cv2.polylines(glow, [pts // 4], True, col1, 3, cv2.LINE_AA)

        elif kind == "clash_spark":
            # Dramatic weapon-clash starburst!
            for k in range(8):
                ang = k * math.pi / 4.0 + 0.2
                ex = int(sx + math.cos(ang) * r * (1.2 - 0.4 * al))
                ey = int(sy + math.sin(ang) * r * (1.2 - 0.4 * al))
                cv2.line(frame, (sx, sy), (ex, ey), scale_color((255, 255, 255), al), max(3, int(6 * z * al)), cv2.LINE_AA)
            cv2.circle(glow, (sx // 4, sy // 4), max(8, r // 4), col2, -1, cv2.LINE_AA)

    # 2. Projectiles
    for p in snap["projs"]:
        kind, wx, wy, c1, c2, ang, rad, tx, ty, al = p
        sx, sy = world_to_screen(wx, wy, cam_x, cam_y, zoom)
        if kind == "laser_beam":
            ex, ey = world_to_screen(tx, ty, cam_x, cam_y, zoom)
            cv2.line(frame, (sx, sy), (ex, ey), c1, max(6, int(14 * z * al)), cv2.LINE_AA)
            cv2.line(frame, (sx, sy), (ex, ey), (255, 255, 255), max(2, int(5 * z * al)), cv2.LINE_AA)
            cv2.line(glow, (sx // 4, sy // 4), (ex // 4, ey // 4), c1, max(4, int(7 * z)), cv2.LINE_AA)
        elif kind == "shuriken":
            sr = max(12, int(rad * z))
            for k in range(4):
                a = ang + k * (math.pi * 0.5)
                p1 = (int(sx + math.cos(a) * sr), int(sy + math.sin(a) * sr))
                p2 = (int(sx + math.cos(a + 0.55) * sr * 0.35), int(sy + math.sin(a + 0.55) * sr * 0.35))
                cv2.line(frame, (sx, sy), p1, c1, max(4, int(6 * z)), cv2.LINE_AA)
                cv2.line(frame, p1, p2, c2, max(2, int(3 * z)), cv2.LINE_AA)
            cv2.circle(frame, (sx, sy), max(4, int(6 * z)), (15, 10, 18), -1, cv2.LINE_AA)
            cv2.circle(glow, (sx // 4, sy // 4), max(4, sr // 4), scale_color(c1, 0.85), -1, cv2.LINE_AA)
        elif kind == "crescent":
            # 剑圣 flying emerald crescent wave!
            cr = max(30, int(rad * z))
            pts = []
            for u in np.linspace(-1.1, 1.1, 13):
                a = ang + u
                pts.append([int(sx + math.cos(a) * cr), int(sy + math.sin(a) * cr)])
            arr = np.array(pts, np.int32)
            cv2.polylines(frame, [arr], False, c1, max(8, int(16 * z)), cv2.LINE_AA)
            cv2.polylines(frame, [arr], False, (240, 255, 245), max(3, int(6 * z)), cv2.LINE_AA)
            cv2.polylines(glow, [arr // 4], False, c1, 5, cv2.LINE_AA)
        elif kind in ("arrow", "charged_arrow", "feather"):
            ln = (120 if kind == "charged_arrow" else 56) * z
            tx2 = int(sx - math.cos(ang) * ln)
            ty2 = int(sy - math.sin(ang) * ln)
            w = max(5, int((11 if kind == "charged_arrow" else 5) * z))
            cv2.line(frame, (tx2, ty2), (sx, sy), c1, w, cv2.LINE_AA)
            cv2.line(frame, (tx2, ty2), (sx, sy), (255, 255, 255), max(1, w // 3), cv2.LINE_AA)
            cv2.line(glow, (tx2 // 4, ty2 // 4), (sx // 4, sy // 4), scale_color(c1, 0.85), max(2, w // 2), cv2.LINE_AA)

    # 3. Particles (Color-matched neon sparks, blood_neon drops, feathers, healing orbs)
    for pt in snap["parts"]:
        wx, wy, col, sz, al, kind = pt
        sx, sy = world_to_screen(wx, wy, cam_x, cam_y, zoom)
        if 0 <= sx < OUT_W and 0 <= sy < OUT_H:
            r = max(2, int(sz * z * al))
            c = scale_color(col, min(1.0, al * 1.2))
            if kind == "feather":
                cv2.ellipse(frame, (sx, sy), (r * 2, max(2, r // 2)), 35, 0, 360, c, -1, cv2.LINE_AA)
            else:
                cv2.circle(frame, (sx, sy), r, c, -1, cv2.LINE_AA)
                if r >= 4:
                    cv2.circle(glow, (sx // 4, sy // 4), max(2, r // 2), scale_color(c, 0.6), -1)

def draw_atmosphere(frame, act, frame_idx):
    """Subtle diagonal rain (Act 0), rising embers (Act 1), or lightning flashes (Act 2)."""
    if act == 0:
        # Crisp diagonal neon rain streaks
        rng = random.Random(frame_idx * 31)
        for _ in range(55):
            rx = rng.randint(0, OUT_W - 1)
            ry = rng.randint(0, OUT_H - 1)
            cv2.line(frame, (rx, ry), (rx - 18, ry + 58), (110, 130, 155), 1, cv2.LINE_AA)
    elif act == 2 and (frame_idx % 97 in (0, 1)):
        # Crisp background storm lightning bolt!
        rng = random.Random(frame_idx // 97)
        lx = rng.randint(600, OUT_W - 600)
        ly = 0
        pts = [(lx, ly)]
        for _ in range(10):
            lx += rng.randint(-95, 95)
            ly += rng.randint(120, 195)
            pts.append((lx, ly))
        arr = np.array(pts, np.int32)
        cv2.polylines(frame, [arr], False, (255, 225, 190), 5, cv2.LINE_AA)

def render_single_frame(snap, bg_cache):
    act = snap["act"]
    cam_x, cam_y, zoom = snap["cam"]
    bg_src = bg_cache[act]

    # Fast parallax crop from 4600x2160 background
    pan_ratio = max(0.0, min(1.0, (cam_x - 800.0) / (WORLD_W - 1600.0)))
    max_off = bg_src.shape[1] - OUT_W
    ox = int(pan_ratio * max_off)
    frame = bg_src[:, ox:ox + OUT_W].copy()
    glow = np.zeros((BH, BW, 3), dtype=np.uint8)

    # Stage & architectural platforms
    draw_architectural_stage(frame, glow, cam_x, cam_y, zoom, act, snap["f"])

    # Zed Shadow Clones
    zed_fd = snap["fighters"][1]
    for (cx, cy, cfacing, calpha) in snap["clones"]:
        clone_fd = dict(zed_fd)
        dx = cx - zed_fd["x"]
        dy = cy - zed_fd["y"]
        cpose = {k: (v[0] + dx, v[1] + dy) if isinstance(v, tuple) else v for k, v in zed_fd["pose"].items()}
        clone_fd["x"], clone_fd["y"], clone_fd["facing"], clone_fd["pose"] = cx, cy, cfacing, cpose
        clone_fd["hidden"] = False
        draw_fighter_silhouette(frame, glow, clone_fd, cam_x, cam_y, zoom, is_clone=True)

    # Fighter Afterimages + Main Silhouettes
    for fd in snap["fighters"]:
        for (ax, ay, af, apose, aalpha) in fd["afterimages"]:
            draw_afterimage(frame, glow, apose, fd["color"], cam_x, cam_y, zoom, aalpha)
    for fd in snap["fighters"]:
        draw_fighter_silhouette(frame, glow, fd, cam_x, cam_y, zoom, is_clone=False)

    # VFX Slashes, Projectiles, Particles
    draw_effects(frame, glow, snap, cam_x, cam_y, zoom)

    # Crisp selective bloom composite (clean & sharp, never muddy!)
    glow_blur = cv2.GaussianBlur(glow, (25, 25), 0)
    glow_up = cv2.resize(glow_blur, (OUT_W, OUT_H), interpolation=cv2.INTER_LINEAR)
    cv2.addWeighted(frame, 1.0, glow_up, 0.62, 0, dst=frame)

    # Atmospheric overlay
    draw_atmosphere(frame, act, snap["f"])
    return frame

def synthesize_audio(audio_events, duration_s, wav_path):
    """Synthesize punchy stereo procedural combat SFX + subtle dark-synth bassline."""
    sr = 44100
    n_samples = int(duration_s * sr)
    buf = np.zeros((n_samples, 2), dtype=np.float32)

    # Subtle driving dark-synth cyberpunk pulse (128 BPM)
    t = np.arange(n_samples, dtype=np.float32) / sr
    beat = (t * (128.0 / 60.0)) % 1.0
    kick_env = np.exp(-beat * 14.0)
    kick = np.sin(2.0 * np.pi * (52.0 + 70.0 * np.exp(-beat * 28.0)) * t) * kick_env * 0.14
    # Bass progression switching every 4 seconds
    bass_freqs = np.array([55.0, 55.0, 65.4, 49.0, 55.0, 73.4, 65.4, 49.0], dtype=np.float32)
    idx_b = ((t / 2.0).astype(np.int32)) % len(bass_freqs)
    bass_f = bass_freqs[idx_b]
    bass_env = 0.5 + 0.5 * np.sin(2.0 * np.pi * (128.0 / 60.0 * 2.0) * t)
    bass = np.tanh(np.sin(2.0 * np.pi * bass_f * t) * 2.2) * bass_env * 0.08
    buf[:, 0] += kick + bass
    buf[:, 1] += kick + bass

    # Pre-build crisp SFX templates
    rng = np.random.default_rng(42)
    def make_sfx(stype):
        if stype == "slash":
            L = int(0.11 * sr)
            tt = np.linspace(0, 0.11, L, dtype=np.float32)
            noise = rng.standard_normal(L).astype(np.float32)
            sweep = np.sin(2 * np.pi * (1600 - 1100 * (tt / 0.11)) * tt)
            return (noise * 0.35 + sweep * 0.45) * np.exp(-tt * 28.0) * 0.35
        elif stype in ("slash_heavy", "alpha"):
            L = int(0.24 * sr)
            tt = np.linspace(0, 0.24, L, dtype=np.float32)
            noise = rng.standard_normal(L).astype(np.float32)
            sweep = np.sin(2 * np.pi * (2200 * np.exp(-tt * 8.0)) * tt)
            return (noise * 0.4 + sweep * 0.65) * np.exp(-tt * 14.0) * 0.52
        elif stype in ("hit", "heavy_hit"):
            dur = 0.22 if stype == "heavy_hit" else 0.12
            L = int(dur * sr)
            tt = np.linspace(0, dur, L, dtype=np.float32)
            thump = np.sin(2 * np.pi * (150 * np.exp(-tt * 18.0)) * tt)
            crack = rng.standard_normal(L).astype(np.float32) * np.exp(-tt * 45.0)
            return (thump * 0.8 + crack * 0.45) * np.exp(-tt * 16.0) * (0.65 if stype == "heavy_hit" else 0.42)
        elif stype in ("clash", "block"):
            L = int(0.22 * sr)
            tt = np.linspace(0, 0.22, L, dtype=np.float32)
            ring = np.sin(2 * np.pi * 2450 * tt) + 0.6 * np.sin(2 * np.pi * 3720 * tt) + 0.4 * np.sin(2 * np.pi * 5180 * tt)
            return ring * np.exp(-tt * 18.0) * 0.34
        elif stype == "hammer_slam":
            L = int(0.45 * sr)
            tt = np.linspace(0, 0.45, L, dtype=np.float32)
            sub = np.sin(2 * np.pi * (95 * np.exp(-tt * 7.0) + 32) * tt)
            rumble = rng.standard_normal(L).astype(np.float32) * np.exp(-tt * 8.0) * 0.55
            return (sub * 0.9 + rumble) * np.exp(-tt * 6.5) * 0.72
        elif stype == "laser":
            L = int(0.25 * sr)
            tt = np.linspace(0, 0.25, L, dtype=np.float32)
            z_wave = np.sin(2 * np.pi * (1400 * np.exp(-tt * 6.0) + 220) * tt)
            return np.tanh(z_wave * 2.5) * np.exp(-tt * 10.0) * 0.38
        elif stype in ("shuriken", "whoosh", "shadow"):
            L = int(0.12 * sr)
            tt = np.linspace(0, 0.12, L, dtype=np.float32)
            sw = np.sin(2 * np.pi * (900 + 800 * tt / 0.12) * tt)
            return (sw * 0.4 + rng.standard_normal(L).astype(np.float32) * 0.3) * np.exp(-tt * 24.0) * 0.28
        else:  # ult, burst, heal, charge
            L = int(0.36 * sr)
            tt = np.linspace(0, 0.36, L, dtype=np.float32)
            ch = np.sin(2 * np.pi * (440 + 440 * tt / 0.36) * tt) + 0.5 * np.sin(2 * np.pi * 660 * tt)
            return ch * np.exp(-tt * 7.5) * 0.38

    templates = {k: make_sfx(k) for k in ("slash", "slash_heavy", "alpha", "hit", "heavy_hit", "clash", "block", "hammer_slam", "laser", "shuriken", "whoosh", "shadow", "ult", "burst", "heal", "charge")}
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
    bg_cache = {0: build_act_background(0), 1: build_act_background(1), 2: build_act_background(2)}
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
        if (idx + 1) % 300 == 0:
            el = time.time() - t0
            print(f"[Worker {chunk_id}] {idx+1}/{len(snaps)} frames ({(idx+1)/el:.2f} fps)", flush=True)
    proc.stdin.close()
    proc.wait()
    el = time.time() - t0
    print(f"[Worker {chunk_id}] DONE {len(snaps)} frames in {el:.1f}s ({len(snaps)/el:.2f} fps)", flush=True)
    return out_part

def render_preview_contact_sheet(frames, out_png):
    bg_cache = {0: build_act_background(0), 1: build_act_background(1), 2: build_act_background(2)}
    sample_indices = [120, 620, 1380, 1980, 2760, 3360]
    thumbs = []
    for idx in sample_indices:
        fr = render_single_frame(frames[idx], bg_cache)
        # Save one native 4K crop around center-left to inspect 1:1 4K sharpness too!
        if idx == 2760:
            cv2.imwrite(out_png.replace(".png", "_4k_crop.png"), fr[800:1900, 1100:2700])
        th = cv2.resize(fr, (960, 540), interpolation=cv2.INTER_AREA)
        cv2.putText(th, f"Frame {idx} ({idx/FPS:.1f}s) | Act {frames[idx]['act']+1}", (24, 48),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2, cv2.LINE_AA)
        thumbs.append(th)
    row1 = np.hstack(thumbs[:3])
    row2 = np.hstack(thumbs[3:])
    sheet = np.vstack([row1, row2])
    cv2.imwrite(out_png, sheet)
    print(f"Saved preview contact sheet: {out_png}")


def main():
    parser = argparse.ArgumentParser(description="Neon Stickman Melee v9 — 4K Procedural Video Exporter")
    parser.add_argument("--preview", action="store_true", help="Render 6-frame 3-act QA contact sheet PNG only")
    parser.add_argument("--output", default="neon_stickman_melee_v9_4K_30fps.mp4", help="Output MP4 filename")
    parser.add_argument("--crf", type=int, default=19, help="H.264 CRF quality (lower = sharper, default: 19)")
    parser.add_argument("--workers", type=int, default=max(1, min(4, os.cpu_count() or 2)), help="Parallel worker processes")
    parser.add_argument("--seed", type=int, default=2026, help="Random seed for combat choreography")
    args = parser.parse_args()

    t0 = time.time()
    sim = CombatSimulator(seed=args.seed)
    frames = sim.run_all()
    print(f"Simulated {len(frames)} frames in {time.time()-t0:.2f}s | hits={sim.total_hits} blocks={sim.total_blocks} clashes={sim.total_clashes}")

    if args.preview:
        render_preview_contact_sheet(frames, "preview_sheet.png")
        return

    os.makedirs("build_tmp", exist_ok=True)
    wav_path = os.path.join("build_tmp", "audio.wav")
    print("Synthesizing stereo combat audio...")
    synthesize_audio(sim.audio_events, TOTAL_FRAMES / FPS, wav_path)

    n_workers = max(1, args.workers)
    chunk_size = (len(frames) + n_workers - 1) // n_workers
    tasks = []
    part_files = []
    for i in range(n_workers):
        chunk = frames[i * chunk_size:(i + 1) * chunk_size]
        if not chunk:
            continue
        pfile = os.path.join("build_tmp", f"part_{i}.mp4")
        part_files.append(pfile)
        tasks.append((i, chunk, pfile, args.crf))

    print(f"Rendering 4K ({OUT_W}x{OUT_H} @ {FPS}fps) with {len(tasks)} workers...")
    t_r = time.time()
    with mp.Pool(len(tasks)) as pool:
        pool.map(worker_render_chunk, tasks)
    print(f"Render complete in {time.time()-t_r:.1f}s")

    concat_txt = os.path.join("build_tmp", "concat.txt")
    with open(concat_txt, "w") as f:
        for pf in part_files:
            f.write(f"file '{os.path.abspath(pf)}'\n")

    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt,
        "-i", wav_path, "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", "-shortest", args.output
    ], check=True)
    sz = os.path.getsize(args.output) / (1024 * 1024)
    print(f"Exported: {args.output} ({sz:.2f} MB)")

if __name__ == "__main__":
    main()
