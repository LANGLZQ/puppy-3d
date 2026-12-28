import argparse, os, sys
from .core import (VERSION, PRIMITIVES, TEMPLATES, PARAM_SPECS, Scene, Object3D,
                   demo_scene, template_scene, render, render_animation, export_obj,
                   import_obj, export_stl, import_stl, export_gltf, import_gltf, clone_array, scatter,
                   set_param, dimensions, push_pull, extrude_profile, sculpt,
                   MODIFIER_TYPES, MATERIAL_PRESETS, add_modifier, remove_modifier,
                   set_modifier_enabled, move_modifier, set_modifier_param,
                   apply_modifiers, modifier_summary, set_material_param,
                   set_path, clear_path, path_summary, curve_point_at, EASINGS,
                   apply_material_preset, material_summary, effective_material)

def _load(path):
    return Scene.load(path) if path else demo_scene()

def _find(scene, name):
    obj = scene.find_object(name) if name else next(
        (o for o in scene.objects if o.kind != "plane"), None)
    if obj is None:
        raise ValueError("找不到物体：%s（先用 info 看物体名）" % name)
    return obj

def _parse_vec(text):
    parts = [float(x) for x in str(text).replace("，", ",").split(",")]
    if len(parts) != 3:
        raise ValueError("向量要 3 个数，如 1.2,0,0")
    return parts

