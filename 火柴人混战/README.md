# Stickman Neon Duel v11 — 闪电处决弹反版

[![License: MIT](https://img.shields.io/badge/License-MIT-00f0ff.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-ffd700.svg)](https://www.python.org/)
[![WebGL2](https://img.shields.io/badge/WebGL2-GLSL%20300%20es-ff2e4c.svg)](shader.glsl)

一个融合 **WebGL2 实时渲染** 与 **Python 60fps 离线高清导出 + 程序化音效合成** 的火柴人霓虹横版动作格斗项目。

## v11 核心优化清单

1. **彻底清除无意义紫色光晕**：背景重构为深海藏青夜空（`#070B14` → `#0E1626`）与钢蓝城市剪影；阵营配色明确区分为**电光青白（主角）**、**金白（精准弹反）**、**霓虹赤红（1血杂兵）**、**琥珀橙（1血弓箭手）**、**熔岩橙红（3血重锤精英 / 双刀 Boss）**。
2. **紧凑高密度 PK 与闪电处决**：压缩无效走动拉扯，全程 36 秒 60fps 连续交锋——主角周身持续迸发高频电弧，通过闪电瞬移突进（Lightning Blink）逐一处决敌人。
3. **重绘武器与骨骼动作**：
   - **战锤（War Hammer）**：修复原版圆球“棒棒糖”造型，改为双手握持长柄 + 斜切多边形重锤头与能量核心。
   - **反曲弓（Recurve Bow）**：修复原版悬浮“D”形线条，改为前手持弓身、后手拉弦至面颊的完整拉弓蓄力与矢尾羽弹道。
4. **1 滴血瞬杀 & 3 滴血破防机制**：
   - 杂兵（刀兵 / 弓箭手）：头顶 **1 枚菱形血格**，精准弹反或闪电突进即可一击瞬杀。
   - 精英 / Boss（重锤巨汉 / 双刀首领）：头顶 **3 枚菱形血格**，需连续格挡弹反削韧破防（附带顿帧 Hitstop 与十字星芒闪光），最终以雷霆处决收尾。
5. **动作张力升级**：引入 4–5 帧打击顿帧（Hitstop）、高速残影（Afterimage）、动态围巾物理与镜头跟随缩放。

## 文件结构

```text
.
├── index.html         # WebGL2 + Canvas2D 交互式实时播放器（支持倍速/暂停/时间轴/着色器开关）
├── shader.glsl        # WebGL2 / GLSL 300 es 后处理着色器（霓虹辉光、顿帧色散、电弧闪光）
├── export.py          # Python 60fps 离线视频渲染 + 44.1kHz 合成音效导出脚本
├── requirements.txt   # Python 依赖（numpy, opencv-python, scipy, Pillow）
├── .gitignore         # Git 忽略规则
├── LICENSE            # MIT 开源协议
└── README.md          # 项目说明文档
```

## 快速开始

### 1. 浏览器实时预览（或部署到 GitHub Pages）

将本仓库推送到 GitHub 后开启 **Settings → Pages** 即可在线游玩/预览；本地预览可使用任意静态服务器：

```bash
python3 -m http.server 8000
# 浏览器打开 http://localhost:8000/index.html
```

### 2. 导出高清 MP4 视频（含合成音效）

确保系统已安装 `ffmpeg`，然后运行：

```bash
pip install -r requirements.txt
# 导出 1080p 60fps（默认，速度更快）
python3 export.py --res 1080p --fps 60 --out 火柴人霓虹混战_v11_闪电处决弹反版.mp4

# 或导出 4K 60fps
python3 export.py --res 4k --fps 60 --out 火柴人霓虹混战_v11_4K60闪电处决弹反版.mp4
```
