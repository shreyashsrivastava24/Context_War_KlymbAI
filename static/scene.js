// WebGL background: a noisy particle orb that, as you scroll, breaks apart into
// 30 "record cards". When the agent answers, cited cards light up and lift forward.
let THREE;
try {
  THREE = await import("https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js");
} catch (e) {
  console.warn("three.js failed to load, background disabled", e);
}

const api = { setResult() {}, pulse() {} };
window.CW_SCENE = api;

if (THREE) init();

function init() {
  const canvas = document.getElementById("gl");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.8));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
  camera.position.set(0, 0, 6);

  const CARDS = 30, COLS = 6, ROWS = 5;
  const PER = innerWidth < 700 ? 180 : 340;
  const N = CARDS * PER;
  const sphere = new Float32Array(N * 3), grid = new Float32Array(N * 3), card = new Float32Array(N), rnd = new Float32Array(N);
  const CW = 0.92, CH = 0.58, GAP = 0.2;
  const gw = COLS * CW + (COLS - 1) * GAP, gh = ROWS * CH + (ROWS - 1) * GAP;
  for (let i = 0; i < N; i++) {
    // fibonacci sphere
    const k = i + 0.5, phi = Math.acos(1 - 2 * k / N), th = Math.PI * (1 + Math.sqrt(5)) * k;
    sphere[i * 3] = Math.cos(th) * Math.sin(phi);
    sphere[i * 3 + 1] = Math.sin(th) * Math.sin(phi);
    sphere[i * 3 + 2] = Math.cos(phi);
    // card grid: half the points trace the border, half fill the card + text lines
    const c = Math.floor(i / PER), col = c % COLS, row = Math.floor(c / COLS);
    const cx = -gw / 2 + CW / 2 + col * (CW + GAP), cy = gh / 2 - CH / 2 - row * (CH + GAP);
    let x, y;
    const r = Math.random();
    if (r < 0.5) {
      const t = Math.random() * 2 * (CW + CH);
      if (t < CW) { x = t - CW / 2; y = CH / 2; }
      else if (t < CW + CH) { x = CW / 2; y = CH / 2 - (t - CW); }
      else if (t < 2 * CW + CH) { x = CW / 2 - (t - CW - CH); y = -CH / 2; }
      else { x = -CW / 2; y = -CH / 2 + (t - 2 * CW - CH); }
    } else {
      const line = Math.floor(Math.random() * 4);
      const len = [0.75, 0.6, 0.7, 0.4][line];
      x = -CW / 2 + 0.1 + Math.random() * (CW - 0.2) * len;
      y = CH / 2 - 0.14 - line * 0.11;
    }
    grid[i * 3] = cx + x; grid[i * 3 + 1] = cy + y; grid[i * 3 + 2] = (Math.random() - 0.5) * 0.02;
    card[i] = c; rnd[i] = Math.random();
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(sphere, 3));
  geo.setAttribute("aGrid", new THREE.BufferAttribute(grid, 3));
  geo.setAttribute("aCard", new THREE.BufferAttribute(card, 1));
  geo.setAttribute("aRand", new THREE.BufferAttribute(rnd, 1));

  const uniforms = {
    uTime: { value: 0 }, uMorph: { value: 0 }, uPulse: { value: 0 }, uScale: { value: 1 },
    uGridScale: { value: 1 }, uOffset: { value: new THREE.Vector2(1.3, 0.2) },
    uMouse: { value: new THREE.Vector3(9, 9, 0) }, uPix: { value: renderer.getPixelRatio() },
    uState: { value: new Array(CARDS).fill(1) },
    uColA: { value: new THREE.Color("#161616") }, uColB: { value: new THREE.Color("#9a988f") },
    uColHi: { value: new THREE.Color("#161616") }, uVerdict: { value: new THREE.Color("#161616") },
  };

  const NOISE = `
  vec3 mod289(vec3 x){return x-floor(x*(1./289.))*289.;}
  vec4 mod289(vec4 x){return x-floor(x*(1./289.))*289.;}
  vec4 permute(vec4 x){return mod289(((x*34.)+1.)*x);}
  vec4 taylorInvSqrt(vec4 r){return 1.79284291400159-0.85373472095314*r;}
  float snoise(vec3 v){
    const vec2 C=vec2(1./6.,1./3.);const vec4 D=vec4(0.,.5,1.,2.);
    vec3 i=floor(v+dot(v,C.yyy));vec3 x0=v-i+dot(i,C.xxx);
    vec3 g=step(x0.yzx,x0.xyz);vec3 l=1.-g;vec3 i1=min(g.xyz,l.zxy);vec3 i2=max(g.xyz,l.zxy);
    vec3 x1=x0-i1+C.xxx;vec3 x2=x0-i2+C.yyy;vec3 x3=x0-D.yyy;i=mod289(i);
    vec4 p=permute(permute(permute(i.z+vec4(0.,i1.z,i2.z,1.))+i.y+vec4(0.,i1.y,i2.y,1.))+i.x+vec4(0.,i1.x,i2.x,1.));
    float n_=.142857142857;vec3 ns=n_*D.wyz-D.xzx;vec4 j=p-49.*floor(p*ns.z*ns.z);
    vec4 x_=floor(j*ns.z);vec4 y_=floor(j-7.*x_);vec4 x=x_*ns.x+ns.yyyy;vec4 y=y_*ns.x+ns.yyyy;vec4 h=1.-abs(x)-abs(y);
    vec4 b0=vec4(x.xy,y.xy);vec4 b1=vec4(x.zw,y.zw);vec4 s0=floor(b0)*2.+1.;vec4 s1=floor(b1)*2.+1.;vec4 sh=-step(h,vec4(0.));
    vec4 a0=b0.xzyw+s0.xzyw*sh.xxyy;vec4 a1=b1.xzyw+s1.xzyw*sh.zzww;
    vec3 p0=vec3(a0.xy,h.x);vec3 p1=vec3(a0.zw,h.y);vec3 p2=vec3(a1.xy,h.z);vec3 p3=vec3(a1.zw,h.w);
    vec4 norm=taylorInvSqrt(vec4(dot(p0,p0),dot(p1,p1),dot(p2,p2),dot(p3,p3)));p0*=norm.x;p1*=norm.y;p2*=norm.z;p3*=norm.w;
    vec4 m=max(.6-vec4(dot(x0,x0),dot(x1,x1),dot(x2,x2),dot(x3,x3)),0.);m=m*m;
    return 42.*dot(m*m,vec4(dot(p0,x0),dot(p1,x1),dot(p2,x2),dot(p3,x3)));}`;

  const mat = new THREE.ShaderMaterial({
    uniforms, transparent: true, depthWrite: false, blending: THREE.NormalBlending,
    vertexShader: `
      attribute vec3 aGrid; attribute float aCard; attribute float aRand;
      uniform float uTime, uMorph, uPulse, uScale, uGridScale, uPix; uniform vec2 uOffset; uniform vec3 uMouse;
      uniform float uState[30];
      varying float vRand; varying float vState; varying float vMorph; varying float vDepth;
      ${NOISE}
      mat3 rotY(float a){float c=cos(a),s=sin(a);return mat3(c,0.,-s,0.,1.,0.,s,0.,c);}
      mat3 rotX(float a){float c=cos(a),s=sin(a);return mat3(1.,0.,0.,0.,c,s,0.,-s,c);}
      void main(){
        vec3 s = position;
        float n = snoise(s*1.4 + vec3(0., uTime*.18, uTime*.12));
        float n2 = snoise(s*3.2 - uTime*.25)*.35;
        s *= 1.45 * uScale * (1. + .22*n + .08*n2 + uPulse*.25*sin(uTime*7.+aRand*6.28));
        s = rotY(uTime*.12) * rotX(.35) * s;
        s.xy += uOffset;

        int ci = int(aCard + .5);
        float st = uState[ci];
        vec3 g = aGrid * uGridScale;
        // 2 = cited (lift + jitter), 3 = superseded/unofficial (sink), 0 = irrelevant (fade back)
        g.z += st > 1.5 && st < 2.5 ? .55 + .04*sin(uTime*3.+aRand*10.) : 0.;
        g.z -= st > 2.5 ? .5 : 0.;
        g.z -= st < .5 ? .9 : 0.;
        g += vec3(snoise(aGrid*4.+uTime*.3), snoise(aGrid*4.-uTime*.3), 0.) * .012;

        float m = clamp(uMorph*1.35 - aRand*.35, 0., 1.); m = m*m*(3.-2.*m);
        vec3 p = mix(s, g, m);
        // swirl while in transit
        float tr = sin(m*3.14159);
        p += vec3(cos(aRand*40.+uTime), sin(aRand*31.+uTime), cos(aRand*17.)) * tr * .9;

        vec3 d = p - uMouse; d.z *= .3;
        float f = exp(-dot(d,d)*2.2);
        p += normalize(d + 1e-4) * f * .45;

        vec4 mv = modelViewMatrix * vec4(p, 1.);
        gl_Position = projectionMatrix * mv;
        float size = mix(2.4, 1.9, m) + aRand*1.6 + (st > 1.5 && st < 2.5 ? 1.6*m : 0.) + f*3.;
        gl_PointSize = size * uPix * (6. / -mv.z);
        vRand = aRand; vState = st; vMorph = m; vDepth = clamp((p.z+1.6)/3.2, 0., 1.);
      }`,
    fragmentShader: `
      uniform vec3 uColA, uColB, uColHi, uVerdict; uniform float uPulse;
      varying float vRand; varying float vState; varying float vMorph; varying float vDepth;
      void main(){
        vec2 c = gl_PointCoord - .5; float d = length(c);
        if (d > .5) discard;
        float a = smoothstep(.5, .2, d);
        // ink tones only: near points darker, far points fade into the paper
        vec3 col = mix(uColB, uColA, smoothstep(.15, .9, vDepth*.8 + vRand*.35));
        float alpha = a * mix(.14, .5, vDepth);
        if (vState > 1.5 && vState < 2.5) { col = mix(col, uVerdict, vMorph); alpha = mix(alpha, a*.55, vMorph); }
        if (vState > 2.5) { col = mix(col, uColB, vMorph); alpha *= 1. - .5*vMorph; }
        if (vState < .5) { alpha *= 1. - .8*vMorph; }
        alpha *= 1. + uPulse*.4;
        gl_FragColor = vec4(col, alpha);
      }`,
  });
  const points = new THREE.Points(geo, mat);
  scene.add(points);

  // ---------------------------------------------------------------- sizing
  function resize() {
    const w = innerWidth, h = innerHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h; camera.updateProjectionMatrix();
    const visH = 2 * camera.position.z * Math.tan((camera.fov * Math.PI) / 360);
    const visW = visH * camera.aspect;
    uniforms.uGridScale.value = Math.min(1.15, (visW * 0.9) / gw, (visH * 0.8) / gh);
    uniforms.uScale.value = w < 700 ? 0.8 : 1;
    baseOffset.set(w < 900 ? 0 : visW * 0.17, w < 900 ? 0.6 : 0.25);
  }
  const baseOffset = new THREE.Vector2(1.3, 0.2);
  addEventListener("resize", resize);
  resize();

  // ---------------------------------------------------------------- input
  const mouseNdc = new THREE.Vector2(9, 9), ray = new THREE.Raycaster(), plane = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0);
  const hit = new THREE.Vector3(), mouseW = new THREE.Vector3(9, 9, 0);
  addEventListener("pointermove", (e) => {
    mouseNdc.set((e.clientX / innerWidth) * 2 - 1, -(e.clientY / innerHeight) * 2 + 1);
  });
  document.addEventListener("pointerleave", () => mouseNdc.set(9, 9));

  // scroll -> morph: 0 in hero, 1 from the pipeline section onwards
  let targetMorph = 0;
  function onScroll() {
    const how = document.getElementById("how");
    const api = document.getElementById("playground");
    if (!how) return;
    const start = how.offsetTop - innerHeight * 0.9, end = how.offsetTop + innerHeight * 0.4;
    const y = scrollY;
    let m = (y - start) / (end - start);
    m = Math.max(0, Math.min(1, m));
    // fade back to the orb near the footer
    if (api) {
      const back = (y - (api.offsetTop + api.offsetHeight - innerHeight * 1.2)) / (innerHeight * 0.8);
      m = Math.min(m, 1 - Math.max(0, Math.min(1, back)));
    }
    targetMorph = m;
  }
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  // ---------------------------------------------------------------- public api
  const stateTarget = new Array(CARDS).fill(1);
  const COLORS = { eligible: "#2f6b4f", ineligible: "#a3412f", insufficient_info: "#946a22" };
  let pulseT = 0;
  api.setResult = (docs, decision) => {
    for (let i = 0; i < CARDS; i++) {
      const d = docs[i];
      if (!d) { stateTarget[i] = 0; continue; }
      stateTarget[i] = d.role === "cited" ? 2 : d.role === "superseded" || d.role === "unofficial" ? 3 : d.role === "irrelevant" ? 0 : 1;
    }
    uniforms.uVerdict.value.set(COLORS[decision] || "#161616");
    pulseT = 1;
  };
  api.pulse = () => { pulseT = 1; };

  // ---------------------------------------------------------------- loop
  const clock = new THREE.Clock();
  let visible = true;
  document.addEventListener("visibilitychange", () => { visible = !document.hidden; if (visible) clock.getDelta(); });
  function tick() {
    requestAnimationFrame(tick);
    if (!visible) return;
    const dt = Math.min(clock.getDelta(), 0.05);
    uniforms.uTime.value += reduce ? dt * 0.2 : dt;
    uniforms.uMorph.value += (targetMorph - uniforms.uMorph.value) * Math.min(1, dt * 3.2);
    const m = uniforms.uMorph.value;
    uniforms.uOffset.value.set(baseOffset.x * (1 - m), baseOffset.y * (1 - m));
    pulseT = Math.max(0, pulseT - dt * 0.9);
    uniforms.uPulse.value = pulseT * pulseT;
    const st = uniforms.uState.value;
    for (let i = 0; i < CARDS; i++) st[i] = stateTarget[i];

    if (mouseNdc.x < 5) {
      ray.setFromCamera(mouseNdc, camera);
      if (ray.ray.intersectPlane(plane, hit)) mouseW.lerp(hit, Math.min(1, dt * 8));
    } else mouseW.lerp(new THREE.Vector3(9, 9, 0), dt * 2);
    uniforms.uMouse.value.copy(mouseW);

    // gentle camera parallax
    const px = mouseNdc.x < 5 ? mouseNdc.x : 0, py = mouseNdc.x < 5 ? mouseNdc.y : 0;
    camera.position.x += (px * 0.25 - camera.position.x) * dt * 2;
    camera.position.y += (py * 0.18 - camera.position.y) * dt * 2;
    camera.lookAt(0, 0, 0);
    renderer.render(scene, camera);
  }
  tick();
}
