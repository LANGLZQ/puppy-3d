import os, struct, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from threedcore.core import (
    Scene, Object3D, demo_scene, render, export_obj, import_obj, export_stl,
    import_stl, make_cube, modifier_array, modifier_mirror, modifier_subdiv,
    add_modifier, remove_modifier, set_modifier_enabled, move_modifier,
    set_modifier_param, apply_modifiers, apply_modifier_stack,
    default_material_nodes, material_preset, add_node, connect_nodes,
    remove_node, set_node_param, evaluate_material_nodes, effective_material,
    set_material_param, apply_material_preset, hex_to_rgb)

def volume(mesh):
    s = 0.0
    for a, b, c in mesh.faces:
        A, B, C = mesh.vertices[a], mesh.vertices[b], mesh.vertices[c]
        s += (A[0]*(B[1]*C[2]-B[2]*C[1]) - A[1]*(B[0]*C[2]-B[2]*C[0])
              + A[2]*(B[0]*C[1]-B[1]*C[0])) / 6
    return s

class TestArrayMirror(unittest.TestCase):
    def test_array_count_spacing_direction(self):
        m = modifier_array(make_cube(1.0), count=4, offset=(0, 2.0, 0))
        self.assertEqual(len(m.vertices), 8*4)
        self.assertEqual(len(m.faces), 12*4)
        ys = [v[1] for v in m.vertices]
        self.assertAlmostEqual(min(ys), -0.5)          # 第一份在原地
        self.assertAlmostEqual(max(ys), -0.5+2.0*3+1.0)  # 第四份顶
        xs = [v[0] for v in m.vertices]
        self.assertAlmostEqual(max(xs)-min(xs), 1.0)   # Y 向阵列不扩 X
        one = modifier_array(make_cube(), count=1, offset=(5, 5, 5))
        self.assertEqual(len(one.faces), 12)
        with self.assertRaises(ValueError):
            modifier_array(make_cube(), count=0)
        with self.assertRaises(ValueError):
            modifier_array(make_cube(), count=201)

    def test_mirror_axis_and_winding(self):
        base = make_cube(1.0)
        # 把立方体挪到 x>0 再镜像，才看得出对称
        shifted = type(base)([(v[0]+1.0, v[1], v[2]) for v in base.vertices], base.faces)
        m = modifier_mirror(shifted, axis="x")
        self.assertEqual(len(m.vertices), 16)
        self.assertEqual(len(m.faces), 24)
        xs = [v[0] for v in m.vertices]
        self.assertAlmostEqual(min(xs), -1.5)
        self.assertAlmostEqual(max(xs), 1.5)
        # 镜像份绕向翻转 -> 两份体积同号叠加（法线朝向一致）
        self.assertAlmostEqual(volume(m), 2*volume(shifted), places=6)
        only = modifier_mirror(shifted, axis="x", keep_original=False)
        self.assertEqual(len(only.faces), 12)
        self.assertLess(max(v[0] for v in only.vertices), 0)
        my = modifier_mirror(shifted, axis="y", keep_original=False)
        self.assertAlmostEqual(min(v[0] for v in my.vertices), 0.5)  # Y 镜像不动 X
        with self.assertRaises(ValueError):
            modifier_mirror(base, axis="w")

class TestSubdiv(unittest.TestCase):
    def test_subdiv_face_count_and_smoothing(self):
        base = make_cube(1.0)
        l1 = modifier_subdiv(base, levels=1)
        self.assertEqual(len(l1.faces), 12*4)
        l2 = modifier_subdiv(base, levels=2)
        self.assertEqual(len(l2.faces), 12*16)
        # 平滑细分：角被磨掉，包围盒收缩、体积变小
        self.assertLess(max(v[0] for v in l2.vertices), 0.5)
        self.assertLess(abs(volume(l2)), abs(volume(base)))
        self.assertGreater(abs(volume(l2)), 0.2)      # 不是塌成一团
        # 线性细分：只加密，形状/体积不变
        lin = modifier_subdiv(base, levels=2, smooth=False)
        self.assertEqual(len(lin.faces), 12*16)
        self.assertAlmostEqual(abs(volume(lin)), 1.0, places=6)
        self.assertAlmostEqual(max(v[0] for v in lin.vertices), 0.5)
        # 级别 0 = 原样；超限报错
        self.assertEqual(len(modifier_subdiv(base, 0).faces), 12)
        with self.assertRaises(ValueError):
            modifier_subdiv(base, levels=4)

    def test_subdiv_open_mesh_boundary(self):
        # 平面（开放网格）细分：边界规则不崩、面数×4、仍在平面内
        from threedcore.core import make_plane
        m = modifier_subdiv(make_plane(2.0), levels=1)
        self.assertEqual(len(m.faces), 8)
        self.assertTrue(all(abs(v[1]) < 1e-9 for v in m.vertices))

