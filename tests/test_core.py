import os, struct, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from threedcore.core import (PRIMITIVES, Scene, Object3D, demo_scene, render,
                             render_animation, export_obj, import_obj,
                             export_stl, import_stl, hex_to_rgb)

class TestPrimitives(unittest.TestCase):
    def test_all_primitives_have_faces(self):
        for kind, (label, fn) in PRIMITIVES.items():
            m = fn()
            self.assertGreater(len(m.vertices), 2, kind)
            self.assertGreater(len(m.faces), 0, kind)
            for f in m.faces:
                for i in f:
                    self.assertTrue(0 <= i < len(m.vertices), kind)
    def test_cube_is_unit(self):
        m = PRIMITIVES["cube"][1]()
        xs = [v[0] for v in m.vertices]
        self.assertAlmostEqual(max(xs)-min(xs), 1.0)

class TestTransformKeyframe(unittest.TestCase):
    def test_keyframe_interpolation_midpoint(self):
        o = Object3D("a", "cube", position=(0,0,0))
        o.keyframes = [
            {"frame":1,"position":[0,0,0],"rotation":[0,0,0],"scale":[1,1,1]},
            {"frame":11,"position":[10,0,0],"rotation":[0,90,0],"scale":[2,2,2]}]
        pos, rot, scl = o.transform_at(6)
        self.assertAlmostEqual(pos[0], 5.0)
        self.assertAlmostEqual(rot[1], 45.0)
        self.assertAlmostEqual(scl[0], 1.5)
    def test_keyframe_clamps_and_smooth(self):
        o = Object3D("a", "cube")
        o.keyframes = [
            {"frame":10,"position":[0,0,0],"rotation":[0,0,0],"scale":[1,1,1]},
            {"frame":20,"position":[10,0,0],"rotation":[0,0,0],"scale":[1,1,1],"easing":"smooth"}]
        self.assertEqual(o.transform_at(1)[0][0], 0)
        self.assertEqual(o.transform_at(99)[0][0], 10)
        # smooth 缓动前段慢于线性
        self.assertLess(o.transform_at(12)[0][0], 2.0)
    def test_world_vertices_move(self):
        o = Object3D("a", "cube", position=(5,0,0))
        xs = [v[0] for v in o.world_vertices()]
        self.assertAlmostEqual(min(xs), 4.5)

class TestRender(unittest.TestCase):
    def test_render_has_objects_and_shadow(self):
        s = demo_scene()
        img = render(s, 320, 240, frame=1)
        bg = hex_to_rgb(s.background)
        non_bg = sum(1 for p in img.pixels if p != bg)
        self.assertGreater(non_bg, 5000)
        colors = set(img.pixels)
        self.assertGreater(len(colors), 10)  # 光照渐变
    def test_shadow_darkens_ground(self):
        s = Scene()
        s.add(Object3D("地面", "plane", position=(0,0,0), color="#808080", specular=0))
        s.add(Object3D("球", "sphere", position=(0,1.2,0), color="#ff0000"))
        with_shadow = render(s, 240, 180)
        s.light["shadows"] = False
        without = render(s, 240, 180)
        diff = sum(1 for a, b in zip(with_shadow.pixels, without.pixels) if a != b)
        self.assertGreater(diff, 50)
    def test_animation_frames_differ(self):
        s = demo_scene()
        a = render(s, 200, 150, frame=1)
        b = render(s, 200, 150, frame=30)
        diff = sum(1 for x, y in zip(a.pixels, b.pixels) if x != y)
        self.assertGreater(diff, 200)
    def test_camera_orbit_changes_view(self):
        s = demo_scene()
        a = render(s, 200, 150)
        s.camera["azimuth"] += 90
        b = render(s, 200, 150)
        self.assertNotEqual(a.pixels, b.pixels)
    def test_png_signature_and_size(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.png")
            render(demo_scene(), 160, 120).save_png(p)
            with open(p, "rb") as f:
                data = f.read()
            self.assertTrue(data.startswith(b"\x89PNG"))
            w, h = struct.unpack(">II", data[16:24])
            self.assertEqual((w, h), (160, 120))

class TestIO(unittest.TestCase):
    def test_obj_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "m.obj")
            export_obj(demo_scene(), p)
            obj = import_obj(p)
            self.assertGreater(len(obj.mesh.faces), 50)
    def test_stl_binary_and_ascii_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            for binary in (True, False):
                p = os.path.join(d, "m.stl")
                export_stl(demo_scene(), p, binary=binary)
                obj = import_stl(p)
                self.assertGreater(len(obj.mesh.faces), 50)
    def test_project_roundtrip_with_keyframes(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            demo_scene().save(p)
            s = Scene.load(p)
            self.assertEqual(len(s.objects), 5)
            cube = next(o for o in s.objects if o.kind == "cube")
            self.assertEqual(len(cube.keyframes), 3)
            self.assertAlmostEqual(cube.transform_at(30)[0][1], 1.7)
    def test_render_animation_sequence(self):
        with tempfile.TemporaryDirectory() as d:
            paths = render_animation(demo_scene(), d, 120, 90, frame_start=1, frame_end=5)
            self.assertEqual(len(paths), 5)
            self.assertTrue(all(os.path.getsize(p) > 500 for p in paths))

if __name__ == "__main__":
    unittest.main()
