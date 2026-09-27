/* Aajeevika Saathi - visual layer (no dependencies, ~12 KB).
 *
 * 1. Flowing "mitti" gradient background: domain-warped 3D noise in an earth palette, drawn at
 *    a fraction of screen resolution. Technique inspired by ruucm/shadergradient (MIT).
 * 2. Saathi's voice orb: a ray-marched, noise-displaced liquid-metal sphere whose motion follows
 *    the conversation state (idle / listening / speaking / thinking). Inspired by
 *    paper-design/liquid-logo.
 * 3. Liquid-glass surfaces are CSS (backdrop blur + SVG displacement), after dashersw/liquid-glass-js (MIT).
 *
 * Everything degrades to static CSS when WebGL is missing, the user prefers reduced motion,
 * Data Saver is on, the device is low on memory, or the page is opened with ?lite=1.
 * Simplex noise: Ian McEwan / Ashima Arts (MIT).
 */
(() => {
  const params = new URLSearchParams(location.search);
  const conn = navigator.connection || {};
  const lite =
    params.get("lite") === "1" ||
    matchMedia("(prefers-reduced-motion: reduce)").matches ||
    conn.saveData === true ||
    (navigator.deviceMemory && navigator.deviceMemory <= 2);
  const dark = () => matchMedia("(prefers-color-scheme: dark)").matches;

  const NOISE = `
  vec3 mod289(vec3 x){return x-floor(x*(1./289.))*289.;}
  vec4 mod289(vec4 x){return x-floor(x*(1./289.))*289.;}
  vec4 permute(vec4 x){return mod289(((x*34.)+1.)*x);}
  vec4 taylorInvSqrt(vec4 r){return 1.79284291400159-.85373472095314*r;}
  float snoise(vec3 v){
    const vec2 C=vec2(1./6.,1./3.);const vec4 D=vec4(0.,.5,1.,2.);
    vec3 i=floor(v+dot(v,C.yyy));vec3 x0=v-i+dot(i,C.xxx);
    vec3 g=step(x0.yzx,x0.xyz);vec3 l=1.-g;vec3 i1=min(g.xyz,l.zxy);vec3 i2=max(g.xyz,l.zxy);
    vec3 x1=x0-i1+C.xxx;vec3 x2=x0-i2+C.yyy;vec3 x3=x0-D.yyy;
    i=mod289(i);
    vec4 p=permute(permute(permute(i.z+vec4(0.,i1.z,i2.z,1.))+i.y+vec4(0.,i1.y,i2.y,1.))+i.x+vec4(0.,i1.x,i2.x,1.));
    float n_=.142857142857;vec3 ns=n_*D.wyz-D.xzx;
    vec4 j=p-49.*floor(p*ns.z*ns.z);vec4 x_=floor(j*ns.z);vec4 y_=floor(j-7.*x_);
    vec4 x=x_*ns.x+ns.yyyy;vec4 y=y_*ns.x+ns.yyyy;vec4 h=1.-abs(x)-abs(y);
    vec4 b0=vec4(x.xy,y.xy);vec4 b1=vec4(x.zw,y.zw);
    vec4 s0=floor(b0)*2.+1.;vec4 s1=floor(b1)*2.+1.;vec4 sh=-step(h,vec4(0.));
    vec4 a0=b0.xzyw+s0.xzyw*sh.xxyy;vec4 a1=b1.xzyw+s1.xzyw*sh.zzww;
    vec3 p0=vec3(a0.xy,h.x);vec3 p1=vec3(a0.zw,h.y);vec3 p2=vec3(a1.xy,h.z);vec3 p3=vec3(a1.zw,h.w);
    vec4 norm=taylorInvSqrt(vec4(dot(p0,p0),dot(p1,p1),dot(p2,p2),dot(p3,p3)));
    p0*=norm.x;p1*=norm.y;p2*=norm.z;p3*=norm.w;
    vec4 m=max(.6-vec4(dot(x0,x0),dot(x1,x1),dot(x2,x2),dot(x3,x3)),0.);m=m*m;
    return 42.*dot(m*m,vec4(dot(p0,x0),dot(p1,x1),dot(p2,x2),dot(p3,x3)));
  }`;

  const VERT = "attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}";

  const BG_FRAG = `precision mediump float;
  uniform vec2 uRes;uniform float uTime;uniform vec3 c0,c1,c2,c3;${NOISE}
  void main(){
    vec2 uv=gl_FragCoord.xy/uRes;
    vec2 p=uv*vec2(uRes.x/uRes.y,1.)*1.15;
    float t=uTime*.035;
    vec2 q=vec2(snoise(vec3(p,t)),snoise(vec3(p+vec2(5.2,1.3),t)));
    vec2 r=vec2(snoise(vec3(p+1.8*q+vec2(1.7,9.2),t*1.2)),snoise(vec3(p+1.8*q+vec2(8.3,2.8),t*1.2)));
    float n=snoise(vec3(p+1.6*r,t*.8));
    vec3 col=c0;
    col=mix(col,c1,smoothstep(-.2,.9,q.x)*.5);
    col=mix(col,c2,smoothstep(.15,.95,r.y)*.42);
    col=mix(col,c3,smoothstep(.45,1.,n)*.2);
    col*=1.-.18*length(uv-.5);          // soft vignette
    gl_FragColor=vec4(col,1.);
  }`;

  const ORB_FRAG = `precision mediump float;
  uniform vec2 uRes;uniform float uTime,uAmp,uFreq;uniform vec3 cA,cB,cC,cD;${NOISE}
  float map(vec3 p){
    float d=length(p)-.72;
    return d-uAmp*snoise(p*uFreq+vec3(0.,0.,uTime*.6))-uAmp*.18*snoise(p*uFreq*1.9-uTime*.4);
  }
  vec3 nrm(vec3 p){vec2 e=vec2(.002,0.);return normalize(vec3(map(p+e.xyy)-map(p-e.xyy),map(p+e.yxy)-map(p-e.yxy),map(p+e.yyx)-map(p-e.yyx)));}
  vec3 band(float x){ // liquid-metal reflections in the earth palette
    x=fract(x);
    vec3 c=mix(cA,cB,smoothstep(0.,.3,x));
    c=mix(c,cC,smoothstep(.3,.55,x));
    c=mix(c,cD,smoothstep(.55,.8,x));
    return mix(c,cA,smoothstep(.8,1.,x));
  }
  void main(){
    vec2 uv=(gl_FragCoord.xy*2.-uRes)/uRes.y;
    vec3 ro=vec3(0.,0.,2.4),rd=normalize(vec3(uv,-1.9));
    float t=0.,d;bool hit=false;
    for(int i=0;i<56;i++){vec3 p=ro+rd*t;d=map(p);if(d<.0015){hit=true;break;}t+=d*.7;if(t>4.)break;}
    if(!hit){gl_FragColor=vec4(0.);return;}
    vec3 p=ro+rd*t,n=nrm(p),rf=reflect(rd,n);
    float fres=pow(1.-max(dot(n,-rd),0.),2.2);
    vec3 col=band(.5+.45*rf.y+.18*snoise(rf*1.6+uTime*.15)+uTime*.02);
    col=mix(col,vec3(1.,.97,.9),fres*.6);
    float spec=pow(max(dot(rf,normalize(vec3(-.4,.8,.6))),0.),40.);
    col+=spec*.8;
    col=mix(col,vec3(.08,.07,.1),smoothstep(.2,.9,-n.y)*.25);  // grounding shadow underneath
    gl_FragColor=vec4(col,1.);
  }`;

  const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
  const PALETTE = {
    light: { bg: ["#efe7da", "#e8b89a", "#f0cf86", "#9aa9cf"], orb: ["#f6ead3", "#e0a236", "#c4532d", "#27407a"] },
    dark: { bg: ["#15120f", "#4a2418", "#4d3a12", "#16244a"], orb: ["#f3e3c3", "#e0a236", "#c4532d", "#3a5aa8"] },
  };

  function program(gl, frag) {
    const sh = (type, src) => {
      const s = gl.createShader(type);
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      return s;
    };
    const pr = gl.createProgram();
    gl.attachShader(pr, sh(gl.VERTEX_SHADER, VERT));
    gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, frag));
    gl.linkProgram(pr);
    gl.useProgram(pr);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(pr, "p");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    const u = {};
    return (name) => (u[name] ??= gl.getUniformLocation(pr, name));
  }

  function surface(canvas, frag, opts) {
    const gl = canvas.getContext("webgl", { premultipliedAlpha: false, alpha: !!opts.alpha, antialias: false, powerPreference: "low-power" });
    if (!gl) return null;
    let u;
    try { u = program(gl, frag); } catch (e) { console.warn("fx shader failed", e); return null; }
    return { canvas, gl, u, scale: opts.scale };
  }

  function size(s) {
    const r = s.canvas.getBoundingClientRect();
    const w = Math.max(1, Math.round(r.width * s.scale)), h = Math.max(1, Math.round(r.height * s.scale));
    if (s.canvas.width !== w || s.canvas.height !== h) { s.canvas.width = w; s.canvas.height = h; }
    s.gl.viewport(0, 0, w, h);
    return [w, h];
  }

  const visible = (el) => el && el.offsetParent !== null && !document.hidden;

  // ---- conversation state -> orb motion ----
  const MODES = {
    idle: { amp: 0.05, freq: 1.15, speed: 0.4 },
    listening: { amp: 0.12, freq: 1.6, speed: 1.4 },
    speaking: { amp: 0.085, freq: 1.35, speed: 0.95 },
    thinking: { amp: 0.07, freq: 2.0, speed: 2.2 },
  };
  let mode = "idle";
  const cur = { amp: 0.05, freq: 1.15, speed: 0.4 };
  let orbTime = 0;

  const Fx = {
    enabled: false,
    setMode(m) {
      mode = MODES[m] ? m : "idle";
      document.documentElement.dataset.voice = mode;
    },
  };
  window.SaathiFx = Fx;
  Fx.setMode("idle");

  function start() {
    if (lite) { document.documentElement.classList.add("fx-lite"); return; }
    const bgCanvas = document.getElementById("bg");
    const bg = bgCanvas && surface(bgCanvas, BG_FRAG, { scale: 0.35, alpha: false });
    const orbs = [...document.querySelectorAll("canvas[data-orb]")]
      .map((c) => surface(c, ORB_FRAG, { scale: Math.min(devicePixelRatio || 1, 2), alpha: true }))
      .filter(Boolean);
    if (!bg && !orbs.length) { document.documentElement.classList.add("fx-lite"); return; }
    Fx.enabled = true;
    document.documentElement.classList.add("fx-on");

    let last = performance.now(), t0 = last, lastBg = 0;
    const frame = (now) => {
      requestAnimationFrame(frame);
      if (document.hidden) return;
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      const pal = PALETTE[dark() ? "dark" : "light"];

      if (bg && now - lastBg > 50) { // background at ~20 fps is plenty for slow motion
        lastBg = now;
        const [w, h] = size(bg);
        const { gl, u } = bg;
        gl.uniform2f(u("uRes"), w, h);
        gl.uniform1f(u("uTime"), (now - t0) / 1000);
        ["c0", "c1", "c2", "c3"].forEach((k, i) => gl.uniform3fv(u(k), hex(pal.bg[i])));
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      }

      const target = MODES[mode];
      const k = 1 - Math.pow(0.02, dt); // smooth transitions between states
      for (const key of ["amp", "freq", "speed"]) cur[key] += (target[key] - cur[key]) * k;
      const pulse = mode === "speaking" ? 0.035 * Math.max(0, Math.sin(now / 110)) : 0;
      orbTime += dt * cur.speed;

      for (const o of orbs) {
        if (!visible(o.canvas)) continue;
        const [w, h] = size(o);
        const { gl, u } = o;
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT);
        gl.uniform2f(u("uRes"), w, h);
        gl.uniform1f(u("uTime"), orbTime);
        gl.uniform1f(u("uAmp"), cur.amp + pulse);
        gl.uniform1f(u("uFreq"), cur.freq);
        ["cA", "cB", "cC", "cD"].forEach((key, i) => gl.uniform3fv(u(key), hex(pal.orb[i])));
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      }
    };
    requestAnimationFrame(frame);
  }

  // Subtle 3D tilt for cards and language tiles (pointer devices only).
  function tilt() {
    if (lite || !matchMedia("(hover: hover)").matches) return;
    document.addEventListener("pointermove", (e) => {
      const el = e.target.closest(".tilt");
      if (!el) return;
      const r = el.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
      el.style.transform = `perspective(900px) rotateX(${(-y * 5).toFixed(2)}deg) rotateY(${(x * 6).toFixed(2)}deg) translateZ(0)`;
      el.style.setProperty("--mx", `${(x + 0.5) * 100}%`);
      el.style.setProperty("--my", `${(y + 0.5) * 100}%`);
    });
    document.addEventListener("pointerout", (e) => {
      const el = e.target.closest && e.target.closest(".tilt");
      if (el && !el.contains(e.relatedTarget)) el.style.transform = "";
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => { start(); tilt(); });
  else { start(); tilt(); }
})();
