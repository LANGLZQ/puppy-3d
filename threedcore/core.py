"""小狗三维核心：场景、图元、关键帧动画、软件渲染、OBJ/STL 导入导出。

v1.2 学 Blender：非破坏性修改器栈（阵列/镜像/Loop 细分）、材质节点图
（原理化参数求值）、集合管理、OBJ+MTL 材质导出。
v1.3：实体化（Solidify）修改器、Catmull-Rom 曲线路径动画，
并修复立方体/球/圆环/挤出面绕向朝内（STL 法线随之朝外）。
纯标准库。渲染是 CPU 光栅化（z-buffer + Lambert/Blinn 光照 + 平面投影阴影），
不是 Blender 的 Cycles/EEVEE，也没有骨骼/物理/完整节点渲染器——
诚实定位：轻量三维场景与动画工具。
"""
import base64, copy, json, math, os, random, re, struct, urllib.parse, zlib

VERSION = "1.3.0"

# ---------- 向量 ----------
def vadd(a, b): return (a[0]+b[0], a[1]+b[1], a[2]+b[2])
def vsub(a, b): return (a[0]-b[0], a[1]-b[1], a[2]-b[2])
def vmul(a, s): return (a[0]*s, a[1]*s, a[2]*s)
def vdot(a, b): return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]
def vcross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
def vlen(a): return math.sqrt(vdot(a, a))
def vnorm(a):
    l = vlen(a)
    return (0.0, 0.0, 0.0) if l < 1e-12 else vmul(a, 1.0/l)

def hex_to_rgb(h):
    h = h.lstrip("#")
    if len(h) == 3: h = "".join(c*2 for c in h)
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c)))) for c in rgb)

def rotate_euler(p, rot_deg):
    """XYZ 欧拉角（度）旋转。"""
    x, y, z = p
    ax, ay, az = (math.radians(a) for a in rot_deg)
    # X
    y, z = y*math.cos(ax)-z*math.sin(ax), y*math.sin(ax)+z*math.cos(ax)
    # Y
    x, z = x*math.cos(ay)+z*math.sin(ay), -x*math.sin(ay)+z*math.cos(ay)
    # Z
    x, y = x*math.cos(az)-y*math.sin(az), x*math.sin(az)+y*math.cos(az)
    return (x, y, z)

# ---------- 网格与图元 ----------
class Mesh:
    def __init__(self, vertices=None, faces=None):
        self.vertices = [tuple(map(float, v)) for v in (vertices or [])]
        self.faces = [tuple(map(int, f)) for f in (faces or [])]
    def to_dict(self):
        return {"vertices": [list(v) for v in self.vertices], "faces": [list(f) for f in self.faces]}
    @classmethod
    def from_dict(cls, d):
        return cls(d.get("vertices", []), d.get("faces", []))

def signed_volume(mesh):
    """有符号体积：闭合网格绕向朝外为正、朝内为负（切片软件判法线方向的依据）。"""
    total = 0.0
    for a, b, c in mesh.faces:
        total += vdot(mesh.vertices[a],
                      vcross(mesh.vertices[b], mesh.vertices[c])) / 6.0
    return total

def make_cube(size=1.0):
    s = size/2
    v = [(-s,-s,-s),(s,-s,-s),(s,s,-s),(-s,s,-s),(-s,-s,s),(s,-s,s),(s,s,s),(-s,s,s)]
    quads = [(0,1,2,3),(5,4,7,6),(4,0,3,7),(1,5,6,2),(3,2,6,7),(4,5,1,0)]
    faces = []
    for a,b,c,d in quads:
        faces += [(a,c,b),(a,d,c)]   # v1.3 绕向朝外（旧版朝内，STL 法线反了）
    return Mesh(v, faces)

def make_plane(size=6.0):
    s = size/2
    return Mesh([(-s,0,-s),(s,0,-s),(s,0,s),(-s,0,s)], [(0,2,1),(0,3,2)])

def make_sphere(radius=0.6, segments=20, rings=14):
    verts, faces = [], []
    for i in range(rings+1):
        phi = math.pi * i / rings
        for j in range(segments):
            theta = 2*math.pi*j/segments
            verts.append((radius*math.sin(phi)*math.cos(theta),
                          radius*math.cos(phi),
                          radius*math.sin(phi)*math.sin(theta)))
    for i in range(rings):
        for j in range(segments):
            a = i*segments+j; b = i*segments+(j+1)%segments
            c = (i+1)*segments+(j+1)%segments; d = (i+1)*segments+j
            faces += [(a,b,c),(a,c,d)]   # v1.3 绕向朝外
    return Mesh(verts, faces)

def _lathe(profile, segments):
    """profile: [(r,y),...] 绕 Y 轴旋转成面。"""
    verts, faces = [], []
    for r, y in profile:
        for j in range(segments):
            t = 2*math.pi*j/segments
            verts.append((r*math.cos(t), y, r*math.sin(t)))
    for i in range(len(profile)-1):
        for j in range(segments):
            a=i*segments+j; b=i*segments+(j+1)%segments
            c=(i+1)*segments+(j+1)%segments; d=(i+1)*segments+j
            faces += [(a,d,c),(a,c,b)]
    return Mesh(verts, faces)

def make_cylinder(radius=0.45, height=1.2, segments=20):
    h = height/2
    return _lathe([(0.0,-h),(radius,-h),(radius,h),(0.0,h)], segments)

def make_cone(radius=0.55, height=1.2, segments=20):
    h = height/2
    return _lathe([(0.0,-h),(radius,-h),(0.0,h)], segments)

def make_torus(radius=0.55, tube=0.2, segments=24, sides=12):
    verts, faces = [], []
    for i in range(segments):
        u = 2*math.pi*i/segments
        for j in range(sides):
            v = 2*math.pi*j/sides
            r = radius + tube*math.cos(v)
            verts.append((r*math.cos(u), tube*math.sin(v), r*math.sin(u)))
    for i in range(segments):
        for j in range(sides):
            a=i*sides+j; b=((i+1)%segments)*sides+j
            c=((i+1)%segments)*sides+(j+1)%sides; d=i*sides+(j+1)%sides
            faces += [(a,c,b),(a,d,c)]   # v1.3 绕向朝外
    return Mesh(verts, faces)

PRIMITIVES = {
    "cube": ("立方体", make_cube),
    "sphere": ("球体", make_sphere),
    "cylinder": ("圆柱", make_cylinder),
    "cone": ("圆锥", make_cone),
    "torus": ("圆环", make_torus),
    "plane": ("平面/地面", make_plane),
}

# ---------- 场景对象 ----------
_next_id = [1]
class Object3D:
    def __init__(self, name="物体", kind="cube", position=(0,0.6,0), rotation=(0,0,0),
                 scale=(1,1,1), color="#e07840", mesh=None, params=None,
                 specular=0.35, wireframe=False, visible=True, keyframes=None, oid=None,
                 smooth=True, texture='none', texture_scale=2.0, parent_id=None,
                 modifiers=None, material_nodes=None, collection_id=None, path=None):
        self.id = oid if oid is not None else _next_id[0]
        _next_id[0] = max(_next_id[0], self.id+1)
        self.name, self.kind = name, kind
        self.position, self.rotation, self.scale = list(position), list(rotation), list(scale)
        self.color, self.specular, self.wireframe, self.visible = color, specular, wireframe, visible
        self.params = params or {}
        self._mesh = mesh
        self.keyframes = keyframes or []
        self.smooth, self.texture, self.texture_scale = smooth, texture, float(texture_scale)
        self.parent_id = parent_id
        # v1.2 Blender 式：修改器栈（非破坏性）/ 材质节点图 / 所属集合
        self.modifiers = copy.deepcopy(modifiers) if modifiers else []
        self.material_nodes = copy.deepcopy(material_nodes) if material_nodes else None
        self.collection_id = collection_id
        # v1.3 曲线路径动画：{points, frame_start, frame_end, align, easing, closed}
        self.path = validate_path(path) if path else None
        self._eval_cache = None
    @property
    def mesh(self):
        if self._mesh is None:
            fn = PRIMITIVES.get(self.kind, (None, make_cube))[1]
            try:
                self._mesh = fn(**{k: v for k, v in self.params.items()
                                   if k in fn.__code__.co_varnames})
            except TypeError:
                self._mesh = fn()
        return self._mesh
    def evaluated_mesh(self):
        """修改器栈求值后的网格（Blender 式非破坏性：原始网格不动）。

        无启用修改器时直接返回原始网格。结果按（原始网格身份+栈内容）缓存，
        渲染/导出反复调用不重复算细分。"""
        if not any(m.get("enabled", True) for m in self.modifiers):
            return self.mesh
        sig = (id(self._mesh), json.dumps(self.modifiers, sort_keys=True, ensure_ascii=False),
               len(self.mesh.vertices), len(self.mesh.faces))
        if self._eval_cache and self._eval_cache[0] == sig:
            return self._eval_cache[1]
        mesh = apply_modifier_stack(self.mesh, self.modifiers)
        self._eval_cache = (sig, mesh)
        return mesh
    def invalidate_evaluated(self):
        self._eval_cache = None
    def transform_at(self, frame):
        """关键帧插值（线性/smooth/bounce/elastic）；有曲线路径时位置沿曲线走。

        路径优先于关键帧位置（Blender Follow Path 式）；align 时朝向切线，
        旋转的滚转角（Z）仍取关键帧/当前值。帧外夹取到路径两端。"""
        if not self.keyframes:
            pos, rot, scl = list(self.position), list(self.rotation), list(self.scale)
        else:
            kfs = sorted(self.keyframes, key=lambda k: k["frame"])
            if frame <= kfs[0]["frame"]:
                k = kfs[0]
                pos, rot, scl = list(k["position"]), list(k["rotation"]), list(k["scale"])
            elif frame >= kfs[-1]["frame"]:
                k = kfs[-1]
                pos, rot, scl = list(k["position"]), list(k["rotation"]), list(k["scale"])
            else:
                pos = rot = scl = None
                for a, b in zip(kfs, kfs[1:]):
                    if a["frame"] <= frame <= b["frame"]:
                        t = (frame - a["frame"]) / max(1, b["frame"] - a["frame"])
                        t = apply_easing(t, b.get("easing", "linear"))
                        mix = lambda u, v: [u[i] + (v[i]-u[i])*t for i in range(3)]
                        pos = mix(a["position"], b["position"])
                        rot = mix(a["rotation"], b["rotation"])
                        scl = mix(a["scale"], b["scale"])
                        break
        if self.path:
            p = self.path
            span = max(1, p["frame_end"] - p["frame_start"])
            u = apply_easing((frame - p["frame_start"]) / span, p["easing"])
            point, tangent = curve_point_at(p, u)
            pos = list(point)
            if p["align"] and vlen(tangent) > 1e-9:
                t = vnorm(tangent)
                pitch = -math.degrees(math.asin(max(-1.0, min(1.0, t[1]))))
                yaw = (math.degrees(math.atan2(t[0], t[2]))
                       if abs(t[0]) + abs(t[2]) > 1e-9 else rot[1])
                rot = [pitch, yaw, rot[2]]
        return pos, rot, scl
    def add_keyframe(self, frame, easing="linear"):
        pos, rot, scl = self.transform_at(frame) if self.keyframes else (self.position, self.rotation, self.scale)
        self.keyframes = [k for k in self.keyframes if k["frame"] != frame]
        self.keyframes.append({"frame": int(frame), "position": list(pos),
                               "rotation": list(rot), "scale": list(scl), "easing": easing})
        self.keyframes.sort(key=lambda k: k["frame"])
    def world_vertices(self, frame=1):
        """世界坐标顶点（用修改器求值后的网格，渲染/导出与所见一致）。"""
        pos, rot, scl = self.transform_at(frame)
        out = []
        for v in self.evaluated_mesh().vertices:
            p = (v[0]*scl[0], v[1]*scl[1], v[2]*scl[2])
            p = rotate_euler(p, rot)
            out.append(vadd(p, pos))
        return out
    def to_dict(self):
        d = {"id": self.id, "name": self.name, "kind": self.kind,
             "position": self.position, "rotation": self.rotation, "scale": self.scale,
             "color": self.color, "specular": self.specular, "wireframe": self.wireframe,
             "visible": self.visible, "params": self.params, "keyframes": self.keyframes,
             "smooth": self.smooth, "texture": self.texture,
             "texture_scale": self.texture_scale, "parent_id": self.parent_id,
             "modifiers": copy.deepcopy(self.modifiers),
             "material_nodes": copy.deepcopy(self.material_nodes),
             "collection_id": self.collection_id,
             "path": copy.deepcopy(self.path)}
        if self.kind == "mesh":
            d["mesh"] = self.mesh.to_dict()
        return d
    @classmethod
    def from_dict(cls, d):
        mesh = Mesh.from_dict(d["mesh"]) if d.get("mesh") else None
        return cls(name=d.get("name","物体"), kind=d.get("kind","cube"),
                   position=d.get("position",(0,0,0)), rotation=d.get("rotation",(0,0,0)),
                   scale=d.get("scale",(1,1,1)), color=d.get("color","#cccccc"),
                   mesh=mesh, params=d.get("params"), specular=d.get("specular",0.35),
                   wireframe=d.get("wireframe",False), visible=d.get("visible",True),
                   keyframes=d.get("keyframes"), oid=d.get("id"), smooth=d.get("smooth", True),
                   texture=d.get("texture","none"), texture_scale=d.get("texture_scale",2.0),
                   parent_id=d.get("parent_id"), modifiers=d.get("modifiers"),
                   material_nodes=d.get("material_nodes"),
                   collection_id=d.get("collection_id"), path=d.get("path"))

