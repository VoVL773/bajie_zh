"""Generate an Isaac-compatible USD learning corner from the supplied URDF.

This stage is a static layout/kinematic preview. It deliberately does not claim
to contain a PhysX articulation, collision-validated motion, OCR or teaching AI.
"""
from pathlib import Path
import json
import math
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics, UsdShade, Vt
from scipy.spatial.transform import Rotation
import trimesh
import xacro

from scripts.paths import ROOT
CFG = json.loads((ROOT / "config/scene.json").read_text())
ROBOT = ROOT / "assets/robot"
SCENE = ROOT / "scenes/learning_corner.usda"


def transform(xyz=(0, 0, 0), rpy=(0, 0, 0)):
    out = np.eye(4)
    out[:3, :3] = Rotation.from_euler("xyz", rpy).as_matrix()
    out[:3, 3] = xyz
    return out


def origin(element):
    if element is None:
        return np.eye(4)
    return transform([float(x) for x in element.get("xyz", "0 0 0").split()],
                     [float(x) for x in element.get("rpy", "0 0 0").split()])


def set_matrix(prim, matrix):
    # USD uses row vectors; URDF/numpy calculations here use column vectors.
    xf = UsdGeom.Xformable(prim)
    xf.ClearXformOpOrder()
    xf.AddTransformOp().Set(Gf.Matrix4d(matrix.T.tolist()))


def expand_urdf():
    # Keep sources relocatable; substitute package lookup only in generated input.
    generated = ROBOT / "generated"
    generated.mkdir(exist_ok=True)
    for src in (ROBOT / "urdf").glob("*.xacro"):
        text = src.read_text().replace("$(find bajie_robot)", str(ROBOT))
        text = text.replace(str(ROBOT / "urdf"), str(generated))
        (generated / src.name).write_text(text)
    xml = xacro.process_file(str(generated / "bajie_robot.urdf.xacro")).toxml()
    xml = xml.replace("package://bajie_robot/", str(ROBOT) + "/")
    (ROBOT / "bajie.expanded.urdf").write_text(xml)
    return ET.fromstring(xml)


def textures():
    target = ROOT / "assets/textures/blackboard.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1650, 1000), (29, 47, 46)).save(target)


