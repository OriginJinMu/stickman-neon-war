# 火柴人霓虹混战 v9 (Neon Stickman Melee 4K Engine)

纯代码驱动的原生 **4K (3840×2160 / 30fps)** 火柴人霓虹格斗动画与程序化立体声音效引擎，融合《火柴人联盟》剪影美学、全角色 8 动作通用库与三幕视差赛博场景。

## 核心特性

- **原生 4K 锐利渲染 (`export.py`)**：3840×2160 矢量抗锯齿绘制 + 1/4 分辨率选择性高斯泛光叠加，双进程并行管道直出 17 Mbps 高码率 H.264 MP4 与 44.1 kHz 立体声战斗音效。
- **全员 8 动作通用库 (`sim_engine.py`)**：所有角色共用双骨解析 IK 与弹簧阻尼动作机，完整支持：行走、奔跑、闪避（化影穿身）、冲刺、跳跃、普攻三连、重击、主动格挡与格挡反击，常态具备实体防重叠碰撞。
- **《火柴人联盟》风格角色与技能**：
  - **剑圣 (Master Yi)**：七眼发光护目镜、Verlet 物理飘带、宽刃光剑；含阿尔法突袭、冥想回血、弧月斩、高原血统狂斩。
  - **劫 (Zed)**：尖角忍盔、双腕刃；含影奥义·诸刃（三连手里剑）、影奥义·分身（同步释放技能）、360° 鬼斩、瞬狱影杀阵 X 印记。
  - **腐败战锤骑士 / 炽翼天使 / 浮游炮机甲师 / 双刃猎弓手**：各自独立配色、受击粒子爆裂与专属技能体系。
- **三幕赛博场景与立体平台**：雨夜高架城、赤月赛博天台、雷暴核心圣殿三幕视差背景，搭配钢构支柱栈桥与底部反重力推进光锥悬浮平台。
- **GitHub Pages 展示页 (`index.html` + `shader.glsl`)**：内置实时霓虹预览与 4K 成片播放切换，以及 GLSL 选择性泛光后处理着色器源码。

## 目录结构

```text
火柴人混战/
├── index.html                           # GitHub Pages 展示与实时霓虹预览页
├── shader.glsl                          # WebGL2 选择性霓虹泛光与暗角后处理着色器
├── export.py                            # 4K 视频与程序化音效并行导出脚本
├── sim_engine.py                        # 物理碰撞、双骨 IK、8 动作库与角色技能引擎
├── requirements.txt                     # Python 依赖清单
├── README.md                            # 项目说明文档
├── LICENSE                              # MIT 开源协议
└── neon_stickman_melee_v9_4K_30fps.mp4  # 原生 4K 渲染成片（建议通过 Git LFS 或 Releases 托管）
```

## 快速开始

### 1. 安装依赖

确保系统已安装 `ffmpeg`，然后安装 Python 依赖：

```bash
pip install -r requirements.txt
```

### 2. 导出原生 4K 视频

```bash
# 快速生成 6 帧三幕预览拼图
python export.py --preview

# 渲染完整 2 分钟原生 4K (3840x2160 @ 30fps) MP4
python export.py --crf 19 --workers 2 --output neon_stickman_melee_v9_4K_30fps.mp4
```

### 3. 部署到 GitHub Pages

1. 将本仓库推送至 GitHub（注意：244 MB 的 4K MP4 超过 GitHub 单文件 100 MB 限制，建议在 `.gitignore` 中排除大视频文件，改用 **GitHub Releases** 或 **Git LFS** 托管）。
2. 在仓库 `Settings -> Pages` 中选择 `main` 分支根目录，即可在线访问 `index.html`。

## License

MIT License