class Scene:
    def __init__(self):
        self.objects = []
        self.camera = {"target": [0,0.6,0], "azimuth": 35.0, "elevation": 22.0,
                       "distance": 8.0, "fov": 45.0}
        self.light = {"direction": [-0.5,-1.0,-0.35], "color": "#ffffff",
                      "intensity": 1.0, "ambient": 0.32, "shadows": True}
        self.background = "#20242c"
        # v1.1 多光源：空则用上面的 legacy light；元素 {type:directional|point, direction/position, color, intensity}
        self.lights = []
        self.frame_start, self.frame_end, self.fps = 1, 60, 24
        # v1.2 Blender 式集合：[{id, name, visible}]；物体用 collection_id 归属，
        # None = 未分组（场景根）。集合隐藏则成员不渲染/不导出。
        self.collections = []
        self._next_collection_id = 1
    def add(self, obj):
        self.objects.append(obj); return obj
    def remove(self, oid):
        self.objects = [o for o in self.objects if o.id != oid]
    def get(self, oid):
        return next((o for o in self.objects if o.id == oid), None)
    def find_object(self, name_or_id):
        """按 id（int/数字串）或名称找物体，找不到返回 None。"""
        for o in self.objects:
            if o.id == name_or_id or o.name == name_or_id or str(o.id) == str(name_or_id):
                return o
        return None
    # ---- 集合（Collection）----
    def get_collection(self, name_or_id):
        for c in self.collections:
            if c["id"] == name_or_id or c["name"] == name_or_id or str(c["id"]) == str(name_or_id):
                return c
        return None
    def create_collection(self, name):
        name = str(name).strip()
        if not name:
            raise ValueError("集合名不能为空")
        if self.get_collection(name):
            raise ValueError("已有同名集合：%s" % name)
        c = {"id": self._next_collection_id, "name": name, "visible": True}
        self._next_collection_id += 1
        self.collections.append(c)
        return c
    def rename_collection(self, name_or_id, new_name):
        c = self.get_collection(name_or_id)
        if c is None:
            raise ValueError("没有这个集合：%s" % name_or_id)
        new_name = str(new_name).strip()
        if not new_name:
            raise ValueError("集合名不能为空")
        other = self.get_collection(new_name)
        if other is not None and other is not c:
            raise ValueError("已有同名集合：%s" % new_name)
        c["name"] = new_name
        return c
    def delete_collection(self, name_or_id):
        """删集合不删物体：成员回到未分组（和 Blender 删集合保留物体一致）。"""
        c = self.get_collection(name_or_id)
        if c is None:
            raise ValueError("没有这个集合：%s" % name_or_id)
        for o in self.objects:
            if o.collection_id == c["id"]:
                o.collection_id = None
        self.collections = [x for x in self.collections if x is not c]
        return c
    def add_to_collection(self, obj, name_or_id):
        c = self.get_collection(name_or_id)
        if c is None:
            raise ValueError("没有这个集合：%s" % name_or_id)
        obj.collection_id = c["id"]   # 一个物体只归一个集合（简化版，Blender 可多归属）
        return c
    def remove_from_collection(self, obj):
        obj.collection_id = None
    def set_collection_visible(self, name_or_id, visible):
        c = self.get_collection(name_or_id)
        if c is None:
            raise ValueError("没有这个集合：%s" % name_or_id)
        c["visible"] = bool(visible)
        return c
    def collection_objects(self, name_or_id):
        c = self.get_collection(name_or_id)
        if c is None:
            raise ValueError("没有这个集合：%s" % name_or_id)
        return [o for o in self.objects if o.collection_id == c["id"]]
    def collection_name_of(self, obj):
        c = self.get_collection(obj.collection_id) if obj.collection_id is not None else None
        return c["name"] if c else None
    def object_effectively_visible(self, obj):
        if not obj.visible:
            return False
        if obj.collection_id is None:
            return True
        c = self.get_collection(obj.collection_id)
        return True if c is None else bool(c.get("visible", True))
    def camera_position(self):
        az, el = math.radians(self.camera["azimuth"]), math.radians(self.camera["elevation"])
        d = self.camera["distance"]; t = self.camera["target"]
        return (t[0]+d*math.cos(el)*math.sin(az), t[1]+d*math.sin(el), t[2]+d*math.cos(el)*math.cos(az))
    def to_dict(self):
        return {"version": VERSION, "objects": [o.to_dict() for o in self.objects],
                "camera": self.camera, "light": self.light, "background": self.background,
                "frame_start": self.frame_start, "frame_end": self.frame_end, "fps": self.fps,
                "lights": self.lights,
                "collections": copy.deepcopy(self.collections)}
    @classmethod
    def from_dict(cls, d):
        s = cls()
        s.objects = [Object3D.from_dict(o) for o in d.get("objects", [])]
        s.camera.update(d.get("camera", {})); s.light.update(d.get("light", {}))
        s.background = d.get("background", s.background)
        s.frame_start = d.get("frame_start", 1); s.frame_end = d.get("frame_end", 60)
        s.fps = d.get("fps", 24)
        s.lights = d.get("lights", [])
        s.collections = copy.deepcopy(d.get("collections", []))  # 旧工程无此字段 -> 空
        if s.collections:
            s._next_collection_id = max(c["id"] for c in s.collections) + 1
        return s
    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=1)
    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            return cls.from_dict(json.load(f))

def demo_scene():
    s = Scene()
    ground = s.add(Object3D("地面", "plane", position=(0,0,0), color="#3a414d", specular=0.05))
    cube = s.add(Object3D("立方体", "cube", position=(-1.3,0.6,0), color="#e07840"))
    cube.keyframes = [
        {"frame":1, "position":[-1.3,0.6,0], "rotation":[0,0,0], "scale":[1,1,1], "easing":"linear"},
        {"frame":30, "position":[-1.3,1.7,0], "rotation":[0,180,0], "scale":[1,1,1], "easing":"smooth"},
        {"frame":60, "position":[-1.3,0.6,0], "rotation":[0,360,0], "scale":[1,1,1], "easing":"smooth"}]
    ball = s.add(Object3D("球体", "sphere", position=(0.2,0.6,0.4), color="#4a90d9", specular=0.6))
    ball.keyframes = [
        {"frame":1, "position":[-0.6,0.6,0.6], "rotation":[0,0,0], "scale":[1,1,1], "easing":"linear"},
        {"frame":60, "position":[1.4,0.6,-0.6], "rotation":[0,0,-360], "scale":[1,1,1], "easing":"linear"}]
    cone = s.add(Object3D("圆锥", "cone", position=(1.6,0.6,-0.9), color="#57b368"))
    ring = s.add(Object3D("圆环", "torus", position=(0.4,1.5,-1.2), rotation=(70,0,20), color="#c9a227", specular=0.7))
    # v1.2 演示：集合分组 + 金属材质节点（原理化参数）
    heroes = s.create_collection("主角")
    props = s.create_collection("道具")
    s.add_to_collection(cube, heroes["id"]); s.add_to_collection(ball, heroes["id"])
    s.add_to_collection(cone, props["id"]); s.add_to_collection(ring, props["id"])
    ring.material_nodes = material_preset("metal", base_color="#c9a227")
    ball.material_nodes = material_preset("ceramic", base_color="#4a90d9")
    return s

# ---------- 软件渲染 ----------
class RenderResult:
    def __init__(self, width, height, pixels):
        self.width, self.height, self.pixels = width, height, pixels  # pixels: list[(r,g,b)]
    def pixel(self, x, y):
        return self.pixels[y*self.width+x]
    def to_ppm_bytes(self):
        head = b"P6\n%d %d\n255\n" % (self.width, self.height)
        return head + bytes(c for px in self.pixels for c in px)
    def save_png(self, path):
        raw = b"".join(b"\x00" + bytes(c for px in self.pixels[y*self.width:(y+1)*self.width] for c in px)
                       for y in range(self.height))
        def chunk(tag, data):
            c = struct.pack(">I", len(data)) + tag + data
            return c + struct.pack(">I", zlib.crc32(tag+data) & 0xffffffff)
        png = (b"\x89PNG\r\n\x1a\n"
               + chunk(b"IHDR", struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(raw, 6))
               + chunk(b"IEND", b""))
        with open(path, "wb") as f:
            f.write(png)
        return path

def _projector(scene, width, height):
    cam = scene.camera_position()
    target = tuple(scene.camera["target"])
    fwd = vnorm(vsub(target, cam))
    right = vnorm(vcross(fwd, (0,1,0))) if abs(fwd[1]) < 0.999 else (1,0,0)
    up = vcross(right, fwd)
    focal = (height/2) / math.tan(math.radians(scene.camera["fov"]/2))
    def project(p):
        d = vsub(p, cam)
        z = vdot(d, fwd)
        if z < 0.05:
            return None
        x = width/2 + vdot(d, right)*focal/z
        y = height/2 - vdot(d, up)*focal/z
        return (x, y, z)
    return cam, project

def _rasterize(pixels, zbuf, width, height, pts, color, ground_mask=None, is_ground=False):
    (x0,y0,z0),(x1,y1,z1),(x2,y2,z2) = pts
    minx = max(0, int(math.floor(min(x0,x1,x2)))); maxx = min(width-1, int(math.ceil(max(x0,x1,x2))))
    miny = max(0, int(math.floor(min(y0,y1,y2)))); maxy = min(height-1, int(math.ceil(max(y0,y1,y2))))
    denom = (y1-y2)*(x0-x2) + (x2-x1)*(y0-y2)
    if abs(denom) < 1e-9:
        return
    for y in range(miny, maxy+1):
        row = y*width
        for x in range(minx, maxx+1):
            w0 = ((y1-y2)*(x-x2) + (x2-x1)*(y-y2)) / denom
            w1 = ((y2-y0)*(x-x2) + (x0-x2)*(y-y2)) / denom
            w2 = 1 - w0 - w1
            if w0 < -0.001 or w1 < -0.001 or w2 < -0.001:
                continue
            z = w0*z0 + w1*z1 + w2*z2
            idx = row + x
            if z < zbuf[idx]:
                zbuf[idx] = z
                pixels[idx] = color
                if ground_mask is not None:
                    ground_mask[idx] = is_ground

def _draw_line(pixels, width, height, a, b, color):
    steps = int(max(abs(b[0]-a[0]), abs(b[1]-a[1]))) + 1
    for i in range(steps+1):
        t = i/steps if steps else 0
        x, y = int(a[0]+(b[0]-a[0])*t), int(a[1]+(b[1]-a[1])*t)
        if 0 <= x < width and 0 <= y < height:
            pixels[y*width+x] = color

def scene_world_vertices(scene, obj, frame=1, _depth=0):
    """Maya 式父子层级：子物体世界坐标 = 父变换 ∘ 子变换（父可带关键帧）。"""
    verts = obj.world_vertices(frame)
    if obj.parent_id is None or _depth > 16:
        return verts
    parent = scene.get(obj.parent_id)
    if parent is None or parent is obj:
        return verts
    # 子坐标按静止世界坐标填写；父动画的增量（位移/旋转差/缩放比）带动子物体
    ppos, prot, pscl = parent.transform_at(frame)
    dpos = vsub(ppos, parent.position)
    drot = [prot[i]-parent.rotation[i] for i in range(3)]
    dscl = [pscl[i]/parent.scale[i] if parent.scale[i] else 1.0 for i in range(3)]
    origin = tuple(parent.position)
    out = []
    for v in verts:
        q = vsub(v, origin)
        q = (q[0]*dscl[0], q[1]*dscl[1], q[2]*dscl[2])
        q = rotate_euler(q, drot)
        out.append(vadd(vadd(q, origin), dpos))
    if parent.parent_id is not None and _depth < 8:
        # 祖父增量再套一层
        gp = scene.get(parent.parent_id)
        if gp is not None:
            gpos, grot, gscl = gp.transform_at(frame)
            gd = vsub(gpos, gp.position)
            gr = [grot[i]-gp.rotation[i] for i in range(3)]
            go = tuple(gp.position)
            out = [vadd(vadd(rotate_euler(vsub(v, go), gr), go), gd) for v in out]
    return out

def _lights_of(scene):
    if scene.lights:
        return scene.lights
    return [{"type": "directional", "direction": scene.light["direction"],
             "color": scene.light["color"], "intensity": scene.light["intensity"]}]

