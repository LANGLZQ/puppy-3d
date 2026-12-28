# 搜索记录（2026-12-22）

## 来源
- 网页横评：Slant Blender vs Krita、bratgen 免费绘图软件对比、Blended BORIS Blender vs FreeCAD、DirJournal 免费 3D 建模 10 款实测、KeenVerdict 2026 免费 3D 建模榜
- GitHub 生态：libhunt 3D 开源榜（three.js 约 12.1 万星、FreeCAD 约 3.6 万星、Babylon.js 约 2.7 万星、OpenSCAD 约 1.1 万星）、开源雷达 3D 865 个项目、three.js vs Babylon.js 对比、浏览器 3D 引擎三条路（three.js/Babylon/Filament）

## 学到的优点 → 落地
- Blender：关键帧插值动画、图元起步、OBJ/STL/glTF 交换格式、一个软件里建模+动画+渲染 → 关键帧时间线、图元库、OBJ/STL、渲染导出
- three.js：Scene/Object3D 场景树、相机/材质/光照分离 → Scene/Object3D/Camera/Light 数据模型
- Babylon.js：开箱即用、动画系统内置 → 打开即示例场景、播放按钮
- OpenSCAD/FreeCAD：参数化图元、改数字重建 → 图元参数存工程 JSON
- Tinkercad（横评提及）：图元拼搭对新手友好 → 一键添加图元、面板填数字
- Krita：界面工具一键可达 → 左图元/中视口/右属性/下时间线布局

## 不学
广告、会员素材、云端锁定；也不假装有 Blender 的雕刻/骨骼/Cycles。

## v1.1 逐个抽优点（2026-12-22 加强轮）
来源：Maxon 3D 建模横评、Atomm 16 款 3D 软件、TopologyTips 选型指南、Wplegible Blender 替代横评。
- Blender：一站式建模/动画/渲染、关键帧 → 平滑着色、多光源、程序纹理补齐渲染质感
- Maya：角色动画与工作室管线 → 父子层级、bounce/elastic 动画曲线（骨骼蒙皮仍未做）
- Cinema 4D：MoGraph 克隆+效果器、参数对象可改 → 克隆阵列三模式+渐变
- ZBrush：高密度雕刻如捏黏土 → 膨胀/平滑/收缩笔刷基础（非高模）
- Houdini：程序化节点、可复现变体 → 种子散布、噪声置换
- FreeCAD：参数化尺寸、改数字模型更新 → 参数规格表+尺寸读数
- SketchUp：推拉快速建模 → 轮廓挤出+选面推拉
- Tinkercad：新手拖拽拼搭 → 五个开箱模板

## v1.2 Blender 式三件套（2026-12-22 加强轮）
搜了谁（网络+GitHub，只学优点自写，不抄代码）：
- Blender 官方手册修改器简介 + 教程站（tutorialscenter/zsc 速成课）：修改器非破坏性、栈从上到下求值、顺序影响结果（镜像与细分换序结果不同）、新修改器加在栈底、Apply 烘焙；阵列 Fixed Count/偏移、镜像选轴+Clipping/Merge、细分每级面数×4
- Blender 材质节点资料（原理化 BSDF 参考、节点入门）：默认图=原理化→材质输出，核心三钥匙基础色/金属度/粗糙度，插口连线驱动参数，粗糙度管高光散开、金属度管高光带色
- Blender 集合/大纲资料：Collection 分层组织、眼睛图标管视口可见性、删集合保留物体
- FreeCAD PartDesign（官方文档/GitHub）：Mirrored/Linear Pattern/Polar Pattern/MultiTransform——变换特征链式叠加、每步可单独抑制/排序，印证修改器栈思路
- Tinkercad（新手指南多篇）：Group/Ungroup、Mirror 按轴翻转、Duplicate 重复——新手向分组与镜像要一键可达
- three.js 生态（GitHub mc-obj-export、threepp、threepipe、mesh-forge）：OBJ 导出带 MTL/usemtl、材质写 diffuse/specular/emissive/shininess + PBR 扩展 Pr/Pm、场景图+检查器面板分区
- 细分算法资料（Loop/Catmull-Clark 讲解）：CC 适合四边面、Loop 适合三角面（1→4 分裂+边/旧点掩码）；我们的网格是三角面，故选 Loop
- MTL 格式资料（Wavefront 规范整理、PBR 扩展提案）：newmtl/Ka/Kd/Ks/Ns/Ke/d/illum 经典字段 + Pr/Pm 扩展，Blender 导出同款，老工具忽略扩展行不报错

