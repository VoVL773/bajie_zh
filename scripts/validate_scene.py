"""Offline structural checks; these do not substitute for an Isaac runtime test."""
import json
from pathlib import Path
import numpy as np
from pxr import Usd, UsdGeom, UsdShade

root = Path(__file__).resolve().parents[1]
stage = Usd.Stage.Open(str(root / "scenes/learning_corner.usda"))
assert stage and UsdGeom.GetStageUpAxis(stage) == "Z"
assert UsdGeom.GetStageMetersPerUnit(stage) == 1.0
for path in ["/World/Bajie", "/World/Blackboard", "/World/Child", "/World/ChildChair",
             "/World/Cameras/Overview", "/World/Cameras/RobotBoardView"]:
    assert stage.GetPrimAtPath(path), f"Missing {path}"
for path in ["/World/SmartScreen", "/World/ScreenStand", "/World/Desk"]:
    assert not stage.GetPrimAtPath(path), f"Unexpected object {path}"
from PIL import Image
board = Image.open(root / "assets/textures/blackboard.png").convert("RGB")
assert board.getextrema() == ((29, 29), (47, 47), (46, 46)), "Board must be blank"
meshes, textures = 0, 0
for prim in stage.Traverse():
    if prim.IsA(UsdGeom.Mesh):
        mesh = UsdGeom.Mesh(prim)
        points = np.asarray(mesh.GetPointsAttr().Get())
        indices = np.asarray(mesh.GetFaceVertexIndicesAttr().Get())
        assert np.isfinite(points).all(), str(prim.GetPath())
        assert indices.min() >= 0 and indices.max() < len(points)
        assert sum(mesh.GetFaceVertexCountsAttr().Get()) == len(indices)
        meshes += 1
    if prim.IsA(UsdShade.Shader):
        inp = UsdShade.Shader(prim).GetInput("file")
        if inp:
            asset = inp.Get()
            assert asset.resolvedPath and Path(asset.resolvedPath).is_file(), str(asset)
            textures += 1
assert textures == 1, f"Expected only blackboard texture, got {textures}"
cache = UsdGeom.XformCache()
for prim in stage.Traverse():
    if prim.GetName() == "PointerTip":
        tip = np.array(cache.GetLocalToWorldTransform(prim).ExtractTranslation())
        target = np.array(json.loads((root / "config/scene.json").read_text())["point_target"])
        assert np.linalg.norm(tip-target) < .005, (tip, target)
        break
else:
    raise AssertionError("Missing pointer tip")
result = {"offline_structure": "PASS", "mesh_count": meshes, "resolved_textures": textures,
          "units": "meters", "up_axis": "Z", "pointer_target_fit": "within 5mm (kinematic only)",
          "isaac_runtime": "not tested by this script", "collision_validation": "not implemented"}
(root / "reports/offline-validation.json").write_text(json.dumps(result, indent=2))
print(json.dumps(result, indent=2))