def render(scene, width=640, height=480, frame=1, supersample=1):
    if supersample > 1:
        big = render(scene, width*supersample, height*supersample, frame, 1)
        px = []
        for y in range(height):
            for x in range(width):
                acc = [0,0,0]
                for dy in range(supersample):
                    for dx in range(supersample):
                        p = big.pixel(x*supersample+dx, y*supersample+dy)
                        for i in range(3): acc[i] += p[i]
                n = supersample*supersample
                px.append(tuple(a//n for a in acc))
        return RenderResult(width, height, px)
    bg = hex_to_rgb(scene.background)
    pixels = [bg]*(width*height)
    zbuf = [1e18]*(width*height)
    ground_mask = [False]*(width*height)
    cam, project = _projector(scene, width, height)
    lights = _lights_of(scene)
    ambient = scene.light["ambient"]
    shadow_tris, wire = [], []
    # 阴影只用第一盏方向光（近似，明说）
    shadow_dir = None
    for L in lights:
        if L.get("type", "directional") == "directional":
            shadow_dir = vnorm(tuple(L.get("direction", (-0.5,-1,-0.35))))
            break
    def shade(base, normal, point, specular, spec_tint=(255, 255, 255), emission=(0, 0, 0)):
        col = [base[i]*ambient + emission[i] for i in range(3)]
        view = vnorm(vsub(cam, point))
        for L in lights:
            lc = hex_to_rgb(L.get("color", "#ffffff"))
            inten = float(L.get("intensity", 1.0))
            if L.get("type") == "point":
                lp = tuple(L.get("position", (3, 4, 3)))
                d = vsub(lp, point); dist = max(0.1, vlen(d))
                to_light = vmul(d, 1.0/dist)
                atten = inten / (1.0 + 0.12*dist*dist)
            else:
                to_light = vmul(vnorm(tuple(L.get("direction", (-0.5,-1,-0.35)))), -1)
                atten = inten
            diff = max(0.0, vdot(normal, to_light)) * atten
            half = vnorm(vadd(to_light, view))
            spec = (max(0.0, vdot(normal, half)) ** 40) * specular * atten
            for i in range(3):
                # 金属度高时高光带基础色（spec_tint），非金属为白色高光
                col[i] += base[i]*diff*(lc[i]/255.0) + lc[i]*(spec_tint[i]/255.0)*spec
        return col
    for obj in scene.objects:
        if not scene.object_effectively_visible(obj):
            continue
        verts = scene_world_vertices(scene, obj, frame)
        emesh = obj.evaluated_mesh()          # 修改器栈求值结果
        local = emesh.vertices
        mat = effective_material(obj)          # 材质节点求值（无节点走旧颜色）
        base = hex_to_rgb(mat["base_color"])
        spec_strength = mat["specular_strength"]
        spec_tint = tuple(int(255 + (base[i]-255)*mat["metallic"]) for i in range(3))
        emission = tuple(c*mat["emission_strength"] for c in hex_to_rgb(mat["emission_color"]))
        is_ground = obj.kind == "plane"
        # 平滑着色：预计算面法线与邻接，顶点法线按折痕角筛选
        face_n, adj = [], [[] for _ in local]
        for fi, f in enumerate(emesh.faces):
            tri = [verts[i] for i in f]
            face_n.append(vnorm(vcross(vsub(tri[1], tri[0]), vsub(tri[2], tri[0]))))
            for i in f: adj[i].append(fi)
        cos_limit = math.cos(math.radians(55.0))
        for fi, face in enumerate(emesh.faces):
            tri = [verts[i] for i in face]
            n = face_n[fi]
            center = vmul(vadd(vadd(tri[0], tri[1]), tri[2]), 1/3)
            flip = vdot(n, vsub(cam, center)) < 0
            pts = [project(p) for p in tri]
            if any(p is None for p in pts):
                continue
            vcols, uvs = [], []
            for vi in face:
                if obj.smooth:
                    acc = (0.0, 0.0, 0.0)
                    for fj in adj[vi]:
                        if vdot(face_n[fj], n) >= cos_limit:
                            acc = vadd(acc, face_n[fj])
                    vn = vnorm(acc) if vlen(acc) > 1e-9 else n
                else:
                    vn = n
                if flip: vn = vmul(vn, -1)
                vcols.append(shade(base, vn, verts[vi], spec_strength, spec_tint, emission))
                lv = local[vi]
                uvs.append((lv[0]*obj.texture_scale, (lv[1]+lv[2])*obj.texture_scale))
            _rasterize_shaded(pixels, zbuf, width, height, pts, vcols, uvs,
                              obj.texture, ground_mask, is_ground)
            if obj.wireframe:
                wire.append(pts)
            if scene.light.get("shadows") and shadow_dir and not is_ground and abs(shadow_dir[1]) > 1e-6:
                spts = []
                for p in tri:
                    t = -p[1]/shadow_dir[1]
                    sp = vadd(p, vmul(shadow_dir, t)) if t > 0 else p
                    spts.append(project(sp))
                if all(spts):
                    shadow_tris.append(spts)
    if shadow_tris:
        dummy_z = [1e18]*(width*height)
        buf = [(0,0,0)]*(width*height)
        for pts in shadow_tris:
            _rasterize(buf, dummy_z, width, height, pts, (1,1,1))
        for i in range(width*height):
            if ground_mask[i] and buf[i] == (1,1,1):
                r,g,b = pixels[i]
                pixels[i] = (int(r*0.45), int(g*0.45), int(b*0.45))
    for pts in wire:
        for a, b in ((0,1),(1,2),(2,0)):
            _draw_line(pixels, width, height, pts[a], pts[b], (240,240,240))
    return RenderResult(width, height, pixels)

def _rasterize_shaded(pixels, zbuf, width, height, pts, vcols, uvs, texture,
                      ground_mask=None, is_ground=False):
    """Gouraud 平滑着色 + 程序纹理逐像素调制（重心坐标增量计算提速）。"""
    (x0,y0,z0),(x1,y1,z1),(x2,y2,z2) = pts
    minx = max(0, int(math.floor(min(x0,x1,x2)))); maxx = min(width-1, int(math.ceil(max(x0,x1,x2))))
    miny = max(0, int(math.floor(min(y0,y1,y2)))); maxy = min(height-1, int(math.ceil(max(y0,y1,y2))))
    denom = (y1-y2)*(x0-x2) + (x2-x1)*(y0-y2)
    if abs(denom) < 1e-9:
        return
    # w0 = a0*x + b0*y + c0 ; w1 = a1*x + b1*y + c1
    a0, b0 = (y1-y2)/denom, (x2-x1)/denom
    c0 = (-(y1-y2)*x2 - (x2-x1)*y2)/denom
    a1, b1 = (y2-y0)/denom, (x0-x2)/denom
    c1 = (-(y2-y0)*x2 - (x0-x2)*y2)/denom
    has_tex = texture and texture != "none"
    dz0, dz1 = z0-z2, z1-z2
    dc = [(vcols[0][i]-vcols[2][i], vcols[1][i]-vcols[2][i], vcols[2][i]) for i in range(3)]
    du = (uvs[0][0]-uvs[2][0], uvs[1][0]-uvs[2][0], uvs[2][0])
    dv = (uvs[0][1]-uvs[2][1], uvs[1][1]-uvs[2][1], uvs[2][1])
    for y in range(miny, maxy+1):
        row = y*width
        w0 = a0*minx + b0*y + c0
        w1 = a1*minx + b1*y + c1
        for x in range(minx, maxx+1):
            w2 = 1 - w0 - w1
            if w0 >= -0.001 and w1 >= -0.001 and w2 >= -0.001:
                z = z2 + w0*dz0 + w1*dz1
                idx = row + x
                if z < zbuf[idx]:
                    f = texture_factor(texture, du[2]+w0*du[0]+w1*du[1],
                                       dv[2]+w0*dv[0]+w1*dv[1]) if has_tex else 1.0
                    zbuf[idx] = z
                    pixels[idx] = tuple(max(0, min(255, int(
                        (dc[i][2] + w0*dc[i][0] + w1*dc[i][1]) * f))) for i in range(3))
                    if ground_mask is not None:
                        ground_mask[idx] = is_ground
            w0 += a0; w1 += a1


def render_animation(scene, out_dir, width=480, height=360, frame_start=None, frame_end=None, step=1):
    import os
    os.makedirs(out_dir, exist_ok=True)
    fs = scene.frame_start if frame_start is None else frame_start
    fe = scene.frame_end if frame_end is None else frame_end
    paths = []
    for fr in range(fs, fe+1, step):
        p = os.path.join(out_dir, "frame_%04d.png" % fr)
        render(scene, width, height, fr).save_png(p)
        paths.append(p)
    return paths

# ---------- OBJ / STL ----------
def _export_objects(scene, collection=None):
    """导出对象筛选：有效可见（物体+集合）且（指定集合时）只含该集合成员。"""
    objs = [o for o in scene.objects if scene.object_effectively_visible(o)]
    if collection is not None:
        c = scene.get_collection(collection)
        if c is None:
            raise ValueError("没有这个集合：%s" % collection)
        objs = [o for o in objs if o.collection_id == c["id"]]
    return objs

def _material_name(obj):
    safe = re.sub(r"[^0-9A-Za-z_]+", "_", obj.name).strip("_") or "obj"
    return "mat_%d_%s" % (obj.id, safe)

def export_mtl(scene, path, collection=None):
    """写 MTL 材质库：经典 Phong 字段 + PBR 扩展 Pr(粗糙度)/Pm(金属度)。

    材质参数来自材质节点求值（effective_material），无节点时由旧颜色/高光推导。
    Blender/three.js 等读 Pr/Pm，老工具读 Kd/Ks/Ns，两边都不落空。"""
    lines = ["# 小狗三维 puppy-3d 材质库"]
    for obj in _export_objects(scene, collection):
        m = effective_material(obj)
        kd = [c/255.0 for c in hex_to_rgb(m["base_color"])]
        # 金属高光带基础色，非金属白色高光，按金属度混合
        ks = [(1.0 + (kd[i]-1.0)*m["metallic"]) * m["specular_strength"] for i in range(3)]
        ke = [c/255.0*m["emission_strength"] for c in hex_to_rgb(m["emission_color"])]
        ns = max(0.0, min(1000.0, (1.0-m["roughness"])**2 * 500.0))
        lines += ["newmtl %s" % _material_name(obj),
                  "Ka %.6f %.6f %.6f" % tuple(k*0.2 for k in kd),
                  "Kd %.6f %.6f %.6f" % tuple(kd),
                  "Ks %.6f %.6f %.6f" % tuple(ks),
                  "Ke %.6f %.6f %.6f" % tuple(ke),
                  "Ns %.3f" % ns,
                  "Ni %.3f" % m["ior"],
                  "d %.6f" % m["alpha"],
                  "illum 2",
                  "Pr %.6f" % m["roughness"],
                  "Pm %.6f" % m["metallic"], ""]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return path

def export_obj(scene, path, frame=1, collection=None, write_mtl=True):
    """导出 OBJ（修改器求值后几何 + 父子变换）；默认同目录写 .mtl 并引用。

    collection 指定时只导出该集合。返回 OBJ 路径（兼容旧调用）。"""
    objs = _export_objects(scene, collection)
    if not objs:
        raise ValueError("没有可导出的物体（都隐藏了，或集合为空）")
    mtl_name = os.path.splitext(os.path.basename(path))[0] + ".mtl"
    lines = ["# 小狗三维 puppy-3d 导出"]
    if write_mtl:
        export_mtl(scene, os.path.join(os.path.dirname(os.path.abspath(path)), mtl_name),
                   collection=collection)
        lines.append("mtllib %s" % mtl_name)
    offset = 1
    for obj in objs:
        lines.append("o %s" % obj.name)
        if write_mtl:
            lines.append("usemtl %s" % _material_name(obj))
        verts = scene_world_vertices(scene, obj, frame)
        for v in verts:
            lines.append("v %.6f %.6f %.6f" % v)
        for f in obj.evaluated_mesh().faces:
            lines.append("f %d %d %d" % tuple(i+offset for i in f))
        offset += len(verts)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines)+"\n")
    return path

def _parse_mtl(path):
    """读 MTL：{材质名: {Kd, Ks, Ke, Ns, d, Pr, Pm, Ni}}，读不到返回空。"""
    mats, cur = {}, None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                p = line.split()
                if not p:
                    continue
                if p[0] == "newmtl" and len(p) > 1:
                    cur = mats[p[1]] = {}
                elif cur is not None and p[0] in ("Kd", "Ks", "Ke", "Ka") and len(p) >= 4:
                    cur[p[0]] = tuple(float(x) for x in p[1:4])
                elif cur is not None and p[0] in ("Ns", "d", "Pr", "Pm", "Ni") and len(p) >= 2:
                    cur[p[0]] = float(p[1])
    except OSError:
        return {}
    return mats

def import_obj(path):
    verts, faces, name = [], [], "导入模型"
    mtllib, usemtl = None, None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "v" and len(parts) >= 4:
                verts.append(tuple(float(x) for x in parts[1:4]))
            elif parts[0] == "f" and len(parts) >= 4:
                idx = []
                for tok in parts[1:]:
                    i = int(tok.split("/")[0])
                    idx.append(i-1 if i > 0 else len(verts)+i)
                for k in range(1, len(idx)-1):
                    faces.append((idx[0], idx[k], idx[k+1]))
            elif parts[0] in ("o", "g") and len(parts) > 1 and name == "导入模型":
                name = parts[1]
            elif parts[0] == "mtllib" and len(parts) > 1:
                mtllib = parts[1]
            elif parts[0] == "usemtl" and len(parts) > 1 and usemtl is None:
                usemtl = parts[1]
    if not verts or not faces:
        raise ValueError("OBJ 里没有可用的顶点/面")
    obj = Object3D(name, "mesh", position=(0,0,0), mesh=Mesh(verts, faces), color="#b8c4d4")
    # 有配套 MTL 时把第一个材质读回来成材质节点（多材质合并为一个物体是已知简化）
    if mtllib:
        mats = _parse_mtl(os.path.join(os.path.dirname(os.path.abspath(path)), mtllib))
        m = mats.get(usemtl) or (next(iter(mats.values())) if mats else None)
        if m and "Kd" in m:
            base = rgb_to_hex(tuple(c*255 for c in m["Kd"]))
            rough = m.get("Pr", max(0.0, min(1.0, 1.0-math.sqrt(m.get("Ns", 100.0)/500.0))))
            obj.color = base
            obj.material_nodes = default_material_nodes(
                base_color=base, roughness=rough, metallic=m.get("Pm", 0.0),
                alpha=m.get("d", 1.0), ior=m.get("Ni", 1.45))
    return obj

def _scene_triangles(scene, frame=1, collection=None):
    for obj in _export_objects(scene, collection):
        verts = scene_world_vertices(scene, obj, frame)
        for f in obj.evaluated_mesh().faces:
            yield [verts[i] for i in f]

def export_stl(scene, path, frame=1, binary=True, collection=None):
    """导出 STL：binary=True 二进制（小），False ASCII（可读）；可只导出某集合。"""
    tris = list(_scene_triangles(scene, frame, collection))
    if not tris:
        raise ValueError("没有可导出的三角形（都隐藏了，或集合为空）")
    if binary:
        with open(path, "wb") as fh:
            fh.write(b"puppy-3d binary STL".ljust(80, b"\0"))
            fh.write(struct.pack("<I", len(tris)))
            for tri in tris:
                n = vnorm(vcross(vsub(tri[1], tri[0]), vsub(tri[2], tri[0])))
                fh.write(struct.pack("<12fH", *(n + tri[0] + tri[1] + tri[2]), 0))
    else:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("solid puppy3d\n")
            for tri in tris:
                n = vnorm(vcross(vsub(tri[1], tri[0]), vsub(tri[2], tri[0])))
                fh.write(" facet normal %g %g %g\n  outer loop\n" % n)
                for v in tri:
                    fh.write("   vertex %g %g %g\n" % v)
                fh.write("  endloop\n endfacet\n")
            fh.write("endsolid puppy3d\n")
    return path

