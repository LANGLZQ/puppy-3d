"""glTF 2.0/GLB 导出导入（学 Blender/three.js/Tinkercad/Womp 单文件 PBR 交付）。

小优化不升版（仍 v1.3.0）：当前帧快照导出 + 几何/节点变换/PBR 因子导入。
"""
import base64, json, math, os, struct, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from threedcore.core import (VERSION, Scene, Object3D, demo_scene, render,
                             export_glb, export_gltf, import_gltf,
                             add_modifier, set_material_param, set_path,
                             apply_material_preset, effective_material,
                             signed_volume)
from threedcore.cli import main


def parse_glb(path):
    data = open(path, "rb").read()
    magic, version, total = struct.unpack_from("<III", data, 0)
    assert magic == 0x46546C67 and version == 2 and total == len(data)
    off, gltf, bin_data = 12, None, None
    while off < total:
        clen, ctype = struct.unpack_from("<II", data, off)
        assert clen % 4 == 0, "chunk 必须 4 字节对齐"
        chunk = data[off+8:off+8+clen]
        if ctype == 0x4E4F534A:
            gltf = json.loads(chunk.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_data = chunk
        off += 8 + clen
    assert off == total
    return gltf, bin_data


def accessor_values(gltf, bin_data, idx):
    acc = gltf["accessors"][idx]
    view = gltf["bufferViews"][acc["bufferView"]]
    fmt = {5125: "I", 5126: "f"}[acc["componentType"]]
    ncomp = {"SCALAR": 1, "VEC3": 3}[acc["type"]]
    raw = bin_data[view["byteOffset"]:view["byteOffset"]+view["byteLength"]]
    vals = struct.unpack("<%d%s" % (acc["count"]*ncomp, fmt), raw)
    return [vals[k:k+ncomp] for k in range(0, len(vals), ncomp)]


class TestGlbExport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_version_unchanged(self):
        self.assertEqual(VERSION, "1.3.0")   # 小优化不升版

    def test_glb_structure_demo(self):
        path = os.path.join(self.tmp, "demo.glb")
        export_glb(demo_scene(), path)
        gltf, bin_data = parse_glb(path)
        self.assertEqual(gltf["asset"]["version"], "2.0")
        self.assertIn("puppy-3d", gltf["asset"]["generator"])
        self.assertEqual(len(gltf["nodes"]), 5)
        self.assertEqual([n["name"] for n in gltf["nodes"]],
                         ["地面", "立方体", "球体", "圆锥", "圆环"])
        self.assertEqual(gltf["scenes"][0]["nodes"], [0, 1, 2, 3, 4])
        self.assertEqual(gltf["nodes"][1]["extras"]["puppy_collection"], "主角")
        self.assertTrue(gltf["materials"][0]["doubleSided"])   # 地面平面
        # buffer 声明长度与 BIN chunk 一致（补齐最多差 3 字节）
        self.assertLessEqual(gltf["buffers"][0]["byteLength"], len(bin_data))
        self.assertLess(len(bin_data) - gltf["buffers"][0]["byteLength"], 4)

    def test_accessors_bounds_normals_indices(self):
        path = os.path.join(self.tmp, "demo.glb")
        export_glb(demo_scene(), path)
        gltf, bin_data = parse_glb(path)
        for mesh in gltf["meshes"]:
            prim = mesh["primitives"][0]
            pos = accessor_values(gltf, bin_data, prim["attributes"]["POSITION"])
            nrm = accessor_values(gltf, bin_data, prim["attributes"]["NORMAL"])
            idx = [v[0] for v in accessor_values(gltf, bin_data, prim["indices"])]
            acc = gltf["accessors"][prim["attributes"]["POSITION"]]
            for i in range(3):   # POSITION min/max 必须是真实 float32 极值
                self.assertEqual(acc["min"][i], min(v[i] for v in pos))
                self.assertEqual(acc["max"][i], max(v[i] for v in pos))
            self.assertEqual(len(pos), len(nrm))
            self.assertTrue(all(0 <= i < len(pos) for i in idx))
            self.assertEqual(len(idx) % 3, 0)
            for n in nrm:        # 法线单位长（极点退化处也给方向）
                self.assertAlmostEqual(math.sqrt(sum(c*c for c in n)), 1.0, places=4)

    def test_pbr_material_mapping_srgb_linear(self):
        s = Scene()
        cube = s.add(Object3D("金块", "cube", color="#ff8000"))
        apply_material_preset(cube, "metal")
        set_material_param(cube, "alpha", 0.5)
        set_material_param(cube, "emission_color", "#00ff00")
        set_material_param(cube, "emission_strength", 2.5)
        path = os.path.join(self.tmp, "gold.glb")
        export_glb(s, path)
        gltf, _ = parse_glb(path)
        mat = gltf["materials"][0]
        pbr = mat["pbrMetallicRoughness"]
        # sRGB 1.0->线性 1.0，0x80/255=0.502 sRGB -> 线性约 0.2158，不是原样抄
        self.assertAlmostEqual(pbr["baseColorFactor"][0], 1.0, places=6)
        self.assertAlmostEqual(pbr["baseColorFactor"][1], 0.21586, places=4)
        self.assertAlmostEqual(pbr["baseColorFactor"][3], 0.5)
        self.assertEqual(pbr["metallicFactor"], 1.0)
        self.assertEqual(pbr["roughnessFactor"], 0.25)
        self.assertEqual(mat["alphaMode"], "BLEND")
        self.assertEqual(mat["emissiveFactor"], [0.0, 1.0, 0.0])
        self.assertEqual(mat["extensions"]["KHR_materials_emissive_strength"]
                         ["emissiveStrength"], 2.5)
        self.assertIn("KHR_materials_emissive_strength", gltf["extensionsUsed"])

    def test_flat_vs_smooth_vertex_count(self):
        for smooth, want_verts in ((True, 8), (False, 36)):
            s = Scene()
            s.add(Object3D("盒", "cube", smooth=smooth))
            path = os.path.join(self.tmp, "c%d.glb" % smooth)
            export_glb(s, path)
            gltf, _ = parse_glb(path)
            prim = gltf["meshes"][0]["primitives"][0]
            acc = gltf["accessors"][prim["attributes"]["POSITION"]]
            self.assertEqual(acc["count"], want_verts)

    def test_modifier_collection_hidden_frame_baked(self):
        s = demo_scene()
        cube = s.find_object("立方体")
        add_modifier(cube, "array", count=3, offset=[2.0, 0, 0])
        path = os.path.join(self.tmp, "heroes.glb")
        export_glb(s, path, frame=1, collection="主角")
        gltf, bin_data = parse_glb(path)
        self.assertEqual([n["name"] for n in gltf["nodes"]], ["立方体", "球体"])
        prim = gltf["meshes"][0]["primitives"][0]
        pos = accessor_values(gltf, bin_data, prim["attributes"]["POSITION"])
        span_x = max(v[0] for v in pos) - min(v[0] for v in pos)
        self.assertGreater(span_x, 4.5)   # 阵列 3 份已烘焙进顶点
        # 隐藏集合/物体不导出；全隐藏报错
        s.set_collection_visible("主角", False)
        s.set_collection_visible("道具", False)
        s.find_object("地面").visible = False
        with self.assertRaises(ValueError):
            export_glb(s, os.path.join(self.tmp, "empty.glb"))

    def test_path_position_baked_at_frame(self):
        s = Scene()
        ball = s.add(Object3D("球", "sphere", position=(0, 0, 0)))
        set_path(ball, [[-3, 1, 0], [0, 2, 0], [3, 1, 0]], 1, 60)
        centers = []
        for frame in (1, 60):
            path = os.path.join(self.tmp, "f%d.glb" % frame)
            export_glb(s, path, frame=frame)
            gltf, bin_data = parse_glb(path)
            prim = gltf["meshes"][0]["primitives"][0]
            pos = accessor_values(gltf, bin_data, prim["attributes"]["POSITION"])
            centers.append(sum(v[0] for v in pos)/len(pos))
        self.assertAlmostEqual(centers[0], -3.0, delta=0.2)
        self.assertAlmostEqual(centers[1], 3.0, delta=0.2)


class TestGltfImport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_roundtrip_demo(self):
        path = os.path.join(self.tmp, "demo.glb")
        export_glb(demo_scene(), path)
        s = import_gltf(path)
        self.assertEqual([o.name for o in s.objects],
                         ["地面", "立方体", "球体", "圆锥", "圆环"])
        cube = s.find_object("立方体")
        self.assertEqual(cube.color, "#e07840")          # 线性->sRGB 还原
        self.assertAlmostEqual(abs(signed_volume(cube.mesh)), 1.0, places=4)
        self.assertGreater(signed_volume(cube.mesh), 0)  # 绕向仍朝外
        torus = s.find_object("圆环")
        m = effective_material(torus)
        self.assertEqual(m["metallic"], 1.0)
        self.assertEqual(m["roughness"], 0.25)
        img = render(s, 320, 240)
        colors = {img.pixel(x, y) for x in range(0, 320, 16)
                  for y in range(0, 240, 16)}
        self.assertGreater(len(colors), 3)               # 导入场景能渲染

    def test_text_gltf_embedded_roundtrip(self):
        path = os.path.join(self.tmp, "scene.gltf")
        export_gltf(demo_scene(), path)
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        self.assertTrue(doc["buffers"][0]["uri"].startswith("data:"))
        s = import_gltf(path)
        self.assertEqual(len(s.objects), 5)

    def _craft_gltf(self, nodes, roots, extra=None):
        # 一个三角形 POSITION+indices，buffer 内嵌 base64
        pos = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
        idx = struct.pack("<3H", 0, 1, 2)
        buf = pos + idx
        doc = {"asset": {"version": "2.0"}, "scene": 0,
               "scenes": [{"nodes": roots}], "nodes": nodes,
               "meshes": [{"name": "tri", "primitives": [
                   {"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
               "materials": [{"pbrMetallicRoughness": {
                   "baseColorFactor": [1, 0, 0, 1], "metallicFactor": 0.0,
                   "roughnessFactor": 0.4}}],
               "accessors": [
                   {"bufferView": 0, "componentType": 5126, "count": 3,
                    "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]},
                   {"bufferView": 1, "componentType": 5123, "count": 3,
                    "type": "SCALAR"}],
               "bufferViews": [
                   {"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
                   {"buffer": 0, "byteOffset": len(pos), "byteLength": len(idx)}],
               "buffers": [{"byteLength": len(buf), "uri":
                            "data:application/octet-stream;base64,"
                            + base64.b64encode(buf).decode()}]}
        if extra:
            doc.update(extra)
        path = os.path.join(self.tmp, "craft.gltf")
        json.dump(doc, open(path, "w"))
        return path

    def test_import_node_hierarchy_trs_and_matrix(self):
        # 父节点平移+缩放，子节点带 mesh；另一根节点用列主序 matrix 平移
        nodes = [{"name": "父", "translation": [10, 0, 0], "scale": [2, 2, 2],
                  "children": [1]},
                 {"name": "子三角", "mesh": 0},
                 {"name": "矩阵三角", "mesh": 0,
                  "matrix": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -5, 3, 0, 1]}]
        s = import_gltf(self._craft_gltf(nodes, [0, 2]))
        self.assertEqual([o.name for o in s.objects], ["子三角", "矩阵三角"])
        child = s.objects[0]
        self.assertIn((12.0, 0.0, 0.0), child.mesh.vertices)   # (1*2+10)
        self.assertIn((10.0, 2.0, 0.0), child.mesh.vertices)
        self.assertIn((-5.0, 3.0, 0.0), s.objects[1].mesh.vertices)
        self.assertEqual(child.color, "#ff0000")

    def test_import_external_bin_and_traversal_guard(self):
        path = self._craft_gltf([{"name": "三角", "mesh": 0}], [0])
        doc = json.load(open(path))
        raw = base64.b64decode(doc["buffers"][0]["uri"].split(",", 1)[1])
        open(os.path.join(self.tmp, "geo.bin"), "wb").write(raw)
        doc["buffers"][0]["uri"] = "geo.bin"
        json.dump(doc, open(path, "w"))
        self.assertEqual(len(import_gltf(path).objects), 1)
        doc["buffers"][0]["uri"] = "../outside.bin"
        json.dump(doc, open(path, "w"))
        with self.assertRaises(ValueError):
            import_gltf(path)
        doc["buffers"][0]["uri"] = "https://example.com/geo.bin"
        json.dump(doc, open(path, "w"))
        with self.assertRaises(ValueError):
            import_gltf(path)

    def test_import_bad_files_raise(self):
        bad = os.path.join(self.tmp, "bad.glb")
        open(bad, "wb").write(b"not a model at all")
        with self.assertRaises(ValueError):
            import_gltf(bad)
        good = os.path.join(self.tmp, "good.glb")
        export_glb(demo_scene(), good)
        data = open(good, "rb").read()
        trunc = os.path.join(self.tmp, "trunc.glb")
        open(trunc, "wb").write(data[:len(data)//2])
        with self.assertRaises(ValueError):
            import_gltf(trunc)


class TestGltfCli(unittest.TestCase):
    def test_cli_export_convert_out_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = os.path.join(tmp, "demo.json")
            glb = os.path.join(tmp, "demo.glb")
            png = os.path.join(tmp, "preview.png")
            back = os.path.join(tmp, "back.json")
            scene = Scene()   # 小场景走 CLI 全链路（demo 大场景结构已在上面测）
            scene.create_collection("主角")
            cube = scene.add(Object3D("立方体", "cube", color="#e07840"))
            ball = scene.add(Object3D("球体", "sphere", position=(1.5, 0.6, 0),
                                      params={"segments": 8, "rings": 6}))
            scene.add_to_collection(cube, "主角")
            scene.add_to_collection(ball, "主角")
            scene.add(Object3D("地面", "plane", position=(0, 0, 0)))
            scene.save(proj)
            self.assertEqual(main(["export", glb, "--project", proj]), 0)
            self.assertEqual(open(glb, "rb").read(4), b"glTF")
            self.assertEqual(main(["convert", glb, png,
                                   "--out-project", back]), 0)
            self.assertTrue(os.path.getsize(png) > 1000)
            s = Scene.load(back)
            self.assertEqual(len(s.objects), 3)
            only = os.path.join(tmp, "heroes.glb")
            self.assertEqual(main(["export", only, "--project", proj,
                                   "--collection", "主角"]), 0)
            gltf, _ = parse_glb(only)
            self.assertEqual(len(gltf["nodes"]), 2)


if __name__ == "__main__":
    unittest.main()
