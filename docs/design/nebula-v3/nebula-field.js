/* 知识宇宙 v3 · 静态稿专用 WebGL2 光场
 *
 * 只服务于 docs/design/nebula-v3 的三张静态设计稿，不接运行代码。
 * 三层渲染：
 *   1) 整屏星云着色器：程序化气团 + 旋臂 + 丝絮（fbm / ridged noise），不是贴图。
 *   2) 粒子着色器：所有光点用软高斯轮廓；L0–L3 用尺寸、密度、光晕、星芒分级。
 *   3) 光丝着色器：带截面衰减、沿线噪声、首尾淡出和色温梯度的 ribbon，
 *      不是 1px 硬线；可选辉光（bright / downsample / upsample）。
 *
 * API：NebulaField.render(canvas, scene)
 *   scene = {
 *     width, height, dpr,
 *     background: { enabled, galaxies, dust },
 *     particles: [{ x, y, size, alpha, color, spike, seed, soft }],
 *     ribbons: [{ points, width, alpha, color, layer, seed, closed, taper }]
 *   }
 * 颜色统一用 [r,g,b] 0..1（屏幕空间亮度的近似值，留在 HDR 里最后压缩）。
 */
(function () {
  'use strict';
  var TAU = Math.PI * 2;
  var MAX_GAL = 3;

  var BG_FS = [
    '#version 300 es',
    'precision highp float;',
    'in vec2 vUV;',
    'uniform vec2 uRes;',
    'uniform vec3 uBg;',
    'uniform float uBgDust;',
    'uniform int uGN;',
    'uniform vec4 uGA[' + MAX_GAL + '];',
    'uniform vec4 uGB[' + MAX_GAL + '];',
    'uniform vec4 uGC[' + MAX_GAL + '];',
    'uniform vec3 uGLo[' + MAX_GAL + '];',
    'uniform vec3 uGHi[' + MAX_GAL + '];',
    'out vec4 o;',
    'float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453123);}',
    'float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.0-2.0*f);',
    '  return mix(mix(hash(i),hash(i+vec2(1.0,0.0)),f.x),mix(hash(i+vec2(0.0,1.0)),hash(i+vec2(1.0,1.0)),f.x),f.y);}',
    'float fbm(vec2 p){float v=0.0,a=0.5;',
    '  for(int i=0;i<4;i++){v+=a*noise(p);p=mat2(0.80,0.60,-0.60,0.80)*p*2.03+vec2(1.7,9.2);a*=0.5;}return v;}',
    'float fbm3(vec2 p){float v=0.0,a=0.5;',
    '  for(int i=0;i<3;i++){v+=a*noise(p);p=mat2(0.80,0.60,-0.60,0.80)*p*2.03+vec2(1.7,9.2);a*=0.5;}return v;}',
    'void main(){',
    '  vec2 screen=vec2(vUV.x*uRes.x,(1.0-vUV.y)*uRes.y);',
    '  vec2 q=(vUV-0.5)*vec2(uRes.x/uRes.y,1.0);',
    '  float r2=dot(q,q);',
    '  vec3 col=mix(uBg,vec3(0.002,0.003,0.008),smoothstep(0.0,0.95,r2));',
    /* 很淡的域间尘埃：不能盖过星系，但让空处不是纯黑 */
    '  vec2 w=screen*0.00165;',
    '  float veil=fbm3(w+vec2(11.3,3.1));',
    '  float veil2=fbm3(w*1.63-vec2(4.1,7.2));',
    '  col+=vec3(0.021,0.014,0.039)*pow(veil,2.15)*uBgDust;',
    '  col+=vec3(0.006,0.016,0.030)*pow(veil2,2.1)*uBgDust;',
    '  for(int i=0;i<' + MAX_GAL + ';i++){',
    '    if(i>=uGN)break;',
    '    vec4 A=uGA[i],B=uGB[i],C=uGC[i];',
    '    vec2 d=screen-A.xy;',
    '    float cr=cos(-A.w),sr=sin(-A.w);',
    '    vec2 p=vec2(d.x*cr-d.y*sr,d.x*sr+d.y*cr);',
    '    p.y/=max(B.x,0.25);',
    '    vec2 loc=p/max(A.z,1.0);',
    '    float rr=length(loc);',
    '    if(rr>2.30)continue;',
    '    float r=max(rr,0.14);',
    '    float th=atan(loc.y,loc.x);',
    '    float ap=th-B.y*log(r)-B.z;',
    '    float arm=pow(0.5+0.5*cos(2.0*ap),max(C.y,0.8));',
    '    float armWide=pow(0.5+0.5*cos(2.0*ap),1.25);',
    '    float armM=mix(armWide,arm,0.70);',
    /* 三个尺度：大团 → 中云 → 细丝；被上一层扰动的 ridged noise 才会长出“丝絮” */
    '    float n1=fbm3(loc*2.25+vec2(C.x,C.x*0.37));',
    '    float n2=fbm3(loc*5.80+vec2(C.x*1.7+3.2,C.x*0.81)+n1*1.25);',
    '    float n3=fbm3(loc*12.7+vec2(C.x*0.4,C.x*2.1)+n2*1.15);',
    '    float n4=fbm3(loc*27.0+vec2(C.x*1.3,C.x*0.5)+n3*1.1);',
    '    float ridge1=pow(1.0-abs(2.0*n2-1.0),3.0);',
    '    float ridge2=pow(1.0-abs(2.0*n3-1.0),5.0);',
    '    float ridge3=pow(1.0-abs(2.0*n4-1.0),6.0);',
    '    float rad=1.02+0.25*(n1-0.5)+0.12*(n2-0.5);',
    '    float outer=exp(-pow(rr/max(rad,0.85),4.0));',
    '    float disk=exp(-rr*2.00);',
    '    float bulge=exp(-rr*rr*max(C.z,5.0));',
    '    float halo=exp(-rr*rr*0.82);',
    '    float armVis=smoothstep(0.08,0.30,rr);',
    '    float dens=(armM*disk*1.42*armVis+bulge*0.22+disk*0.10)*(0.52+0.90*n1);',
    '    float threads=(ridge1*0.52+ridge2*0.30+ridge3*0.18)*(0.22+0.78*armM)*armVis*exp(-rr*1.85);',
    /* 暗尘带：比亮臂往里错开一点，压掉亮度而不是叠一块黑 */
    '    float lane=pow(0.5+0.5*cos(2.0*(ap+0.60)),2.25)*exp(-rr*2.05)*(0.30+0.70*n2);',
    '    float heat=clamp(bulge*0.6+arm*0.45+ridge1*0.35,0.0,1.0);',
    '    vec3 tint=mix(uGLo[i],uGHi[i],heat);',
    '    float bright=dens*0.50+threads*1.18+bulge*0.16+halo*0.045;',
    '    bright*=1.0-C.w*lane;',
    '    bright*=outer;',
    '    col+=tint*bright*B.w;',
    '  }',
    '  o=vec4(col,1.0);',
    '}'
  ].join('\n');

  var QUAD_VS = [
    '#version 300 es',
    'precision highp float;',
    'layout(location=0) in vec2 aP;',
    'out vec2 vUV;',
    'void main(){vUV=aP*0.5+0.5;gl_Position=vec4(aP,0.0,1.0);}'
  ].join('\n');

  var SPRITE_VS = [
    '#version 300 es',
    'precision highp float;',
    'layout(location=0) in vec2 aPos;',
    'layout(location=1) in float aSize;',
    'layout(location=2) in float aAlpha;',
    'layout(location=3) in vec3 aColor;',
    'layout(location=4) in float aSpike;',
    'layout(location=5) in float aSeed;',
    'layout(location=6) in float aSoft;',
    'uniform vec2 uRes;',
    'uniform float uDpr;',
    'out vec4 vColor;',
    'out float vSpike;',
    'out float vSoft;',
    'out float vSeed;',
    'void main(){',
    '  vec2 c=aPos/uRes*2.0-1.0;',
    '  gl_Position=vec4(c.x,-c.y,0.0,1.0);',
    '  gl_PointSize=max(1.0,aSize*uDpr);',
    '  vColor=vec4(aColor,aAlpha);',
    '  vSpike=aSpike;vSoft=aSoft;vSeed=aSeed;',
    '}'
  ].join('\n');

  var SPRITE_FS = [
    '#version 300 es',
    'precision highp float;',
    'in vec4 vColor;',
    'in float vSpike;',
    'in float vSoft;',
    'in float vSeed;',
    'out vec4 o;',
    'float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453123);}',
    'float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.0-2.0*f);',
    '  return mix(mix(hash(i),hash(i+vec2(1.0,0.0)),f.x),mix(hash(i+vec2(0.0,1.0)),hash(i+vec2(1.0,1.0)),f.x),f.y);}',
    'float fbm3(vec2 p){float v=0.0,a=0.5;',
    '  for(int i=0;i<3;i++){v+=a*noise(p);p=mat2(0.80,0.60,-0.60,0.80)*p*2.03+vec2(1.7,9.2);a*=0.5;}return v;}',
    'void main(){',
    '  vec2 q=gl_PointCoord*2.0-1.0;',
    '  float d=length(q);',
    '  if(d>1.0)discard;',
    '  float r2=d*d;',
    '  float core=exp(-r2*24.0);',
    '  float halo=exp(-r2*4.2);',
    '  float a;',
    '  if(vSoft>0.5){',
    /* 大光晕：云团边缘被噪声撕开，不像一个圆盘 */
    '    float n=fbm3(q*1.85+vec2(vSeed*7.1,vSeed*2.7));',
    '    float edge=smoothstep(1.0,0.12,d+(n-0.5)*0.42);',
    '    a=halo*edge*(0.55+0.75*n);',
    '  }else{',
    '    a=core+halo*0.145;',
    '  }',
    '  if(vSpike>0.0){',
    '    vec2 aq=abs(q);',
    '    float streak=exp(-aq.x*24.0)*exp(-aq.y*aq.y*68.0)+exp(-aq.y*24.0)*exp(-aq.x*aq.x*68.0);',
    '    a+=streak*vSpike*0.38;',
    '  }',
    '  a*=vColor.a;',
    '  o=vec4(vColor.rgb*a,a);',
    '}'
  ].join('\n');

  var FIL_VS = [
    '#version 300 es',
    'precision highp float;',
    'layout(location=0) in vec2 aPos;',
    'layout(location=1) in float aT;',
    'layout(location=2) in float aSide;',
    'layout(location=3) in float aAlpha;',
    'layout(location=4) in vec3 aColor;',
    'layout(location=5) in float aLayer;',
    'layout(location=6) in float aSeed;',
    'uniform vec2 uRes;',
    'out float vT;',
    'out float vSide;',
    'out float vAlpha;',
    'out vec3 vColor;',
    'out float vLayer;',
    'out float vSeed;',
    'void main(){',
    '  vec2 c=aPos/uRes*2.0-1.0;',
    '  gl_Position=vec4(c.x,-c.y,0.0,1.0);',
    '  vT=aT;vSide=aSide;vAlpha=aAlpha;vColor=aColor;vLayer=aLayer;vSeed=aSeed;',
    '}'
  ].join('\n');

  var FIL_FS = [
    '#version 300 es',
    'precision highp float;',
    'in float vT;',
    'in float vSide;',
    'in float vAlpha;',
    'in vec3 vColor;',
    'in float vLayer;',
    'in float vSeed;',
    'out vec4 o;',
    'float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453123);}',
    'float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.0-2.0*f);',
    '  return mix(mix(hash(i),hash(i+vec2(1.0,0.0)),f.x),mix(hash(i+vec2(0.0,1.0)),hash(i+vec2(1.0,1.0)),f.x),f.y);}',
    'float fbm3(vec2 p){float v=0.0,a=0.5;',
    '  for(int i=0;i<3;i++){v+=a*noise(p);p=mat2(0.80,0.60,-0.60,0.80)*p*2.03+vec2(1.7,9.2);a*=0.5;}return v;}',
    'void main(){',
    '  float across=abs(vSide);',
    '  float prof=exp(-across*across*3.25);',
    '  if(vLayer>2.5){',
    /* 轨道/脉冲环：没有首尾，不参与丝絮噪声，只保留软截面 */
    '    float a=exp(-across*across*4.0)*vAlpha;',
    '    o=vec4(vColor*a,a);',
    '    return;',
    '  }',
    /* 两端缓慢淡出；光丝不是从节点“接”出来的，而是从星云里浮出来 */
    '  float fade=smoothstep(0.0,0.30,vT)*(1.0-smoothstep(0.70,1.0,vT));',
    '  float n1=fbm3(vec2(vT*4.4+vSeed*13.0,vSeed*7.0));',
    '  float n2=fbm3(vec2(vT*10.0-vSeed*5.0,vSeed*11.0+3.0));',
    '  float ridge=pow(1.0-abs(2.0*n1-1.0),2.0);',
    '  float breakup=(0.32+0.68*ridge)*(0.70+0.30*n2);',
    '  float a=prof*fade*breakup*vAlpha;',
    '  vec3 col=mix(vColor,vec3(0.82,0.92,1.0),0.16*prof);',
    '  o=vec4(col*a,a);',
    '}'
  ].join('\n');

  var PRE_FS = [
    '#version 300 es',
    'precision highp float;',
    'in vec2 vUV;',
    'uniform sampler2D uT;',
    'uniform float uTh;',
    'uniform float uGain;',
    'out vec4 o;',
    'void main(){',
    '  vec3 c=min(texture(uT,vUV).rgb,vec3(4.0));',
    '  float l=max(c.r,max(c.g,c.b));',
    '  c*=smoothstep(uTh,uTh*1.85,l)*uGain;',
    '  o=vec4(c,1.0);',
    '}'
  ].join('\n');

  var DOWN_FS = [
    '#version 300 es',
    'precision highp float;',
    'in vec2 vUV;',
    'uniform sampler2D uT;',
    'uniform vec2 uPx;',
    'out vec4 o;',
    'void main(){',
    '  vec2 h=uPx*0.5;',
    '  vec3 c=(texture(uT,vUV+vec2(-h.x,-h.y)).rgb+texture(uT,vUV+vec2(h.x,-h.y)).rgb+texture(uT,vUV+vec2(-h.x,h.y)).rgb+texture(uT,vUV+vec2(h.x,h.y)).rgb)*0.25;',
    '  o=vec4(c,1.0);',
    '}'
  ].join('\n');

  var UP_FS = [
    '#version 300 es',
    'precision highp float;',
    'in vec2 vUV;',
    'uniform sampler2D uT;',
    'uniform vec2 uPx;',
    'out vec4 o;',
    'void main(){',
    '  vec2 h=uPx*0.5;',
    '  vec3 c=(texture(uT,vUV+vec2(-h.x,-h.y)).rgb+texture(uT,vUV+vec2(h.x,-h.y)).rgb+texture(uT,vUV+vec2(-h.x,h.y)).rgb+texture(uT,vUV+vec2(h.x,h.y)).rgb)*0.25;',
    '  o=vec4(c,1.0);',
    '}'
  ].join('\n');

  var COMP_FS = [
    '#version 300 es',
    'precision highp float;',
    'in vec2 vUV;',
    'uniform sampler2D uScene;',
    'uniform sampler2D uBloom;',
    'uniform vec2 uRes;',
    'uniform float uBloomK;',
    'uniform float uExposure;',
    'uniform float uVignette;',
    'uniform float uSaturation;',
    'out vec4 o;',
    'void main(){',
    '  vec3 sc=texture(uScene,vUV).rgb;',
    '  vec3 bl=texture(uBloom,vUV).rgb;',
    '  vec3 c=sc+bl*uBloomK;',
    '  c*=uExposure;',
    '  c=c/(1.0+c*0.22);',
    '  float l=dot(c,vec3(0.30,0.52,0.18));',
    '  c=mix(vec3(l),c,uSaturation);',
    '  vec2 q=(vUV-0.5)*vec2(uRes.x/uRes.y,1.0);',
    '  float r2=dot(q,q);',
    '  c*=1.0-clamp(r2*0.62,0.0,1.0)*uVignette;',
    '  o=vec4(max(c,0.0),1.0);',
    '}'
  ].join('\n');

  function compile(gl, type, src) {
    var s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
      throw new Error('nebula-field shader: ' + gl.getShaderInfoLog(s));
    }
    return s;
  }

  function program(gl, vsSrc, fsSrc) {
    var p = gl.createProgram();
    gl.attachShader(p, compile(gl, gl.VERTEX_SHADER, vsSrc));
    gl.attachShader(p, compile(gl, gl.FRAGMENT_SHADER, fsSrc));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
      throw new Error('nebula-field link: ' + gl.getProgramInfoLog(p));
    }
    var u = {};
    var n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
    for (var i = 0; i < n; i++) {
      var info = gl.getActiveUniform(p, i);
      u[info.name] = gl.getUniformLocation(p, info.name);
    }
    return { p: p, u: u };
  }

  function fbo(gl, w, h, hdr) {
    var t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texImage2D(gl.TEXTURE_2D, 0, hdr ? gl.RGBA16F : gl.RGBA8, w, h, 0, gl.RGBA, hdr ? gl.HALF_FLOAT : gl.UNSIGNED_BYTE, null);
    var f = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, f);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    return { f: f, t: t, w: w, h: h };
  }

  function ribbonData(ribbons) {
    var out = [];
    for (var r = 0; r < ribbons.length; r++) {
      var s = ribbons[r];
      var pts = s.points;
      if (!pts || pts.length < 2) continue;
      var closed = !!s.closed;
      var n = pts.length;
      var segs = closed ? n : n - 1;
      var width = s.width == null ? 1 : s.width;
      var layer = s.layer == null ? 1 : s.layer;
      var seed = s.seed == null ? 0 : s.seed;
      var taper = s.taper == null ? (closed ? 0 : 0.55) : s.taper;
      var alphaFn = typeof s.alpha === 'function' ? s.alpha : null;
      var colorFn = typeof s.color === 'function' ? s.color : null;
      var baseAlpha = alphaFn ? 0 : (s.alpha == null ? 1 : s.alpha);
      var baseColor = [s.color ? s.color[0] : 1, s.color ? s.color[1] : 1, s.color ? s.color[2] : 1];
      var verts = [];
      for (var i = 0; i < n; i++) {
        var p = pts[i];
        var prev = pts[closed ? (i - 1 + n) % n : Math.max(0, i - 1)];
        var next = pts[closed ? (i + 1) % n : Math.min(n - 1, i + 1)];
        var tx = next[0] - prev[0], ty = next[1] - prev[1];
        var len = Math.hypot(tx, ty) || 1;
        tx /= len; ty /= len;
        var t = closed ? i / n : i / (n - 1);
        var wf = taper > 0 ? (1 - taper + taper * Math.sin(Math.PI * t)) : 1;
        var hw = width * 0.5 * wf;
        var a = alphaFn ? alphaFn(t) : baseAlpha;
        var c = colorFn ? colorFn(t) : baseColor;
        verts.push({
          t: t, x: p[0], y: p[1], nx: -ty, ny: tx, hw: hw, a: a,
          c: [c[0], c[1], c[2]]
        });
      }
      function push(v, side) {
        out.push(v.x + v.nx * v.hw * side, v.y + v.ny * v.hw * side,
          v.t, side, v.a, v.c[0], v.c[1], v.c[2], layer, seed);
      }
      for (var k = 0; k < segs; k++) {
        var a0 = verts[k], b0 = verts[(k + 1) % n];
        push(a0, 1); push(a0, -1); push(b0, 1);
        push(a0, -1); push(b0, -1); push(b0, 1);
      }
    }
    return new Float32Array(out);
  }

  function pointData(particles) {
    var out = new Float32Array(particles.length * 10);
    for (var i = 0; i < particles.length; i++) {
      var p = particles[i], o = i * 10;
      out[o] = p.x; out[o + 1] = p.y;
      out[o + 2] = p.size; out[o + 3] = p.alpha;
      out[o + 4] = p.color[0]; out[o + 5] = p.color[1]; out[o + 6] = p.color[2];
      out[o + 7] = p.spike || 0; out[o + 8] = p.seed || 0; out[o + 9] = p.soft || 0;
    }
    return out;
  }

  function render(canvas, scene) {
    var gl = canvas.getContext('webgl2', {
      alpha: false, antialias: false, depth: false, stencil: false,
      preserveDrawingBuffer: true, powerPreference: 'high-performance'
    });
    if (!gl) throw new Error('WebGL2 unavailable');

    var hdr = !!(gl.getExtension('EXT_color_buffer_float') || gl.getExtension('EXT_color_buffer_half_float'));
    var W = scene.width || 1440, H = scene.height || 900;
    var dpr = scene.dpr || Math.min(window.devicePixelRatio || 1, 2);
    var Wd = Math.max(2, Math.round(W * dpr)), Hd = Math.max(2, Math.round(H * dpr));
    canvas.width = Wd; canvas.height = Hd;

    var progBg = program(gl, QUAD_VS, BG_FS);
    var progP = program(gl, SPRITE_VS, SPRITE_FS);
    var progF = program(gl, FIL_VS, FIL_FS);
    var progPre = program(gl, QUAD_VS, PRE_FS);
    var progDown = program(gl, QUAD_VS, DOWN_FS);
    var progUp = program(gl, QUAD_VS, UP_FS);
    var progComp = program(gl, QUAD_VS, COMP_FS);

    var quadBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quadBuf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    var quadVao = gl.createVertexArray();
    gl.bindVertexArray(quadVao);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.bindVertexArray(null);

    var pData = pointData(scene.particles || []);
    var pBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, pBuf);
    gl.bufferData(gl.ARRAY_BUFFER, pData, gl.STATIC_DRAW);
    var pVao = gl.createVertexArray();
    gl.bindVertexArray(pVao);
    gl.bindBuffer(gl.ARRAY_BUFFER, pBuf);
    var stride = 40;
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, stride, 0);
    gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 1, gl.FLOAT, false, stride, 8);
    gl.enableVertexAttribArray(2); gl.vertexAttribPointer(2, 1, gl.FLOAT, false, stride, 12);
    gl.enableVertexAttribArray(3); gl.vertexAttribPointer(3, 3, gl.FLOAT, false, stride, 16);
    gl.enableVertexAttribArray(4); gl.vertexAttribPointer(4, 1, gl.FLOAT, false, stride, 28);
    gl.enableVertexAttribArray(5); gl.vertexAttribPointer(5, 1, gl.FLOAT, false, stride, 32);
    gl.enableVertexAttribArray(6); gl.vertexAttribPointer(6, 1, gl.FLOAT, false, stride, 36);
    gl.bindVertexArray(null);

    var rData = ribbonData(scene.ribbons || []);
    var rBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, rBuf);
    gl.bufferData(gl.ARRAY_BUFFER, rData, gl.STATIC_DRAW);
    var rVao = gl.createVertexArray();
    gl.bindVertexArray(rVao);
    gl.bindBuffer(gl.ARRAY_BUFFER, rBuf);
    var rStride = 40;
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, rStride, 0);
    gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 1, gl.FLOAT, false, rStride, 8);
    gl.enableVertexAttribArray(2); gl.vertexAttribPointer(2, 1, gl.FLOAT, false, rStride, 12);
    gl.enableVertexAttribArray(3); gl.vertexAttribPointer(3, 1, gl.FLOAT, false, rStride, 16);
    gl.enableVertexAttribArray(4); gl.vertexAttribPointer(4, 3, gl.FLOAT, false, rStride, 20);
    gl.enableVertexAttribArray(5); gl.vertexAttribPointer(5, 1, gl.FLOAT, false, rStride, 32);
    gl.enableVertexAttribArray(6); gl.vertexAttribPointer(6, 1, gl.FLOAT, false, rStride, 36);
    gl.bindVertexArray(null);

    var T = {};
    T.scene = fbo(gl, Wd, Hd, hdr);
    T.b1 = fbo(gl, Math.max(2, Wd >> 1), Math.max(2, Hd >> 1), hdr);
    T.b2 = fbo(gl, Math.max(2, Wd >> 2), Math.max(2, Hd >> 2), hdr);
    T.b3 = fbo(gl, Math.max(2, Wd >> 3), Math.max(2, Hd >> 3), hdr);

    function pass(target, prog, src, sw, sh) {
      gl.bindFramebuffer(gl.FRAMEBUFFER, target.f);
      gl.viewport(0, 0, target.w, target.h);
      gl.useProgram(prog.p);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, src);
      gl.uniform1i(prog.u.uT, 0);
      if (prog.u.uPx !== undefined) gl.uniform2f(prog.u.uPx, 1 / sw, 1 / sh);
      gl.bindVertexArray(quadVao);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.bindVertexArray(null);
    }

    gl.disable(gl.DEPTH_TEST);
    gl.disable(gl.CULL_FACE);
    gl.bindFramebuffer(gl.FRAMEBUFFER, T.scene.f);
    gl.viewport(0, 0, Wd, Hd);
    gl.clearColor(0, 0, 0, 1);
    gl.clear(gl.COLOR_BUFFER_BIT);

    /* 1. 整屏星云 */
    var bg = scene.background || {};
    if (bg.enabled !== false) {
      var gs = bg.galaxies || [];
      var gA = new Float32Array(MAX_GAL * 4), gB = new Float32Array(MAX_GAL * 4),
        gC = new Float32Array(MAX_GAL * 4), gLo = new Float32Array(MAX_GAL * 3),
        gHi = new Float32Array(MAX_GAL * 3);
      for (var i = 0; i < Math.min(gs.length, MAX_GAL); i++) {
        var g = gs[i], k4 = i * 4, k3 = i * 3;
        gA[k4] = g.x; gA[k4 + 1] = g.y; gA[k4 + 2] = g.R || g.r1 || 300; gA[k4 + 3] = g.rot || 0;
        gB[k4] = g.sy || 0.7; gB[k4 + 1] = g.twist || 2; gB[k4 + 2] = g.phase || 0; gB[k4 + 3] = g.intensity == null ? 1 : g.intensity;
        gC[k4] = g.seed || 0; gC[k4 + 1] = g.armSharp || 2; gC[k4 + 2] = g.coreK || 30; gC[k4 + 3] = g.dust == null ? 0.5 : g.dust;
        var lo = g.lo || [0.16, 0.2, 0.53], hi = g.hi || [0.62, 0.74, 1.0];
        gLo[k3] = lo[0]; gLo[k3 + 1] = lo[1]; gLo[k3 + 2] = lo[2];
        gHi[k3] = hi[0]; gHi[k3 + 1] = hi[1]; gHi[k3 + 2] = hi[2];
      }
      var bgc = bg.color || [0.0075, 0.0105, 0.023];
      gl.disable(gl.BLEND);
      gl.useProgram(progBg.p);
      gl.uniform2f(progBg.u.uRes, W, H);
      gl.uniform3f(progBg.u.uBg, bgc[0], bgc[1], bgc[2]);
      gl.uniform1f(progBg.u.uBgDust, bg.dust == null ? 1 : bg.dust);
      gl.uniform1i(progBg.u.uGN, Math.min(gs.length, MAX_GAL));
      gl.uniform4fv(progBg.u['uGA[0]'], gA);
      gl.uniform4fv(progBg.u['uGB[0]'], gB);
      gl.uniform4fv(progBg.u['uGC[0]'], gC);
      gl.uniform3fv(progBg.u['uGLo[0]'], gLo);
      gl.uniform3fv(progBg.u['uGHi[0]'], gHi);
      gl.bindVertexArray(quadVao);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.bindVertexArray(null);
    }

    /* 2. 粒子 + 光丝，全部加色 */
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    if (scene.particles && scene.particles.length) {
      gl.useProgram(progP.p);
      gl.uniform2f(progP.u.uRes, W, H);
      gl.uniform1f(progP.u.uDpr, dpr);
      gl.bindVertexArray(pVao);
      gl.drawArrays(gl.POINTS, 0, scene.particles.length);
      gl.bindVertexArray(null);
    }
    if (scene.ribbons && scene.ribbons.length && rData.length) {
      gl.useProgram(progF.p);
      gl.uniform2f(progF.u.uRes, W, H);
      gl.bindVertexArray(rVao);
      gl.drawArrays(gl.TRIANGLES, 0, rData.length / 11);
      gl.bindVertexArray(null);
    }
    gl.disable(gl.BLEND);

    /* 3. 辉光链：亮部 → 1/2 → 1/4 → 1/8，再叠回去 */
    var bl = scene.bloom || {};
    gl.useProgram(progPre.p);
    gl.uniform1f(progPre.u.uTh, bl.threshold == null ? 0.36 : bl.threshold);
    gl.uniform1f(progPre.u.uGain, bl.gain == null ? 0.95 : bl.gain);
    pass(T.b1, progPre, T.scene.t, Wd, Hd);
    pass(T.b2, progDown, T.b1.t, T.b1.w, T.b1.h);
    pass(T.b3, progDown, T.b2.t, T.b2.w, T.b2.h);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    pass(T.b2, progUp, T.b3.t, T.b3.w, T.b3.h);
    pass(T.b1, progUp, T.b2.t, T.b2.w, T.b2.h);
    gl.disable(gl.BLEND);

    /* 4. 合成 + 柔压缩 */
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, Wd, Hd);
    gl.useProgram(progComp.p);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, T.scene.t);
    gl.uniform1i(progComp.u.uScene, 0);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, T.b1.t);
    gl.uniform1i(progComp.u.uBloom, 1);
    gl.uniform2f(progComp.u.uRes, W, H);
    gl.uniform1f(progComp.u.uBloomK, bl.strength == null ? 0.9 : bl.strength);
    gl.uniform1f(progComp.u.uExposure, bl.exposure == null ? 1 : bl.exposure);
    gl.uniform1f(progComp.u.uVignette, bl.vignette == null ? 0.28 : bl.vignette);
    gl.uniform1f(progComp.u.uSaturation, bl.saturation == null ? 1.06 : bl.saturation);
    gl.bindVertexArray(quadVao);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.bindVertexArray(null);
    gl.flush();
  }

  window.NebulaField = { render: render };
})();