def import_stl(path):
    with open(path, "rb") as fh:
        data = fh.read()
    verts, faces = [], []
    def add_tri(tri):
        base = len(verts)
        verts.extend(tri)
        faces.append((base, base+1, base+2))
    is_binary = len(data) >= 84 and 84 + struct.unpack("<I", data[80:84])[0]*50 == len(data)
    if is_binary:
        count = struct.unpack("<I", data[80:84])[0]
        off = 84
        for _ in range(count):
            vals = struct.unpack_from("<12fH", data, off); off += 50
            add_tri([vals[3:6], vals[6:9], vals[9:12]])
    else:
        tri = []
        for line in data.decode("utf-8", "replace").splitlines():
            p = line.split()
            if len(p) == 4 and p[0] == "vertex":
                tri.append(tuple(float(x) for x in p[1:4]))
                if len(tri) == 3:
                    add_tri(tri); tri = []
    if not faces:
        raise ValueError("STL 里没有三角形")
    return Object3D("导入模型", "mesh", position=(0,0,0), mesh=Mesh(verts, faces), color="#b8c4d4")

# ---------- glTF 2.0 / GLB（学 Blender/three.js/Tinkercad/Womp 的单文件交付）----------
# 导出：当前帧静态快照（修改器求值+父子/路径变换烘焙进顶点），每物体一个
# node/mesh/material，PBR metallic-roughness（颜色 sRGB->线性），法线随
# 平滑/平面着色写。诚实范围：不写动画通道/骨骼/图片纹理（我们也没有 UV
# 图片纹理），程序纹理不烘焙；导入读几何+节点变换+PBR 因子，贴图忽略。

def _srgb_to_linear(c):
    c = max(0.0, min(1.0, float(c)))
    return c/12.92 if c <= 0.04045 else ((c+0.055)/1.055)**2.4

def _linear_to_srgb(c):
    c = max(0.0, min(1.0, float(c)))
    return c*12.92 if c <= 0.0031308 else 1.055*c**(1/2.4)-0.055

def _hex_to_linear_rgb(h):
    return [_srgb_to_linear(c/255.0) for c in hex_to_rgb(h)]

def _f32(x):
    return struct.unpack("<f", struct.pack("<f", float(x)))[0]

def _build_gltf(scene, frame=1, collection=None):
    """组装 glTF dict + 二进制 buffer（GLB 与文本 .gltf 共用）。"""
    objs = _export_objects(scene, collection)
    if not objs:
        raise ValueError("没有可导出的物体（都隐藏了，或集合为空）")
    bin_data = bytearray()
    buffer_views, accessors, meshes, materials, nodes = [], [], [], [], []
    extensions_used = []

    def add_accessor(raw, comp_type, acc_type, count, target, minmax=None):
        while len(bin_data) % 4:
            bin_data.append(0)
        offset = len(bin_data)
        bin_data.extend(raw)
        buffer_views.append({"buffer": 0, "byteOffset": offset,
                             "byteLength": len(raw), "target": target})
        acc = {"bufferView": len(buffer_views)-1, "componentType": comp_type,
               "count": count, "type": acc_type}
        if minmax is not None:
            acc["min"], acc["max"] = minmax
        accessors.append(acc)
        return len(accessors)-1

    for obj in objs:
        world = scene_world_vertices(scene, obj, frame)
        faces = [tuple(f) for f in obj.evaluated_mesh().faces
                 if all(0 <= i < len(world) for i in f)]
        if not world or not faces:
            continue
        if obj.smooth:
            verts = world
            normals = vertex_normals(Mesh(world, faces))
            indices = [i for f in faces for i in f]
        else:  # 平面着色：每面拆顶点，法线=面法线（three.js/Blender 同理）
            verts, normals, indices = [], [], []
            for f in faces:
                tri = [world[i] for i in f]
                n = vnorm(vcross(vsub(tri[1], tri[0]), vsub(tri[2], tri[0])))
                base = len(verts)
                verts.extend(tri); normals.extend([n]*3)
                indices.extend([base, base+1, base+2])
        pos_raw = b"".join(struct.pack("<3f", *v) for v in verts)
        fverts = [tuple(_f32(c) for c in v) for v in verts]
        pos_acc = add_accessor(
            pos_raw, 5126, "VEC3", len(verts), 34962,
            minmax=([min(v[i] for v in fverts) for i in range(3)],
                    [max(v[i] for v in fverts) for i in range(3)]))
        nrm_acc = add_accessor(
            b"".join(struct.pack("<3f", *n) for n in normals),
            5126, "VEC3", len(normals), 34962)
        idx_acc = add_accessor(struct.pack("<%dI" % len(indices), *indices),
                               5125, "SCALAR", len(indices), 34963)
        m = effective_material(obj)
        pbr = {"baseColorFactor": _hex_to_linear_rgb(m["base_color"]) + [m["alpha"]],
               "metallicFactor": m["metallic"], "roughnessFactor": m["roughness"]}
        mat = {"name": _material_name(obj), "pbrMetallicRoughness": pbr}
        if m["alpha"] < 1.0:
            mat["alphaMode"] = "BLEND"
        if obj.kind == "plane":
            mat["doubleSided"] = True   # 地面/平面从背面也要看得见
        if m["emission_strength"] > 0:
            emis = _hex_to_linear_rgb(m["emission_color"])
            if m["emission_strength"] > 1.0:
                mat["emissiveFactor"] = emis
                mat["extensions"] = {"KHR_materials_emissive_strength":
                                     {"emissiveStrength": m["emission_strength"]}}
                if "KHR_materials_emissive_strength" not in extensions_used:
                    extensions_used.append("KHR_materials_emissive_strength")
            else:
                mat["emissiveFactor"] = [c*m["emission_strength"] for c in emis]
        materials.append(mat)
        meshes.append({"name": obj.name, "primitives": [{
            "attributes": {"POSITION": pos_acc, "NORMAL": nrm_acc},
            "indices": idx_acc, "material": len(materials)-1, "mode": 4}]})
        node = {"name": obj.name, "mesh": len(meshes)-1}
        coll_name = scene.collection_name_of(obj)
        if coll_name:
            node["extras"] = {"puppy_collection": coll_name}
        nodes.append(node)
    if not nodes:
        raise ValueError("没有可导出的几何（物体网格为空）")
    gltf = {"asset": {"version": "2.0", "generator": "puppy-3d " + VERSION},
            "scene": 0,
            "scenes": [{"name": "puppy-3d", "nodes": list(range(len(nodes)))}],
            "nodes": nodes, "meshes": meshes, "materials": materials,
            "accessors": accessors, "bufferViews": buffer_views,
            "buffers": [{"byteLength": len(bin_data)}]}
    if extensions_used:
        gltf["extensionsUsed"] = extensions_used
    return gltf, bytes(bin_data)

def export_glb(scene, path, frame=1, collection=None):
    """导出 GLB（glTF 2.0 二进制单文件，Blender/three.js/Babylon 可直接打开）。"""
    gltf, bin_data = _build_gltf(scene, frame, collection)
    json_raw = json.dumps(gltf, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8")
    json_raw += b" " * (-len(json_raw) % 4)          # JSON chunk 空格补齐
    bin_padded = bin_data + b"\x00" * (-len(bin_data) % 4)
    total = 12 + 8 + len(json_raw) + 8 + len(bin_padded)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, total))
        fh.write(struct.pack("<II", len(json_raw), 0x4E4F534A))   # JSON
        fh.write(json_raw)
        fh.write(struct.pack("<II", len(bin_padded), 0x004E4942))  # BIN\0
        fh.write(bin_padded)
    return path

def export_gltf(scene, path, frame=1, collection=None):
    """按扩展名导出：.glb 二进制单文件 / .gltf 文本 JSON（buffer 内嵌 base64）。"""
    if str(path).lower().endswith(".glb"):
        return export_glb(scene, path, frame, collection)
    gltf, bin_data = _build_gltf(scene, frame, collection)
    gltf["buffers"][0]["uri"] = ("data:application/octet-stream;base64,"
                                 + base64.b64encode(bin_data).decode("ascii"))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(gltf, fh, ensure_ascii=False, indent=1)
    return path

# ---- glTF 导入 ----
_GLTF_COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2),
              5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
_GLTF_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4,
               "MAT2": 4, "MAT3": 9, "MAT4": 16}

def _gltf_buffers(gltf, path, glb_bin):
    buffers = []
    base_dir = os.path.dirname(os.path.abspath(path))
    for i, buf in enumerate(gltf.get("buffers", [])):
        uri = buf.get("uri")
        if uri is None:
            if glb_bin is None:
                raise ValueError("glTF buffer %d 没有 uri 且不是 GLB 内嵌" % i)
            buffers.append(glb_bin)
        elif uri.startswith("data:"):
            head, _, payload = uri.partition(",")
            if ";base64" not in head:
                raise ValueError("glTF data URI 只支持 base64")
            try:
                buffers.append(base64.b64decode(payload, validate=True))
            except Exception:
                raise ValueError("glTF 内嵌 buffer base64 损坏")
        else:
            if "://" in uri:
                raise ValueError("不从网络下载 glTF 外部 buffer：%s" % uri)
            rel = urllib.parse.unquote(uri)
            full = os.path.normpath(os.path.join(base_dir, rel))
            if os.path.commonpath([full, base_dir]) != base_dir:
                raise ValueError("glTF 外部 buffer 路径越界：%s" % uri)
            with open(full, "rb") as fh:
                buffers.append(fh.read())
        want = buf.get("byteLength")
        if want is not None and len(buffers[-1]) < int(want):
            raise ValueError("glTF buffer %d 被截断（声明 %s 字节，实际 %d）"
                             % (i, want, len(buffers[-1])))
    return buffers

def _gltf_accessor(gltf, buffers, index):
    """读 accessor -> list[tuple]（SCALAR 为单元素 tuple），越界明确报错。"""
    try:
        acc = gltf["accessors"][index]
    except (KeyError, IndexError, TypeError):
        raise ValueError("glTF accessor %s 不存在" % index)
    if acc.get("sparse"):
        raise ValueError("暂不支持 glTF sparse accessor")
    comp = _GLTF_COMP.get(acc.get("componentType"))
    ncomp = _GLTF_NCOMP.get(acc.get("type"))
    if comp is None or ncomp is None:
        raise ValueError("glTF accessor 类型不支持：%s/%s"
                         % (acc.get("componentType"), acc.get("type")))
    fmt, size = comp
    count = int(acc.get("count", 0))
    if count < 0 or count > 20_000_000:
        raise ValueError("glTF accessor 数量异常：%d" % count)
    if "bufferView" not in acc:
        return [tuple([0]*ncomp) for _ in range(count)]
    try:
        view = gltf["bufferViews"][acc["bufferView"]]
        data = buffers[view.get("buffer", 0)]
    except (KeyError, IndexError, TypeError):
        raise ValueError("glTF bufferView 引用无效")
    stride = int(view.get("byteStride") or size*ncomp)
    start = int(view.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    if stride < size*ncomp or start < 0:
        raise ValueError("glTF accessor 步长/偏移异常")
    if count and start + stride*(count-1) + size*ncomp > len(data):
        raise ValueError("glTF accessor 数据越界（文件可能被截断）")
    normalized = bool(acc.get("normalized")) and fmt in "bBhH"
    out = []
    for k in range(count):
        vals = struct.unpack_from("<%d%s" % (ncomp, fmt), data, start+k*stride)
        if normalized:
            denom = {"b": 127, "B": 255, "h": 32767, "H": 65535}[fmt]
            vals = tuple(max(-1.0, v/denom) for v in vals)
        out.append(tuple(vals))
    return out

def _mat_mul(a, b):
    return [sum(a[r*4+k]*b[k*4+c] for k in range(4))
            for r in range(4) for c in range(4)]

def _mat_point(m, p):
    x, y, z = p
    w = m[12]*x + m[13]*y + m[14]*z + m[15]
    w = w if abs(w) > 1e-12 else 1.0
    return ((m[0]*x+m[1]*y+m[2]*z+m[3])/w,
            (m[4]*x+m[5]*y+m[6]*z+m[7])/w,
            (m[8]*x+m[9]*y+m[10]*z+m[11])/w)

def _node_matrix(node):
    if "matrix" in node:
        cm = [float(x) for x in node["matrix"]]
        if len(cm) != 16:
            raise ValueError("glTF node matrix 要 16 个数")
        return [cm[c*4+r] for r in range(4) for c in range(4)]  # 列主序->行主序
    t = [float(x) for x in node.get("translation", [0, 0, 0])]
    s = [float(x) for x in node.get("scale", [1, 1, 1])]
    x, y, z, w = [float(v) for v in node.get("rotation", [0, 0, 0, 1])]
    rot = [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w), 0,
           2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w), 0,
           2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y), 0,
           0, 0, 0, 1]
    scl = [s[0], 0, 0, 0, 0, s[1], 0, 0, 0, 0, s[2], 0, 0, 0, 0, 1]
    trn = [1, 0, 0, t[0], 0, 1, 0, t[1], 0, 0, 1, t[2], 0, 0, 0, 1]
    return _mat_mul(trn, _mat_mul(rot, scl))

