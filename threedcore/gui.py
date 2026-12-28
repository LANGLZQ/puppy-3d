"""小狗三维 GUI：视口软件渲染、轨道相机、物体/修改器/材质节点/集合面板、关键帧时间线。

v1.3：实体化修改器入口+曲线路径按钮。v1.2：右侧改四页签（物体/修改器/材质节点/集合），学 Blender 属性编辑器分区；
材质节点是参数面板+节点图摘要，不是完整节点画布（诚实标注在界面上）。
"""
import tkinter as tk
from tkinter import ttk, filedialog, colorchooser, messagebox, simpledialog
from .core import (PRIMITIVES, TEMPLATES, TEXTURES, PARAM_SPECS, Scene, Object3D,
                   demo_scene, template_scene, render, export_obj, import_obj,
                   export_stl, import_stl, export_gltf, import_gltf, clone_array, scatter, set_param,
                   dimensions, push_pull, sculpt, noise_displace,
                   MODIFIER_TYPES, MATERIAL_PRESETS, add_modifier, remove_modifier,
                   set_modifier_enabled, move_modifier, apply_modifiers,
                   modifier_summary, set_material_param, apply_material_preset,
                   effective_material, material_summary, set_path, clear_path, path_summary)

class App:
    def __init__(self, root):
        self.root = root
        root.title("小狗三维 puppy-3d v1.3")
        root.geometry("1220x780")
        self.scene = demo_scene()
        self.frame = 1
        self.playing = False
        self.dark = True
        self._photo = None
        self._drag = None
        self._build()
        self.refresh_list()
        self.redraw()

    def _build(self):
        top = ttk.Frame(self.root); top.pack(fill="x", padx=6, pady=4)
        for text, fn in [("打开工程", self.open_project), ("保存工程", self.save_project),
                         ("导入 OBJ/STL/GLB", self.import_model),
                         ("导出 OBJ+MTL", lambda: self.export("obj")),
                         ("导出 STL·二进制", lambda: self.export("stl", binary=True)),
                         ("导出 STL·ASCII", lambda: self.export("stl", binary=False)),
                         ("导出 GLB", lambda: self.export("glb")),
                         ("渲染 PNG", self.render_png),
                         ("导出动画帧", self.export_anim), ("深/浅色", self.toggle_theme)]:
            ttk.Button(top, text=text, command=fn).pack(side="left", padx=2)
        body = ttk.Frame(self.root); body.pack(fill="both", expand=True, padx=6)
        left = ttk.Frame(body, width=215); left.pack(side="left", fill="y")
        ttk.Label(left, text="添加图元").pack(anchor="w")
        for kind, (label, _) in PRIMITIVES.items():
            ttk.Button(left, text="+ " + label,
                       command=lambda k=kind: self.add_primitive(k)).pack(fill="x", pady=1)
        ttk.Label(left, text="场景物体（集合/物体）").pack(anchor="w", pady=(8, 0))
        self.listbox = tk.Listbox(left, height=10, exportselection=False)
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", lambda e: self.sync_panel())
        ttk.Button(left, text="删除选中", command=self.delete_selected).pack(fill="x", pady=2)
        ttk.Label(left, text="新手模板（Tinkercad 式）").pack(anchor="w", pady=(8, 0))
        for key, label in TEMPLATES.items():
            ttk.Button(left, text="模板·" + label,
                       command=lambda k=key: self.load_template(k)).pack(fill="x", pady=1)
        ttk.Label(left, text="克隆/程序化").pack(anchor="w", pady=(8, 0))
        ttk.Button(left, text="克隆环绕 ×8（C4D 式）", command=lambda: self.do_clone("radial")).pack(fill="x", pady=1)
        ttk.Button(left, text="克隆网格 3×3", command=lambda: self.do_clone("grid")).pack(fill="x", pady=1)
        ttk.Button(left, text="程序化散布松树（Houdini 式）", command=self.do_scatter).pack(fill="x", pady=1)
        self.view = tk.Label(body, bg="#20242c", cursor="fleur")
        self.view.pack(side="left", fill="both", expand=True, padx=6)
        self.view.bind("<ButtonPress-1>", lambda e: setattr(self, "_drag", (e.x, e.y)))
        self.view.bind("<B1-Motion>", self.orbit)
        self.view.bind("<MouseWheel>", self.zoom)
        self.view.bind("<Button-4>", lambda e: self.zoom(e, 1))
        self.view.bind("<Button-5>", lambda e: self.zoom(e, -1))
        self._resize_job = None
        self.view.bind("<Configure>", self._on_resize)
        # 右侧四页签（Blender 属性编辑器式分区，避免一长条滚不动）
        self.tabs = ttk.Notebook(body, width=275)
        self.tabs.pack(side="left", fill="y")
        tab_obj = ttk.Frame(self.tabs); self.tabs.add(tab_obj, text="物体")
        tab_mod = ttk.Frame(self.tabs); self.tabs.add(tab_mod, text="修改器")
        tab_mat = ttk.Frame(self.tabs); self.tabs.add(tab_mat, text="材质节点")
        tab_col = ttk.Frame(self.tabs); self.tabs.add(tab_col, text="集合")
        self._build_object_tab(tab_obj)
        self._build_modifier_tab(tab_mod)
        self._build_material_tab(tab_mat)
        self._build_collection_tab(tab_col)
        bottom = ttk.Frame(self.root); bottom.pack(fill="x", padx=6, pady=4)
        self.play_btn = ttk.Button(bottom, text="▶ 播放", command=self.toggle_play)
        self.play_btn.pack(side="left")
        self.timeline = ttk.Scale(bottom, from_=self.scene.frame_start, to=self.scene.frame_end,
                                  command=self.scrub)
        self.timeline.pack(side="left", fill="x", expand=True, padx=6)
        self.frame_label = ttk.Label(bottom, text="帧 1")
        self.frame_label.pack(side="left")
        ttk.Button(bottom, text="◆ 插入关键帧", command=self.insert_key).pack(side="left", padx=4)
        self.status = ttk.Label(self.root, text="就绪", relief="sunken", anchor="w")
        self.status.pack(fill="x")

    def _build_object_tab(self, right):
        ttk.Label(right, text="变换（位置 / 旋转° / 缩放）").pack(anchor="w", pady=(6, 0))
        self.entries = {}
        for group in ("position", "rotation", "scale"):
            row = ttk.Frame(right); row.pack(fill="x", pady=1)
            ttk.Label(row, text={"position":"位置","rotation":"旋转","scale":"缩放"}[group], width=5).pack(side="left")
            for axis in range(3):
                e = ttk.Entry(row, width=7); e.pack(side="left", padx=1)
                self.entries[(group, axis)] = e
        ttk.Button(right, text="应用变换", command=self.apply_transform).pack(fill="x", pady=3)
        ttk.Button(right, text="材质颜色…", command=self.pick_color).pack(fill="x", pady=1)
        self.wire = tk.BooleanVar()
        ttk.Checkbutton(right, text="线框叠加", variable=self.wire, command=self.apply_wire).pack(anchor="w")
        self.smooth = tk.BooleanVar(value=True)
        ttk.Checkbutton(right, text="平滑着色", variable=self.smooth, command=self.apply_smooth).pack(anchor="w")
        row = ttk.Frame(right); row.pack(fill="x", pady=2)
        ttk.Label(row, text="纹理").pack(side="left")
        self.texture = ttk.Combobox(row, values=list(TEXTURES), width=10, state="readonly")
        self.texture.set("none"); self.texture.pack(side="left", padx=4)
        self.texture.bind("<<ComboboxSelected>>", lambda e: self.apply_texture())
        ttk.Label(right, text="参数化尺寸（FreeCAD 式）").pack(anchor="w", pady=(8, 0))
        self.param_label = ttk.Label(right, text="—"); self.param_label.pack(anchor="w")
        prow = ttk.Frame(right); prow.pack(fill="x", pady=1)
        self.param_name = ttk.Combobox(prow, values=[], width=10, state="readonly")
        self.param_name.pack(side="left")
        self.param_value = ttk.Entry(prow, width=8); self.param_value.pack(side="left", padx=2)
        ttk.Button(prow, text="应用", command=self.apply_param).pack(side="left")
        ttk.Label(right, text="建模（推拉/雕刻）").pack(anchor="w", pady=(8, 0))
        ttk.Button(right, text="推拉面 +0.4（SketchUp 式）", command=self.do_push_pull).pack(fill="x", pady=1)
        ttk.Button(right, text="雕刻膨胀笔刷（ZBrush 式）", command=self.do_sculpt).pack(fill="x", pady=1)
        ttk.Button(right, text="噪声置换（Houdini 式）", command=self.do_noise).pack(fill="x", pady=1)
        ttk.Label(right, text="曲线路径动画（Follow Path 式）").pack(anchor="w", pady=(8, 0))
        self.path_label = ttk.Label(right, text="无路径", wraplength=260, justify="left")
        self.path_label.pack(anchor="w")
        ttk.Button(right, text="沿闭合曲线绕行一圈", command=self.do_path_loop).pack(fill="x", pady=1)
        ttk.Button(right, text="清除路径", command=self.do_path_clear).pack(fill="x", pady=1)
        ttk.Label(right, text="光照").pack(anchor="w", pady=(8, 0))
        self.ambient = tk.DoubleVar(value=self.scene.light["ambient"])
        ttk.Scale(right, from_=0, to=0.9, variable=self.ambient,
                  command=lambda v: self.set_light()).pack(fill="x")
        self.shadows = tk.BooleanVar(value=True)
        ttk.Checkbutton(right, text="阴影", variable=self.shadows, command=self.set_light).pack(anchor="w")
        ttk.Button(right, text="加一盏点光源（多光源）", command=self.add_point_light).pack(fill="x", pady=2)
        ttk.Label(right, text="拖动视口旋转相机，滚轮缩放。\n软件渲染，非实时引擎。").pack(anchor="w", pady=8)

    def _build_modifier_tab(self, tab):
        ttk.Label(tab, text="修改器栈（Blender 式·非破坏性）\n从上到下依次应用，原始网格不动",
                  justify="left").pack(anchor="w", pady=(6, 2))
        self.mod_list = tk.Listbox(tab, height=7, exportselection=False)
        self.mod_list.pack(fill="x")
        row = ttk.Frame(tab); row.pack(fill="x", pady=2)
        for text, fn in [("↑上移", lambda: self.mod_move(-1)), ("↓下移", lambda: self.mod_move(1)),
                         ("开/关", self.mod_toggle), ("移除", self.mod_remove)]:
            ttk.Button(row, text=text, command=fn).pack(side="left", expand=True, fill="x", padx=1)
        ttk.Button(tab, text="应用全部（烘焙进网格·不可逆）", command=self.mod_apply).pack(fill="x", pady=2)
        self.eval_label = ttk.Label(tab, text="—", wraplength=260, justify="left")
        self.eval_label.pack(anchor="w", pady=2)
        ttk.Separator(tab).pack(fill="x", pady=4)
        ttk.Label(tab, text="添加修改器").pack(anchor="w")
        row = ttk.Frame(tab); row.pack(fill="x", pady=1)
        ttk.Label(row, text="阵列数量", width=9).pack(side="left")
        self.mod_count = ttk.Entry(row, width=6); self.mod_count.insert(0, "3")
        self.mod_count.pack(side="left")
        ttk.Label(row, text="偏移x,y,z").pack(side="left", padx=(6, 2))
        self.mod_offset = ttk.Entry(row, width=11); self.mod_offset.insert(0, "1.4,0,0")
        self.mod_offset.pack(side="left")
        ttk.Button(tab, text="+ 阵列（等距复制）", command=lambda: self.mod_add("array")).pack(fill="x", pady=1)
        row = ttk.Frame(tab); row.pack(fill="x", pady=1)
        ttk.Label(row, text="镜像轴", width=9).pack(side="left")
        self.mod_axis = ttk.Combobox(row, values=["x", "y", "z"], width=5, state="readonly")
        self.mod_axis.set("x"); self.mod_axis.pack(side="left")
        ttk.Button(tab, text="+ 镜像（轴对称复制）", command=lambda: self.mod_add("mirror")).pack(fill="x", pady=1)
        row = ttk.Frame(tab); row.pack(fill="x", pady=1)
        ttk.Label(row, text="细分级别", width=9).pack(side="left")
        self.mod_levels = ttk.Combobox(row, values=["1", "2", "3"], width=5, state="readonly")
        self.mod_levels.set("1"); self.mod_levels.pack(side="left")
        self.mod_smooth = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, text="平滑（Loop）", variable=self.mod_smooth).pack(side="left", padx=4)
        ttk.Button(tab, text="+ 细分（面×4/级）", command=lambda: self.mod_add("subdiv")).pack(fill="x", pady=1)
        row = ttk.Frame(tab); row.pack(fill="x", pady=1)
        ttk.Label(row, text="实体化厚度", width=9).pack(side="left")
        self.mod_thickness = ttk.Entry(row, width=6); self.mod_thickness.insert(0, "0.1")
        self.mod_thickness.pack(side="left")
        ttk.Label(row, text="offset").pack(side="left", padx=(6, 2))
        self.mod_sol_offset = ttk.Combobox(row, values=["-1", "0", "1"], width=4,
                                           state="readonly")
        self.mod_sol_offset.set("0"); self.mod_sol_offset.pack(side="left")
        ttk.Button(tab, text="+ 实体化（给表面加厚度）",
                   command=lambda: self.mod_add("solidify")).pack(fill="x", pady=1)
        ttk.Label(tab, text="范围说明：阵列为直线等距（无曲线偏移）；\n镜像过物体原点（无接缝合并）；\n细分是 Loop 三角细分（无折痕权重）；\n实体化是简单模式（无复杂模式/顶点组）。",
                  justify="left").pack(anchor="w", pady=6)

    def _build_material_tab(self, tab):
        ttk.Label(tab, text="材质节点（原理化参数）\n参数面板版，非完整节点画布/渲染器",
                  justify="left").pack(anchor="w", pady=(6, 2))
        row = ttk.Frame(tab); row.pack(fill="x", pady=2)
        ttk.Label(row, text="预设").pack(side="left")
        self.mat_preset = ttk.Combobox(
            row, values=["%s %s" % (k, v[0]) for k, v in MATERIAL_PRESETS.items()],
            width=14, state="readonly")
        self.mat_preset.set("plastic 塑料"); self.mat_preset.pack(side="left", padx=4)
        ttk.Button(row, text="套用", command=self.mat_apply_preset).pack(side="left")
        ttk.Button(tab, text="基础色…", command=self.pick_color).pack(fill="x", pady=2)
        self.mat_vars, self.mat_labels = {}, {}
        for key, label in [("roughness", "粗糙度"), ("metallic", "金属度"),
                           ("emission_strength", "自发光强度")]:
            row = ttk.Frame(tab); row.pack(fill="x", pady=1)
            ttk.Label(row, text=label, width=10).pack(side="left")
            var = tk.DoubleVar(value=0.5)
            self.mat_vars[key] = var
            lbl = ttk.Label(row, text="0.50", width=5)
            self.mat_labels[key] = lbl
            ttk.Scale(row, from_=0, to=1, variable=var,
                      command=lambda v, k=key: self.mat_labels[k].config(
                          text="%.2f" % float(v))).pack(side="left", fill="x", expand=True)
            lbl.pack(side="left")
        ttk.Button(tab, text="应用材质参数", command=self.mat_apply).pack(fill="x", pady=3)
        self.mat_summary = ttk.Label(tab, text="—", wraplength=260, justify="left")
        self.mat_summary.pack(anchor="w", pady=2)
        self.node_summary = ttk.Label(tab, text="—", wraplength=260, justify="left")
        self.node_summary.pack(anchor="w", pady=2)

    def _build_collection_tab(self, tab):
        ttk.Label(tab, text="集合（Blender 式分组）\n隐藏集合 = 成员不渲染/不导出",
                  justify="left").pack(anchor="w", pady=(6, 2))
        self.col_list = tk.Listbox(tab, height=8, exportselection=False)
        self.col_list.pack(fill="x")
        row = ttk.Frame(tab); row.pack(fill="x", pady=2)
        self.col_name = ttk.Entry(row, width=14); self.col_name.pack(side="left")
        ttk.Button(row, text="新建集合", command=self.col_create).pack(side="left", padx=2)
        row = ttk.Frame(tab); row.pack(fill="x", pady=1)
        for text, fn in [("改名", self.col_rename), ("删除", self.col_delete),
                         ("显示/隐藏", self.col_toggle)]:
            ttk.Button(row, text=text, command=fn).pack(side="left", expand=True, fill="x", padx=1)
        ttk.Button(tab, text="选中物体加入此集合", command=self.col_add_selected).pack(fill="x", pady=2)
        ttk.Button(tab, text="选中物体移出集合", command=self.col_remove_selected).pack(fill="x", pady=1)
        ttk.Separator(tab).pack(fill="x", pady=4)
        ttk.Button(tab, text="只导出此集合 OBJ+MTL",
                   command=lambda: self.export_collection("obj")).pack(fill="x", pady=1)
        ttk.Button(tab, text="只导出此集合 STL",
                   command=lambda: self.export_collection("stl")).pack(fill="x", pady=1)
        ttk.Button(tab, text="只导出此集合 GLB",
                   command=lambda: self.export_collection("glb")).pack(fill="x", pady=1)

    # ---- 场景操作 ----
    def selected(self):
        sel = self.listbox.curselection()
        return self.scene.objects[sel[0]] if sel and sel[0] < len(self.scene.objects) else None
    def refresh_list(self, keep=None):
        self.listbox.delete(0, "end")
        for o in self.scene.objects:
            col = self.scene.collection_name_of(o)
            label = "%s / %s [%s]" % (col, o.name, o.kind) if col else "%s [%s]" % (o.name, o.kind)
            if not self.scene.object_effectively_visible(o):
                label += "（隐藏）"
            self.listbox.insert("end", label)
        if self.scene.objects:
            idx = keep if keep is not None else len(self.scene.objects)-1
            self.listbox.selection_set(min(idx, len(self.scene.objects)-1))
        self.refresh_collections()
        self.sync_panel()
    def refresh_collections(self, keep=None):
        if not hasattr(self, "col_list"):
            return
        self.col_list.delete(0, "end")
        for c in self.scene.collections:
            self.col_list.insert("end", "%s %s（%d 个）" % (
                "👁" if c["visible"] else "—", c["name"],
                len(self.scene.collection_objects(c["id"]))))
        if self.scene.collections:
            self.col_list.selection_set(
                min(keep or 0, len(self.scene.collections)-1))
    def sync_panel(self):
        o = self.selected()
        if not o:
            return
        pos, rot, scl = o.transform_at(self.frame)
        for group, vals in (("position", pos), ("rotation", rot), ("scale", scl)):
            for axis in range(3):
                e = self.entries[(group, axis)]
                e.delete(0, "end"); e.insert(0, "%.2f" % vals[axis])
        self.wire.set(o.wireframe)
        self.smooth.set(o.smooth); self.texture.set(o.texture)
        spec = PARAM_SPECS.get(o.kind, {})
        self.param_name.config(values=list(spec))
        if spec:
            first = next(iter(spec)); self.param_name.set(first)
            self.param_value.delete(0, "end")
            self.param_value.insert(0, str(o.params.get(first, spec[first][0])))
        self.param_label.config(text="尺寸 %.2f×%.2f×%.2f" % dimensions(o))
        # 修改器页签（保留当前选中行，不每次跳回第一行）
        prev = self.mod_list.curselection()
        self.mod_list.delete(0, "end")
        for idx, name, typ, enabled, desc in modifier_summary(o):
            self.mod_list.insert("end", "%d. [%s] %s·%s %s" % (
                idx, "开" if enabled else "关", name, MODIFIER_TYPES[typ], desc))
        if o.modifiers:
            self.mod_list.selection_set(
                min(prev[0], len(o.modifiers)-1) if prev else 0)
        em = o.evaluated_mesh()
        self.path_label.config(text=path_summary(o))
        self.eval_label.config(text="%s：原始 %d 顶点/%d 面 → 求值 %d 顶点/%d 面" % (
            o.name, len(o.mesh.vertices), len(o.mesh.faces),
            len(em.vertices), len(em.faces)))
        # 材质页签
        try:
            m = effective_material(o)
            for key, var in self.mat_vars.items():
                var.set(m[key]); self.mat_labels[key].config(text="%.2f" % m[key])
            self.mat_summary.config(text=material_summary(o))
        except ValueError as e:
            self.mat_summary.config(text="材质节点有问题：" + str(e))
        if o.material_nodes:
            nodes = "、".join("%s[%s]" % (n["name"], n["type"])
                              for n in o.material_nodes["nodes"])
            links = "；".join("%s.%s→%s.%s" % (*l["from"], *l["to"])
                              for l in o.material_nodes["links"])
            self.node_summary.config(text="节点：%s\n连线：%s" % (nodes, links or "无"))
        else:
            self.node_summary.config(text="节点：无（改参数或套预设会自动建\n原理化→输出 节点图）")
    def add_primitive(self, kind):
        label = PRIMITIVES[kind][0]
        y = 0 if kind == "plane" else 0.6
        o = self.scene.add(Object3D(label, kind, position=(0, y, 0),
                                    color="#3a414d" if kind == "plane" else "#7aa2c9"))
        self.refresh_list(); self.redraw()
        self.status.config(text="已添加 " + label)
    def delete_selected(self):
        o = self.selected()
        if o:
            self.scene.remove(o.id); self.refresh_list(0); self.redraw()
    def apply_transform(self):
        o = self.selected()
        if not o:
            return
        try:
            vals = {g: [float(self.entries[(g, a)].get()) for a in range(3)]
                    for g in ("position", "rotation", "scale")}
        except ValueError:
            messagebox.showwarning("小狗三维", "变换数值填错了，请填数字")
            return
        o.position, o.rotation, o.scale = vals["position"], vals["rotation"], vals["scale"]
        if any(k["frame"] == self.frame for k in o.keyframes):
            o.add_keyframe(self.frame)
        self.redraw()
    def pick_color(self):
        o = self.selected()
        if not o:
            return
        _, hexcol = colorchooser.askcolor(color=o.color, title="基础色")
        if hexcol:
            try:
                set_material_param(o, "base_color", hexcol)
            except ValueError as e:
                messagebox.showwarning("小狗三维", str(e)); return
            self.sync_panel(); self.redraw()
    def apply_wire(self):
        o = self.selected()
        if o:
            o.wireframe = self.wire.get(); self.redraw()
    def set_light(self):
        self.scene.light["ambient"] = float(self.ambient.get())
        self.scene.light["shadows"] = bool(self.shadows.get())
        self.redraw()
    def insert_key(self):
        o = self.selected()
        if not o:
            return
        self.apply_transform()
        o.add_keyframe(self.frame, easing="smooth")
        self.status.config(text="%s 已在帧 %d 插入关键帧（共 %d 个）" % (o.name, self.frame, len(o.keyframes)))
    # ---- 修改器 ----
    def _mod_index(self):
        sel = self.mod_list.curselection()
        return sel[0] if sel else None
    def mod_add(self, mod_type):
        o = self.selected()
        if not o:
            self.status.config(text="先选一个物体"); return
        try:
            if mod_type == "array":
                offset = [float(x) for x in self.mod_offset.get().replace("，", ",").split(",")]
                mod = add_modifier(o, "array", count=int(self.mod_count.get()), offset=offset)
            elif mod_type == "mirror":
                mod = add_modifier(o, "mirror", axis=self.mod_axis.get())
            elif mod_type == "solidify":
                mod = add_modifier(o, "solidify",
                                   thickness=float(self.mod_thickness.get()),
                                   offset=float(self.mod_sol_offset.get()))
            else:
                mod = add_modifier(o, "subdiv", levels=int(self.mod_levels.get()),
                                   smooth=bool(self.mod_smooth.get()))
            em = o.evaluated_mesh()   # 立刻求值验证，超限当场报错不留坏栈
        except ValueError as e:
            if o.modifiers:
                o.modifiers.pop(); o.invalidate_evaluated()
            messagebox.showwarning("小狗三维", str(e)); return
        self.sync_panel(); self.redraw()
        self.status.config(text="%s 已加修改器 %s，求值 %d 顶点/%d 面" % (
            o.name, mod["name"], len(em.vertices), len(em.faces)))
    def mod_remove(self):
        o, i = self.selected(), self._mod_index()
        if o and i is not None:
            mod = remove_modifier(o, i)
            self.sync_panel(); self.redraw()
            self.status.config(text="已移除修改器 " + mod["name"])
    def mod_toggle(self):
        o, i = self.selected(), self._mod_index()
        if o and i is not None:
            cur = o.modifiers[i].get("enabled", True)
            mod = set_modifier_enabled(o, i, not cur)
            self.sync_panel(); self.redraw()
            self.status.config(text="修改器 %s 已%s" % (mod["name"], "启用" if not cur else "禁用"))
    def mod_move(self, delta):
        o, i = self.selected(), self._mod_index()
        if o and i is not None:
            j = move_modifier(o, i, delta)
            self.sync_panel(); self.mod_list.selection_clear(0, "end")
            self.mod_list.selection_set(j); self.redraw()
            self.status.config(text="修改器已移到序号 %d（顺序影响结果）" % j)
    def mod_apply(self):
        o = self.selected()
        if o and o.modifiers:
            if not messagebox.askyesno("小狗三维", "把修改器烘焙进 %s 的网格？\n烘焙后栈清空、不可逆。" % o.name):
                return
            apply_modifiers(o)
            self.refresh_list(self.scene.objects.index(o)); self.redraw()
            self.status.config(text="%s 已烘焙：%d 顶点/%d 面" % (
                o.name, len(o.mesh.vertices), len(o.mesh.faces)))
    # ---- 曲线路径 ----
    def do_path_loop(self):
        o = self.selected()
        if not o:
            self.status.config(text="先选一个物体"); return
        cx, cy, cz = o.position
        pts = [(cx+2, cy, cz), (cx, cy+0.7, cz-1.6),
               (cx-2, cy, cz), (cx, cy, cz+1.6)]
        set_path(o, pts, self.scene.frame_start, self.scene.frame_end,
                 align=True, easing="linear", closed=True)
        self.sync_panel(); self.redraw()
        self.status.config(text="%s 已设%s，播放/拖时间线看它绕行" % (o.name, path_summary(o)))
    def do_path_clear(self):
        o = self.selected()
        if o and o.path:
            clear_path(o); self.sync_panel(); self.redraw()
            self.status.config(text=o.name + " 路径已清除")
    # ---- 材质节点 ----
    def mat_apply_preset(self):
        o = self.selected()
        if not o:
            return
        preset = self.mat_preset.get().split()[0]
        apply_material_preset(o, preset)
        self.sync_panel(); self.redraw()
        self.status.config(text="%s 已套用预设 %s：%s" % (o.name, preset, material_summary(o)))
    def mat_apply(self):
        o = self.selected()
        if not o:
            return
        for key, var in self.mat_vars.items():
            set_material_param(o, key, float(var.get()))
        if float(self.mat_vars["emission_strength"].get()) > 0:
            m = effective_material(o)
            if m["emission_color"] == "#000000":
                set_material_param(o, "emission_color", m["base_color"])
        self.sync_panel(); self.redraw()
        self.status.config(text="%s 材质：%s" % (o.name, material_summary(o)))
    # ---- 集合 ----
    def _selected_collection(self):
        sel = self.col_list.curselection()
        if sel and sel[0] < len(self.scene.collections):
            return self.scene.collections[sel[0]]
        return None
    def col_create(self):
        name = self.col_name.get().strip()
        if not name:
            name = simpledialog.askstring("小狗三维", "集合名：", parent=self.root) or ""
        try:
            c = self.scene.create_collection(name)
        except ValueError as e:
            messagebox.showwarning("小狗三维", str(e)); return
        self.col_name.delete(0, "end")
        self.refresh_collections(len(self.scene.collections)-1)
        self.status.config(text="已建集合 " + c["name"])
    def col_rename(self):
        c = self._selected_collection()
        if not c:
            return
        name = simpledialog.askstring("小狗三维", "新集合名：",
                                      initialvalue=c["name"], parent=self.root)
        if name:
            try:
                self.scene.rename_collection(c["id"], name)
            except ValueError as e:
                messagebox.showwarning("小狗三维", str(e)); return
            self.refresh_list(self.scene.objects.index(self.selected())
                              if self.selected() else 0)
            self.status.config(text="集合已改名 " + name)
    def col_delete(self):
        c = self._selected_collection()
        if c:
            self.scene.delete_collection(c["id"])
            self.refresh_list(0); self.redraw()
            self.status.config(text="已删集合 %s（物体保留为未分组）" % c["name"])
    def col_toggle(self):
        c = self._selected_collection()
        if c:
            self.scene.set_collection_visible(c["id"], not c["visible"])
            keep = self.scene.collections.index(c)
            self.refresh_list(0); self.refresh_collections(keep); self.redraw()
            self.status.config(text="集合 %s 已%s" % (
                c["name"], "显示" if c["visible"] else "隐藏"))
    def col_add_selected(self):
        o, c = self.selected(), self._selected_collection()
        if o and c:
            self.scene.add_to_collection(o, c["id"])
            idx = self.scene.objects.index(o)
            keep = self.scene.collections.index(c)
            self.refresh_list(idx); self.refresh_collections(keep); self.redraw()
            self.status.config(text="%s 已加入集合 %s" % (o.name, c["name"]))
    def col_remove_selected(self):
        o = self.selected()
        if o:
            self.scene.remove_from_collection(o)
            self.refresh_list(self.scene.objects.index(o)); self.redraw()
            self.status.config(text=o.name + " 已移出集合")
    def export_collection(self, fmt):
        c = self._selected_collection()
        if not c:
            self.status.config(text="先在集合页签选一个集合"); return
        path = filedialog.asksaveasfilename(defaultextension="."+fmt)
        if path:
            try:
                if fmt == "glb":
                    export_gltf(self.scene, path, self.frame, collection=c["id"])
                elif fmt == "stl":
                    export_stl(self.scene, path, self.frame, collection=c["id"])
                else:
                    export_obj(self.scene, path, self.frame, collection=c["id"])
            except ValueError as e:
                messagebox.showwarning("小狗三维", str(e)); return
            self.status.config(text="集合 %s 已导出: %s" % (c["name"], path))
    # ---- 相机/时间线 ----
    def orbit(self, e):
        if not self._drag:
            return
        dx, dy = e.x-self._drag[0], e.y-self._drag[1]
        self._drag = (e.x, e.y)
        cam = self.scene.camera
        cam["azimuth"] += dx*0.4
        cam["elevation"] = max(-80, min(85, cam["elevation"]+dy*0.3))
        self.redraw()
    def zoom(self, e, direction=None):
        d = direction if direction is not None else (1 if e.delta > 0 else -1)
        cam = self.scene.camera
        cam["distance"] = max(2.5, min(30, cam["distance"]*(0.9 if d > 0 else 1.1)))
        self.redraw()
    def scrub(self, v):
        self.frame = int(float(v))
        self.frame_label.config(text="帧 %d" % self.frame)
        self.sync_panel(); self.redraw()
    def toggle_play(self):
        self.playing = not self.playing
        self.play_btn.config(text="⏸ 暂停" if self.playing else "▶ 播放")
        if self.playing:
            self._tick()
    def _tick(self):
        if not self.playing:
            return
        self.frame += 1
        if self.frame > self.scene.frame_end:
            self.frame = self.scene.frame_start
        self.timeline.set(self.frame)
        self.root.after(int(1000/max(1, self.scene.fps)), self._tick)
    # ---- 文件 ----
    def open_project(self):
        path = filedialog.askopenfilename(filetypes=[("小狗三维工程", "*.json")])
        if path:
            self.scene = Scene.load(path)
            self.timeline.config(from_=self.scene.frame_start, to=self.scene.frame_end)
            self.refresh_list(0); self.redraw()
    def save_project(self):
        path = filedialog.asksaveasfilename(defaultextension=".json",
                                            filetypes=[("小狗三维工程", "*.json")])
        if path:
            self.scene.save(path); self.status.config(text="工程已保存: " + path)
    def import_model(self):
        path = filedialog.askopenfilename(filetypes=[("模型", "*.obj *.stl *.glb *.gltf")])
        if path:
            try:
                if path.lower().endswith((".glb", ".gltf")):
                    imported = import_gltf(path)
                    for obj in imported.objects:
                        self.scene.add(obj)
                    self.refresh_list(); self.redraw()
                    self.status.config(text="已导入 glTF %d 个物体：%s" % (
                        len(imported.objects),
                        "、".join(o.name for o in imported.objects)))
                    return
                obj = import_stl(path) if path.lower().endswith(".stl") else import_obj(path)
            except (ValueError, OSError) as e:
                messagebox.showwarning("小狗三维", str(e)); return
            self.scene.add(obj); self.refresh_list(); self.redraw()
            self.status.config(text="已导入 %s，材质：%s" % (obj.name, material_summary(obj)))
    def export(self, fmt, binary=True):
        path = filedialog.asksaveasfilename(defaultextension="."+fmt)
        if path:
            try:
                if fmt == "glb":
                    export_gltf(self.scene, path, self.frame)
                elif fmt == "stl":
                    export_stl(self.scene, path, self.frame, binary=binary)
                else:
                    export_obj(self.scene, path, self.frame)
            except ValueError as e:
                messagebox.showwarning("小狗三维", str(e)); return
            self.status.config(text="已导出: " + path +
                               ("（含 .mtl 材质）" if fmt == "obj" else
                                "（glTF 2.0 PBR 单文件）" if fmt == "glb" else
                                "（%s）" % ("二进制" if binary else "ASCII")))
    def render_png(self):
        path = filedialog.asksaveasfilename(defaultextension=".png")
        if path:
            render(self.scene, 1280, 960, self.frame, supersample=2).save_png(path)
            self.status.config(text="渲染完成: " + path)
    def export_anim(self):
        from .core import render_animation
        out = filedialog.askdirectory(title="动画帧输出文件夹")
        if out:
            paths = render_animation(self.scene, out, 640, 480)
            self.status.config(text="动画帧 %d 张 -> %s" % (len(paths), out))
    # ---- v1.1 ----
    def load_template(self, key):
        self.scene = template_scene(key); self.frame = 1
        self.timeline.config(from_=self.scene.frame_start, to=self.scene.frame_end)
        self.timeline.set(1); self.refresh_list(0); self.redraw()
        self.status.config(text="已载入模板：" + TEMPLATES[key])
    def do_clone(self, mode):
        o = self.selected()
        if not o or o.kind == "plane":
            self.status.config(text="先选一个非地面的物体再克隆"); return
        made = clone_array(self.scene, o, mode=mode, count=8, rows=3, cols=3)
        self.refresh_list(); self.redraw()
        self.status.config(text="克隆了 %d 个（%s）" % (len(made), mode))
    def do_scatter(self):
        scatter(self.scene, count=24, seed=len(self.scene.objects))
        self.refresh_list(); self.redraw(); self.status.config(text="程序化散布 24 棵松树")
    def apply_smooth(self):
        o = self.selected()
        if o: o.smooth = self.smooth.get(); self.redraw()
    def apply_texture(self):
        o = self.selected()
        if o: o.texture = self.texture.get(); self.redraw()
    def apply_param(self):
        o = self.selected()
        if not o or not self.param_name.get(): return
        try:
            v = set_param(o, self.param_name.get(), float(self.param_value.get()))
        except ValueError as e:
            messagebox.showwarning("小狗三维", str(e)); return
        self.sync_panel(); self.redraw()
        self.status.config(text="%s 参数 %s=%s，尺寸 %.2f×%.2f×%.2f" % (
            o.name, self.param_name.get(), v, *dimensions(o)))
    def do_push_pull(self):
        o = self.selected()
        if o:
            push_pull(o, 0, 0.4); self.sync_panel(); self.redraw()
            self.status.config(text=o.name + " 已推拉一个面 +0.4")
    def do_sculpt(self):
        o = self.selected()
        if o:
            sculpt(o, center=(0, 0.3, 0), radius=0.8, strength=0.12)
            self.redraw(); self.status.config(text=o.name + " 雕刻膨胀一笔")
    def do_noise(self):
        o = self.selected()
        if o:
            noise_displace(o, 0.06); self.redraw()
            self.status.config(text=o.name + " 噪声置换完成")
    def add_point_light(self):
        if not self.scene.lights:
            self.scene.lights = [{"type": "directional",
                "direction": self.scene.light["direction"], "color": "#ffffff", "intensity": 0.85}]
        colors = ["#ff9a5c", "#5ca8ff", "#ffd75c", "#b45cff"]
        c = colors[(len(self.scene.lights)-1) % len(colors)]
        self.scene.lights.append({"type": "point", "position": [3.5, 3.0, 2.5],
                                  "color": c, "intensity": 1.4})
        self.redraw(); self.status.config(text="光源共 %d 盏（新增点光 %s）" % (len(self.scene.lights), c))
    def toggle_theme(self):
        self.dark = not self.dark
        self.scene.background = "#20242c" if self.dark else "#dfe5ec"
        self.view.config(bg=self.scene.background)
        self.redraw()
    def _on_resize(self, e):
        if self._resize_job:
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(150, self.redraw)
    def redraw(self):
        w = max(320, self.view.winfo_width() or 640)
        h = max(240, self.view.winfo_height() or 480)
        rw = min(w, 760)
        rh = max(200, int(rw * h / w))
        img = render(self.scene, rw, rh, self.frame)
        self._photo = tk.PhotoImage(data=img.to_ppm_bytes())
        self.view.config(image=self._photo)

def run_gui():
    root = tk.Tk()
    App(root)
    root.mainloop()
