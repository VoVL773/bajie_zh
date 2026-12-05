"""Launch from the isolated Isaac Python; license acceptance is interactive."""
import argparse
import importlib.metadata
import json
import traceback
import time
import numpy as np
from pathlib import Path

from scripts.paths import ROOT
parser = argparse.ArgumentParser()
parser.add_argument("--headless", action="store_true")
parser.add_argument("--frames", type=int, default=0, help="0: keep GUI open")
parser.add_argument("--capture", action="store_true", help="Save an actual Isaac viewport image")
parser.add_argument("--camera", default="Overview", choices=["Overview","GripCloseup","ArmCloseup","BoardCloseup","ChildCloseup"])
parser.add_argument("--capture-name", default="isaac-scene.png")
args = parser.parse_args()
if args.headless and args.frames <= 0:
    parser.error("Headless validation requires --frames > 0")

# Import the runtime before omni/pxr. Do not automatically accept NVIDIA EULA.
from isaacsim import SimulationApp

app = SimulationApp({"headless": args.headless, "width": 1280, "height": 720,
                     "renderer": "RaytracedLighting", "anti_aliasing": 2,
                     "create_new_stage": False, "fast_shutdown": True})
try:
    from pxr import UsdShade, Sdf, Gf, UsdGeom
    import omni.usd
    import omni.kit.viewport.utility as viewport_utils
    (ROOT / "reports/isaac-error.txt").unlink(missing_ok=True)
    scene = ROOT / "scenes/learning_corner.usda"
    if not omni.usd.get_context().open_stage(str(scene)):
        raise RuntimeError(f"Cannot open stage: {scene}")
    for _ in range(80):
        app.update()
    stage = omni.usd.get_context().get_stage()
    if not stage.GetPrimAtPath("/World/Bajie"):
        raise RuntimeError("Robot missing from stage")
    viewport = viewport_utils.get_active_viewport()
    viewport_window = None
    if viewport is None:
        viewport_window = viewport_utils.create_viewport_window("Bajie Learning Corner", width=1280, height=720)
        if viewport_window:
            viewport = viewport_window.viewport_api
    if viewport:
        viewport.set_active_camera("/World/Cameras/"+args.camera)
        viewport.set_texture_resolution((1280, 720))
    print("SCENE_LOADED: kinematic robot and child; no PhysX dynamics", flush=True)
    from scripts.simulation.pointing_motion import PointingRig
    rig = PointingRig()
    live_q = dict(rig.home)
    live_x = rig.home_x
    last_command = None
    motion = None
    motion_reported = False
    from scripts.simulation.child_attention import ChildAttention
    from scripts.simulation.child_avatar import ChildAvatar
    # Runtime child lives in the session layer; reopening a scene never duplicates it.
    stage.SetEditTarget(stage.GetSessionLayer())
    child_sim = ChildAttention({**rig.cfg.get('child', {}), 'board': rig.cfg['board_center'][:2]}, time.monotonic())
    avatar = ChildAvatar(stage, child_sim.home, child_sim.zone_radius)
    last_child_command = None
    last_child_report = 0.
    last_child_episode = 0
    child_state = child_sim.snapshot()
    child_window = None
    try:
        import omni.ui as ui
        child_window = ui.Window('Child attention monitor', width=340, height=140)
        with child_window.frame:
            with ui.VStack(spacing=6):
                child_label = ui.Label('Child: attentive', word_wrap=True)
                child_hint = ui.Label('Green zone = listening position\nSimulation state rules; no camera inference', word_wrap=True)
    except ImportError:
        child_label = child_hint = None
    def set_transform(prim, matrix):
        xf = UsdGeom.Xformable(prim)
        ops = xf.GetOrderedXformOps()
        if ops:
            ops[0].Set(Gf.Matrix4d(matrix.T.tolist()))
        else:
            xf.AddTransformOp().Set(Gf.Matrix4d(matrix.T.tolist()))
    def motion_status(command, status):
        result={'id':command['id'],'status':status,'step':command.get('step'), 'time':time.time()}
        if not command.get('stop'):
            result.update({'target':command['pose']['target'],'tip':rig.tip(live_q,live_x).tolist(),
                           'error_m':float(np.linalg.norm(rig.tip(live_q,live_x)-command['pose']['target']))})
        p=ROOT/'reports/lesson-sim-state.json';tmp=p.with_suffix('.tmp')
        tmp.write_text(json.dumps(result));tmp.replace(p)
    # A small animated texture overlays only the glyph area. Reuse its frames
    # across lessons rather than loading dozens of full-board textures to GPU.
    overlay=UsdGeom.Mesh.Define(stage,'/World/Blackboard/StrokeOverlay')
    bx,by,bz=rig.cfg['board_center'];bw,bh=rig.cfg['board_size']
    left=(110/1650-.5)*bw;right=(530/1650-.5)*bw
    top=(.5-215/1000)*bh;bottom=(.5-675/1000)*bh
    overlay.CreatePointsAttr([(left,-.004,bottom),(right,-.004,bottom),(right,-.004,top),(left,-.004,top)])
    overlay.CreateFaceVertexCountsAttr([4]);overlay.CreateFaceVertexIndicesAttr([0,1,2,3])
    overlay.CreateSubdivisionSchemeAttr('none');overlay.CreateDoubleSidedAttr(True)
    UsdGeom.PrimvarsAPI(overlay).CreatePrimvar('st',Sdf.ValueTypeNames.TexCoord2fArray,UsdGeom.Tokens.vertex).Set([(0,0),(1,0),(1,1),(0,1)])
    material=UsdShade.Material.Define(stage,'/World/Looks/StrokeAnimation')
    surface=UsdShade.Shader.Define(stage,'/World/Looks/StrokeAnimation/Surface');surface.CreateIdAttr('UsdPreviewSurface')
    surface.CreateInput('roughness',Sdf.ValueTypeNames.Float).Set(.6)
    texture_shader=UsdShade.Shader.Define(stage,'/World/Looks/StrokeAnimation/Texture');texture_shader.CreateIdAttr('UsdUVTexture')
    texture_input=texture_shader.CreateInput('file',Sdf.ValueTypeNames.Asset)
    texture_shader.CreateInput('sourceColorSpace',Sdf.ValueTypeNames.Token).Set('sRGB')
    uv=UsdShade.Shader.Define(stage,'/World/Looks/StrokeAnimation/UV');uv.CreateIdAttr('UsdPrimvarReader_float2')
    uv.CreateInput('varname',Sdf.ValueTypeNames.Token).Set('st');uv.CreateOutput('result',Sdf.ValueTypeNames.Float2)
    texture_shader.CreateInput('st',Sdf.ValueTypeNames.Float2).ConnectToSource(uv.ConnectableAPI(),'result')
    texture_shader.CreateOutput('rgb',Sdf.ValueTypeNames.Float3)
    surface.CreateInput('diffuseColor',Sdf.ValueTypeNames.Color3f).ConnectToSource(texture_shader.ConnectableAPI(),'rgb')
    surface.CreateOutput('surface',Sdf.ValueTypeNames.Token);material.CreateSurfaceOutput().ConnectToSource(surface.ConnectableAPI(),'surface')
    UsdShade.MaterialBindingAPI.Apply(overlay.GetPrim()).Bind(material)
    overlay.CreateVisibilityAttr().Set(UsdGeom.Tokens.invisible)
    frames=0;live_texture=None;live_stroke=None;last_animation_status=None;board_state={};last_board_updated=None;seen_stroke_frames=set()
    while app.is_running() and (args.frames == 0 or frames < args.frames):
        now = time.monotonic()
        child_command = ROOT/'reports/child-command.json'
        if frames % 3 == 0 and child_command.exists():
            try:
                incoming = json.loads(child_command.read_text())
                if incoming['id'] != last_child_command:
                    last_child_command = incoming['id']
                    if incoming.get('run_id') == child_sim.run_id and 0 <= time.time()-incoming['time'] < 5.:
                        child_sim.command(incoming['action'], now)
            except (OSError, ValueError, KeyError) as error:
                print('CHILD_COMMAND_ERROR: '+str(error), flush=True)
        child_state = child_sim.update(now)
        avatar.update(child_state, now)
        if child_state['intervening'] and motion:
            motion_status(motion['command'], 'attention_paused')
            motion = None
        if child_sim.episode != last_child_episode:
            last_child_episode = child_sim.episode
            print('CHILD_REMINDER: '+str(child_sim.reminder), flush=True)
        if now-last_child_report >= .2:
            last_child_report = now
            dest = ROOT/'reports/child-sim-state.json'
            tmp = dest.with_suffix('.tmp')
            tmp.write_text(json.dumps({**child_state, 'updated': time.time()}, ensure_ascii=False))
            tmp.replace(dest)
            if child_label is not None:
                child_label.text = 'Child: '+child_sim.phase+' / '+(child_sim.issue or child_sim.behavior)
                child_hint.text = ('Robot: STOP and remind; wait for child to return.' if child_state['intervening']
                                   else 'Robot: ready to teach.\nGreen zone = listening position')
        if frames % 3 == 0:
            state_file=ROOT/'reports/board-live-state.json'
            if state_file.exists():
                try:board_state=json.loads(state_file.read_text())
                except (OSError,ValueError):pass
            name=board_state.get('texture','');texture=ROOT/'assets/textures'/name
            if name.startswith('board-live-') and Path(name).name==name and texture.is_file() and name!=live_texture:
                shader=UsdShade.Shader(stage.GetPrimAtPath('/World/Looks/board/Texture'))
                shader.GetInput('file').Set(Sdf.AssetPath(str(texture)));live_texture=name
                print('BOARD_SYNCED: '+name,flush=True)
            animation=board_state.get('animation')
            if animation:
                durations=animation['durations_ms'];elapsed=max(0,(time.time()-animation['started'])*1000) if animation.get('playing') else sum(durations)
                elapsed=min(elapsed,sum(durations))
                frame_index=int(np.searchsorted(np.cumsum(durations),elapsed,side='right'))
                frame_index=min(frame_index,len(animation['frames'])-1);name=animation['frames'][frame_index]
                glyph=ROOT/'assets/textures'/name
                if (len(Path(name).parts)==2 and len(Path(name).parts[0])==1
                    and '\u3400'<=Path(name).parts[0]<='\u9fff'
                    and Path(name).name.startswith('stroke-')
                    and glyph.resolve().is_relative_to((ROOT/'assets/textures').resolve()) and glyph.is_file()):
                    overlay.GetVisibilityAttr().Set(UsdGeom.Tokens.inherited)
                    animation_status='animating' if elapsed<sum(durations) else 'finished'
                    if name!=live_stroke or last_animation_status!=animation_status or last_board_updated!=board_state['updated']:
                        last_animation_status=animation_status
                        texture_input.Set(Sdf.AssetPath(str(glyph)));live_stroke=name
                        if last_board_updated!=board_state['updated']:
                            seen_stroke_frames=set();last_board_updated=board_state['updated']
                        seen_stroke_frames.add(frame_index)
                        report={'status':animation_status,'char':animation['char'],'frame':frame_index,
                                'stroke':animation['counts'][frame_index],'total':animation['count'],
                                'seen_frames':sorted(seen_stroke_frames),'updated':time.time(),'texture':name}
                        dest=ROOT/'reports/stroke-sim-state.json';tmp=dest.with_suffix('.tmp');tmp.write_text(json.dumps(report));tmp.replace(dest)
            else:
                overlay.GetVisibilityAttr().Set(UsdGeom.Tokens.invisible);live_stroke=None
        if frames % 5 == 0:
            command_file=ROOT/'reports/lesson-command.json'
            if command_file.exists():
                try:
                    cmd=json.loads(command_file.read_text())
                    if cmd['id'] != last_command:
                        last_command=cmd['id']
                        if cmd.get('stop'):
                            motion=None
                            motion_status(cmd,'stopped')
                        elif child_state['intervening']:
                            motion = None
                            motion_status(cmd, 'attention_paused')
                        else:
                            try:
                                route=rig.plan_motion(live_q,live_x,cmd['pose'])
                            except ValueError as error:
                                motion=None
                                motion_status(cmd,'blocked')
                                print('LESSON_MOTION_BLOCKED: '+str(error),flush=True)
                                continue
                            motion={'command':cmd,'route':route,'segment':0,'start':time.monotonic(),'q0':dict(live_q),'x0':live_x}
                            motion_reported=False
                            motion_status(cmd,'moving')
                            print('LESSON_POINT_BEGIN: '+cmd.get('step',''),flush=True)
                except (OSError,ValueError,KeyError) as error:
                    print('LESSON_COMMAND_ERROR: '+str(error),flush=True)
        if motion:
            cmd=motion['command'];pose=motion['route'][motion['segment']]
            progress=min(1.0,(time.monotonic()-motion['start'])/max(.2,cmd.get('duration',1.1)))
            alpha=progress*progress*(3-2*progress)
            live_q={name:motion['q0'][name]+alpha*(pose['joints'][name]-motion['q0'][name]) for name in live_q}
            live_x=motion['x0']+alpha*(pose['base_x']-motion['x0'])
            set_transform(stage.GetPrimAtPath('/World/Bajie'),rig.base(live_x))
            for child,joint in rig.joints.items():
                if joint.get('name') in rig.names:
                    set_transform(stage.GetPrimAtPath(rig.paths[child]),rig.local(child,live_q))
            if progress>=1 and motion['segment']<len(motion['route'])-1:
                motion.update(segment=motion['segment']+1,start=time.monotonic(),q0=dict(live_q),x0=live_x)
            elif progress>=1 and not motion_reported:
                motion_status(cmd,'arrived');motion_reported=True
                print('LESSON_POINT_ARRIVED: '+cmd['step'],flush=True)
        app.update()
        frames += 1
        if frames == 30:
            report = {"isaac_version": importlib.metadata.version("isaacsim"),
                      "stage_loaded": True, "render_updates": frames,
                      "robot_dynamics": False, "ocr": False, "kinematic_pointing": True,
                      "child_attention": True, "child_perception": "simulation_state_rules",
                      "stage": str(scene)}
            (ROOT / "reports/isaac-runtime.json").write_text(json.dumps(report, indent=2))
    if args.capture:
        if args.camera=="GripCloseup":
            center=rig.wrist(live_q,live_x)[:3,3]
            view=Gf.Matrix4d().SetLookAt(Gf.Vec3d(*(center+np.array([.35,-.45,.25]))),Gf.Vec3d(*center),Gf.Vec3d(0,0,1))
            xf=UsdGeom.Xformable(stage.GetPrimAtPath('/World/Cameras/GripCloseup'))
            xf.GetOrderedXformOps()[0].Set(view.GetInverse())
        print("CAPTURE_BEGIN", flush=True)
        import omni.replicator.core as rep
        from PIL import Image
        dest = ROOT / "reports" / Path(args.capture_name).name
        dest.unlink(missing_ok=True)
        # An explicit render product also works when headless UI is hidden.
        render_product = rep.create.render_product("/World/Cameras/"+args.camera, (1280, 720))
        rgb = rep.AnnotatorRegistry.get_annotator("rgb")
        rgb.attach([render_product])
        print("CAPTURE_ATTACHED", flush=True)
        for _ in range(4):
            rep.orchestrator.step(rt_subframes=4)
            print("CAPTURE_STEP", flush=True)
        pixels = rgb.get_data()
        if not getattr(pixels, "size", 0):
            raise RuntimeError("Camera render product returned an empty image")
        Image.fromarray(pixels).save(dest)
        rgb.detach([render_product])
        render_product.destroy()
        print(f"ISAAC_CAPTURE: {dest}", flush=True)
    print(f"SCENE_COMPLETE: {frames} frames", flush=True)
except Exception:
    error = traceback.format_exc()
    (ROOT / "reports/isaac-error.txt").write_text(error)
    print(error, flush=True)
    raise
finally:
    app.close()