def import_gltf(path):
    """导入 .glb/.gltf -> Scene：节点层级变换烘焙、PBR 因子转材质节点。

    读三角形/条带/扇形 primitive 与索引/非索引几何；图片贴图、骨骼蒙皮、
    动画通道忽略（诚实标注，几何与材质因子不丢）。"""
    with open(path, "rb") as fh:
        data = fh.read()
    glb_bin = None
    if data[:4] == b"glTF":
        if len(data) < 20:
            raise ValueError("GLB 文件被截断")
        magic, version, total = struct.unpack_from("<III", data, 0)
        if version != 2:
            raise ValueError("只支持 glTF 2.0 GLB（文件版本 %d）" % version)
        if total > len(data):
            raise ValueError("GLB 文件被截断（声明 %d 字节，实际 %d）"
                             % (total, len(data)))
        off, gltf = 12, None
        while off + 8 <= total:
            clen, ctype = struct.unpack_from("<II", data, off)
            off += 8
            if off + clen > total:
                raise ValueError("GLB chunk 被截断")
            chunk = data[off:off+clen]
            if ctype == 0x4E4F534A:
                gltf = json.loads(chunk.decode("utf-8"))
            elif ctype == 0x004E4942:
                glb_bin = chunk
            off += clen
        if gltf is None:
            raise ValueError("GLB 里没有 JSON chunk")
    else:
        try:
            gltf = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("不是有效的 GLB/glTF 文件")
    if str(gltf.get("asset", {}).get("version", "")) not in ("2.0", "2"):
        raise ValueError("只支持 glTF 2.0")
    buffers = _gltf_buffers(gltf, path, glb_bin)
    scene = Scene()
    nodes = gltf.get("nodes", [])
    scenes = gltf.get("scenes", [])
    roots = (scenes[gltf.get("scene", 0)].get("nodes", [])
             if scenes else list(range(len(nodes))))
    identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]

    def material_of(prim):
        mats = gltf.get("materials", [])
        if "material" not in prim or not (0 <= prim["material"] < len(mats)):
            return "#b8c4d4", None
        mat = mats[prim["material"]]
        pbr = mat.get("pbrMetallicRoughness", {})
        factor = pbr.get("baseColorFactor", [1, 1, 1, 1])
        base = rgb_to_hex(tuple(_linear_to_srgb(c)*255 for c in factor[:3]))
        emis = mat.get("emissiveFactor", [0, 0, 0])
        strength = float(mat.get("extensions", {})
                         .get("KHR_materials_emissive_strength", {})
                         .get("emissiveStrength", 1.0))
        emis_hex = rgb_to_hex(tuple(_linear_to_srgb(c)*255 for c in emis[:3]))
        has_emis = any(c > 0 for c in emis[:3])
        nodes_graph = default_material_nodes(
            base_color=base,
            roughness=_clamp01(pbr.get("roughnessFactor", 1.0)),
            metallic=_clamp01(pbr.get("metallicFactor", 1.0)),
            alpha=_clamp01(factor[3]) if len(factor) > 3 else 1.0,
            emission_color=emis_hex if has_emis else "#000000",
            emission_strength=strength if has_emis else 0.0)
        return base, nodes_graph

    def walk(node_idx, parent_mat, depth):
        if depth > 64 or not (0 <= node_idx < len(nodes)):
            raise ValueError("glTF 节点引用无效或层级太深")
        node = nodes[node_idx]
        mat = _mat_mul(parent_mat, _node_matrix(node))
        det = (mat[0]*(mat[5]*mat[10]-mat[6]*mat[9])
               - mat[1]*(mat[4]*mat[10]-mat[6]*mat[8])
               + mat[2]*(mat[4]*mat[9]-mat[5]*mat[8]))
        if "mesh" in node:
            meshes = gltf.get("meshes", [])
            if not (0 <= node["mesh"] < len(meshes)):
                raise ValueError("glTF mesh 引用无效")
            mesh_def = meshes[node["mesh"]]
            prims = mesh_def.get("primitives", [])
            for pi, prim in enumerate(prims):
                mode = prim.get("mode", 4)
                if mode not in (4, 5, 6):
                    continue   # 点/线 primitive 跳过
                attrs = prim.get("attributes", {})
                if "POSITION" not in attrs:
                    continue
                positions = _gltf_accessor(gltf, buffers, attrs["POSITION"])
                verts = [_mat_point(mat, p[:3]) for p in positions]
                if "indices" in prim:
                    idx = [int(v[0]) for v in
                           _gltf_accessor(gltf, buffers, prim["indices"])]
                else:
                    idx = list(range(len(verts)))
                if idx and (min(idx) < 0 or max(idx) >= len(verts)):
                    raise ValueError("glTF 索引越界")
                faces = []
                if mode == 4:
                    faces = [(idx[k], idx[k+1], idx[k+2])
                             for k in range(0, len(idx)-2, 3)]
                elif mode == 5:
                    for k in range(len(idx)-2):
                        faces.append((idx[k], idx[k+1], idx[k+2]) if k % 2 == 0
                                     else (idx[k+1], idx[k], idx[k+2]))
                else:
                    faces = [(idx[0], idx[k], idx[k+1])
                             for k in range(1, len(idx)-1)]
                if det < 0:   # 镜像变换翻绕向，保持朝外
                    faces = [(a, c, b) for a, b, c in faces]
                if not verts or not faces:
                    continue
                base_name = node.get("name") or mesh_def.get("name") or "导入模型"
                name = base_name if len(prims) == 1 else "%s_%d" % (base_name, pi+1)
                color, graph = material_of(prim)
                obj = Object3D(name, "mesh", position=(0, 0, 0),
                               mesh=Mesh(verts, faces), color=color)
                obj.material_nodes = graph
                scene.add(obj)
        for child in node.get("children", []):
            walk(child, mat, depth+1)

    for root in roots:
        walk(root, identity, 0)
    if not scene.objects:
        raise ValueError("glTF 里没有可用的三角形网格")
    return scene

# ---------- v1.1：抽各家优点 ----------
# Blender 一站式+关键帧曲线 / Maya 角色动画(父子层级+缓动曲线) / C4D MoGraph 克隆
# ZBrush 雕刻笔刷 / Houdini 程序化散布与噪声 / FreeCAD 参数化尺寸
# SketchUp 推拉挤出 / Tinkercad 新手模板拼搭

def apply_easing(t, easing="linear"):
    """Maya 式动画曲线缓动：linear/smooth/bounce/elastic。"""
    t = max(0.0, min(1.0, t))
    if easing == "smooth":
        return t*t*(3-2*t)
    if easing == "bounce":  # 落地弹跳
        if t < 1/2.75: return 7.5625*t*t
        if t < 2/2.75: t -= 1.5/2.75; return 7.5625*t*t+0.75
        if t < 2.5/2.75: t -= 2.25/2.75; return 7.5625*t*t+0.9375
        t -= 2.625/2.75; return 7.5625*t*t+0.984375
    if easing == "elastic":
        if t in (0.0, 1.0): return t
        return (2**(-10*t))*math.sin((t*10-0.75)*(2*math.pi/3))+1
    return t

# ---------- v1.3：曲线路径动画（Blender Follow Path 式）----------
# 控制点走 Catmull-Rom 样条（过每个控制点、切线连续），按弧长重参数化，
# 所以物体沿路径匀速（缓动另算），不会在控制点密处加速。
EASINGS = ("linear", "smooth", "bounce", "elastic")

def validate_path(path):
    """校验并规范化路径 dict；坏数据报错不静默。"""
    if not isinstance(path, dict):
        raise ValueError("路径要是 dict（points/frame_start/frame_end）")
    pts = []
    for pt in path.get("points", []):
        if len(pt) != 3:
            raise ValueError("路径控制点要 3 个数 (x,y,z)：%s" % (pt,))
        pts.append([float(x) for x in pt])
    closed = bool(path.get("closed", False))
    if len(pts) < (3 if closed else 2):
        raise ValueError("路径至少 %d 个控制点" % (3 if closed else 2))
    fs, fe = int(path.get("frame_start", 1)), int(path.get("frame_end", 60))
    if fe <= fs:
        raise ValueError("路径结束帧要大于起始帧")
    easing = path.get("easing", "linear")
    if easing not in EASINGS:
        raise ValueError("路径缓动只能 %s" % "/".join(EASINGS))
    return {"points": pts, "frame_start": fs, "frame_end": fe,
            "align": bool(path.get("align", True)), "easing": easing,
            "closed": closed}

def _catmull_rom(p0, p1, p2, p3, t):
    t2, t3 = t*t, t*t*t
    return tuple(0.5*((2*p1[i]) + (-p0[i]+p2[i])*t
                      + (2*p0[i]-5*p1[i]+4*p2[i]-p3[i])*t2
                      + (-p0[i]+3*p1[i]-3*p2[i]+p3[i])*t3) for i in range(3))

def _curve_samples(points, closed, per_segment=32):
    """样条采样点列（开放路径含两端点，闭合路径首尾相接不重复首点）。"""
    pts = [tuple(pt) for pt in points]
    n = len(pts)
    segs = n if closed else n - 1
    out = []
    for i in range(segs):
        p1, p2 = pts[i % n], pts[(i+1) % n]
        p0 = pts[(i-1) % n] if closed else (pts[0] if i == 0 else pts[i-1])
        p3 = pts[(i+2) % n] if closed else (pts[-1] if i == segs-1 else pts[i+2])
        for k in range(per_segment):
            out.append(_catmull_rom(p0, p1, p2, p3, k/per_segment))
    if not closed:
        out.append(pts[-1])
    return out

def curve_length(path):
    """路径弧长（采样折线长）。"""
    p = validate_path(path)
    samples = _curve_samples(p["points"], p["closed"])
    total = sum(vlen(vsub(b, a)) for a, b in zip(samples, samples[1:]))
    if p["closed"] and samples:
        total += vlen(vsub(samples[0], samples[-1]))
    return total

def curve_point_at(path, u):
    """弧长参数 u∈[0,1] 处的位置与切线方向（匀速走路径的关键）。"""
    p = validate_path(path)
    samples = _curve_samples(p["points"], p["closed"])
    if p["closed"]:
        samples = samples + [samples[0]]
    lengths = [0.0]
    for a, b in zip(samples, samples[1:]):
        lengths.append(lengths[-1] + vlen(vsub(b, a)))
    total = lengths[-1]
    if total < 1e-12:
        return samples[0], (0.0, 0.0, 1.0)
    target = max(0.0, min(1.0, float(u))) * total
    for i in range(len(samples)-1):
        if lengths[i] <= target <= lengths[i+1]:
            seg = lengths[i+1] - lengths[i]
            t = 0.0 if seg < 1e-12 else (target - lengths[i]) / seg
            point = tuple(samples[i][k] + (samples[i+1][k]-samples[i][k])*t
                          for k in range(3))
            return point, vsub(samples[i+1], samples[i])
    return samples[-1], vsub(samples[-1], samples[-2])

def set_path(obj, points, frame_start=1, frame_end=60, align=True,
             easing="linear", closed=False):
    """给物体设曲线路径（位置从此由路径决定，关键帧管缩放/滚转）。"""
    obj.path = validate_path({"points": points, "frame_start": frame_start,
                              "frame_end": frame_end, "align": align,
                              "easing": easing, "closed": closed})
    return obj.path

def clear_path(obj):
    obj.path = None

def path_summary(obj):
    if not obj.path:
        return "无路径"
    p = obj.path
    return ("路径 %d 控制点%s 帧%d-%d 缓动%s %s 弧长%.2f" % (
        len(p["points"]), "（闭合）" if p["closed"] else "",
        p["frame_start"], p["frame_end"], p["easing"],
        "朝向切线" if p["align"] else "不朝向", curve_length(p)))

PARAM_SPECS = {  # FreeCAD 式参数化：名称 -> (默认值, 最小, 最大, 中文名)
    "cube": {"size": (1.0, 0.05, 20.0, "边长")},
    "sphere": {"radius": (0.6, 0.05, 10.0, "半径"), "segments": (20, 6, 64, "经线数"), "rings": (14, 4, 48, "纬线数")},
    "cylinder": {"radius": (0.45, 0.05, 10.0, "半径"), "height": (1.2, 0.05, 20.0, "高度"), "segments": (20, 6, 64, "边数")},
    "cone": {"radius": (0.55, 0.05, 10.0, "底半径"), "height": (1.2, 0.05, 20.0, "高度"), "segments": (20, 6, 64, "边数")},
    "torus": {"radius": (0.55, 0.05, 10.0, "主半径"), "tube": (0.2, 0.02, 5.0, "管半径")},
    "plane": {"size": (6.0, 0.5, 100.0, "边长")},
}

def set_param(obj, name, value):
    """改参数即重建网格（参数化精确尺寸）；越界夹取，未知参数报错。"""
    spec = PARAM_SPECS.get(obj.kind, {})
    if name not in spec:
        raise ValueError("%s 没有参数 %s（可用：%s）" % (obj.kind, name, ", ".join(spec) or "无"))
    _d, lo, hi, _label = spec[name]
    v = max(lo, min(hi, float(value)))
    if name in ("segments", "rings"):
        v = int(round(v))
    obj.params = dict(obj.params); obj.params[name] = v
    obj._mesh = None
    return v

def dimensions(obj):
    """世界包围盒尺寸 (宽,高,深)，含缩放不含旋转（精确读数用，按修改器求值后）。"""
    vs = obj.evaluated_mesh().vertices
    if not vs: return (0.0, 0.0, 0.0)
    return tuple((max(v[i] for v in vs)-min(v[i] for v in vs))*abs(obj.scale[i]) for i in range(3))

def clone_object(obj, name=None):
    d = copy.deepcopy(obj.to_dict()); d.pop("id", None)
    c = Object3D.from_dict(d)
    if name: c.name = name
    return c

