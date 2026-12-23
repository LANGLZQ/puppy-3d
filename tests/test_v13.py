"""v1.3：实体化修改器、曲线路径动画、面绕向朝外修复。"""
import json, math, os, sys, tempfile, unittest
from collections import Counter
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from threedcore.core import (VERSION, Scene, Object3D, demo_scene, render,
                             export_obj, export_stl, make_cube, make_plane,
                             make_sphere, make_torus, PRIMITIVES, signed_volume,
                             extrude_profile, modifier_solidify, add_modifier,
                             set_modifier_param, modifier_summary, set_path,
                             clear_path, curve_length, curve_point_at,
                             validate_path, vsub, vcross, vdot)
from threedcore.cli import main


def bbox(mesh):
    return [(min(v[i] for v in mesh.vertices), max(v[i] for v in mesh.vertices))
            for i in range(3)]


def edge_face_counts(mesh):
    c = Counter()
    for a, b, d in mesh.faces:
        for e in ((a, b), (b, d), (d, a)):
            c[(min(e), max(e))] += 1
    return set(c.values())


class TestWinding(unittest.TestCase):
    def test_version(self):
        self.assertEqual(VERSION, "1.3.0")

    def test_closed_primitives_outward(self):
        for kind, (_label, fn) in PRIMITIVES.items():
            if kind == "plane":
                continue
            self.assertGreater(signed_volume(fn()), 0, kind)
        self.assertAlmostEqual(signed_volume(make_cube(1.0)), 1.0, places=9)
        self.assertAlmostEqual(signed_volume(make_cube(2.0)), 8.0, places=9)

    def test_plane_normal_up(self):
        m = make_plane(2)
        for a, b, c in m.faces:
            n = vcross(vsub(m.vertices[b], m.vertices[a]),
                       vsub(m.vertices[c], m.vertices[a]))
            self.assertGreater(n[1], 0)

    def test_extrude_both_profile_directions_outward(self):
        ccw = extrude_profile([(0, 0), (1, 0), (1, 1), (0, 1)], 1.0)
        cw = extrude_profile([(0, 0), (0, 1), (1, 1), (1, 0)], 1.0)
        self.assertAlmostEqual(signed_volume(ccw), 1.0, places=9)
        self.assertAlmostEqual(signed_volume(cw), 1.0, places=9)

    def test_stl_normals_outward(self):
        s = Scene()
        s.add(Object3D("立方体", "cube", position=(0, 0, 0)))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.stl")
            export_stl(s, p, binary=False)
            text = open(p, encoding="utf-8").read()
        normals = []
        for line in text.splitlines():
            parts = line.split()
            if parts[:2] == ["facet", "normal"]:
                normals.append(tuple(float(x) for x in parts[2:5]))
        self.assertEqual(len(normals), 12)
        # 每个法线都应是某个轴向单位向量（立方体），且非零
        for n in normals:
            self.assertAlmostEqual(math.sqrt(sum(x * x for x in n)), 1.0, places=5)
            self.assertAlmostEqual(max(abs(x) for x in n), 1.0, places=5)