def main(argv=None):
    p = argparse.ArgumentParser(prog="puppy-3d", description="小狗三维：场景、关键帧动画、修改器、材质节点、集合、软件渲染（无广告）")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("version")
    sub.add_parser("primitives")
    d = sub.add_parser("demo"); d.add_argument("out", nargs="?", default="demo.puppy3d.json")
    r = sub.add_parser("render")
    r.add_argument("out"); r.add_argument("--project"); r.add_argument("--frame", type=int, default=1)
    r.add_argument("--width", type=int, default=960); r.add_argument("--height", type=int, default=720)
    r.add_argument("--supersample", type=int, default=2)
    a = sub.add_parser("animate")
    a.add_argument("out_dir"); a.add_argument("--project")
    a.add_argument("--width", type=int, default=640); a.add_argument("--height", type=int, default=480)
    a.add_argument("--step", type=int, default=1)
    i = sub.add_parser("info"); i.add_argument("--project")
    e = sub.add_parser("export", help="导出 OBJ(+MTL)/STL/GLB/glTF（按扩展名）；可只导出某集合")
    e.add_argument("out"); e.add_argument("--project")
    e.add_argument("--frame", type=int, default=1)
    e.add_argument("--collection", help="只导出这个集合")
    e.add_argument("--stl-format", choices=["binary", "ascii"], default="binary",
                   help="STL 格式：binary 二进制(默认,小) / ascii 文本(可读)")
    e.add_argument("--no-mtl", action="store_true", help="OBJ 不写配套 .mtl 材质文件")
    c = sub.add_parser("convert", help="OBJ/STL/GLB/glTF 导入并渲染预览图")
    c.add_argument("model"); c.add_argument("out_png")
    c.add_argument("--out-project", help="同时把导入结果存成小狗三维工程 JSON")
    t = sub.add_parser("template", help="新手模板场景 house/robot/tree/rocket/car")
    t.add_argument("name"); t.add_argument("out", nargs="?", default="template.json")
    cl = sub.add_parser("clone", help="克隆阵列 linear/grid/radial")
    cl.add_argument("--project"); cl.add_argument("--mode", default="radial")
    cl.add_argument("--count", type=int, default=8); cl.add_argument("--out", default="clone.json")
    sc = sub.add_parser("scatter", help="程序化散布")
    sc.add_argument("--count", type=int, default=30); sc.add_argument("--seed", type=int, default=7)
    sc.add_argument("--out", default="scatter.json")
    ex = sub.add_parser("extrude", help="推拉挤出演示：星形轮廓挤出渲染")
    ex.add_argument("out_png")
    sub.add_parser("templates")
    # ---- v1.2 修改器栈（Blender 式，非破坏性）----
    mo = sub.add_parser("modifier", help="修改器栈：add/list/remove/toggle/move/set/apply")
    mo_sub = mo.add_subparsers(dest="action")
    for act, help_ in [("add", "加修改器 array/mirror/subdiv/solidify"), ("list", "看修改器栈"),
                       ("remove", "移除"), ("toggle", "启用/禁用"), ("move", "上移/下移"),
                       ("set", "改参数"), ("apply", "烘焙进网格并清空栈")]:
        sp = mo_sub.add_parser(act, help=help_)
        sp.add_argument("--project"); sp.add_argument("--object", help="物体名/id（默认第一个非地面）")
        if act != "list":
            sp.add_argument("--out", default=None, help="保存到的工程（默认覆盖 --project 或 modifier.json）")
        if act == "add":
            sp.add_argument("--type", required=True, choices=list(MODIFIER_TYPES))
            sp.add_argument("--count", type=int, default=3, help="阵列数量")
            sp.add_argument("--offset", default="1.2,0,0", help="阵列偏移向量 x,y,z（方向+间距）")
            sp.add_argument("--axis", default="x", choices=["x", "y", "z"], help="镜像轴")
            sp.add_argument("--no-keep-original", action="store_true", help="镜像只留镜像份")
            sp.add_argument("--levels", type=int, default=1, help="细分级别 0~3")
            sp.add_argument("--linear", action="store_true", help="细分只加密不平滑")
            sp.add_argument("--thickness", type=float, default=0.1, help="实体化壁厚")
            sp.add_argument("--solidify-offset", type=float, default=0.0,
                            help="实体化 offset -1内侧/0居中/1外侧")
            sp.add_argument("--no-rim", action="store_true", help="实体化不补边界侧壁")
            sp.add_argument("--no-even", action="store_true", help="实体化关均厚补偿")
        if act in ("remove", "toggle", "move", "set"):
            sp.add_argument("--index", required=True, help="修改器序号或名称")
        if act == "toggle":
            sp.add_argument("--off", action="store_true", help="禁用（默认启用）")
        if act == "move":
            sp.add_argument("--delta", type=int, default=-1, help="-1 上移先应用，+1 下移")
        if act == "set":
            sp.add_argument("--key", required=True, help="count/offset/axis/levels/smooth/keep_original/thickness/rim/even_thickness")
            sp.add_argument("--value", required=True)
    # ---- v1.2 集合 ----
    co = sub.add_parser("collection", help="集合管理：create/list/rename/delete/add/remove/show/hide")
    co_sub = co.add_subparsers(dest="action")
    for act in ("create", "list", "rename", "delete", "add", "remove", "show", "hide"):
        sp = co_sub.add_parser(act)
        sp.add_argument("--project")
        if act != "list":
            sp.add_argument("--out", default=None)
        if act in ("create", "rename", "delete", "add", "show", "hide"):
            sp.add_argument("--name", required=True, help="集合名")
        if act == "rename":
            sp.add_argument("--new-name", required=True)
        if act in ("add", "remove"):
            sp.add_argument("--object", required=True, help="物体名/id")
    # ---- v1.2 材质节点 ----
    ma = sub.add_parser("material", help="材质节点：show/set/preset（原理化参数）")
    ma_sub = ma.add_subparsers(dest="action")
    for act in ("show", "set", "preset"):
        sp = ma_sub.add_parser(act)
        sp.add_argument("--project"); sp.add_argument("--object")
        if act == "set":
            sp.add_argument("--out", default=None)
            sp.add_argument("--base-color"); sp.add_argument("--roughness", type=float)
            sp.add_argument("--metallic", type=float); sp.add_argument("--specular", type=float)
            sp.add_argument("--alpha", type=float); sp.add_argument("--ior", type=float)
            sp.add_argument("--emission-color"); sp.add_argument("--emission-strength", type=float)
        if act == "preset":
            sp.add_argument("--out", default=None)
            sp.add_argument("--name", required=True, choices=list(MATERIAL_PRESETS))
    # ---- v1.3 曲线路径动画 ----
    pa = sub.add_parser("path", help="曲线路径动画：set/show/clear（Catmull-Rom，弧长匀速）")
    pa_sub = pa.add_subparsers(dest="action")
    for act in ("set", "show", "clear"):
        sp = pa_sub.add_parser(act)
        sp.add_argument("--project"); sp.add_argument("--object")
        if act != "show":
            sp.add_argument("--out", default=None)
        if act == "set":
            sp.add_argument("--points", required=True,
                            help="控制点 x,y,z;x,y,z;...（至少2个，闭合至少3个）")
            sp.add_argument("--start", type=int, default=1)
            sp.add_argument("--end", type=int, default=60)
            sp.add_argument("--easing", default="linear", choices=list(EASINGS))
            sp.add_argument("--no-align", action="store_true", help="不朝向切线")
            sp.add_argument("--closed", action="store_true", help="闭合环路")
    sub.add_parser("gui")
    args = p.parse_args(argv)
    cmd = args.cmd or "gui"
    try:
        if cmd == "version":
            print("小狗三维 puppy-3d", VERSION)
        elif cmd == "primitives":
            for k, (label, _) in PRIMITIVES.items():
                print(k, label)
        elif cmd == "demo":
            demo_scene().save(args.out); print("示例工程已保存:", args.out)
        elif cmd == "render":
            scene = _load(args.project)
            render(scene, args.width, args.height, args.frame, args.supersample).save_png(args.out)
            print("渲染完成:", args.out)
        elif cmd == "animate":
            scene = _load(args.project)
            paths = render_animation(scene, args.out_dir, args.width, args.height, step=args.step)
            print("动画帧序列 %d 张 -> %s" % (len(paths), args.out_dir))
            try:
                from PIL import Image
                imgs = [Image.open(x) for x in paths]
                gif = os.path.join(args.out_dir, "animation.gif")
                imgs[0].save(gif, save_all=True, append_images=imgs[1:],
                             duration=int(1000/scene.fps), loop=0)
                print("GIF 已合成:", gif)
            except ImportError:
                print("未装 Pillow，只导出 PNG 帧序列（pip install pillow 可合成 GIF）")
        elif cmd == "info":
            scene = _load(args.project)
            print("物体 %d 个，集合 %d 个，帧 %d-%d @%dfps" % (
                len(scene.objects), len(scene.collections),
                scene.frame_start, scene.frame_end, scene.fps))
            for c in scene.collections:
                print("集合 [%s] %s（%d 个物体）" % (
                    "显示" if c["visible"] else "隐藏", c["name"],
                    len(scene.collection_objects(c["id"]))))
            for o in scene.objects:
                em = o.evaluated_mesh()
                print("- %s [%s]%s 位置%s 尺寸%s 纹理%s 关键帧%d 修改器%d 求值%d顶点/%d面 材质:%s" % (
                    o.name, o.kind,
                    " 集合:%s" % scene.collection_name_of(o) if o.collection_id else "",
                    o.position, tuple(round(x, 2) for x in dimensions(o)), o.texture,
                    len(o.keyframes), len(o.modifiers), len(em.vertices), len(em.faces),
                    material_summary(o) + (" " + path_summary(o) if o.path else "")))
            print("光源 %d 盏" % (len(scene.lights) or 1))
        elif cmd == "export":
            scene = _load(args.project)
            if args.out.lower().endswith((".glb", ".gltf")):
                export_gltf(scene, args.out, args.frame, collection=args.collection)
                print("已导出 %s（glTF 2.0 PBR，当前帧快照）: %s" % (
                    "GLB 单文件" if args.out.lower().endswith(".glb") else "glTF 文本",
                    args.out))
            elif args.out.lower().endswith(".stl"):
                export_stl(scene, args.out, args.frame,
                           binary=(args.stl_format == "binary"),
                           collection=args.collection)
                print("已导出 STL（%s）: %s" % (args.stl_format, args.out))
            else:
                export_obj(scene, args.out, args.frame, collection=args.collection,
                           write_mtl=not args.no_mtl)
                print("已导出 OBJ: %s%s" % (args.out,
                      "" if args.no_mtl else "（含 .mtl 材质）"))
        elif cmd == "convert":
            if args.model.lower().endswith((".glb", ".gltf")):
                scene = import_gltf(args.model)   # 多物体场景原样导入，不再叠地面
                render(scene, 960, 720, 1, 2).save_png(args.out_png)
                print("glTF 场景 %d 个物体：%s，预览 %s" % (
                    len(scene.objects),
                    "、".join("%s(%d面,%s)" % (o.name, len(o.mesh.faces),
                              material_summary(o)) for o in scene.objects),
                    args.out_png))
            else:
                obj = import_stl(args.model) if args.model.lower().endswith(".stl") else import_obj(args.model)
                scene = Scene()
                scene.add(Object3D("地面", "plane", position=(0,0,0), color="#3a414d", specular=0.05))
                scene.add(obj)
                render(scene, 960, 720, 1, 2).save_png(args.out_png)
                print("模型 %s：%d 顶点 %d 面，预览 %s，材质:%s" % (
                    obj.name, len(obj.mesh.vertices), len(obj.mesh.faces), args.out_png,
                    material_summary(obj)))
            if args.out_project:
                scene.save(args.out_project)
                print("导入结果已存工程:", args.out_project)
        elif cmd == "templates":
            for k, v in TEMPLATES.items(): print(k, v)
        elif cmd == "template":
            template_scene(args.name).save(args.out)
            print("模板 %s 已保存: %s" % (args.name, args.out))
        elif cmd == "clone":
            scene = _load(args.project)
            src = next(o for o in scene.objects if o.kind != "plane")
            made = clone_array(scene, src, mode=args.mode, count=args.count)
            scene.save(args.out)
            print("克隆 %d 个（%s）-> %s" % (len(made), args.mode, args.out))
        elif cmd == "scatter":
            scene = Scene()
            scene.add(Object3D("地面", "plane", position=(0,0,0), color="#3a414d", specular=0.05))
            scatter(scene, count=args.count, seed=args.seed)
            scene.save(args.out)
            print("散布 %d 个（种子%d）-> %s" % (args.count, args.seed, args.out))
        elif cmd == "extrude":
            import math as _m
            pts = []
            for i in range(10):
                r = 1.2 if i % 2 == 0 else 0.5
                a = _m.pi*i/5
                pts.append((r*_m.cos(a), r*_m.sin(a)))
            scene = Scene()
            scene.add(Object3D("地面", "plane", position=(0,0,0), color="#3a414d", specular=0.05))
            star = Object3D("星形挤出", "mesh", position=(0,0.2,0), rotation=(0,0,0),
                            mesh=extrude_profile(pts, 0.8), color="#c9a227", texture="checker")
            scene.add(star)
            render(scene, 800, 600, 1, 2).save_png(args.out_png)
            print("推拉挤出渲染:", args.out_png)
        elif cmd == "modifier":
            if not args.action:
                p.parse_args(["modifier", "--help"])
            scene = _load(args.project)
            obj = _find(scene, args.object)
            if args.action == "list":
                print("%s 原始 %d 顶点/%d 面，求值后 %d 顶点/%d 面" % (
                    obj.name, len(obj.mesh.vertices), len(obj.mesh.faces),
                    len(obj.evaluated_mesh().vertices), len(obj.evaluated_mesh().faces)))
                for idx, name, typ, enabled, desc in modifier_summary(obj):
                    print("  %d. [%s] %s（%s）%s" % (idx, "开" if enabled else "关",
                                                    name, MODIFIER_TYPES[typ], desc))
                if not obj.modifiers:
                    print("  （无修改器）")
            else:
                if args.action == "add":
                    if args.type == "array":
                        mod = add_modifier(obj, "array", count=args.count,
                                           offset=_parse_vec(args.offset))
                    elif args.type == "mirror":
                        mod = add_modifier(obj, "mirror", axis=args.axis,
                                           keep_original=not args.no_keep_original)
                    elif args.type == "solidify":
                        mod = add_modifier(obj, "solidify", thickness=args.thickness,
                                           offset=args.solidify_offset,
                                           rim=not args.no_rim,
                                           even_thickness=not args.no_even)
                    else:
                        mod = add_modifier(obj, "subdiv", levels=args.levels,
                                           smooth=not args.linear)
                    print("已加修改器 %s（%s）到 %s" % (mod["name"], MODIFIER_TYPES[mod["type"]], obj.name))
                elif args.action == "remove":
                    print("已移除修改器", remove_modifier(obj, args.index)["name"])
                elif args.action == "toggle":
                    mod = set_modifier_enabled(obj, args.index, not args.off)
                    print("修改器 %s 已%s" % (mod["name"], "禁用" if args.off else "启用"))
                elif args.action == "move":
                    print("修改器已移到序号", move_modifier(obj, args.index, args.delta))
                elif args.action == "set":
                    value = args.value
                    mod_type = obj.modifiers[int(args.index)]["type"] \
                        if str(args.index).isdigit() else None
                    if args.key in ("count", "levels"):
                        value = int(value)
                    elif args.key == "thickness":
                        value = float(value)
                    elif args.key == "offset" and mod_type == "solidify":
                        value = float(value)
                    elif args.key == "offset":
                        value = _parse_vec(value)
                    elif args.key in ("smooth", "keep_original", "rim",
                                      "even_thickness"):
                        value = value.lower() in ("1", "true", "yes", "开")
                    mod = set_modifier_param(obj, args.index, args.key, value)
                    print("修改器 %s 参数 %s=%s" % (mod["name"], args.key, value))
                elif args.action == "apply":
                    apply_modifiers(obj)
                    print("%s 修改器已烘焙进网格：%d 顶点/%d 面，栈已清空" % (
                        obj.name, len(obj.mesh.vertices), len(obj.mesh.faces)))
                out = args.out or args.project or "modifier.json"
                scene.save(out)
                em = obj.evaluated_mesh()
                print("求值后 %d 顶点/%d 面，已保存: %s" % (len(em.vertices), len(em.faces), out))
        elif cmd == "collection":
            if not args.action:
                p.parse_args(["collection", "--help"])
            scene = _load(args.project)
            if args.action == "list":
                if not scene.collections:
                    print("（无集合）")
                for c in scene.collections:
                    names = "、".join(o.name for o in scene.collection_objects(c["id"])) or "空"
                    print("[%s] %s（id=%d）：%s" % ("显示" if c["visible"] else "隐藏",
                                                    c["name"], c["id"], names))
                loose = [o.name for o in scene.objects if o.collection_id is None]
                if loose:
                    print("未分组：", "、".join(loose))
            else:
                if args.action == "create":
                    print("已建集合", scene.create_collection(args.name)["name"])
                elif args.action == "rename":
                    print("集合已改名", scene.rename_collection(args.name, args.new_name)["name"])
                elif args.action == "delete":
                    print("已删集合（物体保留）", scene.delete_collection(args.name)["name"])
                elif args.action == "add":
                    obj = _find(scene, args.object)
                    scene.add_to_collection(obj, args.name)
                    print("%s 已加入集合 %s" % (obj.name, args.name))
                elif args.action == "remove":
                    obj = _find(scene, args.object)
                    scene.remove_from_collection(obj)
                    print("%s 已移出集合" % obj.name)
                elif args.action in ("show", "hide"):
                    c = scene.set_collection_visible(args.name, args.action == "show")
                    print("集合 %s 已%s" % (c["name"], "显示" if c["visible"] else "隐藏"))
                out = args.out or args.project or "collection.json"
                scene.save(out); print("已保存:", out)
        elif cmd == "material":
            if not args.action:
                p.parse_args(["material", "--help"])
            scene = _load(args.project)
            obj = _find(scene, args.object)
            if args.action == "show":
                print(obj.name, material_summary(obj))
                if obj.material_nodes:
                    for n in obj.material_nodes["nodes"]:
                        print("  节点 %s [%s] %s" % (n["id"], n["type"], n.get("params", {})))
                    for l in obj.material_nodes["links"]:
                        print("  连线 %s.%s -> %s.%s" % (*l["from"], *l["to"]))
                print("  求值:", effective_material(obj))
            else:
                if args.action == "preset":
                    apply_material_preset(obj, args.name)
                    print("%s 已套用材质预设 %s（%s）" % (
                        obj.name, args.name, MATERIAL_PRESETS[args.name][0]))
                else:
                    changed = []
                    for key, val in [("base_color", args.base_color),
                                     ("roughness", args.roughness),
                                     ("metallic", args.metallic),
                                     ("specular", args.specular),
                                     ("alpha", args.alpha), ("ior", args.ior),
                                     ("emission_color", args.emission_color),
                                     ("emission_strength", args.emission_strength)]:
                        if val is not None:
                            set_material_param(obj, key, val); changed.append(key)
                    if not changed:
                        raise ValueError("没给要改的材质参数，如 --roughness 0.2 --metallic 1")
                    print("%s 材质已改：%s" % (obj.name, "、".join(changed)))
                print(obj.name, material_summary(obj))
                out = args.out or args.project or "material.json"
                scene.save(out); print("已保存:", out)
        elif cmd == "path":
            if not args.action:
                p.parse_args(["path", "--help"])
            scene = _load(args.project)
            obj = _find(scene, args.object)
            if args.action == "show":
                print(obj.name, path_summary(obj))
                if obj.path:
                    for label, u in (("起点", 0.0), ("中点", 0.5), ("终点", 1.0)):
                        point, _t = curve_point_at(obj.path, u)
                        print("  %s %s" % (label, tuple(round(x, 3) for x in point)))
            else:
                if args.action == "set":
                    points = [_parse_vec(t) for t in
                              args.points.replace("；", ";").split(";") if t.strip()]
                    set_path(obj, points, args.start, args.end,
                             align=not args.no_align, easing=args.easing,
                             closed=args.closed)
                    print("%s 已设%s" % (obj.name, path_summary(obj)))
                else:
                    clear_path(obj)
                    print("%s 路径已清除" % obj.name)
                out = args.out or args.project or "path.json"
                scene.save(out); print("已保存:", out)
        elif cmd == "gui":
            from .gui import run_gui
            run_gui()
    except (OSError, ValueError, KeyError) as e:
        print("出错了:", e, file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