def clone_array(scene, obj, mode="linear", count=5, spacing=1.2, rows=3, cols=3,
                radius=2.0, scale_step=1.0, rotate_step=0.0):
    """C4D MoGraph 克隆：linear 直线 / grid 网格 / radial 环绕；scale/rotate_step 是效果器式渐变。"""
    made = []
    total = rows*cols if mode == "grid" else int(count)
    if total < 1 or total > 500:
        raise ValueError("克隆数量要在 1~500")
    for i in range(total):
        c = clone_object(obj, "%s 克隆%d" % (obj.name, i+1))
        c.keyframes = []
        if mode == "linear":
            c.position = [obj.position[0]+spacing*i, obj.position[1], obj.position[2]]
        elif mode == "grid":
            r, col = divmod(i, cols)
            c.position = [obj.position[0]+spacing*(col-(cols-1)/2), obj.position[1],
                          obj.position[2]+spacing*(r-(rows-1)/2)]
        elif mode == "radial":
            a = 2*math.pi*i/total
            c.position = [obj.position[0]+radius*math.cos(a), obj.position[1],
                          obj.position[2]+radius*math.sin(a)]
            c.rotation = [obj.rotation[0], obj.rotation[1]-math.degrees(a), obj.rotation[2]]
        else:
            raise ValueError("克隆模式只能 linear/grid/radial")
        f = scale_step ** i
        c.scale = [s*f for s in obj.scale]
        if rotate_step and mode != "radial":
            c.rotation = [obj.rotation[0], obj.rotation[1]+rotate_step*i, obj.rotation[2]]
        scene.add(c); made.append(c)
    return made

def scatter(scene, kind="cone", count=30, area=8.0, seed=7, color="#57b368", y=0.6):
    """Houdini 程序化散布：同种子同结果，可复现可调参。"""
    rng = random.Random(seed)
    made = []
    for i in range(int(count)):
        o = Object3D("散布%d" % (i+1), kind,
                     position=(rng.uniform(-area/2, area/2), y, rng.uniform(-area/2, area/2)),
                     rotation=(0, rng.uniform(0, 360), 0),
                     scale=[rng.uniform(0.6, 1.6)]*3, color=color)
        scene.add(o); made.append(o)
    return made

def noise_displace(obj, amount=0.08, seed=3):
    """Houdini/ZBrush 式噪声置换：沿顶点法线方向按伪噪声推拉表面。"""
    mesh = obj.mesh
    normals = vertex_normals(mesh)
    verts = []
    for i, v in enumerate(mesh.vertices):
        n = math.sin(v[0]*5.1+seed)*math.cos(v[1]*4.3-seed)*math.sin(v[2]*6.7+seed*2)
        verts.append(vadd(v, vmul(normals[i], amount*n)))
    obj.kind, obj._mesh = "mesh", Mesh(verts, mesh.faces)
    return obj

def sculpt(obj, center=(0, 0, 0), radius=0.6, strength=0.15, mode="inflate"):
    """ZBrush 雕刻笔刷基础：inflate 膨胀 / smooth 平滑 / pinch 收缩，带衰减。"""
    if mode not in ("inflate", "smooth", "pinch"):
        raise ValueError("笔刷只能 inflate/smooth/pinch")
    mesh = obj.mesh
    normals = vertex_normals(mesh)
    verts = list(mesh.vertices)
    for i, v in enumerate(verts):
        d = vlen(vsub(v, center))
        if d >= radius: continue
        fall = (1-(d/radius)**2)**2
        if mode == "inflate":
            verts[i] = vadd(v, vmul(normals[i], strength*fall))
        elif mode == "pinch":
            verts[i] = vadd(v, vmul(vsub(center, v), strength*fall))
        else:  # smooth：向邻居平均靠拢
            nb = [mesh.vertices[j] for f in mesh.faces if i in f for j in f if j != i]
            if nb:
                avg = tuple(sum(p[k] for p in nb)/len(nb) for k in range(3))
                verts[i] = vadd(v, vmul(vsub(avg, v), min(1.0, strength*fall)))
    obj.kind, obj._mesh = "mesh", Mesh(verts, mesh.faces)
    return obj

def extrude_profile(points, depth=1.0):
    """SketchUp 推拉：2D 轮廓 [(x,z),...] 沿 Y 挤出成棱柱网格。"""
    if len(points) < 3:
        raise ValueError("轮廓至少 3 个点")
    n = len(points)
    verts = [(x, 0.0, z) for x, z in points] + [(x, depth, z) for x, z in points]
    faces = []
    for i in range(1, n-1):
        faces.append((0, i+1, i))                # 底
        faces.append((n, n+i, n+i+1))            # 顶
    for i in range(n):
        j = (i+1) % n
        faces += [(i, j, n+j), (i, n+j, n+i)]    # 侧壁
    # v1.3：按轮廓在 XZ 平面的有符号面积统一绕向朝外（两种画法都得到正体积）
    area2 = sum(points[i][0]*points[(i+1) % n][1]
                - points[(i+1) % n][0]*points[i][1] for i in range(n))
    if area2 > 0:
        faces = [(a, c, b) for a, b, c in faces]
    return Mesh(verts, faces)

def push_pull(obj, face_index=0, distance=0.5):
    """SketchUp 推拉面：选中面沿法线推/拉，自动补侧壁与新顶面。"""
    mesh = obj.mesh
    if not (0 <= face_index < len(mesh.faces)):
        raise ValueError("面编号超出范围")
    face = mesh.faces[face_index]
    tri = [mesh.vertices[i] for i in face]
    normal = vnorm(vcross(vsub(tri[1], tri[0]), vsub(tri[2], tri[0])))
    centroid = tuple(sum(v[i] for v in mesh.vertices)/len(mesh.vertices) for i in range(3))
    center = vmul(vadd(vadd(tri[0], tri[1]), tri[2]), 1/3)
    if vdot(normal, vsub(center, centroid)) < 0:
        normal = vmul(normal, -1)  # 朝外推，不受面绕向影响
    verts = list(mesh.vertices)
    cap = []
    for i in face:
        cap.append(len(verts))
        verts.append(vadd(mesh.vertices[i], vmul(normal, distance)))
    faces = [f for k, f in enumerate(mesh.faces) if k != face_index]
    faces.append(tuple(cap))
    for a in range(3):
        b = (a+1) % 3
        faces += [(face[a], face[b], cap[b]), (face[a], cap[b], cap[a])]
    obj.kind, obj._mesh = "mesh", Mesh(verts, faces)
    return obj

def vertex_normals(mesh, crease_deg=55.0):
    """平滑着色顶点法线：只平均夹角小于折痕角的面，立方体棱角不糊。"""
    face_n = []
    for f in mesh.faces:
        tri = [mesh.vertices[i] for i in f]
        raw = vcross(vsub(tri[1], tri[0]), vsub(tri[2], tri[0]))
        face_n.append(raw)  # 面积加权，退化面（球极点）权重自动≈0
    adj = [[] for _ in mesh.vertices]
    for fi, f in enumerate(mesh.faces):
        for i in f: adj[i].append(fi)
    cos_limit = math.cos(math.radians(crease_deg))
    out = []
    for i in range(len(mesh.vertices)):
        # 以第一个相邻面为基准筛选（渲染时还会按面再筛，这里给雕刻/置换用全平均）
        acc = (0.0, 0.0, 0.0)
        for fi in adj[i]:
            acc = vadd(acc, face_n[fi])
        if vlen(acc) <= 1e-9:  # 极点等退化处：用离开质心方向
            c = tuple(sum(v[k] for v in mesh.vertices)/len(mesh.vertices)
                      for k in range(3))
            acc = vsub(mesh.vertices[i], c)
        # v1.3 起图元绕向朝外，法线直接按面绕向（导入网格绕向如何就如何）
        out.append(vnorm(acc) if vlen(acc) > 1e-9 else (0.0, 1.0, 0.0))
    return out

TEXTURES = ("none", "checker", "stripes", "dots", "gradient")
def texture_factor(texture, u, v):
    """程序纹理（无外部图片）：返回 0.55~1.15 亮度系数。u/v 为局部坐标*scale。"""
    if texture == "checker":
        return 1.12 if (int(math.floor(u))+int(math.floor(v))) % 2 == 0 else 0.55
    if texture == "stripes":
        return 1.1 if math.sin(u*math.pi) > 0 else 0.6
    if texture == "dots":
        du, dv = u-math.floor(u)-0.5, v-math.floor(v)-0.5
        return 0.55 if du*du+dv*dv < 0.08 else 1.1
    if texture == "gradient":
        return 0.6+0.55*(0.5+0.5*math.sin(v*math.pi))
    return 1.0

def template_scene(name):
    """Tinkercad 新手模板：开箱可改的拼搭场景。"""
    s = Scene()
    s.add(Object3D("地面", "plane", position=(0, 0, 0), color="#3a414d", specular=0.05))
    if name == "house":
        s.add(Object3D("墙体", "cube", position=(0, 0.75, 0), scale=(2.4, 1.5, 2.0), color="#e8dcc3"))
        roof = s.add(Object3D("屋顶", "cone", position=(0, 2.1, 0), scale=(1.9, 1.2, 1.6),
                              rotation=(0, 45, 0), color="#b84a39", params={"segments": 4}))
        s.add(Object3D("门", "cube", position=(0, 0.55, 1.02), scale=(0.5, 1.1, 0.06), color="#7a4a21"))
        for x in (-0.7, 0.7):
            s.add(Object3D("窗", "cube", position=(x, 0.95, 1.02), scale=(0.45, 0.45, 0.06),
                           color="#9fd4e8", specular=0.8))
        s.add(Object3D("烟囱", "cylinder", position=(0.65, 2.0, -0.35), scale=(0.5, 0.8, 0.5), color="#8a8a8a"))
    elif name == "robot":
        body = s.add(Object3D("身体", "cube", position=(0, 1.0, 0), scale=(1.0, 1.2, 0.6), color="#7aa2c9"))
        head = s.add(Object3D("头", "cube", position=(0, 2.05, 0), scale=(0.8, 0.7, 0.7),
                              color="#b8c4d4", parent_id=body.id))
        for x in (-0.2, 0.2):
            s.add(Object3D("眼睛", "sphere", position=(x, 2.15, 0.36), scale=(0.35, 0.35, 0.35),
                           color="#222222", specular=0.9, parent_id=head.id))
        for x in (-0.75, 0.75):
            s.add(Object3D("手臂", "cylinder", position=(x, 1.0, 0), scale=(0.6, 1.0, 0.6),
                           color="#5b7fa6", parent_id=body.id))
        for x in (-0.3, 0.3):
            s.add(Object3D("腿", "cylinder", position=(x, 0.25, 0), scale=(0.7, 0.5, 0.7), color="#5b7fa6"))
        body.keyframes = [
            {"frame": 1, "position": [0, 1.0, 0], "rotation": [0, -20, 0], "scale": [1, 1.2, 0.6], "easing": "linear"},
            {"frame": 30, "position": [0, 1.25, 0], "rotation": [0, 20, 0], "scale": [1, 1.2, 0.6], "easing": "bounce"},
            {"frame": 60, "position": [0, 1.0, 0], "rotation": [0, -20, 0], "scale": [1, 1.2, 0.6], "easing": "smooth"}]
    elif name == "tree":
        s.add(Object3D("树干", "cylinder", position=(0, 0.7, 0), scale=(0.7, 1.4, 0.7), color="#7a4a21"))
        for i, (y, sc) in enumerate([(1.7, 1.6), (2.4, 1.2), (3.0, 0.8)]):
            s.add(Object3D("树冠%d" % i, "cone", position=(0, y, 0), scale=(sc, 1.4, sc), color="#3f8f4f"))
        scatter(s, "cone", count=8, area=9, seed=11, y=0.5)
    elif name == "rocket":
        s.add(Object3D("箭体", "cylinder", position=(0, 1.3, 0), scale=(1.0, 2.2, 1.0), color="#e8e8e8", specular=0.6))
        s.add(Object3D("箭头", "cone", position=(0, 3.0, 0), scale=(1.0, 1.2, 1.0), color="#d94f3d"))
        for a in (0, 120, 240):
            x, z = 0.55*math.cos(math.radians(a)), 0.55*math.sin(math.radians(a))
            s.add(Object3D("尾翼", "cube", position=(x, 0.45, z), rotation=(0, -a, 0),
                           scale=(0.08, 0.9, 0.55), color="#d94f3d"))
        s.add(Object3D("舷窗", "sphere", position=(0, 1.9, 0.42), scale=(0.45, 0.45, 0.45),
                       color="#9fd4e8", specular=0.9))
    elif name == "car":
        s.add(Object3D("车身", "cube", position=(0, 0.55, 0), scale=(2.4, 0.55, 1.1), color="#d94f3d", specular=0.7))
        s.add(Object3D("车舱", "cube", position=(-0.1, 1.05, 0), scale=(1.2, 0.5, 1.0), color="#9fd4e8", specular=0.8))
        for x in (-0.8, 0.8):
            for z in (-0.58, 0.58):
                s.add(Object3D("车轮", "cylinder", position=(x, 0.32, z), rotation=(90, 0, 0),
                               scale=(0.65, 0.25, 0.65), color="#222222"))
    else:
        raise ValueError("模板只有 house/robot/tree/rocket/car")
    return s

TEMPLATES = {"house": "小房子", "robot": "机器人", "tree": "松树林", "rocket": "火箭", "car": "小汽车"}

# ---------- v1.2：Blender 式修改器 / 材质节点 / 集合 ----------
# 修改器非破坏性：原始网格不动，求值时按栈顺序（上→下）依次作用；
# 顺序影响结果（先镜像后细分 ≠ 先细分后镜像），和 Blender 一致。
# 诚实范围：阵列=等距直线复制（无曲线/对象偏移）；镜像=过原点的轴平面
# （无镜像物体/裁剪/合并缝）；细分=Loop 三角细分（我们的网格是三角面，
# 不是 Catmull-Clark 四边面细分，无折痕/锐边权重）；无布尔/倒角。
# v1.3 实体化：简单模式（顶点法线偏移+边界侧壁），无复杂模式/顶点组/材质偏移。

MODIFIER_TYPES = {
    "array": "阵列",
    "mirror": "镜像",
    "subdiv": "细分",
    "solidify": "实体化",
}
_MAX_EVAL_FACES = 600000   # 求值面数上限，防阵列×细分把内存/渲染拖死

