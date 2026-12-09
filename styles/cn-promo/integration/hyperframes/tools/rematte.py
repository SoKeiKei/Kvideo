import subprocess, numpy as np, sys
src, cut, out = sys.argv[1:4]
W,H=720,1280; n=W*H
def frames(cmd, ch):
    p=subprocess.Popen(cmd, stdout=subprocess.PIPE)
    while True:
        b=p.stdout.read(n*ch)
        if len(b)<n*ch: break
        yield np.frombuffer(b,np.uint8).reshape(H,W,ch)
rgb=frames(['ffmpeg','-loglevel','error','-i',src,'-f','rawvideo','-pix_fmt','rgb24','-'],3)
rgba=frames(['ffmpeg','-loglevel','error','-c:v','libvpx-vp9','-i',cut,'-f','rawvideo','-pix_fmt','rgba','-'],4)
enc=subprocess.Popen(['ffmpeg','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgba','-s',f'{W}x{H}','-r','24','-i','-','-c:v','libvpx-vp9','-pix_fmt','yuva420p','-b:v','0','-crf','24','-row-mt','1','-deadline','good','-cpu-used','4','-auto-alt-ref','0',out],stdin=subprocess.PIPE)
bg=None; k=0
for a,b in zip(rgb,rgba):
    f=a.astype(np.float32)
    if bg is None:
        # 背景色：取左右上角样本中位数
        s=np.concatenate([f[20:200,10:80].reshape(-1,3),f[20:200,-80:-10].reshape(-1,3)]); bg=np.median(s,0); print('bg',bg)
    bmg=f[...,2]-f[...,1]
    ck=np.clip((12-bmg)/10,0,1)          # 色键：粉色背景 B-G≈27，本子/皮肤/黄衣服 B-G<0
    ma=b[...,3].astype(np.float32)/255
    al=np.maximum(ma, ck)
    # 去粉边：贴着抠像边缘 14px 内、偏粉的像素压暗去色（头发缝里透出来的粉墙）
    import scipy.ndimage as nd
    inner=nd.minimum_filter(al>0.5, size=29)
    edge=(al>0.02)&(~inner)
    pink=edge&((f[...,0]-f[...,1])>35)&(bmg>-2)
    lum=(0.3*f[...,0]+0.59*f[...,1]+0.11*f[...,2])*0.35
    rgb=f.copy()
    for c in range(3): rgb[...,c]=np.where(pink, lum, f[...,c])
    o=np.dstack([rgb.clip(0,255).astype(np.uint8), (al*255).astype(np.uint8)])
    enc.stdin.write(o.tobytes()); k+=1
enc.stdin.close(); enc.wait(); print('frames',k)