class Builder:
    def __init__(self):
        self.stage = Usd.Stage.CreateNew(str(SCENE))
        UsdGeom.SetStageUpAxis(self.stage, UsdGeom.Tokens.z)
        UsdGeom.SetStageMetersPerUnit(self.stage, 1.0)
        world = UsdGeom.Xform.Define(self.stage, "/World").GetPrim()
        self.stage.SetDefaultPrim(world)
        self.stage.SetMetadata("comment", "Static preview: no robot dynamics or OCR yet")
        self.stage.SetStartTimeCode(0)
        self.stage.SetEndTimeCode(0)
        UsdPhysics.Scene.Define(self.stage, "/World/PhysicsScene")
        self.materials = {}
        self.mat("wood", (.54, .33, .18))
        self.mat("floor", (.63, .48, .32))
        self.mat("wall", (.84, .80, .71))
        self.mat("silver", (.64, .68, .72), .65)
        self.mat("dark", (.045, .055, .07), .35)
        self.mat("blue", (.02, .35, .9), .4)
        self.mat("board", (1., 1., 1.), texture="blackboard.png")

    def mat(self, name, color, metallic=0., texture=None, emission=False):
        path = f"/World/Looks/{name}"
        material = UsdShade.Material.Define(self.stage, path)
        shader = UsdShade.Shader.Define(self.stage, path + "/Surface")
        shader.CreateIdAttr("UsdPreviewSurface")
        shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*color))
        shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(.6)
        shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(metallic)
        if texture:
            tex = UsdShade.Shader.Define(self.stage, path + "/Texture")
            tex.CreateIdAttr("UsdUVTexture")
            tex.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(
                Sdf.AssetPath("../assets/textures/" + texture))
            tex.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("sRGB")
            reader = UsdShade.Shader.Define(self.stage, path + "/UV")
            reader.CreateIdAttr("UsdPrimvarReader_float2")
            reader.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("st")
            reader.CreateOutput("result", Sdf.ValueTypeNames.Float2)
            tex.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(reader.ConnectableAPI(), "result")
            tex.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
            shader.GetInput("diffuseColor").ConnectToSource(tex.ConnectableAPI(), "rgb")
            if emission:
                shader.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(tex.ConnectableAPI(), "rgb")
        shader.CreateOutput("surface", Sdf.ValueTypeNames.Token)
        material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
        self.materials[name] = material

    def bind(self, prim, material):
        UsdShade.MaterialBindingAPI.Apply(prim).Bind(self.materials[material])

    def cube(self, path, pos, size, material, collision=True):
        obj = UsdGeom.Cube.Define(self.stage, path)
        obj.CreateSizeAttr(1.)
        xf = UsdGeom.Xformable(obj)
        xf.AddTranslateOp().Set(Gf.Vec3d(*pos))
        xf.AddScaleOp().Set(Gf.Vec3f(*size))
        self.bind(obj.GetPrim(), material)
        if collision:
            UsdPhysics.CollisionAPI.Apply(obj.GetPrim())
        return obj

    def panel(self, path, center, width, height, material):
        group = UsdGeom.Xform.Define(self.stage, path)
        set_matrix(group.GetPrim(), transform(center))
        mesh = UsdGeom.Mesh.Define(self.stage, path + "/Surface")
        mesh.CreatePointsAttr([(-width/2, 0, -height/2), (width/2, 0, -height/2),
                              (width/2, 0, height/2), (-width/2, 0, height/2)])
        mesh.CreateFaceVertexCountsAttr([4])
        mesh.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
        mesh.CreateSubdivisionSchemeAttr("none")
        mesh.CreateDoubleSidedAttr(True)
        UsdGeom.PrimvarsAPI(mesh).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray,
            UsdGeom.Tokens.vertex).Set([(0, 0), (1, 0), (1, 1), (0, 1)])
        self.bind(mesh.GetPrim(), material)
        return group.GetPrim()

    def camera(self, path, eye, target, focal=25):
        camera = UsdGeom.Camera.Define(self.stage, path)
        # LookAt is a view transform; invert it for the camera's world transform.
        matrix = Gf.Matrix4d().SetLookAt(Gf.Vec3d(*eye), Gf.Vec3d(*target), Gf.Vec3d(0, 0, 1))
        UsdGeom.Xformable(camera).AddTransformOp().Set(matrix.GetInverse())
        camera.CreateFocalLengthAttr(focal)
        camera.CreateHorizontalApertureAttr(36)
        camera.CreateClippingRangeAttr(Gf.Vec2f(.01, 100))
        return camera

    def room(self):
        self.cube("/World/Room/Floor", (0, 0, -.055), (5.8, 4.8, .1), "floor")
        self.cube("/World/Room/BackWall", (0, 1.95, 1.5), (5.8, .1, 3), "wall")
        # Thin floor strips keep the room legible without external asset downloads.
        for i in range(12):
            self.cube(f"/World/Room/Plank{i}", (-2.75+i*.5, 0, -.003),
                      (.006, 4.8, .003), "wood", False)
        x, y, z = CFG["board_center"]
        w, h = CFG["board_size"]
        board = self.panel("/World/Blackboard", (x, y, z), w, h, "board")
        board.CreateAttribute("teaching:width", Sdf.ValueTypeNames.Float).Set(w)
        board.CreateAttribute("teaching:height", Sdf.ValueTypeNames.Float).Set(h)
        # Board coordinates: x right, y up, z towards the viewer (-world Y).
        frame = UsdGeom.Xform.Define(self.stage, "/World/Blackboard/BoardFrame")
        set_matrix(frame.GetPrim(), transform(rpy=(math.pi/2, 0, 0)))
        for name, pos, size in [
            ("Top", (0, .025, h/2+.025), (w+.1, .08, .05)),
            ("Bottom", (0, .025, -h/2-.025), (w+.1, .08, .05)),
            ("Left", (-w/2-.025, .025, 0), (.05, .08, h)),
            ("Right", (w/2+.025, .025, 0), (.05, .08, h)),
            ("Tray", (0, -.06, -h/2-.06), (w+.1, .19, .035)),
        ]:
            self.cube("/World/Blackboard/"+name, pos, size, "wood")
        for i, dx in enumerate((-.6, .6)):
            self.cube(f"/World/BoardStand/Leg{i}", (x+dx, y+.045, .34), (.055, .075, .68), "wood")
            self.cube(f"/World/BoardStand/Foot{i}", (x+dx, y, .035), (.16, .58, .07), "wood")
        dome = UsdLux.DomeLight.Define(self.stage, "/World/Lighting/Ambient")
        dome.CreateIntensityAttr(550)
        dome.CreateColorAttr(Gf.Vec3f(.87, .92, 1))
        sun = UsdLux.DistantLight.Define(self.stage, "/World/Lighting/Sun")
        sun.CreateIntensityAttr(2200)
        sun.CreateAngleAttr(12)
        UsdGeom.Xformable(sun).AddRotateXYZOp().Set(Gf.Vec3f(25, -30, -25))
        self.camera("/World/Cameras/Overview", CFG["overview_eye"], CFG["overview_target"], 32)
        self.camera("/World/Cameras/BoardCloseup", (0, -1.6, 1.3), CFG["board_center"], 35)

    def robot(self, xml):
        joints = {j.find("child").get("link"): j for j in xml.findall("joint")}
        links = {l.get("name"): l for l in xml.findall("link")}
        q = {"lift_joint": .18, "pitch_joint": .82}
        joint_names = [f"joint{i}" for i in range(1, 7)]
        base = transform(CFG["robot_position"], (0, 0, math.radians(CFG["robot_yaw_deg"])))

        def local(link, values):
            j = joints.get(link)
            if j is None:
                return np.eye(4)
            t = origin(j.find("origin"))
            v = values.get(j.get("name"), 0.)
            axis = np.array([float(x) for x in j.find("axis").get("xyz").split()]) if j.find("axis") is not None else np.zeros(3)
            if j.get("type") == "revolute":
                motion = np.eye(4)
                motion[:3, :3] = Rotation.from_rotvec(axis*v).as_matrix()
                t = t @ motion
            elif j.get("type") == "prismatic":
                t = t @ transform(axis*v)
            return t

        def fk(link, values):
            j = joints.get(link)
            return base if j is None else fk(j.find("parent").get("link"), values) @ local(link, values)

        # Share the tool frame and collision-aware pose solver with live pointing.
        from scripts.simulation.pointing_motion import PointingRig
        rig=PointingRig()
        pose=rig.solve(CFG['point_target'])
        q=pose['joints']
        base=rig.base(pose['base_x'])
        target=np.array(CFG['point_target'])
        tip_local=np.array([0,0,CFG['pointer_length'],1])
        world_paths = {}

        def emit(link):
            if link in world_paths:
                return world_paths[link]
            j = joints.get(link)
            parent_path = "/World/Bajie" if j is None else emit(j.find("parent").get("link"))
            path = parent_path + "/" + link
            prim = UsdGeom.Xform.Define(self.stage, path).GetPrim()
            set_matrix(prim, local(link, q))
            world_paths[link] = path
            for index, visual in enumerate(links[link].findall("visual")):
                geom = visual.find("geometry/mesh")
                if geom is None:
                    continue
                model = trimesh.load_mesh(geom.get("filename"), process=False)
                model.apply_scale([float(x) for x in geom.get("scale", "1 1 1").split()])
                vp = path+f"/Visual{index}"
                xform = UsdGeom.Xform.Define(self.stage, vp)
                set_matrix(xform.GetPrim(), origin(visual.find("origin")))
                mesh = UsdGeom.Mesh.Define(self.stage, vp+"/Mesh")
                mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(model.vertices.astype(np.float32)))
                mesh.CreateFaceVertexCountsAttr([3]*len(model.faces))
                mesh.CreateFaceVertexIndicesAttr(model.faces.flatten().tolist())
                mesh.CreateSubdivisionSchemeAttr("none")
                mesh.CreateDoubleSidedAttr(True)
                dark = any(s in link for s in ("arm", "gripper", "camera", "scan", "head", "wheel", "caster"))
                self.bind(mesh.GetPrim(), "dark" if dark else "silver")
            return path

        root = UsdGeom.Xform.Define(self.stage, "/World/Bajie").GetPrim()
        set_matrix(root, base)
        root.CreateAttribute("teaching:mode", Sdf.ValueTypeNames.String).Set("visual_kinematic_only")
        for link in links:
            emit(link)
        pointer = UsdGeom.Cylinder.Define(self.stage, world_paths["objects_link"]+"/Pointer")
        pointer.CreateRadiusAttr(.006)
        pointer.CreateHeightAttr(CFG["pointer_length"]+CFG.get("pointer_rear_length",.025))
        UsdGeom.Xformable(pointer).AddTranslateOp().Set(Gf.Vec3d(0, 0, (CFG["pointer_length"]-CFG.get("pointer_rear_length",.025))/2))
        self.bind(pointer.GetPrim(), "wood")
        tip_frame = UsdGeom.Xform.Define(self.stage, world_paths["objects_link"]+"/PointerTip")
        set_matrix(tip_frame.GetPrim(), transform((0, 0, CFG["pointer_length"])))
        grip=fk("objects_link",q)
        grip_center=grip[:3,3]
        self.camera("/World/Cameras/GripCloseup", (grip_center+np.array([.35,-.45,.25])).tolist(), grip_center.tolist(), 48)
        self.camera("/World/Cameras/ArmCloseup", (np.array(CFG['robot_position'])+np.array([1.4,-1.8,1.55])).tolist(), (base[:3,3]+np.array([.2,.1,.85])).tolist(), 48)
        head = fk("berxel_upper_base_link", q)[:3, 3]
        self.camera("/World/Cameras/RobotBoardView", head.tolist(), CFG["board_center"], 18)
        tip = (fk("objects_link", q) @ tip_local)[:3]
        return {"joint_positions": q, "base_x":pose["base_x"], "proxy_collision":rig.collision.report(rig.frames(q,pose["base_x"])), "pointer_tip": tip.tolist(), "target": target.tolist(),
                "endpoint_fit_error_m": float(np.linalg.norm(tip-target)),
                "robot_link_count": len(links), "collision_validated": False,
                "camera_note": "RobotBoardView is aimed for preview, not calibrated optical extrinsics"}


def main():
    textures()
    b = Builder()
    b.room()
    from scripts.simulation.child_avatar import ChildAvatar
    from scripts.simulation.child_attention import ChildAttention
    child_cfg = {**CFG.get('child', {}), 'board': CFG['board_center'][:2]}
    child = ChildAttention(child_cfg)
    ChildAvatar(b.stage, child.home, child.zone_radius).update(child.snapshot(), 0.)
    b.camera('/World/Cameras/ChildCloseup', (2.5, 1.3, 1.75), (.85, -.85, .8), 40)
    report = b.robot(expand_urdf())
    b.stage.GetRootLayer().Save()
    report.update({"scene": str(SCENE), "mode": CFG["mode"], "runtime_validation_report": "reports/isaac-runtime.json"})
    (ROOT / "reports/scene-build.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