抽什么 → 落地什么：
- Blender 修改器栈 → 非破坏性栈（顺序求值/启停/移位/改参/移除/烘焙），阵列（数量+偏移向量）、镜像（轴+绕向翻转）、Loop 细分（真掩码：边点 3/8+1/8、旧点 β、边界规则；线性模式保形）
- Blender 原理化节点 → 节点图数据模型（原理化→输出，RGB/数值/混合/数学节点连线驱动，环路/类型不匹配报错）、求值出最终参数、预设、渲染高光按粗糙度/金属度、GUI 参数面板+节点摘要
- Blender 集合 → 建/删/改名/加入/移出/显隐/持久化，隐藏不渲染不导出，删集合保留物体
- three.js 生态导出 → OBJ+MTL（经典字段+Pr/Pm）、STL 二进制/ASCII、按集合导出、导入回读 MTL
- FreeCAD/Tinkercad → 变换链可抑制排序（栈启停/移位）、分组镜像入口放 GUI 页签一键可达

没做什么（诚实）：
- 阵列无曲线/对象偏移/适配长度；镜像无镜像物体/Clipping 裁剪/Merge 接缝合并；细分无 Catmull-Clark 四边面、无折痕权重；无布尔/倒角/实体化等其它修改器
- 材质节点非完整节点渲染器：无纹理坐标/噪波/图片纹理/法线等逐像素节点，无透明混合，GUI 无节点画布拖拽（参数面板+摘要）
- 集合无嵌套、物体单归属（Blender 可多归属），大纲是列表非树；无 glTF 导出（路线图 v2.0）

## v1.3 实体化+曲线路径+绕向修复（2026-12-23 中午轮）
搜了谁（网络榜单/官网/社区+GitHub，只学优点自写，不抄代码）：
- Blender 4.5 LTS（2025-07 官网/80.lv/CG Channel）：Vulkan 后端、Manifold 布尔求解器、动画时间线与曲线操作（Separate/Join/Split）加强、UV 全模式可见；5.0 规划新 Array/Scatter 修改器。学：修改器与曲线仍是主线，布尔质量靠求解器（我们无布尔，明说）
- Blender 手册 Solidify + 教程站：Thickness 壁厚、Offset -1~1 定壳体内/居中/外（0 居中）、Even Thickness 锐角保厚、Fill Rim 补边界侧壁、简单/复杂两种模式（复杂保流形）、厚度按局部坐标算。学：参数语义照此（offset 符号在教程间有出入，我们在 README 明定义自己的语义），先做简单模式
- FreeCAD 1.1（官网发行说明/9to5Linux）：PartDesign 透明预览、Fillet/Chamfer 交互拖拽柄、三点光照、Clarify Selection 临时透明选隐藏几何、变换工具精确数值输入。学：改参数立刻看结果、数值精确可填（我们的修改器栈+CLI 数值参数同理）
- Spline 2.5（2026-12 官网 changelog）：浏览器内路径追踪 Spline RT、着色器节点图（噪波/图片纹理/法线/置换）、全局光照。学：材质节点向逐像素走是方向（我们仍参数求值，图片纹理留路线图）；不学云端/付费墙
- Womp（官网 changelog 2025）：Lattices 晶格（强度/轻量/厚度/重复可调）、Smart Templates、Flip 三轴翻转、免费档可导入网格。学：厚度类参数要给可调数值+模板开箱（我们已有模板）；不学生成式付费点数
- Tinkercad（2026 浏览器 3D 横评）：图元加减拼搭、STL/OBJ 导出对切片友好、天花板是无扫掠/真倒角。学：导出给切片软件的网格法线必须朝外——本轮修绕向正是为这个
- three.js（GitHub r180+ 迁移指南/PR）：WebGPU/TSL 节点材质、PBR 物理准确性改进、阴影质量。学：PBR 参数语义与时俱进（我们 Pr/Pm 导出已对齐）；GPU 渲染留 v2.0
- Nomad Sculpt 2.x（App Store/评测）：自动 UV、重拓扑、VDM 笔刷、与 Blender 实时同步、PBR 渲染。学：雕刻与 UV 是移动端标配（我们雕刻只是基础笔刷，明说）
- 3DCoat 2025 / Shapelab 2025（CG Channel/Steam）：Soft Booleans 自动倒角、参数图元带 bevel/chamfer/taper 参数。学：倒角是高频需求（留 v1.4 路线图，本轮先实体化）
- GitHub/Blender 源码站 solidify 实现资料（只看概念不抄 GPL 代码）：内外壳+rim 侧壁、均厚靠法线夹角补偿、非流形边特殊处理。学：算法结构自写（最小二乘均厚）

抽什么 → 落地什么：
- Blender Solidify → 实体化修改器（简单模式）：thickness/offset(-1内/0中/1外)/rim 侧壁/even 均厚（≤3 平面最小二乘解偏移，立方体壁厚精确；平滑面夹角补偿封顶防冒尖），进修改器栈可启停/排序/烘焙，GUI+CLI 入口
- Blender Follow Path → 曲线路径动画：Catmull-Rom 过控制点、弧长重参数化匀速、朝向切线（pitch/yaw）、缓动、闭合环路、帧外夹取；CLI path set/show/clear，GUI 一键绕行
- Tinkercad 切片友好 → 修历史绕向 bug：立方体/球/圆环/挤出面绕向朝内改朝外（有符号体积为正），STL 法线朝外，切片软件不用再修复
没做什么（诚实）：
- 实体化无复杂模式（非流形保流形求解）、无顶点组厚度、无材质偏移、无厚度钳制；厚度只许正数（内外靠 offset）
- 路径无曲线物体编辑/权重、不能沿路径变形（Curve 修改器式弯曲未做），朝向只算 pitch/yaw+原滚转
- 仍无布尔/倒角、图片纹理/UV、逐像素节点、透明混合（路线图 v1.4）

