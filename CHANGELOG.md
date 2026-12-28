# 更新日志

## v1.3.0 小优化 - 2026-12-23（不升版）
glTF 2.0/GLB 导出导入（详见 RESEARCH.md 本轮段）：
- 导出 GLB 单文件 + 文本 .gltf（内嵌 buffer）：当前帧快照（修改器求值/父子/路径变换烘焙）、每物体 node/mesh/material、PBR metallic-roughness（颜色 sRGB→线性、alpha BLEND、地面双面、自发光>1 走 KHR_materials_emissive_strength）、平滑/平面法线、按集合导出、隐藏不导出；CLI export 按扩展名、GUI 导出 GLB/集合 GLB 按钮
- 导入 .glb/.gltf 回场景：节点层级 TRS/matrix 烘焙、镜像翻绕向、外部 .bin/data URI（路径越界与网络 URI 拒绝）、PBR 因子转材质节点；CLI convert 预览 + --out-project 存回工程，GUI 导入入口
- 诚实范围：静态快照无动画通道/骨骼，程序纹理不烘焙，导入忽略贴图/骨骼/动画；无 Draco/相机灯光导出
- 测试 65 -> 78（新增 test_gltf.py：容器结构/对齐、accessor 极值/法线/索引、PBR 映射、修改器/集合/路径烘焙、往返导入、层级变换、外部 buffer 安全、坏文件、CLI 端到端）

## v1.3.0 - 2026-12-23
实体化+曲线路径+绕向修复（详见 RESEARCH.md v1.3 段）：
- 实体化修改器（Solidify 简单模式，进修改器栈）：厚度/offset(-1内侧/0居中/1外侧)/边界侧壁 rim/均厚补偿（相邻面≤3 平面时最小二乘解偏移向量，立方体壁厚精确到面距；平滑面夹角补偿封顶 1.5 防极点冒尖）；外壳原绕向、内壳反绕向，平面变闭合板（流形、体积=面积×厚度）；GUI 修改器页签+CLI --type solidify，set 可改 thickness/offset/rim/even_thickness
- 曲线路径动画（Follow Path 式）：Catmull-Rom 样条过控制点、弧长重参数化匀速（控制点疏密不影响速度）、朝向切线 pitch/yaw、缓动、闭合环路、帧外夹取；路径优先于关键帧位置，随工程保存，旧工程无 path 字段可打开；CLI path set/show/clear，GUI 物体页签一键绕行/清除
- 修面绕向朝内历史 bug：立方体/球体/圆环/轮廓挤出（两种轮廓画法）统一朝外，有符号体积为正（新增 signed_volume），STL 法线朝外；顶点法线去掉质心翻转 hack
- 测试 46 -> 65（新增 test_v13.py：绕向/STL 法线、实体化几何/均厚/流形/栈/持久化、路径匀速/闭合/缓动/持久化/渲染位移、CLI 端到端）

## v1.2.0 - 2026-12-22
Blender 式三件套（详见 RESEARCH.md v1.2 段）：
- 修改器栈（非破坏性）：阵列（数量/偏移向量）、镜像（轴对称复制，绕向翻转）、细分（Loop 三角细分真掩码，平滑/线性，面数×4/级）；顺序应用/启用禁用/上下移/改参数/移除/烘焙；渲染与导出用求值几何，求值面数上限防卡死
- 材质节点基础：节点图数据模型（原理化→输出 + RGB/数值/混合颜色/数学节点连线驱动）、求值出最终材质参数（颜色/粗糙度/金属度/自发光等）、五种预设、随工程保存；渲染按粗糙度/金属度算高光（金属高光带基础色）；诚实标注非完整节点渲染器（无逐像素纹理节点、透明不混合）
- 集合管理：建/删/改名、加入/移出、显示/隐藏（不渲染不导出）、持久化；GUI 集合页签 + CLI collection 子命令
- 导出增强：OBJ 默认带 .mtl（Kd/Ks/Ns/Ke/d + Pr/Pm PBR 扩展）、STL 二进制/ASCII 可选、只导出选中集合、含修改器求值与父子变换；导入 OBJ 回读 MTL 成材质节点
- GUI：右侧改四页签（物体/修改器/材质节点/集合），物体列表显示集合归属与隐藏标记，导出按钮区分 OBJ+MTL/STL 二进制/ASCII；修多列表抢选中（exportselection）
- CLI 新增 modifier/collection/material 子命令，export 加 --collection/--stl-format/--no-mtl，info 显示集合/修改器/求值面数/材质
- 示例工程带主角/道具集合与金属/陶瓷材质节点；旧版工程（无新字段）可直接打开
- 测试 26 -> 46（新增 test_v12.py 覆盖阵列/镜像/细分几何、栈、节点求值、集合、导出内容、CLI）

## v1.1.0 - 2026-12-22
逐个抽同类优点加强（详见 RESEARCH.md）：
- Blender 一站式/关键帧：平滑着色（折痕角顶点法线）、多光源（方向光+彩色点光源）、程序纹理（棋盘/条纹/圆点/渐变）
- Maya 角色动画：父子层级（父动画带动子）、bounce/elastic 缓动曲线
- Cinema 4D MoGraph：克隆阵列 linear/grid/radial + 缩放/旋转效果器渐变
- ZBrush 雕刻：inflate/smooth/pinch 笔刷（带衰减）
- Houdini 程序化：种子散布、噪声置换
- FreeCAD 参数化：尺寸参数编辑+精确尺寸读数，改数字重建网格
- SketchUp 推拉：2D 轮廓挤出、选面推拉补侧壁
- Tinkercad 新手拼搭：小房子/机器人/松树林/火箭/小汽车模板
- CLI 新增 template/templates/clone/scatter/extrude；GUI 新增模板/克隆/散布/纹理/参数/推拉/雕刻/点光源入口
- 修：推拉面朝外、球极点法线、光栅化提速

## v1.0.0 - 2026-12-22
- 首版：6 种图元、变换/材质、轨道相机、方向光+阴影
- 关键帧动画时间线（线性/smooth 缓动）、播放与拖动预览
- OBJ/STL 导入导出、工程 JSON
- 软件渲染 PNG（超采样抗锯齿）、动画帧序列 + 可选 GIF
- GUI + CLI，无广告无会员
