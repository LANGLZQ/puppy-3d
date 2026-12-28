# 小狗三维 puppy-3d

轻量三维场景与关键帧动画工具。无广告、无会员、无水印，纯 Python 标准库（Pillow 可选，仅动画合成 GIF）。

**先说实话：这不是 Blender。** 没有骨骼绑定、物理模拟、Cycles 路径追踪；GLB 导出是当前帧静态快照（无动画通道）。渲染是 CPU 软件光栅化（z-buffer + Lambert/Blinn 光照 + 平面投影阴影），适合摆场景、做简单动画、学三维原理、导出模型。v1.2 学 Blender 的三件套（修改器/材质节点/集合）是基础版，范围在下面明说。

## 功能（v1.3.0 小优化，glTF/GLB 导出导入，不升版）
- **GLB 单文件导出（学 Blender/three.js/Tinkercad/Womp）**：glTF 2.0 二进制 .glb + 文本 .gltf，Blender/three.js/Babylon 可直接打开；当前帧快照（修改器求值/父子/路径变换烘焙）、PBR 金属粗糙度材质（颜色 sRGB→线性、透明 BLEND、自发光强度扩展）、按集合导出、隐藏不导出。无动画通道/骨骼，程序纹理不烘焙
- **GLB/glTF 导入**：节点层级变换烘焙、PBR 因子转回材质节点、外部 .bin 支持（路径越界拒绝）；贴图/骨骼/动画忽略（明说）

## 功能（v1.3.0，实体化+曲线路径+绕向修复）
- **实体化修改器（Solidify，简单模式）**：给平面/壳面加真实壁厚成闭合壳体；厚度、offset（-1 壳在内侧/0 居中/+1 在外侧，方向按面法线）、边界侧壁（rim）、均厚补偿（立方体角点壁厚精确，平滑面夹角补偿）；进修改器栈可启停/排序/烘焙。无复杂模式/顶点组/材质偏移，厚度只许正数
- **曲线路径动画（Follow Path 式）**：Catmull-Rom 样条过控制点、按弧长匀速、朝向切线、缓动（linear/smooth/bounce/elastic）、闭合环路；路径优先于关键帧位置，关键帧仍管缩放/滚转。无沿路径弯曲变形
- **面绕向修复**：立方体/球/圆环/轮廓挤出此前绕向朝内，现统一朝外（有符号体积为正），STL 法线朝外，切片软件不用再修复

## 功能（v1.2.0，Blender 式三件套）
- **修改器栈（非破坏性）**：阵列（数量/偏移向量定方向与间距）、镜像（X/Y/Z 轴对称复制）、细分（Loop 三角细分，面数×4/级，平滑/线性可选）；栈顺序应用（顺序影响结果）、启用/禁用、上下移、改参数、移除、一键烘焙进网格。原始网格不动，渲染/导出用求值结果
- **材质节点基础**：节点图数据模型（原理化→材质输出，另有 RGB/数值/混合颜色/数学节点可连线驱动参数）、参数求值出最终材质（基础色/粗糙度/金属度/高光/IOR/透明度/自发光）、塑料/金属/陶瓷/橡胶/自发光预设、随工程保存。GUI 是参数面板+节点图摘要，**不是完整节点画布/渲染器**：没有纹理坐标/噪波/法线等逐像素节点，透明度只存/导出、渲染不做透明混合
- **集合管理**：建/删/改名、物体加入/移出、集合显示/隐藏（成员不渲染/不导出）、随工程持久化；GUI 集合页签 + CLI 全套。简化：一个物体只归一个集合（Blender 可多归属），无嵌套集合
- **导出增强**：OBJ 默认带 .mtl 材质（Kd/Ks/Ns/Ke/d 经典字段 + Pr 粗糙度/Pm 金属度 PBR 扩展，Blender/three.js 可读）、STL 二进制/ASCII 可选、只导出选中集合；导出含修改器求值几何与父子变换。导入 OBJ 会回读配套 MTL 成材质节点（多材质合并为一个物体）

## 功能（v1.1.0，逐个抽同类优点）
- 渲染质感（学 Blender）：平滑着色、多光源（方向光+彩色点光源）、程序纹理棋盘/条纹/圆点/渐变
- 动画（学 Maya）：父子层级父带子、bounce/elastic 缓动曲线
- 克隆（学 Cinema 4D MoGraph）：linear/grid/radial 阵列 + 缩放/旋转渐变
- 雕刻（学 ZBrush）：膨胀/平滑/收缩笔刷；程序化（学 Houdini）：种子散布、噪声置换
- 参数化（学 FreeCAD）：改尺寸数字重建网格 + 精确尺寸读数
- 推拉（学 SketchUp）：2D 轮廓挤出、选面推拉；模板（学 Tinkercad）：小房子/机器人/松树林/火箭/小汽车