class TestModifierStack(unittest.TestCase):
    def test_stack_order_matters(self):
        # 先阵列(间距2)后镜像x：副本在 ±0,±2；先镜像后阵列：副本只在正向排开
        a = Object3D("a", "cube")
        add_modifier(a, "array", count=2, offset=(2.0, 0, 0))
        add_modifier(a, "mirror", axis="x")
        b = Object3D("b", "cube")
        add_modifier(b, "mirror", axis="x")
        add_modifier(b, "array", count=2, offset=(2.0, 0, 0))
        self.assertEqual(len(a.evaluated_mesh().faces), 48)
        self.assertEqual(len(b.evaluated_mesh().faces), 48)
        self.assertLess(min(v[0] for v in a.evaluated_mesh().vertices), -2.0)
        self.assertGreater(min(v[0] for v in b.evaluated_mesh().vertices), -0.6)

    def test_enable_disable_remove_move_set(self):
        o = Object3D("方", "cube")
        add_modifier(o, "array", count=3, offset=(1.5, 0, 0))
        add_modifier(o, "subdiv", levels=1)
        self.assertEqual(len(o.evaluated_mesh().faces), 12*3*4)
        set_modifier_enabled(o, 1, False)              # 关细分
        self.assertEqual(len(o.evaluated_mesh().faces), 36)
        set_modifier_enabled(o, "细分", True)           # 按名字开
        self.assertEqual(len(o.evaluated_mesh().faces), 144)
        set_modifier_param(o, 0, "count", 2)           # 改参数
        self.assertEqual(len(o.evaluated_mesh().faces), 12*2*4)
        move_modifier(o, 1, -1)                        # 细分挪到阵列前
        self.assertEqual([m["type"] for m in o.modifiers], ["subdiv", "array"])
        remove_modifier(o, 0)
        self.assertEqual(len(o.evaluated_mesh().faces), 24)
        # 非破坏性：原始网格始终 8 顶点/12 面
        self.assertEqual((len(o.mesh.vertices), len(o.mesh.faces)), (8, 12))
        with self.assertRaises(ValueError):
            add_modifier(o, "boolean")
        with self.assertRaises(ValueError):
            remove_modifier(o, 99)

    def test_apply_bakes_and_clears(self):
        o = Object3D("方", "cube")
        add_modifier(o, "mirror", axis="z")
        apply_modifiers(o)
        self.assertEqual(o.modifiers, [])
        self.assertEqual(o.kind, "mesh")
        self.assertEqual(len(o.mesh.faces), 24)
        self.assertEqual(len(o.evaluated_mesh().faces), 24)

    def test_stack_persistence_and_render(self):
        s = Scene()
        s.add(Object3D("地面", "plane", position=(0, 0, 0), color="#3a414d"))
        o = s.add(Object3D("柱", "cylinder", position=(0, 0.6, 0), color="#d94f3d"))
        add_modifier(o, "array", count=4, offset=(1.3, 0, 0))
        plain = render(s, 240, 180)
        set_modifier_enabled(o, 0, False)
        single = render(s, 240, 180)
        self.assertNotEqual(plain.pixels, single.pixels)   # 阵列真的画出来了
        set_modifier_enabled(o, 0, True)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json"); s.save(p)
            s2 = Scene.load(p)
        o2 = next(x for x in s2.objects if x.name == "柱")
        self.assertEqual(len(o2.modifiers), 1)
        self.assertEqual(o2.modifiers[0]["count"], 4)
        self.assertEqual(len(o2.evaluated_mesh().faces),
                         len(o.evaluated_mesh().faces))

