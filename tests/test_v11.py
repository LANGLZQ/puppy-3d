import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from threedcore.core import (Scene, Object3D, render, template_scene, TEMPLATES,
                             clone_array, scatter, set_param, dimensions,
                             push_pull, extrude_profile, sculpt, noise_displace,
                             apply_easing, texture_factor, scene_world_vertices,
                             hex_to_rgb)

class TestSmoothTextureLights(unittest.TestCase):
    def _ball_scene(self, **kw):
        s = Scene()
        s.add(Object3D("地面", "plane", position=(0,0,0), color="#3a414d", specular=0.05))
        s.add(Object3D("球", "sphere", position=(0,0.7,0), color="#4a90d9", **kw))
        return s
    def test_smooth_more_gradients_than_flat(self):
        flat = render(self._ball_scene(smooth=False), 240, 180)
        smooth = render(self._ball_scene(smooth=True), 240, 180)
        self.assertGreater(len(set(smooth.pixels)), len(set(flat.pixels)))
    def test_texture_changes_pixels(self):
        plain = render(self._ball_scene(), 240, 180)
        check = render(self._ball_scene(texture="checker"), 240, 180)
        diff = sum(1 for a, b in zip(plain.pixels, check.pixels) if a != b)
        self.assertGreater(diff, 300)
        self.assertNotEqual(texture_factor("checker", 0.1, 0.1),
                            texture_factor("checker", 1.1, 0.1))
    def test_multi_light_point_adds_color(self):
        s = self._ball_scene()
        one = render(s, 240, 180)
        s.lights = [{"type":"directional","direction":[-0.5,-1,-0.35],"color":"#ffffff","intensity":0.7},
                    {"type":"point","position":[3,2,2],"color":"#ff6020","intensity":2.0}]
        two = render(s, 240, 180)
        self.assertNotEqual(one.pixels, two.pixels)
        warm = sum(1 for r,g,b in two.pixels if r > b + 20)
        self.assertGreater(warm, 50)

class TestCloneScatter(unittest.TestCase):
    def test_clone_modes(self):
        s = Scene(); src = s.add(Object3D("柱", "cylinder", position=(0,0.6,0)))
        made = clone_array(s, src, mode="radial", count=8, radius=2.0)
        self.assertEqual(len(made), 8)
        import math
        for c in made:
            self.assertAlmostEqual(math.hypot(c.position[0], c.position[2]), 2.0, places=5)
        s2 = Scene(); src2 = s2.add(Object3D("方", "cube"))
        grid = clone_array(s2, src2, mode="grid", rows=3, cols=3, spacing=1.5)
        self.assertEqual(len(grid), 9)
        lin = clone_array(s2, src2, mode="linear", count=4, spacing=2.0, scale_step=0.8)
        self.assertAlmostEqual(lin[3].position[0], 6.0)
        self.assertLess(lin[3].scale[0], lin[0].scale[0])
        with self.assertRaises(ValueError):
            clone_array(s2, src2, mode="nope")
    def test_scatter_deterministic(self):
        a, b = Scene(), Scene()
        scatter(a, count=10, seed=42); scatter(b, count=10, seed=42)
        self.assertEqual([o.position for o in a.objects],
                         [o.position for o in b.objects])

class TestParametricPushPullSculpt(unittest.TestCase):
    def test_set_param_exact_dimensions(self):
        o = Object3D("柱", "cylinder")
        set_param(o, "radius", 0.5); set_param(o, "height", 2.4)
        w, h, d = dimensions(o)
        self.assertAlmostEqual(w, 1.0, places=5)
        self.assertAlmostEqual(h, 2.4, places=5)
        self.assertEqual(set_param(o, "radius", 999), 10.0)  # 夹取
        with self.assertRaises(ValueError):
            set_param(o, "nope", 1)
    def test_extrude_and_push_pull(self):
        mesh = extrude_profile([(0,0),(1,0),(1,1),(0,1)], depth=2.0)
        ys = [v[1] for v in mesh.vertices]
        self.assertEqual((min(ys), max(ys)), (0.0, 2.0))
        o = Object3D("方", "cube")
        before = len(o.mesh.faces)
        push_pull(o, 0, 0.5)
        self.assertEqual(len(o.mesh.faces), before + 6)  # -1 旧面 +1 顶 +6 侧
        self.assertLess(min(v[2] for v in o.mesh.vertices), -0.5)  # 背面朝外推
        with self.assertRaises(ValueError):
            push_pull(o, 999, 1)
    def test_sculpt_and_noise_change_mesh(self):
        o = Object3D("球", "sphere")
        orig = list(o.mesh.vertices)
        sculpt(o, center=(0,0.6,0), radius=0.8, strength=0.2)
        self.assertNotEqual(orig, o.mesh.vertices)
        self.assertGreater(max(v[1] for v in o.mesh.vertices), 0.6)
        o2 = Object3D("球", "sphere")
        noise_displace(o2, 0.1, seed=5)
        self.assertNotEqual(orig, o2.mesh.vertices)

class TestTemplatesHierarchyEasing(unittest.TestCase):
    def test_all_templates_render(self):
        for name in TEMPLATES:
            s = template_scene(name)
            img = render(s, 240, 180, frame=15)
            bg = hex_to_rgb(s.background)
            self.assertGreater(sum(1 for p in img.pixels if p != bg), 2000, name)
        with self.assertRaises(ValueError):
            template_scene("nope")
    def test_parent_follows_animation(self):
        s = template_scene("robot")
        head = next(o for o in s.objects if o.name == "头")
        y1 = max(v[1] for v in scene_world_vertices(s, head, frame=1))
        y30 = max(v[1] for v in scene_world_vertices(s, head, frame=30))
        self.assertGreater(y30, y1 + 0.1)  # 身体弹跳带动头
    def test_easing_curves(self):
        self.assertEqual(apply_easing(0, "bounce"), 0)
        self.assertAlmostEqual(apply_easing(1, "bounce"), 1.0)
        self.assertAlmostEqual(apply_easing(1, "elastic"), 1.0)
        self.assertLess(apply_easing(0.25, "smooth"), 0.25)
    def test_project_roundtrip_v11_fields(self):
        s = template_scene("house")
        s.objects[1].texture = "stripes"
        s.lights = [{"type":"point","position":[2,3,2],"color":"#ffd75c","intensity":1.2}]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.json"); s.save(p)
            s2 = Scene.load(p)
        self.assertEqual(s2.objects[1].texture, "stripes")
        self.assertEqual(len(s2.lights), 1)
        robot = template_scene("robot")
        head = next(o for o in robot.objects if o.name == "头")
        self.assertIsNotNone(head.parent_id)

if __name__ == "__main__":
    unittest.main()