- 图元：立方体、球体、圆柱、圆锥、圆环、平面/地面（参数化生成）
- 变换：移动 / 旋转（欧拉角）/ 缩放，材质颜色、高光、线框叠加
- 相机：轨道拖动旋转、滚轮缩放；光照：方向光 + 环境光 + 阴影开关
- 关键帧动画：时间线播放/拖动、插入关键帧、线性与 smooth 缓动插值
- 导入导出：OBJ(+MTL)、STL（二进制/ASCII）、GLB/glTF 导入导出；工程 JSON 保存/打开（旧版工程可直接打开）
- 渲染：PNG 导出（2 倍超采样抗锯齿）、动画 PNG 帧序列（装 Pillow 时自动合成 GIF）
- GUI 右侧四页签（物体/修改器/材质节点/集合）+ 深/浅背景切换 + CLI 全套命令

## 用法
```bash
python puppy_3d.py                 # 打开 GUI
python puppy_3d.py demo demo.json  # 生成示例工程（立方体跳跃+球滚动，带集合/金属材质）
python puppy_3d.py render out.png --project demo.json --frame 30
python puppy_3d.py animate frames/ --project demo.json
python puppy_3d.py export scene.obj --project demo.json          # OBJ+MTL
python puppy_3d.py export scene.stl --project demo.json --stl-format ascii
python puppy_3d.py export heroes.obj --project demo.json --collection 主角
python puppy_3d.py export scene.glb --project demo.json --frame 30   # GLB 单文件（PBR）
python puppy_3d.py export heroes.glb --project demo.json --collection 主角
python puppy_3d.py convert scene.glb preview.png --out-project back.json  # GLB 导入预览并存回工程
python puppy_3d.py modifier add --project demo.json --object 圆锥 --type array --count 5 --offset 0.9,0,0.4
python puppy_3d.py modifier add --project demo.json --object 立方体 --type mirror --axis x
python puppy_3d.py modifier add --project demo.json --object 球体 --type subdiv --levels 1
python puppy_3d.py modifier add --project demo.json --object 地面 --type solidify --thickness 0.2 --solidify-offset 1
python puppy_3d.py path set --project demo.json --object 球体 --points=-2,1.2,0\;0,2,-1\;2,1.2,0 --start 1 --end 60
python puppy_3d.py path show --project demo.json --object 球体
python puppy_3d.py modifier list --project demo.json --object 球体
python puppy_3d.py modifier toggle --project demo.json --object 球体 --index 0 --off
python puppy_3d.py collection list --project demo.json
python puppy_3d.py collection create --project demo.json --name 新组
python puppy_3d.py collection add --project demo.json --name 新组 --object 圆锥
python puppy_3d.py material show --project demo.json --object 圆环
python puppy_3d.py material set --project demo.json --object 圆锥 --roughness 0.2 --metallic 1
python puppy_3d.py material preset --project demo.json --object 圆锥 --name ceramic
python puppy_3d.py convert model.stl preview.png
python puppy_3d.py info --project demo.json
python puppy_3d.py template robot robot.json   # 新手模板
python puppy_3d.py clone --mode radial --count 8
python puppy_3d.py scatter --count 30 --seed 7
python puppy_3d.py extrude star.png            # 推拉挤出演示
```

## 短板与路线图（诚实）
- 修改器范围：阵列只有直线等距（无曲线/对象偏移/适配长度）；镜像过物体原点（无镜像物体、裁剪、接缝合并）；细分是 Loop 三角细分（无 Catmull-Clark 四边面、无折痕/锐边权重，三角化立方体细分收缩明显）；实体化是简单模式（无复杂模式保流形、无顶点组/材质偏移/厚度钳制，非流形边不补侧壁）；无布尔/倒角/骨架等其它修改器
- 材质节点是参数求值图，不是逐像素节点渲染器；无图片纹理/UV、无透明混合；金属度只影响高光染色与强度，无环境反射
- 集合无嵌套、物体单归属；大纲是列表不是树
- 导入的外部网格若绕向朝内，实体化/雕刻方向随其法线走（不自动修复导入网格绕向）
- 阴影是平面投影近似，只落在地面上；大模型/高细分软件渲染会慢（求值面数上限 60 万防卡死）
- v1.4：倒角修改器、图片纹理导入、骨骼/蒙皮基础、粒子、高模雕刻
- v2.0：GPU 渲染（OpenGL）、glTF 动画通道/相机灯光/Draco、3MF 打印导出、安卓版