class TestMaterialNodes(unittest.TestCase):
    def test_default_graph_evaluates(self):
        g = default_material_nodes(base_color="#ff0000", roughness=0.3, metallic=0.9)
        m = evaluate_material_nodes(g)
        self.assertEqual(m["base_color"], "#ff0000")
        self.assertAlmostEqual(m["roughness"], 0.3)
        self.assertAlmostEqual(m["metallic"], 0.9)

    def test_rgb_value_mix_math_drive_principled(self):
        g = default_material_nodes(base_color="#000000", roughness=0.9)
        rgb = add_node(g, "rgb", {"color": "#00ff00"})
        connect_nodes(g, rgb["id"], "color", "principled", "base_color")
        val = add_node(g, "value", {"value": 0.25})
        math_n = add_node(g, "math", {"op": "multiply", "b": 0.8})
        connect_nodes(g, val["id"], "value", math_n["id"], "a")
        connect_nodes(g, math_n["id"], "value", "principled", "roughness")
        m = evaluate_material_nodes(g)
        self.assertEqual(m["base_color"], "#00ff00")       # RGB 节点驱动
        self.assertAlmostEqual(m["roughness"], 0.2)        # 数值×数学节点驱动
        # 混合颜色：黑白各半 = 中灰
        g2 = default_material_nodes()
        mix = add_node(g2, "mix_color",
                       {"color_a": "#000000", "color_b": "#ffffff", "factor": 0.5})
        connect_nodes(g2, mix["id"], "color", "principled", "base_color")
        self.assertEqual(evaluate_material_nodes(g2)["base_color"], "#808080")

    def test_graph_errors_are_honest(self):
        g = default_material_nodes()
        with self.assertRaises(ValueError):   # 类型不匹配：颜色口连数值口
            rgb = add_node(g, "rgb", {"color": "#fff"})
            connect_nodes(g, rgb["id"], "color", "principled", "roughness")
        with self.assertRaises(ValueError):   # 输出不能删
            remove_node(g, "output")
        g2 = default_material_nodes()
        remove_node(g2, "principled")         # 断线后求值报错不装没事
        with self.assertRaises(ValueError):
            evaluate_material_nodes(g2)
        g3 = default_material_nodes()         # 环路报错
        m1 = add_node(g3, "math", {"op": "add"})
        m2 = add_node(g3, "math", {"op": "add"})
        connect_nodes(g3, m1["id"], "value", m2["id"], "a")
        connect_nodes(g3, m2["id"], "value", m1["id"], "a")
        connect_nodes(g3, m1["id"], "value", "principled", "roughness")
        with self.assertRaises(ValueError):
            evaluate_material_nodes(g3)

    def test_presets_and_set_param_and_render_effect(self):
        o = Object3D("球", "sphere", color="#c9a227")
        apply_material_preset(o, "metal")
        m = effective_material(o)
        self.assertEqual(m["metallic"], 1.0)
        self.assertLess(m["roughness"], 0.4)
        set_material_param(o, "roughness", 5.0)        # 夹取到 1
        self.assertEqual(effective_material(o)["roughness"], 1.0)
        set_material_param(o, "base_color", "#112233")
        self.assertEqual(o.color, "#112233")           # 同步旧字段
        with self.assertRaises(ValueError):
            set_material_param(o, "nope", 1)
        with self.assertRaises(ValueError):
            material_preset("nope")
        # 自发光真的影响渲染像素
        def scene_with(preset):
            s = Scene()
            s.add(Object3D("地面", "plane", position=(0, 0, 0), color="#3a414d"))
            b = s.add(Object3D("球", "sphere", position=(0, 0.7, 0), color="#ff6020"))
            if preset:
                apply_material_preset(b, preset)
            return render(s, 200, 150)
        self.assertNotEqual(scene_with(None).pixels, scene_with("emissive").pixels)

    def test_material_persistence(self):
        s = demo_scene()   # demo 自带金属圆环+陶瓷球节点图
        ring = next(o for o in s.objects if o.name == "圆环")
        self.assertEqual(effective_material(ring)["metallic"], 1.0)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json"); s.save(p)
            s2 = Scene.load(p)
        ring2 = next(o for o in s2.objects if o.name == "圆环")
        self.assertIsNotNone(ring2.material_nodes)
        self.assertEqual(effective_material(ring2)["base_color"], "#c9a227")

