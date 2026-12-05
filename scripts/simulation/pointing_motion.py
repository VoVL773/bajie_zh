"""Pointing preview with joint limits and conservative self-collision proxies."""
from pathlib import Path
import json
import xml.etree.ElementTree as ET
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from scripts.simulation.pointing_collision import CollisionProxies

from scripts.paths import ROOT

def transform(xyz=(0,0,0),rpy=(0,0,0)):
    t=np.eye(4); t[:3,:3]=Rotation.from_euler('xyz',rpy).as_matrix();t[:3,3]=xyz
    return t

class PointingRig:
    def __init__(self):
        self.cfg=json.loads((ROOT/'config/scene.json').read_text())
        xml=ET.parse(ROOT/'assets/robot/bajie.expanded.urdf').getroot()
        self.joints={j.find('child').get('link'):j for j in xml.findall('joint')}
        self.names=[f'joint{i}' for i in range(1,7)]
        report_path=ROOT/'reports/scene-build.json'
        report=json.loads(report_path.read_text()) if report_path.exists() else {'joint_positions':dict(lift_joint=.18,pitch_joint=.82,**dict(zip(self.names,[.0,1.2,.8,.1,-1.5,0])))}
        self.home=report['joint_positions']
        self.home_x=report.get('base_x',self.cfg['robot_position'][0])
        self.home.update({n:self.cfg.get('finger_grip_angle',.075) for n in ['arm_finger_joint1','arm_finger_joint2']})
        self.collision=CollisionProxies(xml,self.cfg)
        self.lower=[];self.upper=[];self.origins={};self.axes={};self.paths={}
        for child,j in self.joints.items():
            o=j.find('origin')
            self.origins[child]=transform([float(v) for v in o.get('xyz','0 0 0').split()], [float(v) for v in o.get('rpy','0 0 0').split()]) if o is not None else np.eye(4)
            a=j.find('axis');self.axes[child]=np.array([float(v) for v in a.get('xyz').split()]) if a is not None else np.zeros(3)
        for name in self.names:
            j=next(j for j in self.joints.values() if j.get('name')==name)
            self.lower.append(float(j.find('limit').get('lower')));self.upper.append(float(j.find('limit').get('upper')))
        for link in xml.findall('link'): self.path(link.get('name'))
        self.chain=[]; link='objects_link'
        while link in self.joints:
            self.chain.append(link);link=self.joints[link].find('parent').get('link')
        self.chain.reverse()
        self.cache={}
    def path(self,link):
        if link not in self.paths:
            j=self.joints.get(link)
            self.paths[link]=('/World/Bajie' if j is None else self.path(j.find('parent').get('link'))) + '/' + link
        return self.paths[link]
    def local(self,child,q):
        j=self.joints[child]; t=self.origins[child].copy();v=q.get(j.get('name'),0)
        m=np.eye(4)
        if j.get('type')=='revolute':m[:3,:3]=Rotation.from_rotvec(self.axes[child]*v).as_matrix()
        elif j.get('type')=='prismatic':m[:3,3]=self.axes[child]*v
        return t@m
    def base(self,x):
        pos=list(self.cfg['robot_position']);pos[0]=x
        return transform(pos,(0,0,np.deg2rad(self.cfg['robot_yaw_deg'])))
    def wrist(self,q,x):
        t=self.base(x)
        for child in self.chain:t=t@self.local(child,q)
        return t
    def tip(self,q,x):
        return (self.wrist(q,x)@np.array([0,0,self.cfg['pointer_length'],1]))[:3]
    def frames(self,q,x):
        result={}
        def frame(link):
            if link not in result:
                j=self.joints.get(link)
                result[link]=self.base(x) if j is None else frame(j.find('parent').get('link'))@self.local(link,q)
            return result[link]
        for name,_,_ in self.collision.boxes:frame(name)
        return result
    def clearance(self,q,x):
        return self.collision.clearances(self.frames(q,x))
    def segment_clearance(self,q0,x0,q1,x1):
        delta=max(abs(q1[n]-q0[n]) for n in self.names)
        samples=max(12,int(delta/.035)+2,int(abs(x1-x0)/.015)+2)
        return min(float(self.clearance({n:q0[n]+a*(q1[n]-q0[n]) for n in q0},x0+a*(x1-x0)).min())
                   for a in np.linspace(0,1,samples))
    def plan_motion(self,q0,x0,pose):
        q1,x1=pose['joints'],pose['base_x']
        if self.segment_clearance(q0,x0,q1,x1)>=.001:return [pose]
        if (self.segment_clearance(q0,x0,self.home,self.home_x)>=.001 and
            self.segment_clearance(self.home,self.home_x,q1,x1)>=.001):
            return [{'joints':self.home,'base_x':self.home_x},pose]
        raise ValueError('过渡动作会碰到机身，已停止移动，请更换讲解位置')
    def solve(self,target):
        key=tuple(round(v,6) for v in target)
        if key in self.cache:return self.cache[key]
        target=np.array(target);home=np.array([self.home[n] for n in self.names]);bx=self.cfg['robot_position'][0]
        direction=np.array([.25,.55,.8]);direction/=np.linalg.norm(direction)
        def residual(v):
            q=dict(self.home,**dict(zip(self.names,v[:6])));x=v[6]
            frames=self.frames(q,x);w=frames['objects_link']
            tip=(w@np.array([0,0,self.cfg['pointer_length'],1]))[:3]
            gaps=self.collision.clearances(frames)
            return np.r_[(tip-target)*80,(w[:3,2]-direction)*.8,
                         (v[:6]-home)*.015,(x-bx)*.08,np.maximum(0,.004-gaps)*100]
        best=None
        seeds=[home,np.array([-.2,1.2,.8,.1,-1.5,0]),np.array([.5,.7,1.3,-.5,-.8,0]),np.array([-.6,1,.3,1,-1,0])]
        for seed in seeds:
            fit=least_squares(residual,np.r_[seed,bx+.12],bounds=(self.lower+[bx],self.upper+[-.25]),max_nfev=240)
            q=dict(self.home,**dict(zip(self.names,map(float,fit.x[:6]))));x=float(fit.x[6])
            err=float(np.linalg.norm(self.tip(q,x)-target));gap=float(self.clearance(q,x).min())
            if err<.006 and gap>=.001:
                score=float(np.linalg.norm(fit.fun))
                if best is None or score<best['score']:
                    best={'joints':q,'base_x':x,'target':target.tolist(),'error_m':err,'proxy_clearance_m':gap,'score':score}
                if score<.5:break
        if best is None:raise ValueError('这个落点暂时没有找到不穿模的姿态，请换一个落点或稍后重试')
        self.cache[key]=best
        return best