def _check_face_budget(mesh, what):
    if len(mesh.faces) > _MAX_EVAL_FACES:
        raise ValueError("%s 后面数 %d 超过上限 %d，请减小数量/级别"
                         % (what, len(mesh.faces), _MAX_EVAL_FACES))
    return mesh

def modifier_array(mesh, count=3, offset=(1.2, 0.0, 0.0)):
    """阵列：沿 offset 向量等距复制 count 份（含原始一份，Blender 语义）。

    offset 的方向即阵列方向、长度即间距，如 (0,1.5,0) 是向上排楼梯式。"""
    count = int(count)
    if not 1 <= count <= 200:
        raise ValueError("阵列数量要在 1~200")
    off = tuple(float(x) for x in offset)
    if len(off) != 3:
        raise ValueError("阵列偏移要 3 个数 (x,y,z)")
    if count == 1:
        return Mesh(list(mesh.vertices), list(mesh.faces))
    verts, faces = [], []
    nv = len(mesh.vertices)
    for i in range(count):
        d = vmul(off, i)
        verts += [vadd(v, d) for v in mesh.vertices]
        faces += [tuple(j + i*nv for j in f) for f in mesh.faces]
    return _check_face_budget(Mesh(verts, faces), "阵列")

def modifier_mirror(mesh, axis="x", keep_original=True):
    """镜像：过原点、垂直于 axis 的平面镜像复制（面绕向翻转保法线朝外）。

    keep_original=False 时只留镜像那份（纯翻转）。不做接缝合并/裁剪：
    原始网格跨过镜像面时会重叠，和 Blender 关掉 Merge/Clipping 时一样。"""
    if axis not in ("x", "y", "z"):
        raise ValueError("镜像轴只能 x/y/z")
    ai = "xyz".index(axis)
    def flip(v):
        w = list(v); w[ai] = -w[ai]; return tuple(w)
    mverts = [flip(v) for v in mesh.vertices]
    mfaces = [(a, c, b) for a, b, c in mesh.faces]   # 镜像翻转绕向
    if not keep_original:
        return Mesh(mverts, mfaces)
    nv = len(mesh.vertices)
    return _check_face_budget(
        Mesh(list(mesh.vertices) + mverts,
             list(mesh.faces) + [tuple(j+nv for j in f) for f in mfaces]), "镜像")

def _loop_subdivide_once(mesh, smooth=True):
    """Loop 细分一步：每三角面 1→4。

    smooth=True 用 Loop 掩码（边点 3/8 端点+1/8 对顶点，旧点按价数 β 收缩，
    边界边点取中点、边界旧点 3/4+1/8+1/8），表面变圆滑但体积略缩；
    smooth=False 只取中点线性细分，形状不变只加密。"""
    verts, faces = mesh.vertices, mesh.faces
    edge_faces, edge_opp = {}, {}
    for fi, (a, b, c) in enumerate(faces):
        for e, opp in (((a, b), c), ((b, c), a), ((c, a), b)):
            key = (min(e), max(e))
            edge_faces.setdefault(key, []).append(fi)
            edge_opp.setdefault(key, []).append(opp)
    edge_point = {}
    new_verts = list(verts)
    for (a, b), opps in edge_opp.items():
        if smooth and len(opps) == 2:      # 内部边：Loop 边掩码
            p = tuple(0.375*(verts[a][i]+verts[b][i])
                      + 0.125*(verts[opps[0]][i]+verts[opps[1]][i]) for i in range(3))
        else:                               # 边界/非流形边或线性模式：中点
            p = tuple(0.5*(verts[a][i]+verts[b][i]) for i in range(3))
        edge_point[(a, b)] = len(new_verts)
        new_verts.append(p)
    if smooth:
        neighbors = [set() for _ in verts]
        boundary_nb = [set() for _ in verts]
        for (a, b), fis in edge_faces.items():
            neighbors[a].add(b); neighbors[b].add(a)
            if len(fis) == 1:
                boundary_nb[a].add(b); boundary_nb[b].add(a)
        for i, v in enumerate(verts):
            if len(boundary_nb[i]) == 2:    # 边界旧点掩码
                n1, n2 = sorted(boundary_nb[i])
                new_verts[i] = tuple(0.75*v[k] + 0.125*(verts[n1][k]+verts[n2][k])
                                     for k in range(3))
            elif neighbors[i]:              # 内部旧点：β 掩码
                n = len(neighbors[i])
                beta = 3.0/16.0 if n == 3 else 3.0/(8.0*n)
                new_verts[i] = tuple(
                    (1-n*beta)*v[k] + beta*sum(verts[j][k] for j in neighbors[i])
                    for k in range(3))
    def ep(a, b):
        return edge_point[(min(a, b), max(a, b))]
    new_faces = []
    for a, b, c in faces:
        ab, bc, ca = ep(a, b), ep(b, c), ep(c, a)
        new_faces += [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]
    return Mesh(new_verts, new_faces)

def modifier_subdiv(mesh, levels=1, smooth=True):
    """细分：levels 级 Loop 细分，每级面数 ×4（级别 0~3，防爆炸）。"""
    levels = int(levels)
    if not 0 <= levels <= 3:
        raise ValueError("细分级别要在 0~3（每级面数×4）")
    out = Mesh(list(mesh.vertices), list(mesh.faces))
    for _ in range(levels):
        out = _check_face_budget(_loop_subdivide_once(out, smooth), "细分")
    return out

def modifier_solidify(mesh, thickness=0.1, offset=0.0, rim=True,
                      even_thickness=True):
    """实体化（Solidify，简单模式）：给表面加真实厚度，成闭合壳体。

    thickness>0 为壁厚；offset∈[-1,1] 定壳体相对原表面的位置：
    -1 壳全在内侧（原表面=外表面）、0 居中、+1 全在外侧（原表面=内表面），
    方向由面绕向的法线决定。外壳沿原绕向、内壳反绕向，边界边（只被一个
    面用）补侧壁 rim，闭合网格无边界则只生成内外两层壳。
    even_thickness 按顶点法线与面法线夹角放大偏移，锐角处壁厚不缩水
    （立方体角点偏移放大 √3 倍，壁面距离恰为 thickness）；关掉则纯沿
    顶点法线走 thickness。非流形边（>2 面共用）不补侧壁。"""
    thickness = float(thickness)
    if not 0 < thickness <= 5.0:
        raise ValueError("实体化厚度要在 (0, 5]（用 offset 定内外侧）")
    offset = float(offset)
    if not -1.0 <= offset <= 1.0:
        raise ValueError("实体化 offset 要在 -1~1")
    if not mesh.vertices or not mesh.faces:
        raise ValueError("实体化需要有面的网格")
    # 面积加权顶点法线 + 每顶点与相邻面法线的平均夹角余弦（均厚补偿）
    acc = [(0.0, 0.0, 0.0)] * len(mesh.vertices)
    face_unit = []
    for a, b, c in mesh.faces:
        raw = vcross(vsub(mesh.vertices[b], mesh.vertices[a]),
                     vsub(mesh.vertices[c], mesh.vertices[a]))
        face_unit.append(vnorm(raw))
        for i in (a, b, c):
            acc[i] = vadd(acc[i], raw)
    normals = [vnorm(a) if vlen(a) > 1e-12 else (0.0, 1.0, 0.0) for a in acc]
    # 每顶点偏移向量：实际位移 = 距离 × offset_vec。
    # 均厚且相邻面 ≤3 个不同平面（立方体角/楔边）时解最小二乘
    # n_f·x = 1，使到每个相邻面的垂直距离都恰为厚度；平滑曲面用
    # 法线×夹角补偿（封顶 1.5，防球极点这类退化处冒尖）。
    offset_vec = list(normals)
    if even_thickness:
        adj_faces = [[] for _ in mesh.vertices]
        for fi, f in enumerate(mesh.faces):
            for i in f:
                adj_faces[i].append(fi)
        for i, fis in enumerate(adj_faces):
            planes = []
            for fi in fis:
                n = face_unit[fi]
                if vlen(n) > 1e-9 and all(vdot(n, q) < 0.999 for q in planes):
                    planes.append(n)
            solved = None
            if 1 <= len(planes) <= 3:
                # 正规方程 (A^T A) x = A^T 1，3x3 高斯消元
                ata = [[sum(n[r]*n[c] for n in planes) for c in range(3)]
                       for r in range(3)]
                atb = [sum(n[r] for n in planes) for r in range(3)]
                aug = [ata[r] + [atb[r]] for r in range(3)]
                ok = True
                for col in range(3):
                    piv = max(range(col, 3), key=lambda r: abs(aug[r][col]))
                    if abs(aug[piv][col]) < 1e-9:
                        ok = False; break
                    aug[col], aug[piv] = aug[piv], aug[col]
                    for r in range(3):
                        if r != col:
                            f = aug[r][col] / aug[col][col]
                            aug[r] = [aug[r][k] - f*aug[col][k] for k in range(4)]
                if ok:
                    solved = tuple(aug[r][3] / aug[r][r] for r in range(3))
            if solved is not None and vlen(solved) <= 3.0:
                offset_vec[i] = solved
            elif fis:
                dots = [abs(vdot(normals[i], face_unit[fi])) for fi in fis
                        if vlen(face_unit[fi]) > 1e-9]
                if dots:
                    avg = sum(dots) / len(dots)
                    factor = max(1.0, min(1.5, 1.0/avg)) if avg > 1e-6 else 1.5
                    offset_vec[i] = vmul(normals[i], factor)
    outer_d = thickness * (1.0 + offset) / 2.0
    inner_d = -thickness * (1.0 - offset) / 2.0
    outer = [vadd(v, vmul(offset_vec[i], outer_d))
             for i, v in enumerate(mesh.vertices)]
    inner = [vadd(v, vmul(offset_vec[i], inner_d))
             for i, v in enumerate(mesh.vertices)]
    nv = len(mesh.vertices)
    faces = list(mesh.faces)
    faces += [(a+nv, c+nv, b+nv) for a, b, c in mesh.faces]   # 内壳反绕向
    if rim:
        edge_count, directed = {}, []
        for a, b, c in mesh.faces:
            for e in ((a, b), (b, c), (c, a)):
                edge_count[(min(e), max(e))] = edge_count.get((min(e), max(e)), 0) + 1
                directed.append(e)
        for a, b in directed:
            if edge_count[(min(a, b), max(a, b))] == 1:       # 边界边补侧壁
                faces += [(a, b+nv, b), (a, a+nv, b+nv)]
    return _check_face_budget(Mesh(outer + inner, faces), "实体化")

def _validate_modifier(mod):
    t = mod.get("type")
    if t not in MODIFIER_TYPES:
        raise ValueError("修改器类型只能 %s" % "/".join(MODIFIER_TYPES))
    m = {"type": t, "name": mod.get("name") or MODIFIER_TYPES[t],
         "enabled": bool(mod.get("enabled", True))}
    if t == "array":
        count = int(mod.get("count", 3))
        if not 1 <= count <= 200:
            raise ValueError("阵列数量要在 1~200")
        offset = [float(x) for x in mod.get("offset", (1.2, 0, 0))]
        if len(offset) != 3:
            raise ValueError("阵列偏移要 3 个数 (x,y,z)")
        m.update(count=count, offset=offset)
    elif t == "mirror":
        axis = str(mod.get("axis", "x")).lower()
        if axis not in ("x", "y", "z"):
            raise ValueError("镜像轴只能 x/y/z")
        m.update(axis=axis, keep_original=bool(mod.get("keep_original", True)))
    elif t == "subdiv":
        levels = int(mod.get("levels", 1))
        if not 0 <= levels <= 3:
            raise ValueError("细分级别要在 0~3")
        m.update(levels=levels, smooth=bool(mod.get("smooth", True)))
    else:   # solidify
        thickness = float(mod.get("thickness", 0.1))
        if not 0 < thickness <= 5.0:
            raise ValueError("实体化厚度要在 (0, 5]")
        off = float(mod.get("offset", 0.0))
        if not -1.0 <= off <= 1.0:
            raise ValueError("实体化 offset 要在 -1~1")
        m.update(thickness=thickness, offset=off,
                 rim=bool(mod.get("rim", True)),
                 even_thickness=bool(mod.get("even_thickness", True)))
    return m

def add_modifier(obj, mod_type, name=None, **params):
    """往修改器栈底部加一个（最后应用，和 Blender 一致）。返回该修改器 dict。"""
    mod = _validate_modifier(dict(params, type=mod_type, name=name))
    # 同名自动加序号（Blender 同物体修改器名唯一）
    names = {m["name"] for m in obj.modifiers}
    if mod["name"] in names:
        i = 2
        while "%s.%03d" % (mod["name"], i) in names:
            i += 1
        mod["name"] = "%s.%03d" % (mod["name"], i)
    obj.modifiers.append(mod)
    obj.invalidate_evaluated()
    return mod

def _modifier_at(obj, index_or_name):
    if isinstance(index_or_name, int) or str(index_or_name).isdigit():
        i = int(index_or_name)
        if not 0 <= i < len(obj.modifiers):
            raise ValueError("修改器编号超出范围（共 %d 个）" % len(obj.modifiers))
        return i
    for i, m in enumerate(obj.modifiers):
        if m["name"] == index_or_name:
            return i
    raise ValueError("没有这个修改器：%s" % index_or_name)

def remove_modifier(obj, index_or_name):
    i = _modifier_at(obj, index_or_name)
    mod = obj.modifiers.pop(i)
    obj.invalidate_evaluated()
    return mod

def set_modifier_enabled(obj, index_or_name, enabled):
    i = _modifier_at(obj, index_or_name)
    obj.modifiers[i]["enabled"] = bool(enabled)
    obj.invalidate_evaluated()
    return obj.modifiers[i]

