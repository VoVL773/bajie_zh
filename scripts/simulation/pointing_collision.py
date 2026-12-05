"""Conservative URDF box proxies and separating-axis clearance for preview IK.

Cylinders are enclosed in boxes. Adjacent joints and the intended finger/tool
contact are excluded. This checks geometry, not a PhysX contact simulation.
"""
import numpy as np
from scipy.spatial.transform import Rotation


def origin(node):
    out=np.eye(4)
    if node is not None:
        out[:3,3]=[float(v) for v in node.get('xyz','0 0 0').split()]
        out[:3,:3]=Rotation.from_euler('xyz',[float(v) for v in node.get('rpy','0 0 0').split()]).as_matrix()
    return out


class CollisionProxies:
    def __init__(self,xml,cfg):
        self.boxes=[]
        body=['base_link','lift_base_link','lift_link','head_pitch_link']
        arm=['arm_base_link']+[f'arm{i}_link' for i in range(1,7)]
        hand=['gripper_link','gripper_left_link','gripper_right_link']
        for link in xml.findall('link'):
            name=link.get('name')
            if name not in body+arm+hand:continue
            for c in link.findall('collision'):
                b=c.find('geometry/box');cy=c.find('geometry/cylinder')
                if b is not None:size=[float(v) for v in b.get('size').split()]
                elif cy is not None:size=[2*float(cy.get('radius'))]*2+[float(cy.get('length'))]
                else:continue
                self.boxes.append((name,origin(c.find('origin')),np.array(size)/2))
        length=cfg['pointer_length'];rear=cfg.get('pointer_rear_length',.025)
        t=np.eye(4);t[2,3]=(length-rear)/2
        self.boxes.append(('objects_link',t,np.array([.006,.006,(length+rear)/2])))
        pairs=[]
        for i,(a,_,_) in enumerate(self.boxes):
            for j,(b,_,_) in enumerate(self.boxes[:i]):
                if a==b or a in body and b in body:continue
                if a in arm and b in arm and abs(arm.index(a)-arm.index(b))<=1:continue
                if a in hand+['objects_link'] and b in hand+['objects_link']:continue
                if a in hand+['objects_link'] and b in arm[-2:] or b in hand+['objects_link'] and a in arm[-2:]:continue
                # The shoulder is mounted to the torso; its adjacent housing is expected contact.
                if a in arm[:2] and b in body or b in arm[:2] and a in body:continue
                pairs.append((i,j))
        self.pairs=np.array(pairs);self.half=np.array([b[2] for b in self.boxes])

    def clearances(self,frames):
        matrices=np.array([frames[name]@t for name,t,_ in self.boxes])
        i,j=self.pairs.T;ra=matrices[i,:3,:3];rb=matrices[j,:3,:3]
        aa=ra.transpose(0,2,1);bb=rb.transpose(0,2,1)
        cross=np.cross(aa[:,:,None,:],bb[:,None,:,:]).reshape(-1,9,3)
        norms=np.linalg.norm(cross,axis=2,keepdims=True)
        cross=cross/np.maximum(norms,1e-12)
        axes=np.concatenate([aa,bb,cross],axis=1)
        delta=matrices[i,:3,3]-matrices[j,:3,3]
        d=np.abs(np.einsum('nki,ni->nk',axes,delta))
        ar=np.einsum('nkj,nj->nk',np.abs(axes@ra),self.half[i])
        br=np.einsum('nkj,nj->nk',np.abs(axes@rb),self.half[j])
        gaps=d-ar-br
        gaps[:,6:]=np.where(norms[:,:,0]>1e-8,gaps[:,6:],-1e6)
        return gaps.max(axis=1)

    def report(self,frames):
        gaps=self.clearances(frames);k=int(np.argmin(gaps));i,j=self.pairs[k]
        return {'minimum_proxy_clearance_m':float(gaps[k]),'closest_links':[self.boxes[i][0],self.boxes[j][0]],
                'penetrating_pairs':int(np.sum(gaps<0)),'method':'URDF boxes / enclosing cylinder boxes, adjacent contacts excluded'}