class TestSolidify(unittest.TestCase):
    def test_plane_becomes_closed_slab(self):
        m = modifier_solidify(make_plane(2), thickness=0.2, offset=0)
        self.assertEqual((len(m.vertices), len(m.faces)), (8, 12))
        self.assertEqual(bbox(m)[1], (-0.1, 0.1))
        self.assertAlmostEqual(signed_volume(m), 0.8, places=9)  # 2×2×0.2
        self.assertEqual(edge_face_counts(m), {2})               # 流形闭合

    def test_offset_places_shell(self):
        inner = modifier_solidify(make_plane(2), 0.2, offset=-1)
        outer = modifier_solidify(make_plane(2), 0.2, offset=1)
        self.assertEqual(bbox(inner)[1], (-0.2, 0.0))
        self.assertEqual(bbox(outer)[1], (0.0, 0.2))

    def test_cube_even_thickness_exact(self):
        m = modifier_solidify(make_cube(1), 0.1, offset=1)
        self.assertEqual((len(m.vertices), len(m.faces)), (16, 24))
        for lo, hi in bbox(m):                    # 均厚：外壳恰为 1.2 立方体
            self.assertAlmostEqual(hi - lo, 1.2, places=9)
        self.assertAlmostEqual(signed_volume(m), 1.2 ** 3 - 1.0, places=9)
        self.assertEqual(edge_face_counts(m), {2})

    def test_sphere_shell_volume_positive(self):
        m = modifier_solidify(make_sphere(0.6), 0.05, offset=0)
        # 球极点有重复顶点形成的边界边，侧壁把极点洞也补上：560×2+80
        self.assertEqual(len(m.faces), 560 * 2 + 80)
        self.assertGreater(signed_volume(m), 0.15)
        for lo, hi in bbox(m):
            self.assertAlmostEqual(hi - lo, 1.25, delta=0.01)

    def test_no_rim_open_shell(self):
        m = modifier_solidify(make_plane(2), 0.2, 0, rim=False)
        self.assertEqual(len(m.faces), 4)

    def test_invalid_params(self):
        for kw in ({"thickness": 0}, {"thickness": -0.1}, {"thickness": 6},
                   {"thickness": 0.1, "offset": 2}):
            with self.assertRaises(ValueError):
                modifier_solidify(make_plane(2), **kw)

    def test_in_stack_and_persistence(self):
        o = Object3D("板", "plane", params={"size": 2.0})
        add_modifier(o, "solidify", thickness=0.2, offset=1)
        add_modifier(o, "array", count=3, offset=(0, 0.5, 0))
        self.assertEqual(len(o.evaluated_mesh().faces), 12 * 3)
        self.assertIn("实体化", modifier_summary(o)[0][1])
        set_modifier_param(o, 0, "thickness", 0.4)
        self.assertAlmostEqual(bbox(o.evaluated_mesh())[1][1]
                               - bbox(o.evaluated_mesh())[1][0], 1.0 + 0.4, places=9)
        s = Scene(); s.add(o)
        back = Scene.from_dict(json.loads(json.dumps(s.to_dict())))
        self.assertEqual(back.objects[0].modifiers[0]["type"], "solidify")
        self.assertEqual(len(back.objects[0].evaluated_mesh().faces), 36)