class TestCollections(unittest.TestCase):
    def test_crud_membership_visibility(self):
        s = Scene()
        a = s.add(Object3D("甲", "cube")); b = s.add(Object3D("乙", "sphere"))
        c = s.create_collection("道具")
        with self.assertRaises(ValueError):
            s.create_collection("道具")                 # 重名
        s.add_to_collection(a, "道具")
        self.assertEqual([o.name for o in s.collection_objects("道具")], ["甲"])
        self.assertTrue(s.object_effectively_visible(a))
        s.set_collection_visible("道具", False)
        self.assertFalse(s.object_effectively_visible(a))   # 集合隐藏带成员
        self.assertTrue(s.object_effectively_visible(b))
        s.rename_collection("道具", "大道具")
        self.assertEqual(s.collection_name_of(a), "大道具")
        s.remove_from_collection(a)
        self.assertIsNone(a.collection_id)
        s.add_to_collection(b, c["id"])
        s.delete_collection("大道具")                    # 删集合不删物体
        self.assertIsNone(b.collection_id)
        self.assertEqual(len(s.objects), 2)
        with self.assertRaises(ValueError):
            s.add_to_collection(a, "不存在")

    def test_collection_visibility_render_and_persistence(self):
        s = demo_scene()
        self.assertEqual(len(s.collections), 2)
        shown = render(s, 200, 150)
        s.set_collection_visible("主角", False)
        hidden = render(s, 200, 150)
        self.assertNotEqual(shown.pixels, hidden.pixels)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json"); s.save(p)
            s2 = Scene.load(p)
        self.assertEqual(len(s2.collections), 2)
        cube = next(o for o in s2.objects if o.name == "立方体")
        self.assertEqual(s2.collection_name_of(cube), "主角")
        self.assertFalse(s2.get_collection("主角")["visible"])

    def test_old_project_without_collections_loads(self):
        # v1.1 工程没有 collections/modifiers/material_nodes 字段，要能打开
        import json
        old = {"version": "1.1.0", "objects": [
            {"id": 1, "name": "旧方", "kind": "cube", "position": [0, 0.6, 0],
             "rotation": [0, 0, 0], "scale": [1, 1, 1], "color": "#ff0000"}],
            "camera": {}, "light": {}, "background": "#20242c"}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "old.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(old, f)
            s = Scene.load(p)
        self.assertEqual(s.collections, [])
        self.assertEqual(s.objects[0].modifiers, [])
        self.assertIsNone(s.objects[0].material_nodes)
        self.assertEqual(len(s.objects[0].evaluated_mesh().faces), 12)

