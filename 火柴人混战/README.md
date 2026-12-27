# Stickman Neon Duel v12 — 2分钟连续剧情 · 多方高手混战版

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-00f0ff.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-ffd700.svg)](https://www.python.org/)
[![WebGL2](https://img.shields.io/badge/WebGL2-GLSL%20300%20es-ff2e4c.svg)](shader.glsl)

一个基于 **连续状态机 AI + 横向卷轴剧情关卡** 的火柴人霓虹动作格斗工程，支持 **WebGL2 实时预览** 与 **Python 60fps 2分钟高清 MP4 + 合成音效导出**。

## v12 核心升级内容

1. **2 分钟（120 秒）无缝连续剧情**：取消分段卡顿，在 4800px 横向卷轴霓虹都市中连续推进——街区突围 → 高架平台三方混战 → 重装围剿 → 终极剑圣决斗，镜头平滑跟随。
2. **多角色与多方势力混战**：
   - **主角·雷霆剑圣（6 血，电光青）**：高机动闪电突进、主动弹反（`PARRY!`）并触发反击。
   - **赤红联合（Faction 1）**：赤红刀兵（2 血）、翡翠双刀刺客（3 血）、熔岩重锤手（5 血）。
   - **琥珀佣兵（Faction 2）**：反曲弓游侠（2–3 血）、金盾长枪兵（4 血）——中段与赤红联合及主角展开三方混战。
   - **终极 Boss·绯红剑圣（6 血）**：压轴登场的 6 血剑圣，具备跳跃斩、格挡与居合重击。
3. **全角色完整动作状态机 & 差异化血量伤害**：
   - 每个角色均具备 **步行（Walk）、跳跃（Jump）、格挡（Block）、普攻（Light）、重击（Heavy）** 状态。
   - **普攻掉 1 滴血（`-1`）**，可被格挡化解；**重击掉 2 滴血（`-2`）**，附带武器金光蓄力前摇与破防/顿帧效果；血厚角色 4–6 滴血，杂兵 2–3 滴血。
4. **干净高辨识度视觉**：彻底移除无意义紫色光晕，保留多边形重锤与完整拉弦反曲弓造型。

## 快速开始

```bash
# 1. 浏览器实时预览
python3 -m http.server 8000
# 打开 http://localhost:8000/index.html

# 2. 导出 2 分钟 1080p 60fps MP4（含合成音效）
pip install -r requirements.txt
python3 export.py --res 1080p --fps 60 --out 火柴人霓虹混战_v12_2分钟连续剧情混战版.mp4
```