## v1.3.0 小优化：glTF 2.0/GLB 导出导入（2026-12-23 晚轮，不升版）
搜了谁（网络横评/官网/文档 + GitHub，多轮，只学优点自写，不抄代码）：
- 2026 免费 3D 横评多篇（Mechanical Geek 3D 打印 CAD 对比、Beets3D TOP6、Meshy 14 款、Mixos 浏览器建模）：Blender/FreeCAD/Tinkercad/Fusion/Onshape/OpenSCAD/Spline/Womp 的导出矩阵里，glTF/GLB 已是 Tinkercad/Womp/Spline 的标配交付格式，STL/OBJ 只剩切片与老管线；Spline/Womp 还把 GLB 导出放付费档——我们免费给，不学付费墙/水印
- Blender→three.js glTF 导出指南（threejsresources/MasterAllArts）：GLB 单文件一请求、无丢贴图；原理化 BSDF 映射到 glTF metallic-roughness（baseColor/metallic/roughness/emissive），导出前 Apply 修改器、Y-up。学：我们的材质节点本就是原理化参数，正好一一映射；修改器求值烘焙、我们本就 Y-up 无需轴转换
- Khronos glTF 规范生态（GitHub KhronosGroup/glTF、glTF-Validator、glTF-Tutorials）+ GLB 结构资料（Open3D/meshio++ 文档）：12 字节头（magic glTF/版本2/总长）+ JSON chunk（空格补齐）+ BIN chunk（零补齐）、4 字节对齐、buffers→bufferViews→accessors 间接层、POSITION 必须带真实 min/max、校验器查 accessor 越界与对齐。学：按规范自写容器与校验式测试，不引第三方库
- three.js GLTFExporter/GLTFLoader 与 Babylon.js glTF serializer（GitHub/官方文档、mc-gltf-export、node-three-gltf）：场景图 node/mesh/material 分离、binary:true 打 GLB、导出后用 Loader 回读做冒烟测试、onlyVisible 语义。学：每物体一个 node、隐藏/集合隐藏不导出、导出后自家导入回读验证
- FreeCAD/OpenSCAD 格式讨论（FreeCAD 论坛 3MF 帖、格式对比文）：3MF 管打印（单位/多材料）、glTF 管实时交付（PBR/场景图），定位不同。学：本轮补 glTF 交付口，3MF 留路线图，不混为一谈
- Blender 3D Print Toolbox 手册：watertight/非流形/退化面检查。学：导出前几何健康意识（本轮靠绕向已朝外+索引/法线校验测试；完整网格体检留后续）

抽什么 → 落地什么：
- Blender/three.js/Tinkercad/Womp 的 GLB 单文件交付 → export_glb/export_gltf：glTF 2.0 二进制 GLB + 文本 .gltf（内嵌 base64 buffer），当前帧快照（修改器求值+父子/路径变换烘焙）、按集合导出、隐藏不导出、集合名进 node extras
- 原理化→PBR 映射 → baseColorFactor（sRGB 转线性，校验器/three.js 按线性读）、metallic/roughnessFactor、alpha<1 时 alphaMode BLEND、地面 doubleSided、自发光强度>1 走 KHR_materials_emissive_strength 扩展；平滑着色共享顶点法线、平面着色拆面法线
- three.js 回读冒烟 → import_gltf：GLB/.gltf 导入回场景（节点层级 TRS/matrix 烘焙、镜像翻绕向、索引/非索引、三角/条带/扇形、外部 .bin 与 data URI、PBR 因子转回材质节点、线性转回 sRGB）；外部 buffer 路径越界/网络 URI 拒绝，截断/坏文件明确报错；CLI convert 支持 GLB 预览+--out-project 存回工程，GUI 导出 GLB/集合 GLB/导入 GLB 入口

没做什么（诚实）：
- 导出是当前帧静态快照：无动画通道/骨骼蒙皮/形态键，关键帧与路径只烘焙所选帧姿态
- 无图片纹理/UV（我们本就没有 UV 图片纹理），程序纹理不烘焙进 GLB；导入忽略贴图/骨骼/动画，只保几何+变换+PBR 因子
- 无 Draco 压缩（KHR_draco_mesh_compression）、无相机/灯光导出（KHR_lights_punctual 留后续）；3MF/倒角/布尔仍在路线图
