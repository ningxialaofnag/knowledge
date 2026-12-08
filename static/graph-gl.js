/* 知识图谱 · 显卡画法（2D）—— 2026-12-08 审计重做，12-08 晚按用户反馈重做观感
   借的是「知识星云」页（templates/nebula.html，源自开源项目 agent-display 的「NEURAL 神经星环」）的 WebGL2 画法：
   点、线、背景星、辉光一次交给显卡画，每帧只改「镜头在哪」几个数；名字另用一层 2D 画布。
   以前用的 force-graph 是每个点每一帧由 JS 算位置、再一个个画，1.6 万个点放大后只有 4 帧。
   对外接口（zoom / centerAt / graphData / width / height / pauseAnimation …）和 force-graph 保持一致，页面其余逻辑不用改。
   没有显卡可用的设备不会走到这里：页面自己退回原来的画法。

   画面从下到上一共六层：① 深空底色；② 星云 —— 每个大类一朵，颜色跟着类走，有团有丝、是透明的，星点画在它上面
   （着色器里现算，算在四分之一大小的图上再放大，不费）；③ 会闪、推拉镜头时会拉成光线的背景星；④ 连线；
   ⑤ 星点（颜色跟着所在星云走，连接越多越亮、光芒越长）；⑥ 沿线跑的光点和穿梭时星点拖出的尾巴。

   分工：每个点此刻在哪，仍由页面每帧算一遍（悬停、名字都要用这份数），这里把它整包交给显卡，
   所以画出来的点和 JS 认为的位置永远是同一份，不会「点在这、名字在那」。
   省力的三处：① 转动在页面算位置时顺手做了，显卡不再逐点算三角函数；
              ② 线只在「换档」时筛一遍（推到哪一档就只把该露的线交给显卡），每帧不逐条判断；
              ③ 着色器里不用 exp / pow（软件渲染和低端显卡上它们最贵），光晕全用乘法凑。 */
