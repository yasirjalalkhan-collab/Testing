import bpy,sys
sys.path.insert(0,'../../karachi_landing')
bpy.ops.wm.read_factory_settings(use_empty=True)
import scene as S
S.make_sticker=lambda r:None
root,fans,gears,flaps,lamps,m=S.make_jet()
for o in list(bpy.data.objects):
    if any(p in gears for p in [o.parent,o]) or o.type=='LIGHT': 
        if o not in gears: bpy.data.objects.remove(o,do_unlink=True)
bpy.ops.export_scene.gltf(filepath='data/jet.glb',export_format='GLB',export_apply=True)
print('objs',len(bpy.data.objects))