class TestCurvePath(unittest.TestCase):
    def test_straight_path_midpoint_and_align(self):
        o = Object3D("球", "sphere")
        set_path(o, [(-2, 1, 0), (2, 1, 0)], 1, 61)
        self.assertEqual(o.transform_at(1)[0], [-2.0, 1.0, 0.0])
        self.assertEqual(o.transform_at(31)[0], [0.0, 1.0, 0.0])
        self.assertEqual(o.transform_at(61)[0], [2.0, 1.0, 0.0])
        self.assertAlmostEqual(o.transform_at(31)[1][1], 90.0, places=6)  # 朝 +X
        self.assertAlmostEqual(curve_length(o.path), 4.0, places=6)

    def test_frames_clamped_outside_range(self):
        o = Object3D("球", "sphere")
        set_path(o, [(0, 0, 0), (3, 0, 0)], 10, 20, align=False)
        self.assertEqual(o.transform_at(1)[0], [0.0, 0.0, 0.0])
        self.assertEqual(o.transform_at(99)[0], [3.0, 0.0, 0.0])
        self.assertEqual(o.transform_at(15)[1], [0, 0, 0])  # 不朝向时旋转不动

    def test_closed_loop_returns_and_passes_points(self):
        o = Object3D("球", "sphere")
        set_path(o, [(2, 1, 0), (0, 1, -2), (-2, 1, 0), (0, 1, 2)],
                 1, 61, closed=True)
        for frame, want in ((1, (2, 1, 0)), (16, (0, 1, -2)),
                            (31, (-2, 1, 0)), (46, (0, 1, 2)), (61, (2, 1, 0))):
            got = o.transform_at(frame)[0]
            for g, w in zip(got, want):
                self.assertAlmostEqual(g, w, places=6)
        self.assertGreater(curve_length(o.path), 11.0)

    def test_arc_length_uniform_speed(self):
        # 控制点疏密不均，弧长参数化下等 u 步长走等距离
        path = validate_path({"points": [[0, 0, 0], [0.1, 0, 0], [4, 0, 0]],
                              "frame_start": 1, "frame_end": 60})
        # 量每 1/4 参数区间内沿曲线的实际路程（密采样折线），应四段相等
        dense = [curve_point_at(path, u / 400)[0] for u in range(401)]
        quarters = [sum(math.dist(b, a) for a, b in
                        zip(dense[k*100:(k+1)*100], dense[k*100+1:(k+1)*100+1]))
                    for k in range(4)]
        for d in quarters:
            self.assertAlmostEqual(d, quarters[0], delta=0.02)

    def test_easing_and_clear_and_invalid(self):
        o = Object3D("球", "sphere")
        set_path(o, [(0, 0, 0), (4, 0, 0)], 1, 101, easing="smooth")
        self.assertLess(o.transform_at(26)[0][0], 1.0)   # smooth 起步慢
        self.assertAlmostEqual(o.transform_at(51)[0][0], 2.0, places=6)
        clear_path(o)
        self.assertIsNone(o.path)
        with self.assertRaises(ValueError):
            set_path(o, [(0, 0, 0)], 1, 60)
        with self.assertRaises(ValueError):
            set_path(o, [(0, 0, 0), (1, 0, 0)], 60, 60)
        with self.assertRaises(ValueError):
            set_path(o, [(0, 0, 0), (1, 0, 0)], 1, 60, easing="warp")

    def test_path_persistence_and_render_moves(self):
        s = demo_scene()
        ball = s.find_object("球体")
        set_path(ball, [(-2, 1.2, 0), (0, 2.0, -1), (2, 1.2, 0)], 1, 60)
        back = Scene.from_dict(json.loads(json.dumps(s.to_dict())))
        self.assertEqual(back.find_object("球体").path["points"][1],
                         [0.0, 2.0, -1.0])
        img1 = render(s, 160, 120, frame=1)
        img2 = render(s, 160, 120, frame=60)
        self.assertNotEqual(img1.pixels, img2.pixels)
        # 旧工程（无 path 字段）可打开
        d = s.to_dict()
        for od in d["objects"]:
            od.pop("path", None)
        self.assertIsNone(Scene.from_dict(d).objects[0].path)


class TestCliV13(unittest.TestCase):
    def test_cli_solidify_and_path(self):
        with tempfile.TemporaryDirectory() as d:
            proj = os.path.join(d, "demo.json")
            self.assertEqual(main(["demo", proj]), 0)
            self.assertEqual(main(["modifier", "add", "--project", proj,
                                   "--object", "地面", "--type", "solidify",
                                   "--thickness", "0.2",
                                   "--solidify-offset", "1"]), 0)
            self.assertEqual(main(["path", "set", "--project", proj,
                                   "--object", "球体",
                                   "--points=-2,1.2,0;0,2,-1;2,1.2,0",  # 负数开头要用 = 形式
                                   "--start", "1", "--end", "60"]), 0)
            self.assertEqual(main(["path", "show", "--project", proj,
                                   "--object", "球体"]), 0)
            s = Scene.load(proj)
            ground = s.find_object("地面")
            self.assertEqual(len(ground.evaluated_mesh().faces), 12)
            self.assertIsNotNone(s.find_object("球体").path)
            obj_path = os.path.join(d, "scene.obj")
            export_obj(s, obj_path, frame=30)
            text = open(obj_path, encoding="utf-8").read()
            self.assertIn("usemtl", text)
            self.assertEqual(main(["path", "clear", "--project", proj,
                                   "--object", "球体"]), 0)
            self.assertIsNone(Scene.load(proj).find_object("球体").path)


if __name__ == "__main__":
    unittest.main()