class TestExportV12(unittest.TestCase):
    def _scene(self):
        s = Scene()
        s.add(Object3D("地面", "plane", position=(0, 0, 0), color="#3a414d"))
        hero = s.add(Object3D("主角方", "cube", position=(0, 0.6, 0), color="#c9a227"))
        apply_material_preset(hero, "metal")
        add_modifier(hero, "array", count=3, offset=(1.5, 0, 0))
        prop = s.add(Object3D("道具球", "sphere", position=(0, 0.7, 2), color="#4a90d9"))
        heroes = s.create_collection("主角"); props = s.create_collection("道具")
        s.add_to_collection(hero, heroes["id"]); s.add_to_collection(prop, props["id"])
        return s

    def test_obj_with_mtl_content(self):
        s = self._scene()
        with tempfile.TemporaryDirectory() as d:
            obj_path = os.path.join(d, "scene.obj")
            export_obj(s, obj_path)
            mtl_path = os.path.join(d, "scene.mtl")
            self.assertTrue(os.path.exists(mtl_path))
            obj_text = open(obj_path, encoding="utf-8").read()
            mtl_text = open(mtl_path, encoding="utf-8").read()
            self.assertIn("mtllib scene.mtl", obj_text)
            self.assertIn("usemtl ", obj_text)
            # 阵列求值进导出：主角方 3 份 × 12 面
            self.assertEqual(obj_text.count("\nf ") + obj_text.startswith("f "), 2 + 36 + 560)
            # MTL：金属材质 Kd 是金色、Pm=1、Pr=0.25
            self.assertIn("newmtl ", mtl_text)
            self.assertIn("Pm 1.000000", mtl_text)
            self.assertIn("Pr 0.250000", mtl_text)
            kd = [l for l in mtl_text.splitlines() if l.startswith("Kd ")]
            self.assertTrue(any(abs(float(l.split()[1]) - 0xc9/255) < 0.01 for l in kd))
            # 导回：材质读回来
            back = import_obj(obj_path)
            self.assertIsNotNone(back.material_nodes)
            self.assertEqual(len(back.mesh.faces), 2 + 36 + 560)

    def test_obj_no_mtl_and_collection_only(self):
        s = self._scene()
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "only.obj")
            export_obj(s, p, collection="主角")
            text = open(p, encoding="utf-8").read()
            self.assertIn("主角方", text)
            self.assertNotIn("道具球", text)
            self.assertNotIn("地面", text)
            self.assertEqual(text.count("\nf "), 36)    # 只有阵列后的立方体
            p2 = os.path.join(d, "nomtl.obj")
            export_obj(s, p2, write_mtl=False)
            self.assertFalse(os.path.exists(os.path.join(d, "nomtl.mtl")))
            self.assertNotIn("mtllib", open(p2, encoding="utf-8").read())
            with self.assertRaises(ValueError):
                export_obj(s, p, collection="不存在的集合")

    def test_stl_binary_ascii_and_collection(self):
        s = self._scene()
        with tempfile.TemporaryDirectory() as d:
            pb = os.path.join(d, "a.stl")
            export_stl(s, pb, binary=True, collection="主角")
            data = open(pb, "rb").read()
            count = struct.unpack("<I", data[80:84])[0]
            self.assertEqual(count, 36)                  # 阵列 3×12
            self.assertEqual(len(data), 84 + count*50)
            pa = os.path.join(d, "b.stl")
            export_stl(s, pa, binary=False, collection="主角")
            text = open(pa, encoding="utf-8").read()
            self.assertTrue(text.startswith("solid"))
            self.assertEqual(text.count("facet normal"), 36)
            self.assertIn("endsolid", text)
            back = import_stl(pa)
            self.assertEqual(len(back.mesh.faces), 36)
            # 隐藏集合不导出
            s.set_collection_visible("主角", False)
            with self.assertRaises(ValueError):
                export_stl(s, pb, collection="主角")

class TestCLIv12(unittest.TestCase):
    def test_cli_modifier_collection_material_export(self):
        from threedcore.cli import main
        with tempfile.TemporaryDirectory() as d:
            proj = os.path.join(d, "demo.json")
            self.assertEqual(main(["demo", proj]), 0)
            out = os.path.join(d, "m.json")
            self.assertEqual(main(["modifier", "add", "--project", proj,
                                   "--object", "立方体", "--type", "mirror",
                                   "--axis", "x", "--out", out]), 0)
            s = Scene.load(out)
            cube = next(o for o in s.objects if o.name == "立方体")
            self.assertEqual(len(cube.evaluated_mesh().faces), 24)
            self.assertEqual(main(["modifier", "list", "--project", out,
                                   "--object", "立方体"]), 0)
            self.assertEqual(main(["collection", "create", "--project", out,
                                   "--name", "新组", "--out", out]), 0)
            self.assertEqual(main(["collection", "add", "--project", out,
                                   "--name", "新组", "--object", "圆锥",
                                   "--out", out]), 0)
            self.assertEqual(main(["material", "set", "--project", out,
                                   "--object", "圆锥", "--roughness", "0.2",
                                   "--metallic", "1", "--out", out]), 0)
            cone = next(o for o in Scene.load(out).objects if o.name == "圆锥")
            self.assertEqual(effective_material(cone)["metallic"], 1.0)
            obj_path = os.path.join(d, "x.obj")
            self.assertEqual(main(["export", obj_path, "--project", out,
                                   "--collection", "新组"]), 0)
            self.assertTrue(os.path.exists(os.path.join(d, "x.mtl")))
            stl_path = os.path.join(d, "x.stl")
            self.assertEqual(main(["export", stl_path, "--project", out,
                                   "--stl-format", "ascii"]), 0)
            self.assertTrue(open(stl_path, encoding="utf-8").read().startswith("solid"))
            self.assertEqual(main(["info", "--project", out]), 0)
            self.assertEqual(main(["modifier", "add", "--project", out,
                                   "--object", "不存在", "--type", "array"]), 1)

if __name__ == "__main__":
    unittest.main()