(function(){
'use strict';
const MAXGAL=8,MAXSIG=6400,MAXXSIG=420;
/* 线分四档露：推到哪一档，同星球 / 同星系 / 跨星系 各露到第几名（按权重排）。
   全貌时也露出每个点最强的那条跨星系线：星系之间才有「连着」的样子，沿线跑的光点才有线可走 */
const TIER_K=[[0,0,1],[1,1,1],[3,2,2],[6,2,2]];
/* 弧线分段：三类线（同星团 / 同星系 / 跨星系）各留多大的缓冲 —— 短线一段就够，长线多分几段才圆 */
const SEGB=[1,3,12];

/* ---------- 各个着色器共用的两件事：按序号取一个点此刻的位置；世界坐标 → 屏幕 ---------- */
const COMMON=[
'precision highp float;',
'uniform sampler2D uPos;uniform int uPper;',
'uniform vec2 uRes;uniform vec3 uCam;',
'vec2 nodePos(float i){int k=int(i+0.5);return texelFetch(uPos,ivec2(k%uPper,k/uPper),0).xy;}',
'vec2 toClip(vec2 p){p=(p-uCam.xy)*uCam.z;return vec2(p.x/(uRes.x*0.5),-p.y/(uRes.y*0.5));}',
''].join('\n');

/* 点：亮核 + 四道光芒 + 一圈光晕。颜色跟着所在星云走：小星是饱和的星云色，连接多的越来越白、越来越亮 */
const NODE_VS='#version 300 es\n'+COMMON+[
'in float aI;in float aDeg;in float aGal;in float aDep;in float aState;in float aBorn;in float aTyp;',
'uniform float uZr;uniform float uDpr;uniform float uNow;uniform float uSec;uniform float uDim;uniform float uLite;',
'uniform vec3 uGalCol['+MAXGAL+'];',
'out vec4 vCol;out float vSpike;',
'void main(){',
'  gl_Position=vec4(toClip(nodePos(aI)),0.,1.);',
'  float deg=max(aDeg,1.),sq=sqrt(deg);',
'  float sk0=uZr<1.?pow(uZr,0.9):pow(uZr,0.6);float sizeK=0.9*min(sk0,2.0+0.26*(sk0-2.0));',
'  float grow=1.;if(aBorn>0.){float p=clamp((uNow-aBorn)/900.,0.,1.);grow=p<0.6?p/0.6:1.+0.35*sin((p-0.6)/0.4*3.14159);}',
'  /* 连接越多越像一颗亮星：半径、光芒都跟着长 */',
'  float hub=clamp((sq-1.)/5.,0.,1.);',
'  float rs=clamp((0.98+(aTyp<0.5?0.22:0.)+sq*0.105)*sizeK*grow,0.95,1.85);',   // 放到很深时星点接着慢慢变大（挨着的星分得开），最大就到 2.4
'  float flick=0.72+0.28*sin(uSec*2.3+aI*0.37);',
'  /* 出现：连接越多的点越先出现；刚适配全图时主体和枢纽可见，最外围的小点要推近一点才出现 */',
'  float a=clamp((uZr-(0.45+0.75/(1.+sq)))/0.25,0.,1.);',
'  /* 状态：0 平时 1 被选中的点 2 它的邻居 3 被压暗的其它点 */',
'  float hl=aState<0.5?1.:(aState<1.5?1.5:(aState<2.5?1.25:uDim));',
'  vec3 gc=uGalCol[int(aGal+0.5)];',
'  vec3 col=mix(gc,vec3(1.),0.01+0.30*hub);col=max(vec3(0.),mix(vec3(dot(col,vec3(.3,.5,.2))),col,1.58));',
'  if(aTyp<0.5)col=mix(col,vec3(1.,.86,.56),0.50);',
'  a*=1.04*(0.80+0.40*aDep)*(0.86+0.14*flick)*hl*mix(0.78,0.94,smoothstep(1.0,2.5,uZr));',
'  vCol=vec4(col,a);vSpike=(0.10+min(0.52,sq*0.02))*(0.35+0.65*hub);',
'  gl_PointSize=clamp(rs*2.*(1.15+min(0.95,sq*0.055))*uDpr*(uLite>1.5?0.8:1.),1.8,8.5);}',
''].join('\n');
const NODE_FS='#version 300 es\n'+[
'precision highp float;in vec4 vCol;in float vSpike;uniform float uLite;out vec4 o;',
'void main(){vec2 q=gl_PointCoord-.5;',
'  float d=length(q)*2.;if(d>1.)discard;',
'  float core=smoothstep(.36,.07,d);',
'  float sp=0.;if(uLite<1.5){vec2 a=abs(q)*2.;sp=(1.-a.x)*(1.-a.y);sp=sp*sp;sp=sp*sp*vSpike*(1.-d*.45);}',
'  float e=max(0.,1.-d);float halo=e*e*e*.17;',
'  float b=(core*1.45+sp+halo)*vCol.a;',
'  vec3 tint=mix(vCol.rgb,vec3(1.),core*0.06);',
'  o=vec4(tint*(0.66+0.34*core)*b,b);}',      // 亮核只往白里掺一点：星系的蓝、绿、粉要留得住',
''].join('\n');

/* 线：1 像素的光丝，颜色是关系的颜色。哪条线该露由 JS 在换档时筛好；这里只管长短 —— 长线淡、短线亮 */
/* 弧线的控制点：在线段中点的基础上，朝宇宙中心那一侧推出去（推多少按线的序号定，11%..28% 个线长）——
   所有的线都像沿着轨道走：星团里几十条从枢纽散出去的线朝同一个方向弯，看上去是旋涡；星系之间的长线是弧形的航道 */
const CURVE=[
'vec2 ctrl(vec2 a,vec2 b,float li){vec2 d=b-a;float L=max(length(d),1e-5);vec2 n=vec2(-d.y,d.x)/L;',
'  if(dot(n,-(a+b))<0.)n=-n;',
'  float k=0.11+0.17*fract(li*0.618034);return (a+b)*0.5+n*L*k;}',
''].join('\n');
const LINE_VS='#version 300 es\n'+COMMON+CURVE+[
'in float aL;uniform sampler2D uLK;uniform sampler2D uLS;uniform int uLKper;uniform int uLSper;',
'uniform float uZr;uniform float uSelOn;uniform float uSeg;',
'out vec4 vCol;out vec2 vPa;out vec2 vPb;out vec2 vP;out float vRa;out float vRb;',
'void main(){int li=int(aL+0.5);',
'  ivec2 lp=ivec2((li%uLKper)*2,li/uLKper);',
'  vec4 L0=texelFetch(uLK,lp,0);vec4 L1=texelFetch(uLK,lp+ivec2(1,0),0);',
'  float cls=L0.z,w=L0.w;',
'  vec2 pa=nodePos(L0.x),pb=nodePos(L0.y),pc=ctrl(pa,pb,float(li));',
'  float t0=floor(float(gl_VertexID>>1))/uSeg,t1=t0+1.0/uSeg;',
'  vec2 pp=(gl_VertexID&1)==0?mix(mix(pa,pc,t0),mix(pc,pb,t0),t0):mix(mix(pa,pc,t1),mix(pc,pb,t1),t1);',
'  gl_Position=vec4(toClip(pp),0.,1.);vP=(pp-uCam.xy)*uCam.z;',
'  vPa=(pa-uCam.xy)*uCam.z;vPb=(pb-uCam.xy)*uCam.z;',
'  float da=mod(L1.a,64.),db=floor(L1.a/64.);',   // L1.a 里藏着两头连接数的平方根（各 0..63）
'  vRa=da>3.5?(6.+da*0.5):0.;vRb=db>3.5?(6.+db*0.5):0.;',      // 淡出的范围按屏幕像素算（亮核周围二三十像素），不随放大倍数涨
'  /* 推近后满屏乱飞的是长线（远处的关联）；近处的网是短线 —— 按屏幕上的长度衰减 */',
'  float len=distance(pa,pb)*uCam.z;',
'  float fade=max(0.55,1.-max(0.,uZr-1.)*0.14),far=max(0.25,min(1.,(1.7-uZr)/0.7));',
'  float al=cls<0.5?0.26*fade:(cls<1.5?(0.10+0.06*min(1.,w/4.))*fade:(0.04+0.035*min(1.,w/4.))*far);',
'  float lref=cls<0.5?200.:(cls<1.5?110.:65.);float lf=lref/max(len,1.);lf=lf*sqrt(lf);',
'  al*=clamp(lf,cls<0.5?0.11:(cls<1.5?0.02:0.006),1.)*mix(0.30,1.0,smoothstep(1.0,2.4,uZr))*(1.+0.28*smoothstep(6.,20.,uZr));',
'  if(uSelOn>0.5){float st=texelFetch(uLS,ivec2(li%uLSper,li/uLSper),0).r;al*=st>1.5?0.14:(st>0.5?2.2:0.);}',
'  vCol=vec4(L1.rgb*1.32+vec3(0.05),al);}',
''].join('\n');
const FLAT_FS='#version 300 es\nprecision mediump float;in vec4 vCol;out vec4 o;void main(){o=vec4(vCol.rgb*vCol.a,vCol.a);}';
const LINE_FS='#version 300 es\nprecision highp float;in vec4 vCol;in vec2 vPa;in vec2 vPb;in vec2 vP;in float vRa;in float vRb;out vec4 o;'
  +'void main(){float f=1.;'
  +'if(vRa>0.5)f*=smoothstep(vRa*0.45,vRa*1.6,distance(vP,vPa));'
  +'if(vRb>0.5)f*=smoothstep(vRb*0.45,vRb*1.6,distance(vP,vPb));'
  +'o=vec4(vCol.rgb*(vCol.a*f),vCol.a*f);}';

/* 背景星：三层、带视差、有冷有暖。推近时从画面中心向外飞、拉远时往里收；推拉得快时拉成光线（跃迁的感觉） */
const STAR_VS='#version 300 es\n'+[
'precision highp float;in vec2 aP;in vec2 aS;in float aSide;',
'uniform vec2 uRes;uniform vec3 uCam;uniform float uRot;uniform float uZr;uniform float uDpr;uniform float uSec;uniform float uWarp;',
'out vec4 vCol;',
'vec2 rot2(vec2 v,float a){float c=cos(a),s=sin(a);return vec2(c*v.x-s*v.y,s*v.x+c*v.y);}',
'void main(){float par=mix(0.035,0.20,aS.x);float R=length(uRes)*0.85;',
'  vec2 q=rot2(aP*R,uRot*0.6);',
'  float sc=clamp(1.+(uZr-1.)*par*0.9,0.8,1.9);',
'  vec2 p=q*sc-uCam.xy*uCam.z*par;',
'  vec2 hb=uRes*0.5+30.;vec2 sp=mod(p+hb,hb*2.)-hb;',
'  float tw=0.55+0.45*sin(uSec*(1.4+aS.x*2.6)+aS.y*6.2832);',
'  float a=(0.30+0.62*aS.x)*tw;',
'  /* 推拉镜头时，背景星朝画面中心拉成光线 */',
'  sp*=1.+aSide*uWarp*(0.14+0.52*aS.x);a*=(1.-aSide*0.45);a+=aSide*uWarp*0.75*aS.x;',
'  gl_Position=vec4(sp.x/(uRes.x*0.5),-sp.y/(uRes.y*0.5),0.,1.);',
'  vec3 warm=mix(vec3(0.74,0.84,1.0),vec3(1.0,0.86,0.66),step(0.80,fract(aS.y*13.7)));',
'  vCol=vec4(warm,a);',
'  gl_PointSize=clamp((1.0+1.7*aS.x*aS.x)*(0.8+0.4*tw)*uDpr,1.,5.);}',
''].join('\n');
const DOT_FS='#version 300 es\nprecision mediump float;in vec4 vCol;out vec4 o;void main(){vec2 q=gl_PointCoord-.5;float d=length(q)*2.;if(d>1.)discard;float e=max(0.,1.-d);float a=e*e*vCol.a;o=vec4(vCol.rgb*a,a);}';

/* 穿梭时星点拖出的尾巴：推拉得快，每个点从画面中心向外拉出一条短线（越靠边越长），颜色是所在星云的颜色 */
const STRK_VS='#version 300 es\n'+COMMON+[
'in float aI;in float aDeg;in float aGal;',
'uniform float uWarp;uniform vec3 uGalCol['+MAXGAL+'];',
'out vec4 vCol;',
'void main(){vec2 p=nodePos(aI);vec2 s=(p-uCam.xy)*uCam.z;',
'  float tail=float(gl_VertexID&1);',
'  vec2 q=s*(1.+uWarp*0.24*tail);',
'  gl_Position=vec4(q.x/(uRes.x*0.5),-q.y/(uRes.y*0.5),0.,1.);',
'  float sq=sqrt(max(aDeg,1.));',
'  vCol=vec4(mix(uGalCol[int(aGal+0.5)],vec3(1.),0.42),uWarp*(0.16+min(0.58,sq*0.04))*(1.-tail*0.78));}',
''].join('\n');

/* 沿线流动的小光点两种：同星球里权重 ≥2 的短线（推近才出现），和跨星系最强的那几百条长线 ——
   后者全貌时就在星系之间来回跑（用户要的「沿线穿梭」），推近后淡出。都跟着线一起露出 */
const SIG_VS='#version 300 es\n'+COMMON+CURVE+[
'in vec3 aSg;uniform sampler2D uLK;uniform int uLKper;',
'uniform float uSec;uniform float uZr;uniform float uDpr;',
'out vec4 vCol;',
'void main(){int li=int(aSg.x+0.5);ivec2 lp=ivec2((li%uLKper)*2,li/uLKper);',
'  vec4 L0=texelFetch(uLK,lp,0);vec4 L1=texelFetch(uLK,lp+ivec2(1,0),0);',
'  float f=fract(uSec*aSg.z+aSg.y),cross=step(0.5,L0.z);',
'  vec2 pa=nodePos(L0.x),pb=nodePos(L0.y),pc=ctrl(pa,pb,float(li));',
'  gl_Position=vec4(toClip(mix(mix(pa,pc,f),mix(pc,pb,f),f)),0.,1.);',
'  float aSame=uZr<1.25?0.:min(1.,(uZr-1.25)/0.5);',
'  float aCross=1.-clamp((uZr-2.2)/1.6,0.,1.);',
'  vCol=vec4(mix(L1.rgb*1.2,vec3(1.),0.75),mix(aSame*0.9,aCross,cross));',
'  gl_PointSize=clamp(mix(2.1,3.4,cross)*uDpr,1.5,6.);}',
''].join('\n');

/* 星云：整屏算一遍（算在四分之一大小的图上）。每个大类一朵：以星系中心为心，两圈噪声（大团 + 被大团扰动过的丝缕）
   乘一个边上渐隐的圆，颜色跟着大类走 —— 暗处是深色，亮处接近白。叠在一起最多是它们自己的颜色，不会发白成一团雾。
   推近后淡出：穿进星云里以后它只是一层薄薄的底色，不挡星点；穿梭很快时压暗，像是在云里飞 */
const NEB_FS='#version 300 es\n'+[
'precision highp float;in vec2 vUV;uniform vec2 uRes;uniform vec3 uCam;',
'uniform float uZr;uniform float uWarp;uniform int uGN;uniform vec4 uGP['+MAXGAL+'];uniform vec3 uGC['+MAXGAL+'];out vec4 o;',
'float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}',
'float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);',
'  return mix(mix(hash(i),hash(i+vec2(1.,0.)),f.x),mix(hash(i+vec2(0.,1.)),hash(i+vec2(1.,1.)),f.x),f.y);}',
'float fbm(vec2 p){float v=0.,a=.5;for(int i=0;i<4;i++){v+=a*noise(p);p=p*2.03+vec2(1.7,9.2);a*=.5;}return v;}',
'void main(){',
'  vec2 w=(vUV-.5)*uRes/uCam.z+uCam.xy;',
'  vec3 c=vec3(0.);',
'  for(int i=0;i<'+MAXGAL+';i++){if(i>=uGN)break;',
'    vec2 d=w-uGP[i].xy;float R=uGP[i].z;float r=length(d)/R;',
'    if(r>1.3)continue;',
'    float sw=r*0.85;float cs=cos(sw),sn=sin(sw);vec2 dr=vec2(d.x*cs-d.y*sn,d.x*sn+d.y*cs);',
'    vec2 q=dr/R+vec2(float(i)*7.31,float(i)*3.17);',
'    float n=fbm(q*2.2);',
'    float m=fbm(q*5.4+vec2(3.7,1.3)+n*1.7);',
'    float fil=1.-abs(m*2.-1.);fil=fil*fil*fil;',
'    float dens=clamp((n*0.82+m*0.52-0.48)*2.3,0.,1.);',
'    float fall=smoothstep(1.12,0.06,r);',
'    float coreG=max(0.,1.-r*1.35);coreG=coreG*coreG*coreG;',
'    vec3 hiC=mix(uGC[i],vec3(1.,0.96,1.),0.32);',
'    float fine=fbm(q*(12.0+uZr*0.8)+vec2(2.2,5.5));',   // 细丝跟着放大倍数变细：放得越近，眼前的云丝越细
'    c+=(mix(uGC[i]*0.34,uGC[i]*1.05,dens)*dens+hiC*fil*0.44+uGC[i]*coreG*0.85+uGC[i]*fine*fine*0.60)*fall*uGP[i].w*0.95;}',
'  float gh=fbm(w*0.0026+vec2(11.3,3.1)),gb=fbm(w*0.0042-vec2(4.1,7.2));',
'  c+=vec3(0.10,0.05,0.20)*gh*gh*0.05+vec3(0.03,0.07,0.16)*gb*gb*0.04;',   // 只剩一点点星尘：原来这两团低频雾跟星系无关，放大后就是几块飘在空处的脏云（2026-12-09）
'  c*=mix(1.0,0.20,smoothstep(1.8,16.0,uZr))*(1.0-0.30*uWarp);',   // 越放大越淡：飞进星团里以后只剩一层很薄的底色，不糊成一片雾
'  o=vec4(c*0.74,1.);}',
''].join('\n');

/* 后期：辉光（阈值 → 逐级缩小 → 逐级放大叠回）+ 合成（底色、星云、暗角）。做法同星云页。
   进辉光的亮度封顶在 2.5：再亮的地方也只散出一圈柔光，不会糊成一大团白雾 */
const QUAD_VS='#version 300 es\nin vec2 aP;out vec2 vUV;void main(){vUV=aP*.5+.5;gl_Position=vec4(aP,0.,1.);}';
const PRE_FS='#version 300 es\nprecision highp float;in vec2 vUV;uniform sampler2D uT;uniform float uTh;uniform float uGain;out vec4 o;'+
  'void main(){vec3 c=min(texture(uT,vUV).rgb,vec3(2.5));float l=max(c.r,max(c.g,c.b));c*=smoothstep(uTh,uTh*1.9,l)*uGain;o=vec4(c,1.);}';
const DOWN_FS='#version 300 es\nprecision highp float;in vec2 vUV;uniform sampler2D uT;uniform vec2 uPx;out vec4 o;'+
  'void main(){vec2 h=uPx*.5;o=vec4((texture(uT,vUV+vec2(-h.x,-h.y)).rgb+texture(uT,vUV+vec2(h.x,-h.y)).rgb+texture(uT,vUV+vec2(-h.x,h.y)).rgb+texture(uT,vUV+vec2(h.x,h.y)).rgb)*.25,1.);}';
const UP_FS='#version 300 es\nprecision highp float;in vec2 vUV;uniform sampler2D uT;uniform vec2 uPx;out vec4 o;'+
  'void main(){vec2 h=uPx*.5;o=vec4((texture(uT,vUV+vec2(-h.x,-h.y)).rgb+texture(uT,vUV+vec2(h.x,-h.y)).rgb+texture(uT,vUV+vec2(-h.x,h.y)).rgb+texture(uT,vUV+vec2(h.x,h.y)).rgb)*.25,1.);}';
const COMP_FS='#version 300 es\n'+[
'precision highp float;in vec2 vUV;uniform sampler2D uScene;uniform sampler2D uBloom;uniform sampler2D uNebT;',
'uniform vec2 uRes;uniform float uBloomK;out vec4 o;',
'void main(){vec3 sc=texture(uScene,vUV).rgb;vec3 bl=texture(uBloom,vUV).rgb;vec3 nb=texture(uNebT,vUV).rgb;',
'  vec2 ar=vec2(uRes.x/uRes.y,1.);vec2 q=(vUV-.5)*ar;float r2=dot(q,q);',
'  vec3 bg=mix(vec3(.028,.020,.058),vec3(.004,.004,.012),clamp(r2*1.25,0.,1.));',
'  vec3 c=bg+nb+sc+bl*uBloomK;',
'  float lm=dot(c,vec3(.3,.5,.2));c=mix(vec3(lm),c,1.22);',
'  c=c*1.12/(1.0+c*.42);',
'  c*=1.0-clamp(r2*.62,0.,1.)*.50;',
'  o=vec4(c,1.);}',
''].join('\n');

function GraphGL(el,opts){
  opts=opts||{};
  if(getComputedStyle(el).position==='static')el.style.position='relative';
  const cv=document.createElement('canvas');cv.className='ggl-scene';
  const lb=document.createElement('canvas');lb.className='ggl-labels';
  const css='position:absolute;left:0;top:0;width:100%;height:100%;display:block;';
  cv.style.cssText=css+'touch-action:none;';lb.style.cssText=css+'pointer-events:none;';
  el.insertBefore(cv,el.firstChild);el.appendChild(lb);
  let gl=null;
  try{gl=cv.getContext('webgl2',{alpha:false,antialias:false,depth:false,stencil:false,powerPreference:'high-performance'});}catch(e){}
  if(!gl){cv.remove();lb.remove();return null;}
  const ctx=lb.getContext('2d');
  const HDR=!!gl.getExtension('EXT_color_buffer_float');
  const A={hazes:null,overlay:null,selOn:false,pos:null,nst:null,lst:null,paused:false,freeze:false,lines:null,dbg:{bloom:1,haze:1,lines:1,nodes:1,stars:1,sig:1}};   // dbg：量帧率时逐项关掉看谁最费
  let VW=1,VH=1,DPR=1,adapt=1,prog={},quadVAO=null,T_=null,anim=null,fc=0;
  const nebP=new Float32Array(MAXGAL*4),nebC=new Float32Array(MAXGAL*3);let nebN=0;   // 星云：页面每帧给的位置、半径、强度；颜色取星系自己的

  const cam={x:0,y:0,z:0.5};
  let rot=0,z0=0.5,lite=0,dim=0.22,nowMs=0,sec=0;
  let data={nodes:[],links:[]},N=0,M=0,NSIG=0,res=null;
  const fps={t:0,n:0,v:0};
  let warp=0,lastZ=0;          // 镜头推拉的速度（0..1）：背景星拉成光线用

  /* ---------- 着色器 / 程序 ---------- */
  function sh(type,src){const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);
    if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw new Error('graph-gl 着色器编译失败：'+gl.getShaderInfoLog(s));return s;}
  function prg(vs,fs){const p=gl.createProgram();gl.attachShader(p,sh(gl.VERTEX_SHADER,vs));gl.attachShader(p,sh(gl.FRAGMENT_SHADER,fs));gl.linkProgram(p);
    if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw new Error('graph-gl 着色器连接失败：'+gl.getProgramInfoLog(p));
    const u={},n=gl.getProgramParameter(p,gl.ACTIVE_UNIFORMS);
    for(let i=0;i<n;i++){const inf=gl.getActiveUniform(p,i);u[inf.name.replace('[0]','')]=gl.getUniformLocation(p,inf.name);}
    return {p:p,u:u};}
  try{
    prog.node=prg(NODE_VS,NODE_FS);prog.line=prg(LINE_VS,LINE_FS);
    prog.neb=prg(QUAD_VS,NEB_FS);prog.star=prg(STAR_VS,DOT_FS);prog.sig=prg(SIG_VS,DOT_FS);prog.strk=prg(STRK_VS,FLAT_FS);
    prog.pre=prg(QUAD_VS,PRE_FS);prog.down=prg(QUAD_VS,DOWN_FS);prog.up=prg(QUAD_VS,UP_FS);prog.comp=prg(QUAD_VS,COMP_FS);
  }catch(e){console.error(e.message);try{gl.getExtension('WEBGL_lose_context').loseContext();}catch(_){}
    cv.remove();lb.remove();return null;}
  gl.useProgram(prog.pre.p);gl.uniform1f(prog.pre.u.uTh,HDR?0.80:0.50);gl.uniform1f(prog.pre.u.uGain,0.28);

  /* ---------- 小工具 ---------- */
  function tex(w,h,data,internal,format){const t=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,t);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.NEAREST);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
    gl.texImage2D(gl.TEXTURE_2D,0,internal,w,h,0,format,gl.FLOAT,data||null);return t;}
  function fbo(w,h){const t=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,t);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
    gl.texImage2D(gl.TEXTURE_2D,0,HDR?gl.RGBA16F:gl.RGBA8,w,h,0,gl.RGBA,HDR?gl.HALF_FLOAT:gl.UNSIGNED_BYTE,null);
    const f=gl.createFramebuffer();gl.bindFramebuffer(gl.FRAMEBUFFER,f);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,t,0);
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);return {f:f,t:t,w:w,h:h};}
  function free(o){if(!o)return;gl.deleteFramebuffer(o.f);gl.deleteTexture(o.t);}
  const per=n=>Math.max(1,Math.ceil(n/1024));
  function buf(dta,usage){const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,dta,usage||gl.STATIC_DRAW);return b;}
  function attrib(p,name,size,stride,off,div){const lo=gl.getAttribLocation(p,name);if(lo<0)return;
    gl.enableVertexAttribArray(lo);gl.vertexAttribPointer(lo,size,gl.FLOAT,false,stride,off);if(div!=null)gl.vertexAttribDivisor(lo,div);}

  /* ---------- 数据：一次性整理好，存进显卡 ---------- */
  function rebuild(d){
    freeRes();
    data=d;const nodes=d.nodes||[],links=d.links||[];N=nodes.length;
    const idx=new Map();for(let i=0;i<N;i++){nodes[i].__gi=i;idx.set(nodes[i].id,i);}
    const galI=new Map(),gals=[];
    for(const n of nodes){const g=n.__g;if(g&&!galI.has(g)){galI.set(g,Math.min(gals.length,MAXGAL-1));g.__gi=galI.get(g);gals.push(g);}}
    const attr=new Float32Array(N*7),nst=new Uint8Array(N),pper=per(N),pos=new Float32Array(pper*1024*2);
    /* 页面每帧算位置要用的三个数也在这里备好：在星球里的方向（y 压扁一点）、离星球中心的距离、前后深浅 */
    const RZ=(opts.rz&&opts.rz())||0;
    for(let i=0;i<N;i++){const n=nodes[i],k=i*7,c=n.__c||{},a=n.__a0||0;
      n.__ux=Math.cos(a);n.__uy=Math.sin(a)*0.86;n.__rho=(n.__rn||0)*(c.r||1);
      const sq=Math.sqrt(n.degree||1);n.__srB=0.85+(n.type==='source'?0.25:0)+sq*0.11;n.__thr=0.45+0.75/(1+sq);   // 底径、出现门槛：和着色器里同一个式子
      if(RZ>0&&c.mz!=null)n.__dep0=Math.max(0,Math.min(1,0.5+0.5*c.mz/RZ));else if(n.__dep0==null)n.__dep0=0.5;
      attr[k]=i;attr[k+1]=n.degree||1;attr[k+2]=(n.__g&&n.__g.__gi)||0;attr[k+3]=n.__dep0;
      attr[k+4]=0;attr[k+5]=n.__born||0;attr[k+6]=n.type==='source'?1:0;}
    /* 线：两端、类别（0 同星球 1 同星系 2 跨星系）、权重；颜色；在本类里按权重排的名次 */
    const rows=[];let m=0;
    for(const l of links){const sa=typeof l.source==='object'?l.source.id:l.source,sb=typeof l.target==='object'?l.target.id:l.target;
      const a=idx.get(sa),b=idx.get(sb);if(a==null||b==null||a===b)continue;
      const ca=nodes[a].__c,cb=nodes[b].__c,cls=(!ca||!cb)?2:(ca===cb?0:(ca.g===cb.g?1:2));
      l.__li=m;rows.push([a,b,cls,Math.max(.3,+l.w||1),m,l]);m++;}
    M=m;rows.sort((x,y)=>y[3]-x[3]);
    const lkper=per(M||1),LK=new Float32Array(lkper*1024*2*4),LS=new Float32Array(lkper*1024),cnt=new Int32Array(N*3),sig=[];
    const lcls=new Uint8Array(M),lw=new Float32Array(M),lrk=new Uint8Array(M),eA=new Uint32Array(M),eB=new Uint32Array(M),hub=new Uint8Array(M);
    for(const r of rows){const a=r[0],b=r[1],cls=r[2],w=r[3],li=r[4],l=r[5],o=(li%lkper)*2*4+((li/lkper)|0)*lkper*2*4;
      LK[o]=a;LK[o+1]=b;LK[o+2]=cls;LK[o+3]=w;
      const rgb=String(l.__rgb||'110,128,150').split(',');
      LK[o+4]=(+rgb[0]||110)/255;LK[o+5]=(+rgb[1]||128)/255;LK[o+6]=(+rgb[2]||150)/255;
      LK[o+7]=Math.floor(Math.min(63,Math.sqrt(nodes[a].degree||1)))+Math.floor(Math.min(63,Math.sqrt(nodes[b].degree||1)))*64;
      if(cls===0&&(nodes[a].degree>200||nodes[b].degree>200))hub[li]=1;   // 同一个星团里、连着大枢纽的线：不画
      lcls[li]=cls;lw[li]=w;lrk[li]=Math.min(cnt[a*3+cls],cnt[b*3+cls]);eA[li]=a;eB[li]=b;cnt[a*3+cls]++;cnt[b*3+cls]++;   // 权重从大到小过一遍，前面已有几条就是第几名
      if(cls===0&&w>=2&&sig.length<MAXSIG)sig.push(li,0.55+((li*0.618)%1)*0.5,(li*0.618)%1,w>=6?2:1);}
    {let nx=0;for(const r of rows){if(nx>=MAXXSIG)break;const cls=r[2],w=r[3],li=r[4];   // 跨星系的：按权重从大到小取前几百条，走得慢（一趟七八到十四秒）
      if(cls===0||w<5)continue;sig.push(li,0.07+((li*0.618)%1)*0.07,(li*0.618)%1,1);nx++;}}
    /* 背景星每颗两个顶点：平时只画第一个（点），推拉镜头时两个连成一条光线 */
    const stars=[],sidx=[],slines=[];const NSTAR=5200;
    for(let i=0;i<NSTAR;i++){const a=Math.random()*6.2832,r=Math.pow(Math.random(),0.6),x=Math.cos(a)*r,y=Math.sin(a)*r,l=Math.random(),ph=Math.random();
      stars.push(x,y,l,ph,0,x,y,l,ph,1);sidx.push(i*2);slines.push(i*2,i*2+1);}
    const quad=[-1,-1,1,-1,-1,1,1,1];
    const kattr=new Float32Array(N*6);for(let i=0;i<N;i++){kattr[i*6]=i;kattr[i*6+3]=i;kattr[i*6+1]=kattr[i*6+4]=attr[i*7+1];kattr[i*6+2]=kattr[i*6+5]=attr[i*7+2];}   // 穿梭拖尾：每个点两个顶点（号、连接数、所在星系）
    res={pper:pper,lkper:lkper,lcls:lcls,lw:lw,lrk:lrk,eA:eA,eB:eB,bL2:new Float32Array(Math.max(2,M*2)),
         hub:hub,tPos:tex(pper,1024,pos,gl.RG32F,gl.RG),tLK:tex(lkper*2,1024,LK,gl.RGBA32F,gl.RGBA),tLS:tex(lkper,1024,LS,gl.R32F,gl.RED),
         bN:buf(attr),bSt:buf(new Float32Array(stars)),
         iSt:gl.createBuffer(),iStL:gl.createBuffer(),nstar:NSTAR,
         bL:[0,1,2].map(c=>buf(new Float32Array(Math.max(2,M*2*SEGB[c])),gl.DYNAMIC_DRAW)),   // 三类线各一份：0 同星团 1 同星系 2 跨星系
         bLv:[0,1,2].map(()=>new Float32Array(Math.max(2,M))),bLc:[0,1,2].map(c=>new Float32Array(Math.max(2,M*2*SEGB[c]))),
         bK:buf(kattr),seg:[1,1,1],bS:buf(new Float32Array(Math.max(2,sig.length/4*2*3)),gl.DYNAMIC_DRAW),
         SG:new Float32Array(sig.length),nsg:sig.length/4,SGv:new Float32Array(sig.length),         attr:attr,col:new Float32Array(MAXGAL*3),tier:-1,nvis:[0,0,0],nd:[0,0,0],culled:0,up:null};
    res.SG.set(sig);
    A.pos=pos;A.nst=nst;A.lst=LS;A.sxy=pos?new Float32Array(N*2).fill(NaN):null;
    res.nVAO=gl.createVertexArray();gl.bindVertexArray(res.nVAO);gl.bindBuffer(gl.ARRAY_BUFFER,res.bN);
    ['aI','aDeg','aGal','aDep','aState','aBorn','aTyp'].forEach((nm,i)=>attrib(prog.node.p,nm,1,28,i*4));
    res.lVAO=[0,1,2].map(i=>{const v=gl.createVertexArray();gl.bindVertexArray(v);gl.bindBuffer(gl.ARRAY_BUFFER,res.bL[i]);attrib(prog.line.p,'aL',1,4,0);return v;});
    res.sVAO=gl.createVertexArray();gl.bindVertexArray(res.sVAO);gl.bindBuffer(gl.ARRAY_BUFFER,res.bS);attrib(prog.sig.p,'aSg',3,12,0);
    res.stVAO=gl.createVertexArray();gl.bindVertexArray(res.stVAO);gl.bindBuffer(gl.ARRAY_BUFFER,res.bSt);
    attrib(prog.star.p,'aP',2,20,0);attrib(prog.star.p,'aS',2,20,8);attrib(prog.star.p,'aSide',1,20,16);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,res.iSt);gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint16Array(sidx),gl.STATIC_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,res.iStL);gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint16Array(slines),gl.STATIC_DRAW);
    res.kVAO=gl.createVertexArray();gl.bindVertexArray(res.kVAO);gl.bindBuffer(gl.ARRAY_BUFFER,res.bK);
    ['aI','aDeg','aGal'].forEach((nm,i)=>attrib(prog.strk.p,nm,1,12,i*4));
    if(!quadVAO){quadVAO=gl.createVertexArray();gl.bindVertexArray(quadVAO);gl.bindBuffer(gl.ARRAY_BUFFER,buf(new Float32Array(quad)));
      gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,2,gl.FLOAT,false,0,0);}
    gl.bindVertexArray(null);
    gals.forEach((g,i)=>{const c=g.col||[196,210,228];res.col[i*3]=c[0]/255;res.col[i*3+1]=c[1]/255;res.col[i*3+2]=c[2]/255;});
    return A;
  }
  function freeRes(){if(!res)return;[res.tPos,res.tLK,res.tLS].forEach(t=>gl.deleteTexture(t));
    [res.bN,res.bS,res.bSt,res.bK,...res.bL,res.iSt,res.iStL].forEach(b=>gl.deleteBuffer(b));
    [res.nVAO,...res.lVAO,res.sVAO,res.stVAO,res.kVAO].forEach(a=>gl.deleteVertexArray(a));res=null;}
  /* 把一类线「每条线 2×段数 个顶点、每个顶点记自己的线号」展开后交给显卡。全貌时线长，多分几段；流畅动效下少分几段 */
  function upLines(c,n,src,tier,lite){const seg=lite>=2?Math.min(SEGB[c],c===2?6:1):(tier===0?SEGB[c]:Math.min(SEGB[c],c===2?8:2)),k=seg*2;
    const L=res.bLc[c];let o=0;for(let v=0;v<n;v++){const li=src[v];for(let j=0;j<k;j++)L[o++]=li;}
    res.seg[c]=seg;gl.bindBuffer(gl.ARRAY_BUFFER,res.bL[c]);gl.bufferData(gl.ARRAY_BUFFER,L.subarray(0,o),gl.DYNAMIC_DRAW);}
  /* 换档：把这一档该露的线、该跑的光点筛出来交给显卡（每档只做一次，不是每帧） */
  function setTier(ti){
    const K=TIER_K[ti],c2max=ti===0?65:220,nv=res.nvis,bc=res.bLv;nv[0]=nv[1]=nv[2]=0;let c2=0;
    for(let li=0;li<M;li++){const c=res.lcls[li],k=c===0?K[0]:(c===1?K[1]:K[2]);
      if(res.lrk[li]>=k)continue;
      if(c===0&&res.hub[li])continue;if(c===1&&res.lw[li]<1.5)continue;if(c===2&&(res.lw[li]<(ti===0?7.5:3.0)||c2>=c2max))continue;if(c===2)c2++;      // 跨星系的线两头都对准最大的枢纽，几十条叠在一起就是一根光柱：全貌时只留最强的几条
      bc[c][nv[c]++]=li;}
    res.nd[0]=nv[0];res.nd[1]=nv[1];res.nd[2]=nv[2];res.culledOn=0;res.up=[ti,lite<2?0:2];
    for(let c=0;c<3;c++)upLines(c,nv[c],bc[c],ti,lite);
    const sg=res.SG,sv=res.SGv;let m=0;
    for(let s=0;s<res.nsg;s++){const li=sg[s*4],c=res.lcls[li];if(res.lrk[li]>=(c===0?K[0]:(c===1?K[1]:K[2])))continue;
      const npt=sg[s*4+3];for(let k=0;k<npt;k++){sv[m*3]=li;sv[m*3+1]=(sg[s*4+2]+k/npt)%1;sv[m*3+2]=sg[s*4+1];m++;}}
    NSIG=m;gl.bindBuffer(gl.ARRAY_BUFFER,res.bS);gl.bufferData(gl.ARRAY_BUFFER,sv.subarray(0,m*3),gl.DYNAMIC_DRAW);
    res.tier=ti;}

  function setCam(z,x,y,dur){
    z=Math.max(0.02,Math.min(64,z));
    if(dur>0){anim={t0:performance.now(),dur:dur,from:{z:cam.z,x:cam.x,y:cam.y},to:{z:z,x:x,y:y}};return;}
    anim=null;cam.z=z;cam.x=x;cam.y=y;}
  function stepAnim(now){if(!anim)return;const p=Math.min(1,(now-anim.t0)/anim.dur),e=1-Math.pow(1-p,3);
    cam.z=anim.from.z+(anim.to.z-anim.from.z)*e;cam.x=anim.from.x+(anim.to.x-anim.from.x)*e;cam.y=anim.from.y+(anim.to.y-anim.from.y)*e;if(p>=1)anim=null;}
  function bounds(){const d=data.nodes;let x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;
    for(let i=0;i<N;i++){const n=d[i],c=n.__c||{ox:0,oy:0},g=n.__g||{mx:0,my:0},x=g.mx+c.ox,y=g.my+c.oy;
      if(x<x0)x0=x;if(x>x1)x1=x;if(y<y0)y0=y;if(y>y1)y1=y;}
    return x1<x0?null:[x0,y0,x1,y1];}

  function size(){
    const dpr=Math.min(window.devicePixelRatio||1,2),w=Math.max(2,Math.round(VW*dpr*adapt)),h=Math.max(2,Math.round(VH*dpr*adapt));DPR=w/VW;
    if(cv.width!==w||cv.height!==h){cv.width=w;cv.height=h;
      if(T_)Object.keys(T_).forEach(k=>free(T_[k]));
      T_={scene:fbo(w,h)};T_.nb=fbo(Math.max(2,w>>2),Math.max(2,h>>2));let pw=Math.max(2,w>>1),ph=Math.max(2,h>>1);T_.b1=fbo(pw,ph);
      pw=Math.max(2,pw>>1);ph=Math.max(2,ph>>1);T_.b2=fbo(pw,ph);}
    const lw=Math.round(VW*dpr),lh=Math.round(VH*dpr);
    if(lb.width!==lw||lb.height!==lh){lb.width=lw;lb.height=lh;}}

  function render(now){
    nowMs=now||performance.now();
    const cw=cv.clientWidth,ch=cv.clientHeight;
    if(cw>10&&ch>10&&(Math.abs(cw-VW)>1||Math.abs(ch-VH)>1)){VW=cw;VH=ch;}
    size();stepAnim(nowMs);
    if(!res||!T_)return;
    const W=cv.width,H=cv.height,zr=cam.z/z0,km=zr*1.15;
    if(lastZ>0)warp+=(Math.min(1,Math.abs(Math.log(cam.z/lastZ))*16)-warp)*0.22;lastZ=cam.z;   // 镜头一动，光线跟着来；停下就收
    const wp=Math.min(1.6,warp+(A.warpX||0));      // 加上页面按画面移动速度给的「穿梭」强度
    fc++;
    if(A.dbg.haze&&nebN&&(lite<2||fc%3===0)){const p=prog.neb,t=T_.nb;      // 星云：算在四分之一大小的图上；流畅动效下三帧算一次
      gl.bindFramebuffer(gl.FRAMEBUFFER,t.f);gl.viewport(0,0,t.w,t.h);gl.disable(gl.BLEND);gl.useProgram(p.p);
      gl.uniform2f(p.u.uRes,VW,VH);gl.uniform3f(p.u.uCam,cam.x,cam.y,cam.z);gl.uniform1f(p.u.uZr,zr);gl.uniform1f(p.u.uWarp,wp);
      gl.uniform1i(p.u.uGN,nebN);gl.uniform4fv(p.u.uGP,nebP);gl.uniform3fv(p.u.uGC,nebC);
      gl.bindVertexArray(quadVAO);gl.drawArrays(gl.TRIANGLE_STRIP,0,4);gl.bindVertexArray(null);}
    gl.bindFramebuffer(gl.FRAMEBUFFER,T_.scene.f);gl.viewport(0,0,W,H);
    gl.clearColor(0,0,0,1);gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE);gl.disable(gl.DEPTH_TEST);
    if(lite<2&&A.dbg.stars){const p=prog.star;gl.useProgram(p.p);
      gl.uniform2f(p.u.uRes,VW,VH);gl.uniform3f(p.u.uCam,cam.x,cam.y,cam.z);gl.uniform1f(p.u.uRot,rot);
      gl.uniform1f(p.u.uZr,zr);gl.uniform1f(p.u.uDpr,DPR);gl.uniform1f(p.u.uSec,sec);gl.uniform1f(p.u.uWarp,wp);
      gl.bindVertexArray(res.stVAO);
      if(wp>0.02){gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,res.iStL);gl.drawElements(gl.LINES,res.nstar*2,gl.UNSIGNED_SHORT,0);}
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,res.iSt);gl.drawElements(gl.POINTS,res.nstar,gl.UNSIGNED_SHORT,0);gl.bindVertexArray(null);}
    if(N){
      /* 这一帧每个点的位置整包交给显卡 */
      gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,res.tPos);
      gl.texSubImage2D(gl.TEXTURE_2D,0,0,0,res.pper,1024,gl.RG,gl.FLOAT,A.pos);
      gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,res.tLK);
      gl.activeTexture(gl.TEXTURE2);gl.bindTexture(gl.TEXTURE_2D,res.tLS);
      const common=u=>{gl.uniform1i(u.uPos,0);gl.uniform1i(u.uPper,res.pper);
        if(u.uLK!==undefined){gl.uniform1i(u.uLK,1);gl.uniform1i(u.uLS,2);gl.uniform1i(u.uLKper,res.lkper);gl.uniform1i(u.uLSper,res.lkper);}
        gl.uniform2f(u.uRes,VW,VH);gl.uniform3f(u.uCam,cam.x,cam.y,cam.z);};
      const ti=km<1.3?0:km<2.4?1:km<4?2:3;if(ti!==res.tier||(!A.cull&&res.culledOn))setTier(ti);      // 剔过线之后又回到全貌：把整档的线放回去
      if(res.up&&(res.up[0]!==res.tier||res.up[1]!==(lite<2?0:2))){for(let c=0;c<3;c++)upLines(c,res.nvis[c],res.bLv[c],res.tier,lite);res.up=null;res.culledOn=0;}   // 流畅动效开关变了：按新的段数重传一遍
      const nd=res.nd,nv=res.nvis;nd[0]=nv[0];nd[1]=nv[1];nd[2]=nv[2];res.culled=0;
      if(A.cull&&A.sxy){                    // 两端都在画面外同一侧的线不交给显卡（页面给的屏幕位置，单位是 CSS 像素）；弧线会往外鼓，留的边按线长放
        const sxy=A.sxy,eA=res.eA,eB=res.eB,x1=VW,y1=VH;
        for(let c=0;c<3;c++){const bl=res.bLv[c],L=res.bLc[c],n=nv[c],k=res.seg[c]*2;let m=0,o=0;
          for(let v=0;v<n;v++){const li=bl[v],a=eA[li]*2,b=eB[li]*2,ax=sxy[a],ay=sxy[a+1],bx=sxy[b],by=sxy[b+1];
            const mg=60+(Math.abs(ax-bx)+Math.abs(ay-by))*0.16;
            if((ax<-mg&&bx<-mg)||(ax>x1+mg&&bx>x1+mg)||(ay<-mg&&by<-mg)||(ay>y1+mg&&by>y1+mg))continue;
            for(let j=0;j<k;j++)L[o++]=li;m++;}
          nd[c]=m;res.culled+=n-m;gl.bindBuffer(gl.ARRAY_BUFFER,res.bL[c]);gl.bufferData(gl.ARRAY_BUFFER,L.subarray(0,o),gl.DYNAMIC_DRAW);}
        res.culledOn=1;}
      else res.culledOn=0;
      if(A.dbg.lines){const p=prog.line;gl.useProgram(p.p);common(p.u);
        gl.uniform1f(p.u.uZr,zr);gl.uniform1f(p.u.uSelOn,A.selOn?1:0);
        for(let c=0;c<3;c++){if(!nd[c])continue;gl.uniform1f(p.u.uSeg,res.seg[c]);gl.bindVertexArray(res.lVAO[c]);gl.drawArrays(gl.LINES,0,nd[c]*res.seg[c]*2);}
        gl.bindVertexArray(null);}
      if(A.dbg.nodes){const p=prog.node;gl.useProgram(p.p);common(p.u);
        gl.uniform1f(p.u.uZr,zr);gl.uniform1f(p.u.uDpr,DPR);gl.uniform1f(p.u.uNow,nowMs);gl.uniform1f(p.u.uSec,sec);gl.uniform1f(p.u.uDim,dim);gl.uniform1f(p.u.uLite,lite);
        gl.uniform3fv(p.u.uGalCol,res.col);
        gl.bindVertexArray(res.nVAO);gl.drawArrays(gl.POINTS,0,N);gl.bindVertexArray(null);}
      if(wp>0.04&&A.dbg.nodes){const p=prog.strk;gl.useProgram(p.p);common(p.u);gl.uniform1f(p.u.uWarp,wp);gl.uniform3fv(p.u.uGalCol,res.col);
        gl.bindVertexArray(res.kVAO);gl.drawArrays(gl.LINES,0,N*2);gl.bindVertexArray(null);}      // 穿梭：星点拖出尾巴
      if(NSIG&&lite<2&&A.dbg.sig){const p=prog.sig;gl.useProgram(p.p);common(p.u);
        gl.uniform1f(p.u.uSec,sec);gl.uniform1f(p.u.uZr,zr);gl.uniform1f(p.u.uDpr,DPR);
        gl.bindVertexArray(res.sVAO);gl.drawArrays(gl.POINTS,0,NSIG);gl.bindVertexArray(null);}
    }
    gl.disable(gl.BLEND);
    /* --- 后期：辉光 + 合成 --- */
    const pass=(t,p,src,sw,sh)=>{gl.bindFramebuffer(gl.FRAMEBUFFER,t.f);gl.viewport(0,0,t.w,t.h);gl.useProgram(p.p);
      gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,src);gl.uniform1i(p.u.uT,0);gl.uniform2f(p.u.uPx,1/sw,1/sh);
      gl.bindVertexArray(quadVAO);gl.drawArrays(gl.TRIANGLE_STRIP,0,4);gl.bindVertexArray(null);};
    if(lite<2&&A.dbg.bloom){pass(T_.b1,prog.pre,T_.scene.t,W,H);
      pass(T_.b2,prog.down,T_.b1.t,T_.b1.w,T_.b1.h);
      gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE);
      pass(T_.b1,prog.up,T_.b2.t,T_.b2.w,T_.b2.h);
      gl.disable(gl.BLEND);}
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.viewport(0,0,W,H);gl.useProgram(prog.comp.p);
    gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,T_.scene.t);gl.uniform1i(prog.comp.u.uScene,0);
    gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,(lite<2?T_.b1:T_.b2).t);gl.uniform1i(prog.comp.u.uBloom,1);
    gl.activeTexture(gl.TEXTURE2);gl.bindTexture(gl.TEXTURE_2D,T_.nb.t);gl.uniform1i(prog.comp.u.uNebT,2);
    gl.uniform2f(prog.comp.u.uRes,W,H);gl.uniform1f(prog.comp.u.uBloomK,lite>=2?0.0:0.75);
    gl.bindVertexArray(quadVAO);gl.drawArrays(gl.TRIANGLE_STRIP,0,4);gl.bindVertexArray(null);
    if(A.overlay)A.overlay(ctx,VW,VH);
    /* 帧率：连续慢就降分辨率，流畅了再升回去 */
    fps.n++;if(!fps.t)fps.t=nowMs;
    if(nowMs-fps.t>1500){fps.v=fps.n*1000/(nowMs-fps.t);fps.n=0;fps.t=nowMs;
      if(A.freeze)return;
      if(fps.v<30&&adapt>(lite>=2?0.5:0.66)){adapt=adapt>0.9?0.8:(adapt>0.7?0.66:0.5);size();}   // 连一秒半都不到 30 帧：降一档；已是流畅动效还慢，降到一半
      else if(fps.v>46&&adapt<1){adapt=adapt<0.7?0.8:1;size();}}           // 流畅了：一档一档升回去
  }

  A.graphData=d=>{if(!d)return data;return rebuild(d);};
  A.zoom=(k,dur)=>{if(k==null)return cam.z;setCam(k,cam.x,cam.y,dur||0);return A;};
  A.centerAt=(x,y,dur)=>{if(x==null)return {x:cam.x,y:cam.y};setCam(cam.z,x,y,dur||0);return A;};
  A.width=w=>{if(w!=null){VW=Math.max(10,w);size();return A;}return VW;};
  A.height=h=>{if(h!=null){VH=Math.max(10,h);size();return A;}return VH;};
  A.resize=(w,h)=>{VW=Math.max(10,w);VH=Math.max(10,h);size();return A;};
  A.pauseAnimation=()=>{A.paused=true;};
  A.resumeAnimation=()=>{A.paused=false;};
  A.isEngineRunning=()=>true;
  A.d3Force=()=>({strength(){return this;}});
  A.d3ReheatSimulation=()=>{};
  A.zoomToFit=(ms,pad)=>{const b=bounds();if(!b)return A;const p=pad||40,z=Math.min((VW-p*2)/Math.max(b[2]-b[0],1),(VH-p*2)/Math.max(b[3]-b[1],1));
    setCam(Math.max(0.02,Math.min(14,z)),(b[0]+b[2])/2,(b[1]+b[3])/2,ms||0);return A;};
  /* 页面每帧给的：背景星转到的角度、内部时间（闪烁、光点用它）；基准缩放（适配全图时的倍数）、流畅模式 */
  A.setRot=r=>{rot=r||0;return A;};
  A.setTime=t=>{sec=t||0;return A;};
  A.context=o=>{if(o&&o.z0>0)z0=o.z0;if(o)lite=o.lite||0;if(o&&o.dim>0)dim=o.dim;return A;};
  /* 点和线的状态（0 平时 1 选中 2 邻居/相连 3 压暗）：悬停、聚焦变了才调 */
  A.setState=(nst,lst,selOn)=>{A.selOn=!!selOn;if(!res)return A;
    if(nst){for(let i=0;i<N;i++)res.attr[i*7+4]=nst[i];
      gl.bindBuffer(gl.ARRAY_BUFFER,res.bN);gl.bufferSubData(gl.ARRAY_BUFFER,0,res.attr);}
    if(lst){gl.bindTexture(gl.TEXTURE_2D,res.tLS);gl.texSubImage2D(gl.TEXTURE_2D,0,0,0,res.lkper,1024,gl.RED,gl.FLOAT,lst);}
    return A;};
  /* 星云：页面每帧给每个星系此刻的位置、半径、强度、它是第几个星系（5 个数一个）；颜色取星系自己的 */
  A.setNebulae=(rec,cnt)=>{nebN=Math.min(cnt||0,MAXGAL);for(let i=0;i<nebN;i++){nebP[i*4]=rec[i*5];nebP[i*4+1]=rec[i*5+1];nebP[i*4+2]=rec[i*5+2];nebP[i*4+3]=rec[i*5+3];
    const g=Math.max(0,Math.min(MAXGAL-1,rec[i*5+4]|0));nebC[i*3]=res.col[g*3];nebC[i*3+1]=res.col[g*3+1];nebC[i*3+2]=res.col[g*3+2];}return A;};
  A.render=now=>{render(now);return A;};
  A.setAdapt=v=>{adapt=Math.max(0.3,Math.min(1,v));size();return A;};      // 量帧率用：把内部分辨率定在某一档（配合 freeze）
  A.stats=()=>({fps:+fps.v.toFixed(1),adapt:+adapt.toFixed(2),hdr:HDR,nodes:N,links:M,drawn:res?res.nd[0]+res.nd[1]+res.nd[2]:0,culled:res?res.culled:0,tier:res?res.tier:-1,sig:NSIG,w:VW,h:VH});
  A.destroy=()=>{freeRes();if(T_)Object.keys(T_).forEach(k=>free(T_[k]));T_=null;
    try{gl.getExtension('WEBGL_lose_context').loseContext();}catch(e){}cv.remove();lb.remove();};

  /* ---------- 指针：拖动平移、双指缩放、松手后滑一段（滚轮由页面自己的惯性推进接管） ---------- */
  const ptrs=new Map();let pinch0=null,last=0,vel={x:0,y:0,t:0};
  const r=()=>cv.getBoundingClientRect();
  cv.addEventListener('pointerdown',e=>{try{cv.setPointerCapture(e.pointerId);}catch(_){}
    ptrs.set(e.pointerId,{x:e.clientX,y:e.clientY});anim=null;last=0;
    if(ptrs.size===2){const a=[...ptrs.values()];pinch0={d:Math.max(20,Math.hypot(a[0].x-a[1].x,a[0].y-a[1].y)),z:cam.z};}});
  cv.addEventListener('pointermove',e=>{const p=ptrs.get(e.pointerId);if(!p)return;
    const dx=e.clientX-p.x,dy=e.clientY-p.y;p.x=e.clientX;p.y=e.clientY;
    if(ptrs.size===1){cam.x-=dx/cam.z;cam.y-=dy/cam.z;const t=performance.now();vel={x:dx/Math.max(1,t-vel.t),y:dy/Math.max(1,t-vel.t),t:t};last=t;}
    else if(ptrs.size===2&&pinch0){const a=[...ptrs.values()],d=Math.max(20,Math.hypot(a[0].x-a[1].x,a[0].y-a[1].y)),b=r();
      const mx=(a[0].x+a[1].x)/2-b.left,my=(a[0].y+a[1].y)/2-b.top,oz=cam.z,nz=Math.max(0.02,Math.min(14,pinch0.z*d/pinch0.d));
      const wx=(mx-VW/2)/oz+cam.x,wy=(my-VH/2)/oz+cam.y;cam.z=nz;cam.x=wx-(mx-VW/2)/nz;cam.y=wy-(my-VH/2)/nz;}});
  const up=e=>{ptrs.delete(e.pointerId);if(ptrs.size<2)pinch0=null;
    if(ptrs.size===0&&last&&performance.now()-last<60)inertia();};
  cv.addEventListener('pointerup',up);cv.addEventListener('pointercancel',up);
  cv.addEventListener('wheel',e=>{e.preventDefault();
    const b=r(),mx=e.clientX-b.left,my=e.clientY-b.top,oz=cam.z;
    const nz=Math.max(0.02,Math.min(14,oz*Math.exp(-e.deltaY*(e.deltaMode?0.06:0.0022))));
    const wx=(mx-VW/2)/oz+cam.x,wy=(my-VH/2)/oz+cam.y;cam.z=nz;cam.x=wx-(mx-VW/2)/nz;cam.y=wy-(my-VH/2)/nz;},{passive:false});
  function inertia(){const t0=performance.now(),v={x:vel.x,y:vel.y};
    const step=()=>{const now=performance.now(),dt=(now-t0)/1000,k=Math.exp(-dt*3.4);
      cam.x-=v.x*k*16/cam.z;cam.y-=v.y*k*16/cam.z;if(k>0.04&&!ptrs.size&&!anim)requestAnimationFrame(step);};requestAnimationFrame(step);}
  return A;
}
GraphGL.supported=function(){try{if(!window.WebGL2RenderingContext)return false;const c=document.createElement('canvas');
  const g=c.getContext('webgl2');if(!g)return false;const e=g.getExtension('WEBGL_lose_context');if(e)e.loseContext();return true;}catch(e){return false;}};
window.GraphGL=GraphGL;
})();