def move_modifier(obj, index_or_name, delta):
    """栈内上移/下移（delta=-1 上移先应用，+1 下移后应用），越界夹取。"""
    i = _modifier_at(obj, index_or_name)
    j = max(0, min(len(obj.modifiers)-1, i+int(delta)))
    mod = obj.modifiers.pop(i)
    obj.modifiers.insert(j, mod)
    obj.invalidate_evaluated()
    return j

def set_modifier_param(obj, index_or_name, key, value):
    i = _modifier_at(obj, index_or_name)
    mod = dict(obj.modifiers[i]); mod[key] = value
    obj.modifiers[i] = _validate_modifier(mod)
    obj.invalidate_evaluated()
    return obj.modifiers[i]

def apply_modifier_stack(mesh, modifiers):
    """按栈顺序（上→下）依次应用启用的修改器，返回新网格（不改入参）。"""
    out = Mesh(list(mesh.vertices), list(mesh.faces))
    for mod in modifiers:
        if not mod.get("enabled", True):
            continue
        m = _validate_modifier(mod)
        if m["type"] == "array":
            out = modifier_array(out, m["count"], m["offset"])
        elif m["type"] == "mirror":
            out = modifier_mirror(out, m["axis"], m["keep_original"])
        elif m["type"] == "solidify":
            out = modifier_solidify(out, m["thickness"], m["offset"],
                                    m["rim"], m["even_thickness"])
        else:
            out = modifier_subdiv(out, m["levels"], m["smooth"])
    return out

def apply_modifiers(obj):
    """把整个栈烘焙进原始网格并清空栈（Blender 的 Apply，不可逆）。"""
    if not obj.modifiers:
        return obj
    obj._mesh = obj.evaluated_mesh()
    obj.kind = "mesh"
    obj.modifiers = []
    obj.invalidate_evaluated()
    return obj

def modifier_summary(obj):
    """[(序号, 名称, 类型, 启用, 参数说明)]，GUI/CLI 列表用。"""
    out = []
    for i, m in enumerate(obj.modifiers):
        if m["type"] == "array":
            desc = "数量%d 偏移%s" % (m.get("count", 3), tuple(m.get("offset", (1.2, 0, 0))))
        elif m["type"] == "mirror":
            desc = "%s 轴%s" % (m.get("axis", "x").upper(),
                                "" if m.get("keep_original", True) else "（仅镜像）")
        elif m["type"] == "solidify":
            desc = "厚度%.3g offset%.2g%s%s" % (
                m.get("thickness", 0.1), m.get("offset", 0.0),
                "" if m.get("rim", True) else " 无侧壁",
                " 均厚" if m.get("even_thickness", True) else "")
        else:
            desc = "级别%d %s" % (m.get("levels", 1), "平滑" if m.get("smooth", True) else "线性")
        out.append((i, m["name"], m["type"], bool(m.get("enabled", True)), desc))
    return out

# ---- 材质节点（基础版）----
# 数据模型照 Blender：节点 + 连线，原理化节点 -> 材质输出。
# 诚实范围：这是参数求值图，不是完整节点渲染器——没有纹理坐标/噪波/法线
# 等逐像素节点，求值结果是一组最终材质参数（颜色/粗糙度/金属度/自发光等）
# 喂给现有光栅化渲染与 MTL 导出；alpha 只存/导出，渲染不做透明混合。

NODE_TYPES = {
    "output":    {"label": "材质输出", "inputs": {"surface": "shader"}, "outputs": {}},
    "principled": {"label": "原理化",
                   "inputs": {"base_color": "color", "roughness": "value",
                              "metallic": "value", "emission_color": "color"},
                   "outputs": {"surface": "shader"}},
    "rgb":       {"label": "RGB 颜色", "inputs": {}, "outputs": {"color": "color"}},
    "value":     {"label": "数值", "inputs": {}, "outputs": {"value": "value"}},
    "mix_color": {"label": "混合颜色",
                  "inputs": {"color_a": "color", "color_b": "color", "factor": "value"},
                  "outputs": {"color": "color"}},
    "math":      {"label": "数学",
                  "inputs": {"a": "value", "b": "value"}, "outputs": {"value": "value"}},
}
_PRINCIPLED_DEFAULTS = {"base_color": "#cccccc", "roughness": 0.5, "metallic": 0.0,
                        "specular": 0.5, "ior": 1.45, "alpha": 1.0,
                        "emission_color": "#000000", "emission_strength": 0.0}

def default_material_nodes(base_color="#cccccc", roughness=0.5, metallic=0.0, **kw):
    """默认节点图：原理化 -> 输出（和 Blender 新建材质一样）。"""
    params = dict(_PRINCIPLED_DEFAULTS, base_color=base_color,
                  roughness=float(roughness), metallic=float(metallic))
    params.update({k: v for k, v in kw.items() if k in _PRINCIPLED_DEFAULTS})
    return {"nodes": [
                {"id": "principled", "type": "principled", "name": "原理化",
                 "params": params},
                {"id": "output", "type": "output", "name": "材质输出", "params": {}}],
            "links": [{"from": ["principled", "surface"], "to": ["output", "surface"]}]}

MATERIAL_PRESETS = {
    "plastic":  ("塑料", {"roughness": 0.35, "metallic": 0.0, "specular": 0.5}),
    "metal":    ("金属", {"roughness": 0.25, "metallic": 1.0, "specular": 0.9}),
    "ceramic":  ("陶瓷", {"roughness": 0.12, "metallic": 0.0, "specular": 0.8}),
    "rubber":   ("橡胶", {"roughness": 0.9, "metallic": 0.0, "specular": 0.15}),
    "emissive": ("自发光", {"roughness": 0.5, "metallic": 0.0,
                            "emission_strength": 0.8}),
}

def material_preset(name, base_color="#cccccc"):
    if name not in MATERIAL_PRESETS:
        raise ValueError("材质预设只有 %s" % "/".join(MATERIAL_PRESETS))
    kw = dict(MATERIAL_PRESETS[name][1])
    if name == "emissive":
        kw["emission_color"] = base_color
    return default_material_nodes(base_color=base_color, **kw)

def _node_by_id(graph, node_id):
    return next((n for n in graph.get("nodes", []) if n["id"] == node_id), None)

def add_node(graph, node_type, params=None, name=None):
    if node_type not in NODE_TYPES:
        raise ValueError("节点类型只能 %s" % "/".join(NODE_TYPES))
    base = node_type
    nid, i = base, 2
    while _node_by_id(graph, nid):
        nid = "%s_%d" % (base, i); i += 1
    node = {"id": nid, "type": node_type,
            "name": name or NODE_TYPES[node_type]["label"],
            "params": dict(params or {})}
    if node_type == "principled":
        node["params"] = dict(_PRINCIPLED_DEFAULTS, **node["params"])
    graph.setdefault("nodes", []).append(node)
    graph.setdefault("links", [])
    return node

def connect_nodes(graph, from_id, from_socket, to_id, to_socket):
    """连线（校验节点/插口存在且类型匹配；同一输入口新线替换旧线）。"""
    src, dst = _node_by_id(graph, from_id), _node_by_id(graph, to_id)
    if src is None or dst is None:
        raise ValueError("节点不存在：%s / %s" % (from_id, to_id))
    outs = NODE_TYPES[src["type"]]["outputs"]
    ins = NODE_TYPES[dst["type"]]["inputs"]
    if from_socket not in outs:
        raise ValueError("%s 没有输出口 %s" % (from_id, from_socket))
    if to_socket not in ins:
        raise ValueError("%s 没有输入口 %s" % (to_id, to_socket))
    if outs[from_socket] != ins[to_socket]:
        raise ValueError("插口类型不匹配：%s -> %s" % (outs[from_socket], ins[to_socket]))
    graph["links"] = [l for l in graph.get("links", [])
                      if l["to"] != [to_id, to_socket]]
    link = {"from": [from_id, from_socket], "to": [to_id, to_socket]}
    graph["links"].append(link)
    return link

def remove_node(graph, node_id):
    node = _node_by_id(graph, node_id)
    if node is None:
        raise ValueError("没有这个节点：%s" % node_id)
    if node["type"] == "output":
        raise ValueError("材质输出节点不能删")
    graph["nodes"] = [n for n in graph["nodes"] if n["id"] != node_id]
    graph["links"] = [l for l in graph.get("links", [])
                      if l["from"][0] != node_id and l["to"][0] != node_id]
    return node

def set_node_param(graph, node_id, key, value):
    node = _node_by_id(graph, node_id)
    if node is None:
        raise ValueError("没有这个节点：%s" % node_id)
    node.setdefault("params", {})[key] = value
    return node

def _clamp01(x):
    return max(0.0, min(1.0, float(x)))

def evaluate_material_nodes(graph):
    """求值节点图 -> 最终材质参数 dict。

    从材质输出沿连线回溯：原理化参数可被 RGB/数值/混合/数学节点驱动，
    没连线的输入用节点自身参数。环路/断线报错，不静默给错结果。"""
    if not graph or not graph.get("nodes"):
        raise ValueError("材质节点图为空")
    links_to = {tuple(l["to"]): tuple(l["from"]) for l in graph.get("links", [])}

    def eval_socket(node_id, socket, seen):
        if (node_id, socket) in seen:
            raise ValueError("材质节点有环路：%s.%s" % (node_id, socket))
        node = _node_by_id(graph, node_id)
        if node is None:
            raise ValueError("连线指向不存在的节点：%s" % node_id)
        seen = seen | {(node_id, socket)}
        p = node.get("params", {})

        def input_value(name, default):
            src = links_to.get((node_id, name))
            return eval_socket(src[0], src[1], seen) if src else default

        t = node["type"]
        if t == "rgb":
            return p.get("color", "#ffffff")
        if t == "value":
            return float(p.get("value", 0.0))
        if t == "mix_color":
            a = hex_to_rgb(input_value("color_a", p.get("color_a", "#000000")))
            b = hex_to_rgb(input_value("color_b", p.get("color_b", "#ffffff")))
            f = _clamp01(input_value("factor", p.get("factor", 0.5)))
            return rgb_to_hex(tuple(a[i] + (b[i]-a[i])*f for i in range(3)))
        if t == "math":
            a = float(input_value("a", p.get("a", 0.0)))
            b = float(input_value("b", p.get("b", 0.0)))
            op = p.get("op", "add")
            if op == "add": return a + b
            if op == "multiply": return a * b
            if op == "subtract": return a - b
            if op == "min": return min(a, b)
            if op == "max": return max(a, b)
            if op == "clamp": return _clamp01(a)
            raise ValueError("数学节点运算只能 add/multiply/subtract/min/max/clamp")
        if t == "principled":
            merged = dict(_PRINCIPLED_DEFAULTS, **p)
            return {
                "base_color": input_value("base_color", merged["base_color"]),
                "roughness": _clamp01(input_value("roughness", merged["roughness"])),
                "metallic": _clamp01(input_value("metallic", merged["metallic"])),
                "specular": _clamp01(merged["specular"]),
                "ior": max(1.0, min(3.0, float(merged["ior"]))),
                "alpha": _clamp01(merged["alpha"]),
                "emission_color": input_value("emission_color", merged["emission_color"]),
                "emission_strength": max(0.0, float(merged["emission_strength"])),
            }
        raise ValueError("不能求值 %s 节点的 %s 口" % (t, socket))

    out_node = next((n for n in graph["nodes"] if n["type"] == "output"), None)
    if out_node is None:
        raise ValueError("材质节点图没有材质输出节点")
    src = links_to.get((out_node["id"], "surface"))
    if src is None:
        raise ValueError("材质输出没有连线（原理化 -> 输出）")
    result = eval_socket(src[0], src[1], set())
    if not isinstance(result, dict):
        raise ValueError("材质输出连的不是原理化节点")
    return result

def effective_material(obj):
    """物体最终材质参数：有节点图走求值，没有由旧 color/specular 推导。

    返回含 specular_strength（渲染高光强度：粗糙度越低越强）。"""
    if obj.material_nodes:
        m = evaluate_material_nodes(obj.material_nodes)
    else:
        m = dict(_PRINCIPLED_DEFAULTS, base_color=obj.color,
                 roughness=_clamp01(1.0-obj.specular), specular=_clamp01(obj.specular))
    m["specular_strength"] = _clamp01((1.0-m["roughness"])**2 * (0.35+0.65*m["specular"])
                                      + 0.25*m["metallic"]*(1.0-m["roughness"]))
    return m

def set_material_param(obj, key, value):
    """改原理化参数（无节点图时先按当前颜色建默认图）；同步旧 color 字段。"""
    if key not in _PRINCIPLED_DEFAULTS:
        raise ValueError("材质参数只能 %s" % "/".join(_PRINCIPLED_DEFAULTS))
    if not obj.material_nodes:
        obj.material_nodes = default_material_nodes(
            base_color=obj.color, roughness=_clamp01(1.0-obj.specular))
    node = next(n for n in obj.material_nodes["nodes"] if n["type"] == "principled")
    if key in ("base_color", "emission_color"):
        hex_to_rgb(str(value))   # 校验颜色格式，错了抛 ValueError
        value = str(value)
    elif key == "ior":
        value = max(1.0, min(3.0, float(value)))
    elif key == "emission_strength":
        value = max(0.0, float(value))
    else:
        value = _clamp01(value)
    node["params"][key] = value
    if key == "base_color":
        obj.color = value
    return value

def apply_material_preset(obj, preset):
    obj.material_nodes = material_preset(preset, base_color=obj.color)
    return obj.material_nodes

def material_summary(obj):
    m = effective_material(obj)
    return ("颜色%s 粗糙度%.2f 金属度%.2f 自发光%.2f%s" % (
        m["base_color"], m["roughness"], m["metallic"], m["emission_strength"],
        "（节点图 %d 节点 %d 连线）" % (len(obj.material_nodes["nodes"]),
                                        len(obj.material_nodes["links"]))
        if obj.material_nodes else "（旧式颜色，无节点图）"))
