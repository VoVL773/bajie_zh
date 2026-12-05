"""Editable procedural USD child; animated kinematically without external assets."""
import math
from pxr import Gf, Sdf, UsdGeom, UsdShade


class ChildAvatar:
    def __init__(self, stage, home=(.85, -.85), zone_radius=.5):
        self.stage = stage
        # Reuse geometry saved by the builder without appending duplicate ops.
        for prim in stage.Traverse():
            if any(prim.GetPath().HasPrefix(Sdf.Path(p)) for p in ['/World/Child','/World/ChildChair','/World/ChildListeningZone']):
                if prim.IsA(UsdGeom.Xformable):
                    UsdGeom.Xformable(prim).ClearXformOpOrder()
        self.root = UsdGeom.Xform.Define(stage, '/World/Child')
        self.translate = self.root.AddTranslateOp()
        self.rotate = self.root.AddRotateZOp()
        self.parts = {}
        self.materials = {}
        for name, color in [('skin', (.95, .67, .44)), ('shirt', (.96, .53, .12)),
                            ('pants', (.12, .30, .52)), ('hair', (.09, .055, .025)),
                            ('white', (.95, .96, .9)), ('eye', (.04, .04, .035)),
                            ('green', (.16, .65, .32)), ('red', (.95, .12, .06)),
                            ('amber', (1., .65, .05)), ('chair', (.42, .25, .12))]:
            mat = UsdShade.Material.Define(stage, '/World/Looks/Child_' + name)
            shader = UsdShade.Shader.Define(stage, str(mat.GetPath()) + '/Surface')
            shader.CreateIdAttr('UsdPreviewSurface')
            shader.CreateInput('diffuseColor', Sdf.ValueTypeNames.Color3f).Set(color)
            shader.CreateInput('roughness', Sdf.ValueTypeNames.Float).Set(.65)
            shader.CreateOutput('surface', Sdf.ValueTypeNames.Token)
            mat.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), 'surface')
            self.materials[name] = mat
        self.part('Torso', (0, 0, .68), (.30, .19, .37), 'shirt')
        self.part('Neck', (0, 0, .92), (.09, .09, .1), 'skin', sphere=True)
        self.head = UsdGeom.Xform.Define(stage, '/World/Child/Head')
        self.head.AddTranslateOp().Set(Gf.Vec3d(0, 0, 1.07))
        self.head_rotate = self.head.AddRotateZOp()
        self.part('Face', (0, 0, 0), (.30, .27, .32), 'skin', sphere=True, parent='Head')
        self.part('Hair', (0, -.025, .105), (.31, .25, .15), 'hair', sphere=True, parent='Head')
        self.part('Nose', (0, .139, -.02), (.045, .045, .055), 'skin', sphere=True, parent='Head')
        for side, x in [('Left', -.065), ('Right', .065)]:
            self.part(side+'EyeWhite', (x, .122, .025), (.075, .028, .058), 'white', True, 'Head')
            self.part(side+'Eye', (x, .14, .025), (.032, .018, .038), 'eye', True, 'Head')
            self.part(side+'ClosedEye', (x, .14, .025), (.07, .014, .009), 'eye', False, 'Head')
        self.limbs = {}
        self.knees = {}
        for side, x in [('Left', -.105), ('Right', .105)]:
            group = UsdGeom.Xform.Define(stage, '/World/Child/'+side+'Leg')
            group.AddTranslateOp().Set(Gf.Vec3d(x, 0, .5))
            self.limbs[side+'Leg'] = group.AddRotateXOp()
            self.part('Leg', (0, 0, -.11), (.10, .12, .22), 'pants', parent=side+'Leg')
            knee=UsdGeom.Xform.Define(stage, '/World/Child/'+side+'Leg/Knee')
            knee.AddTranslateOp().Set(Gf.Vec3d(0,0,-.22))
            self.knees[side]=knee.AddRotateXOp()
            self.part('Shin', (0, 0, -.105), (.09, .11, .21), 'pants', parent=side+'Leg/Knee')
            self.part('Shoe', (0, .035, -.235), (.13, .22, .09), 'white', parent=side+'Leg/Knee')
            group = UsdGeom.Xform.Define(stage, '/World/Child/'+side+'Arm')
            group.AddTranslateOp().Set(Gf.Vec3d(x*1.9, 0, .83))
            self.limbs[side+'Arm'] = group.AddRotateXOp()
            self.part('Arm', (0, 0, -.15), (.08, .09, .30), 'shirt', parent=side+'Arm')
            self.part('Hand', (0, 0, -.32), (.085, .085, .09), 'skin', True, side+'Arm')
        self.indicator = self.part('AttentionLight', (0, 0, 1.36), (.09, .09, .09), 'green', True)
        zone = UsdGeom.Cylinder.Define(stage, '/World/ChildListeningZone')
        zone.CreateRadiusAttr(zone_radius)
        zone.CreateHeightAttr(.006)
        UsdGeom.Xformable(zone).AddTranslateOp().Set(Gf.Vec3d(*home, .004))
        self.bind(zone.GetPrim(), 'green')
        chair=UsdGeom.Xform.Define(stage,'/World/ChildChair')
        chair.AddTranslateOp().Set(Gf.Vec3d(*home,0))
        self.chair_yaw=chair.AddRotateZOp()
        for name,pos,size in [('Seat',(0,-.015,.205),(.42,.38,.05)),
                              ('Back',(0,-.205,.49),(.42,.045,.55))]+[
                                  (f'Leg{i}',(x,y,.09),(.045,.045,.18))
                                  for i,(x,y) in enumerate([(-.16,-.15),(.16,-.15),(-.16,.13),(.16,.13)])]:
            cube=UsdGeom.Cube.Define(stage,'/World/ChildChair/'+name)
            cube.CreateSizeAttr(1.)
            xf=UsdGeom.Xformable(cube)
            xf.AddTranslateOp().Set(Gf.Vec3d(*pos));xf.AddScaleOp().Set(Gf.Vec3f(*size))
            self.bind(cube.GetPrim(),'chair')

    def bind(self, prim, material):
        UsdShade.MaterialBindingAPI.Apply(prim).Bind(self.materials[material])

    def part(self, name, pos, size, material, sphere=False, parent=''):
        path = '/World/Child/' + (parent+'/' if parent else '') + name
        obj = UsdGeom.Sphere.Define(self.stage, path) if sphere else UsdGeom.Cube.Define(self.stage, path)
        if sphere:
            obj.CreateRadiusAttr(.5)
        else:
            obj.CreateSizeAttr(1.)
        xf = UsdGeom.Xformable(obj)
        xf.AddTranslateOp().Set(Gf.Vec3d(*pos))
        xf.AddScaleOp().Set(Gf.Vec3f(*size))
        self.bind(obj.GetPrim(), material)
        self.parts[(parent, name)] = obj
        return obj

    def update(self, state, now):
        walking = state['speed'] > .01
        sitting = state.get('sit_fraction',1.)
        wave = math.sin(now * (13. if state['speed'] > .8 else 7.)) if walking else 0.
        # Keep the feet on the floor while hips rise and knees unfold.
        seat_drop=.22*(math.cos(math.pi*sitting/2.)-1.)
        self.translate.Set(Gf.Vec3d(*state['position'], seat_drop+.015*abs(wave)))
        self.chair_yaw.Set(state['home_yaw'])
        self.rotate.Set(state['yaw'] if not walking else (-90. if state['phase']=='distracted' else 90.))
        self.head_rotate.Set(state['head_yaw'])
        for side, sign in [('Left', 1), ('Right', -1)]:
            self.limbs[side+'Leg'].Set(90.*sitting+sign*wave*25.)
            self.knees[side].Set(-90.*sitting)
            self.limbs[side+'Arm'].Set(-sign*wave*30.)
            for name in [side+'EyeWhite', side+'Eye', side+'ClosedEye']:
                visible = state['eyes_closed'] == name.endswith('ClosedEye')
                self.parts[('Head', name)].GetVisibilityAttr().Set(UsdGeom.Tokens.inherited if visible else UsdGeom.Tokens.invisible)
        color = 'red' if state['intervening'] else 'amber' if state['phase']=='distracted' else 'green'
        self.bind(self.indicator.GetPrim(), color)
