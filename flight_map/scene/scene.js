// Flight game map trial: real cities (index.html?city=karachi|london&shot=high|mid|low). Same technique the phone would run (Three.js, WebGL).
// Map data (c) OpenStreetMap contributors; contains modified Copernicus Sentinel data 2026.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
const V = (x, y, z) => new THREE.Vector3(x, z, -y);            // east, north, up -> three
const QS = new URLSearchParams(location.search), LON = QS.get('city') === 'london', STRIP = QS.get('city') === 'strip', DIR = LON ? 'london/' : STRIP ? 'strip/' : 'data/';
const SHOTS = STRIP ? {
  cock: { jet: [-2300, -420, 420], yaw: 12, bank: 0, cam: [0, 0, 0], look: [420, 0, -59], fov: 50, sh: 1500, trees: 6000, inside: 1 },
  fly:  { jet: [-1500, -900, 420], yaw: 12, bank: 14, cam: [-64, -8, 17], look: [420, 0, -70], fov: 48, sh: 1500, trees: 6000 },
  land: { jet: [-300, 0, 21], yaw: 0, bank: 0, cam: [-56, 8.5, 5.5], look: [420, -46, -14], fov: 46, sh: 1200, trees: 6000, gear: 1, pitch: .06 },
  pc:   { jet: [-1900, 900, 520], yaw: -20, bank: -18, cam: [-60, 10, 17], look: [420, 0, -90], fov: 46, sh: 1900, trees: 6000 },
} : LON ? {
  high: { jet: [-5200, -4300, 3000], yaw: 38, bank: -10, cam: [-88, 16, 30], look: [900, 60, -400], fov: 52, sh: 5200, trees: 0 },
  mid:  { jet: [-2750, -1500, 560], yaw: 37, bank: 12, cam: [-74, 14, 25], look: [520, 30, -120], fov: 52, sh: 2300, trees: 2900 },
  low:  { jet: [2080, -345, 175], yaw: 157, bank: -5, cam: [-66, -14, 17], look: [420, -6, -36], fov: 54, sh: 1150, trees: 2300 },
} : {
  high: { jet: [-2600, -5200, 3000], yaw: 62, bank: -10, cam: [-88, 16, 30], look: [900, 60, -420], fov: 52, sh: 5200, trees: 0 },
  mid:  { jet: [-1150, -1750, 720], yaw: 112, bank: 14, cam: [-74, -14, 25], look: [520, -40, -190], fov: 52, sh: 2300, trees: 2600 },
  low:  { jet: [-1010, -560, 135], yaw: 131, bank: 4, cam: [-66, 12, 17], look: [420, 10, -62], fov: 54, sh: 1050, trees: 2300 },
};
const S = SHOTS[QS.get('shot') || 'mid'];
const W = innerWidth, H = innerHeight;
const r = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, logarithmicDepthBuffer: true });
r.setSize(W, H); r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFShadowMap;
r.toneMapping = THREE.ACESFilmicToneMapping; r.toneMappingExposure = 0.92; document.body.append(r.domElement);
const sc = new THREE.Scene(), HAZE = new THREE.Color(0.50, 0.62, 0.75);
// fog is mixed after tone mapping: linear value of the horizon colour as displayed
sc.fog = new THREE.FogExp2(new THREE.Color(0.578, 0.638, 0.694), S.jet[2] > 2000 ? 0.000050 : 0.000068);
const cam = new THREE.PerspectiveCamera(S.fov, W / H, 1, 90000);
const az = (LON ? 205 : 222) * Math.PI / 180, el = 36 * Math.PI / 180;
const SUN = V(Math.sin(az) * Math.cos(el), Math.cos(az) * Math.cos(el), Math.sin(el));
const rnd = (s => () => (s = (s * 16807) % 2147483647) / 2147483647)(77);

// jet frame (x forward, y left, z up) and chase camera
const yaw = S.yaw * Math.PI / 180, J = V(...S.jet);
const loc = (f, l, u) => V(f * Math.cos(yaw) - l * Math.sin(yaw), f * Math.sin(yaw) + l * Math.cos(yaw), u).add(J);
cam.position.copy(loc(...S.cam)); cam.lookAt(loc(...S.look));
const focus = loc(S.sh * 0.72, 0, 0); focus.y = 0;

const sun = new THREE.DirectionalLight(0xffe6c4, 3.5); sun.castShadow = true;
sun.position.copy(focus).addScaledVector(SUN, 9000); sun.target.position.copy(focus);
Object.assign(sun.shadow.camera, { left: -S.sh, right: S.sh, top: S.sh, bottom: -S.sh, near: 10, far: 16000 });
sun.shadow.mapSize.set(4096, 4096); sun.shadow.bias = -0.0004; sun.shadow.normalBias = S.sh / 900;
sc.add(sun, sun.target, new THREE.HemisphereLight(0xbfd6f2, 0x7d6c55, 0.85));

const NOISE = `
float h21(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<6;i++){s+=a*vn(p);p=mat2(1.6,1.2,-1.2,1.6)*p;a*=.5;}return s;}`;

// sky with thin clouds
sc.add(new THREE.Mesh(new THREE.SphereGeometry(80000, 48, 32), new THREE.ShaderMaterial({
  side: THREE.BackSide, depthWrite: false, uniforms: { sun: { value: SUN }, haze: { value: HAZE } },
  vertexShader: `varying vec3 d;
  #include <common>
  #include <logdepthbuf_pars_vertex>
  void main(){d=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
  #include <logdepthbuf_vertex>
  }`,
  fragmentShader: NOISE + `varying vec3 d;uniform vec3 sun,haze;
  #include <logdepthbuf_pars_fragment>
  void main(){
  #include <logdepthbuf_fragment>
  vec3 n=normalize(d);float h=max(n.y,0.);
  vec3 c=mix(haze*1.12,vec3(.09,.25,.58),1.-exp(-h*5.));
  vec2 p=n.xz/(h+.10)*1.15;float k=fbm(p*1.3+3.),q=fbm(p*1.3+3.+normalize(sun).xz*.10);
  float m=smoothstep(.50,.74,k)*smoothstep(.015,.16,h);vec3 cl=mix(vec3(.66,.71,.79),vec3(1.05,1.03,1.),clamp(.55+(k-q)*5.,0.,1.));
  c=mix(c,cl,m*.85);float s=max(dot(n,normalize(sun)),0.);c+=vec3(1.,.85,.6)*(pow(s,900.)*6.+pow(s,12.)*.12);
  gl_FragColor=vec4(c,1.);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
  }` })));

const tl = new THREE.TextureLoader();
const [ground, water] = await Promise.all([DIR + 'ground.jpg', DIR + 'water.png'].map(u => tl.loadAsync(u)));
ground.colorSpace = THREE.SRGBColorSpace; for (const t of [ground, water]) t.anisotropy = 16;
const gm = new THREE.MeshStandardMaterial({ map: ground, roughness: 1 });
gm.onBeforeCompile = s => {
  s.uniforms.wat = { value: water }; s.uniforms.sunD = { value: SUN }; s.uniforms.haze = { value: HAZE }; s.uniforms.river = { value: LON ? 1 : 0 };
  s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 wp;').replace('#include <begin_vertex>', '#include <begin_vertex>\nwp=(modelMatrix*vec4(position,1.)).xyz;');
  s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 wp;uniform sampler2D wat;uniform vec3 sunD,haze;uniform float river;float gW;vec3 gRaw;' + NOISE)
    .replace('#include <map_fragment>', `vec4 g=texture2D(map,vMapUv);gRaw=g.rgb;gW=texture2D(wat,vMapUv).r;float gd=length(wp-cameraPosition);
     float near=1.-smoothstep(500.,2600.,gd);
     float nz=(fbm(wp.xz*.045)-.5)*.35+(fbm(wp.xz*.55)-.5)*.5*(1.-smoothstep(80.,700.,gd));
     diffuseColor.rgb=mix(pow(g.rgb,vec3(1.08))*1.2,pow(g.rgb,vec3(.88))*1.25,river)*(1.+nz*near);`)
    .replace('#include <opaque_fragment>', `
     if(gW>.01){vec3 v=normalize(cameraPosition-wp);float f1=1.-smoothstep(300.,3500.,gd),f2=1.-smoothstep(2500.,16000.,gd);
      vec2 p=wp.xz;float e=.6;
      float a=fbm(p*.16),ax=fbm((p+vec2(e,0.))*.16),ay=fbm((p+vec2(0.,e))*.16);
      float b=fbm(p*.022+7.),bx=fbm((p+vec2(5.,0.))*.022+7.),by=fbm((p+vec2(0.,5.))*.022+7.);
      vec3 n=normalize(vec3((a-ax)*.9*f1+(b-bx)*.55*f2,1.,(a-ay)*.9*f1+(b-by)*.55*f2));
      float fr=.02+.98*pow(1.-max(dot(n,v),0.),5.);fr=min(fr,.62);
      vec3 deep=vec3(.012,.062,.085)+gRaw*vec3(.75,1.25,1.2);deep=mix(deep,vec3(.060,.066,.048)+min(gRaw,vec3(.07,.075,.055))*.55,river);
      vec3 sk=mix(haze*.95,vec3(.20,.38,.66),clamp(reflect(-v,n).y*1.6,0.,1.));
      vec3 w=mix(deep*1.25,sk,fr);w+=vec3(1.,.9,.72)*pow(max(dot(n,normalize(v+sunD)),0.),260.)*1.6;
      float shore=smoothstep(.12,.45,gW)*(1.-smoothstep(.55,.97,gW));
      w=mix(w,vec3(.82,.86,.86),shore*smoothstep(.42,.62,fbm(p*.07))*.85*f2*(1.-river));
      outgoingLight=mix(outgoingLight,w,smoothstep(.25,.7,gW));}
     outgoingLight=mix(outgoingLight,haze*1.12,smoothstep(12500.,19800.,length(wp.xz)));
     #include <opaque_fragment>`);
};
const gp = new THREE.Mesh(new THREE.PlaneGeometry(40960, 40960), gm); gp.rotation.x = -Math.PI / 2; gp.receiveShadow = true; sc.add(gp);

const [map, trees] = await Promise.all([DIR + (LON ? 'scene.json' : 'map.json'), DIR + 'trees.json'].map(u => fetch(u).then(x => x.json())));
// satellite pixels, for roof tint
const cv = new OffscreenCanvas(4096, 4096), cx = cv.getContext('2d', { willReadFrequently: true }); cx.drawImage(ground.image, 0, 0);
const px = cx.getImageData(0, 0, 4096, 4096).data;
const sat = (x, y) => { const i = 4 * (Math.min(4095, Math.max(0, Math.floor((20480 - y) / 10))) * 4096 + Math.floor((x + 20480) / 10)); return [px[i], px[i + 1], px[i + 2]]; };

// ------------------------------------------------ buildings
const PAL = [[.80, .74, .63], [.86, .82, .74], [.72, .66, .56], [.88, .87, .83], [.76, .70, .62], [.66, .60, .53], [.82, .76, .69], [.70, .69, .67], [.79, .68, .55]];
const BRICK = [[.50, .35, .27], [.60, .49, .37], [.66, .57, .44], [.44, .31, .25], [.78, .75, .68], [.70, .66, .59], [.56, .44, .34], [.84, .82, .77], [.55, .53, .51]];
const SPECIAL = LON ? [{ n: 'shard', c: [589, -167], r: 62 }, { n: 'gherkin', c: [1019, 946], r: 34 }, { n: 'dome', c: [-236, 868], r: 40 }] : [];
const near0 = (c, R) => { const dx = c[0] - cam.position.x, dy = -c[1] - cam.position.z; return dx * dx + dy * dy < R * R; };
const wp = [], wn = [], wc = [], wu = [], ws = [], rp = [], rc = [], heads = [], tanks = [];
const area = p => { let a = 0; for (let i = 0; i < p.length; i++) { const q = p[(i + 1) % p.length]; a += p[i][0] * q[1] - q[0] * p[i][1]; } return a / 2; };
function block(p, z0, z1, col, roof, seed, kind, para = kind > 1 ? 1.4 : 0.95, top = 1) {
  const n = p.length;
  for (let i = 0; i < n; i++) {
    const a = p[i], b = p[(i + 1) % n], L = Math.hypot(b[0] - a[0], b[1] - a[1]); if (L < .05) continue;
    const nx = (b[1] - a[1]) / L, ny = -(b[0] - a[0]) / L, t = z1 + para;
    for (const [q, z, u] of [[a, z0, 0], [b, z0, L], [b, t, L], [a, z0, 0], [b, t, L], [a, t, 0]]) {
      wp.push(q[0], z, -q[1]); wn.push(nx, 0, -ny); wc.push(...col); wu.push(u, z, L, z1); ws.push(seed, kind); }
  }
  if (!top) return;
  const pts = p.map(q => new THREE.Vector2(...q));
  for (const f of THREE.ShapeUtils.triangulateShape(pts, [])) for (const i of f) { rp.push(p[i][0], z1, -p[i][1]); rc.push(...roof); }
}
// pitched roof: every wall corner runs up to a ridge along the long axis of the house
const rnorm = [];
function pitched(p, c, h, rise, roof) {
  let xx = 0, xy = 0, yy = 0; for (const q of p) { const a = q[0] - c[0], b = q[1] - c[1]; xx += a * a; xy += a * b; yy += b * b; }
  const th = .5 * Math.atan2(2 * xy, xx - yy), ax = Math.cos(th), ay = Math.sin(th);
  const top = p.map(q => { const t = ((q[0] - c[0]) * ax + (q[1] - c[1]) * ay) * .86; return [c[0] + ax * t, c[1] + ay * t]; });
  for (let i = 0; i < p.length; i++) { const j = (i + 1) % p.length, A = [p[i][0], h, -p[i][1]], B = [p[j][0], h, -p[j][1]], D = [top[j][0], h + rise, -top[j][1]], E = [top[i][0], h + rise, -top[i][1]];
    for (const v of [A, B, D, A, D, E]) { rp.push(...v); rc.push(...roof); } }
}
function lathe(cx, cy, prof, seg, col, seed, kind) {            // round landmark from [radius, height] rows
  for (let k = 0; k < prof.length - 1; k++) for (let i = 0; i < seg; i++) { const a = i / seg * 6.28319, b = (i + 1) / seg * 6.28319, [r0, z0] = prof[k], [r1, z1] = prof[k + 1], L = 6.28319 * prof[0][0] / seg, sl = (r0 - r1) / (z1 - z0 || 1);
    for (const [r, z, t, u] of [[r0, z0, a, 0], [r0, z0, b, L], [r1, z1, b, L], [r0, z0, a, 0], [r1, z1, b, L], [r1, z1, a, 0]]) { wp.push(cx + r * Math.cos(t), z, -(cy + r * Math.sin(t))); const m = Math.hypot(1, sl); wn.push(Math.cos(t) / m, sl / m, -Math.sin(t) / m); wc.push(...col); wu.push(u, z, L, kind ? 999 : 0); ws.push(seed, kind); } }
}
let count = 0;
for (const b of map.buildings) {
  let p = b.p; const A = Math.abs(area(p)); if (A < 12) continue; if (area(p) < 0) p = p.slice().reverse();
  const c = [0, 1].map(k => p.reduce((s, q) => s + q[k], 0) / p.length), s = rnd();
  if (LON) {
    const sp = SPECIAL.find(e => Math.hypot(c[0] - e.c[0], c[1] - e.c[1]) < e.r);
    if (sp && (sp.n === 'dome' ? b.mh === 66 : (b.h || 0) > 45 || (sp.n === 'gherkin' && b.mh))) { if (!sp.p || A > sp.A) { sp.p = p; sp.A = A; sp.m = c; } continue; }
    const h = b.h || (A > 700 ? 10 + s * 6 : A > 45 ? 6.2 + Math.floor(rnd() * 2.6) * 2.9 : 3), z0 = b.mh || 0;
    const kind = h > 55 && A > 120 ? 2 : h > 20 ? 1 : 0, g = Math.hypot(c[0] + 2095, c[1] + 700) < 190 ? [.70, .62, .47] : (kind === 2 ? [[.42, .50, .56], [.36, .43, .48], [.48, .56, .60], [.40, .47, .50], [.33, .41, .47], [.62, .60, .55]] : BRICK)[Math.floor(rnd() * (kind === 2 ? 6 : BRICK.length))], v = .85 + rnd() * .25;
    const col = g.map(k => Math.pow(k * v, 1.95)); count++;
    if (b.boat) { block(p, 0, h, [.10, .10, .11], [.30, .30, .29], s, 0, 0); continue; }
    if (z0 && h > 55 && Math.hypot(c[0] + 1705, c[1] + 301) < 90) { block(p, z0, h, [.80, .82, .84], [.8, .82, .84], s, 3, 0); continue; }
    if (z0 && h > 105) { block(p, z0, h, [.13, .19, .24], [.2, .2, .2], s, 2, 0); continue; }
    if (z0 || A < 45) { block(p, z0, h, (z0 ? [.66, .61, .51] : g).map(k => Math.pow(k * .92, 1.9)), [.20, .20, .20], s, 0, 0); continue; }
    if (A < 420 && h < 17) { block(p, 0, h, col, null, s, 0, 0, 0); const t = rnd(), k = .8 + rnd() * .4; pitched(p, c, h, Math.min(3.6, 1.5 + Math.sqrt(A) * .13), (t < .62 ? [.085, .088, .098] : [.19, .085, .055]).map(e => e * k)); if (A > 60) heads.push([c[0], c[1], h + 2.2, s, [.24, .13, .09], -1]); }
    else { const t = sat(...c), m = Math.max(...t, 1), rf = t.map(k => Math.pow(Math.min(1, .22 + .42 * k / m * (.55 + .45 * s)), 2)); block(p, 0, h, col, rf, s, kind); if (A > 300) heads.push([c[0], c[1], h, s, rf, kind || 1]); }
    continue;
  }
  let h = b.h; if (!h || h === 8 || h < 3) h = A > 900 ? 9 + rnd() * 9 : A > 90 ? 6.4 + Math.floor(rnd() * 2.4) * 3.2 : 3.6 + Math.floor(rnd() * 2.5) * 3.1;
  const kind = h > 34 ? 2 : h > 15 ? 1 : 0, g = PAL[Math.floor(rnd() * PAL.length)], v = .82 + rnd() * .26;
  const col = (kind === 2 && rnd() < .5 ? [.62, .68, .73] : g).map(k => Math.pow(k * v, 1.9));
  const t = sat(...c), m = Math.max(...t, 1), rf = t.map(k => Math.pow(Math.min(1, .30 + .55 * k / m * (.62 + .38 * s)), 2.1));
  count++;
  if (!kind && A > 130 && h > 6 && rnd() < .72) {               // house with a terrace: smaller upper floor
    const an = p[Math.floor(rnd() * p.length)], k = .68 + rnd() * .2, up = p.map(q => [an[0] + (q[0] - an[0]) * k + (c[0] - an[0]) * .03, an[1] + (q[1] - an[1]) * k + (c[1] - an[1]) * .03]);
    block(p, 0, h - 3.2, col, rf, s, 0); block(up, h - 3.2, h, col, rf, s + .37, 0);
    c[0] = an[0] + (c[0] - an[0]) * k; c[1] = an[1] + (c[1] - an[1]) * k;
  } else block(p, 0, h, col, rf, s, kind);
  if (A > 60) { heads.push([c[0], c[1], h, s, col, kind]); if (rnd() < .75) tanks.push([c[0] + (rnd() - .5) * 5, c[1] + 3 + rnd() * 2, h, rnd()]); }
}
for (const e of SPECIAL) if (e.p) {
  const [x, y] = e.m; count++;
  if (e.n === 'gherkin') lathe(x, y, [[24.5, 0], [26.5, 20], [27.8, 45], [28.2, 70], [27.4, 95], [25, 120], [20.5, 143], [14, 162], [7, 174], [0, 180]], 36, [.13, .19, .21], .3, 2);
  if (e.n === 'dome') { const r = Math.sqrt(e.A / Math.PI); lathe(x, y, [...Array(9)].map((_, i) => [r * Math.cos(i / 8 * 1.42), 64 + 22 * Math.sin(i / 8 * 1.42)]), 36, [.30, .33, .34], .3, 0); }
  if (e.n === 'shard') { const n = e.p.length, at = (q, z) => { const k = 1 - .90 * z / 306; return [x + (q[0] - x) * k, z, -(y + (q[1] - y) * k)]; };
    for (let i = 0; i < n; i++) { const a = e.p[i], b = e.p[(i + 1) % n], L = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, nx = (b[1] - a[1]) / L, ny = -(b[0] - a[0]) / L;
      for (let z = 0; z < 306; z += 17) for (const [q, h, u] of [[a, z, 0], [b, z, L], [b, z + 17, L], [a, z, 0], [b, z + 17, L], [a, z + 17, 0]]) { wp.push(...at(q, h)); wn.push(nx, .1, -ny); wc.push(.30, .37, .42); wu.push(u, h, Math.max(L, 3), 999); ws.push(.4, 2); } } }
}
if (LON) {                                                       // clock tower spire; spokes and legs of the wheel
  lathe(-2049, -590, [[8.4, 63], [6.6, 70], [5.6, 79], [2.2, 88], [0, 97]], 4, [.17, .20, .19], .3, 3);
  const hub = [-1713, -296, 70], ax = [-.127, -.992], add = (a, b, r) => { const d = new THREE.Vector3().subVectors(V(...b), V(...a)), g = new THREE.CylinderGeometry(r, r, d.length(), 6), m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: 0xe4e8ec, roughness: .5 })); m.position.copy(V(...a)).addScaledVector(d, .5); m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.clone().normalize()); m.castShadow = true; sc.add(m); };
  for (let i = 0; i < 32; i++) { const t = i / 32 * 6.28319; add(hub, [hub[0] + ax[0] * 61 * Math.cos(t), hub[1] + ax[1] * 61 * Math.cos(t), 70 + 61 * Math.sin(t)], .22); }
  for (const k of [-1, 1]) add([hub[0] + 5, hub[1], 70], [hub[0] + 36, hub[1] + k * 22, 0], 1.5);
}
const geo = (p, c) => { const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3)); g.setAttribute('color', new THREE.Float32BufferAttribute(c, 3)); return g; };
const wg = geo(wp, wc); wg.setAttribute('normal', new THREE.Float32BufferAttribute(wn, 3)); wg.setAttribute('fu', new THREE.Float32BufferAttribute(wu, 4)); wg.setAttribute('fs', new THREE.Float32BufferAttribute(ws, 2));
const wm = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: .85, side: THREE.DoubleSide });
wm.onBeforeCompile = s => {
  s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute vec4 fu;attribute vec2 fs;varying vec4 vf;varying vec2 vs;varying vec3 vw;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvf=fu;vs=fs;vw=position;');
  s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec4 vf;varying vec2 vs;varying vec3 vw;float gl;' + NOISE)
    .replace('#include <color_fragment>', `#include <color_fragment>
     gl=0.;float dd=length(vw-cameraPosition),fl=3.2,plain=step(2.5,vs.y),bay=vs.y>1.5?2.6:mix(3.0,4.4,fract(vs.x*7.3));
     float nb=max(1.,floor(vf.z/bay)),u=vf.x/vf.z*nb,y=vf.y/fl;vec2 id=vec2(floor(u),floor(y)),f=vec2(fract(u),fract(y));
     float rr=h21(id+vs.x*91.),ww=vs.y>1.5?.40:mix(.20,.33,fract(vs.x*13.7)),aa=fwidth(u)*.8+.01,ab=fwidth(y)*.8+.01;
     float wx=smoothstep(.5-ww-aa,.5-ww+aa,f.x)*(1.-smoothstep(.5+ww-aa,.5+ww+aa,f.x));
     float wy=smoothstep(.30-ab,.30+ab,f.y)*(1.-smoothstep(.80-ab,.80+ab,f.y));
     float ok=step(vf.y,vf.w-.3)*step(1.8,vf.z)*(vs.y<.5?step(.22,rr):1.);
     float win=(1.-plain)*wx*wy*ok*(1.-smoothstep(1800.,5200.,dd)*.55);
     float fade=1.-smoothstep(300.,1400.,dd);
     float slab=(1.-smoothstep(.05,.09,abs(f.y-.02)))*ok*fade;
     float shade=smoothstep(.86,.80,f.y)*smoothstep(.70,.80,f.y)*wx*ok*fade;
     float grime=fbm(vec2(vf.x*.35+vs.x*50.,vf.y*.12))*.34+fbm(vw.xz*.03+vf.y*.05)*.18;
     diffuseColor.rgb*=1.12-grime*.62*(1.-plain);diffuseColor.rgb*=1.-.13*smoothstep(3.,0.,vf.y);diffuseColor.rgb*=1.+slab*.18;
     float mul=(1.-smoothstep(.02,.05,abs(f.x-.5)))*fade;
     vec3 gc=mix(vec3(.045,.06,.075),vec3(.10,.14,.18),rr);gc=mix(gc,vec3(.36,.33,.28),step(.80,rr)*.7);
     if(vs.y>1.5)gc=mix(vec3(.06,.10,.14),vec3(.14,.21,.28),rr);
     diffuseColor.rgb=mix(diffuseColor.rgb,mix(gc,vec3(.5),mul*.5),win);diffuseColor.rgb*=1.-shade*.35;gl=win;`)
    .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor=mix(roughnessFactor,.18,gl);')
    .replace('#include <opaque_fragment>', `vec3 rv=reflect(-normalize(vViewPosition),normal);vec3 rw=inverseTransformDirection(rv,viewMatrix);outgoingLight+=gl*mix(vec3(.16,.15,.13),vec3(.20,.29,.40),smoothstep(-.1,.4,rw.y))*.55;\n#include <opaque_fragment>`);
};
if (!wp.length) wg.setAttribute('position', new THREE.Float32BufferAttribute([0, 0, 0], 3));
const walls = new THREE.Mesh(wg, wm); walls.castShadow = walls.receiveShadow = true; if (wp.length) sc.add(walls);
const rg = geo(rp, rc); { rg.computeVertexNormals(); const n = rg.attributes.normal; for (let i = 0; i < n.count; i++) if (n.getY(i) < 0) n.setXYZ(i, -n.getX(i), -n.getY(i), -n.getZ(i)); }
const noisy = (mat, sc1, amt) => { mat.onBeforeCompile = s => {
  s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vw;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvw=position;');
  s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vw;' + NOISE).replace('#include <color_fragment>', `#include <color_fragment>\ndiffuseColor.rgb*=1.+(fbm(vw.xz*${sc1})-.5)*${amt};`); }; return mat; };
const roofs = new THREE.Mesh(rg, noisy(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: .95, side: LON ? THREE.FrontSide : THREE.DoubleSide }), '.35', LON ? '.45' : '.7')); roofs.receiveShadow = roofs.castShadow = true; if (rp.length) sc.add(roofs);
const M = new THREE.Matrix4(), Q = new THREE.Quaternion(), C = new THREE.Color(), UP = new THREE.Vector3(0, 1, 0);
const near = (x, y, R) => { const dx = x - cam.position.x, dy = -y - cam.position.z; return dx * dx + dy * dy < R * R; };
function inst(g, mat, list, put) { if (!list.length) return; const m = new THREE.InstancedMesh(g, mat, list.length); list.forEach((e, i) => { put(e); m.setMatrixAt(i, M); m.setColorAt(i, C); }); m.castShadow = m.receiveShadow = true; m.frustumCulled = false; sc.add(m); return m; }
if (S.trees) {
  const ang = Math.PI / 4;
  inst(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial({ roughness: .9 }), heads.filter(h => near(h[0], h[1], h[5] < 0 ? 1800 : 4500)), ([x, y, h, s, c, k]) => { if (k < 0) { M.compose(V(x + 2, y + 1, h + .6), Q.setFromAxisAngle(UP, s * 3), new THREE.Vector3(.8, 2.6, 1.9)); C.setRGB(...c); return; } const w = k ? 6 : 3.2; Q.setFromAxisAngle(UP, ang); M.compose(V(x, y, h + (k ? 1.8 : 1.3)), Q, new THREE.Vector3(w, k ? 3.6 : 2.6, w * .8)); C.setRGB(...c); });
  inst(new THREE.CylinderGeometry(.75, .75, 1.5, 12), new THREE.MeshStandardMaterial({ roughness: .6 }), tanks.filter(h => near(h[0], h[1], 2600)), ([x, y, h, s]) => { M.compose(V(x, y, h + 1.2), Q.identity(), new THREE.Vector3(1, 1, 1)); C.setRGB(...(s < .55 ? [.03, .12, .32] : s < .8 ? [.6, .6, .58] : [.03, .03, .035])); });
}
// ------------------------------------------------ roads and cars
const RW = { highway: 15, major_road: 11, minor_road: 6 }, op = [], oc = [], ou = [], cars = [], wpB = [];
for (const rd of map.roads) {
  const w = RW[rd.k] / 2, L = rd.l; let dist = 0; const e = [];
  L.forEach((p, i) => { const a = L[Math.max(0, i - 1)], b = L[Math.min(L.length - 1, i + 1)], n = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1; if (i) dist += Math.hypot(p[0] - a[0], p[1] - a[1]); const nx = -(b[1] - a[1]) / n, ny = (b[0] - a[0]) / n; e.push([p[0] + nx * w, p[1] + ny * w, p[0] - nx * w, p[1] - ny * w, dist, rd.z ? rd.z[i] : 0]); });
  const z = rd.k === 'minor_road' ? .10 : rd.k === 'major_road' ? .16 : .22, kk = rd.k === 'minor_road' ? 0 : 1;
  for (let i = 0; i < e.length - 1; i++) { const a = e[i], b = e[i + 1];
    for (const [x, y, u, t] of [[a[0], a[1], 0, a[4]], [a[2], a[3], 1, a[4]], [b[2], b[3], 1, b[4]], [a[0], a[1], 0, a[4]], [b[2], b[3], 1, b[4]], [b[0], b[1], 0, b[4]]]) { op.push(x, z + (t === a[4] ? a[5] : b[5]), -y); oc.push(1, 1, 1); ou.push(u, t, kk); }
    if (a[5] > 1 || b[5] > 1) for (const o of [0, 2]) for (const [e2, top] of [[a, 1], [b, 1], [b, 0], [a, 1], [b, 0], [a, 0]]) { wpB.push(e2[o], z + e2[5] + (top ? 1 : -2.2), -e2[o + 1]); }
    const p = L[i], q = L[i + 1], n = Math.hypot(q[0] - p[0], q[1] - p[1]), th = Math.atan2(q[1] - p[1], q[0] - p[0]);
    if (S.trees && near(p[0], p[1], 2300)) for (let t = rnd() * 40; t < n; t += (kk ? 34 : 60) * (.4 + 1.6 * rnd())) { const f = t / n, o = (rnd() < .5 ? -1 : 1) * w * (kk ? .28 + .38 * rnd() : .62); cars.push([p[0] + (q[0] - p[0]) * f - Math.sin(th) * o, p[1] + (q[1] - p[1]) * f + Math.cos(th) * o, th, rnd(), a[5] + (b[5] - a[5]) * f]); } }
}
const og = geo(op, oc); og.setAttribute('normal', new THREE.Float32BufferAttribute(op.map((_, i) => i % 3 === 1 ? 1 : 0), 3)); og.setAttribute('ru', new THREE.Float32BufferAttribute(ou, 3));
const om = new THREE.MeshStandardMaterial({ roughness: .92, side: THREE.DoubleSide, transparent: true, depthWrite: false });
om.onBeforeCompile = s => {
  s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute vec3 ru;varying vec3 vr;varying vec3 vw;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvr=ru;vw=position;');
  s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vr;varying vec3 vw;' + NOISE).replace('#include <color_fragment>', `
   float dd=length(vw-cameraPosition),n=fbm(vw.xz*.25);vec3 a=mix(vec3(.105,.103,.10),vec3(.155,.145,.13),n);
   float e=min(vr.x,1.-vr.x);a=mix(vec3(.33,.28,.21),a,smoothstep(.0,.09+.05*n,e));
   float aa=fwidth(vr.x)+.004;float ln=(1.-smoothstep(.006,.006+aa,abs(vr.x-.5)))*step(.4,fract(vr.y/9.))*vr.z*(1.-smoothstep(200.,800.,dd));
   diffuseColor.rgb=mix(a,vec3(.75),ln*.8);diffuseColor.a=mix(.93,.35,smoothstep(900.,4500.,dd))*mix(.86,1.,vr.z);`);
};
if (wpB.length) { const bg = new THREE.BufferGeometry(); bg.setAttribute('position', new THREE.Float32BufferAttribute(wpB, 3)); bg.computeVertexNormals(); const bm = new THREE.Mesh(bg, new THREE.MeshStandardMaterial({ color: 0xa39c8e, roughness: .9, side: THREE.DoubleSide })); bm.castShadow = true; sc.add(bm); }
if (STRIP) {                                                     // test runway: markings drawn on a canvas
  const c = new OffscreenCanvas(8192, 256), k = c.getContext('2d'), X = 8192 / 3000, Y = 256 / 60;
  k.fillStyle = '#4b4b4a'; k.fillRect(0, 0, 8192, 256); for (let i = 0; i < 26000; i++) { k.fillStyle = rnd() < .5 ? 'rgba(20,20,20,.10)' : 'rgba(150,150,145,.07)'; k.fillRect(rnd() * 8192, rnd() * 256, 10 + rnd() * 90, 1 + rnd() * 2); }
  k.fillStyle = 'rgba(15,15,15,.35)'; for (const e of [0, 1]) for (let i = 0; i < 90; i++) k.fillRect((e ? 2350 : 330) * X + rnd() * 700, 128 + (rnd() - .5) * 60, 200 + rnd() * 300, 3);
  k.fillStyle = '#e9e9e4'; for (let x = 150; x < 2850; x += 50) k.fillRect(x * X, 126, 30 * X, 4);
  for (const y of [5, 247]) k.fillRect(0, y, 8192, 4);
  for (const x of [8, 2962]) for (let i = 0; i < 12; i++) k.fillRect(x * X, (5 + i * 4.3) * Y, 30 * X, 2 * Y);
  for (const x of [300, 2655]) for (const y of [15, 36]) k.fillRect(x * X, y * Y, 45 * X, 9 * Y);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 16;
  const m = new THREE.Mesh(new THREE.PlaneGeometry(3000, 60), new THREE.MeshStandardMaterial({ map: t, roughness: .9 })); m.rotation.x = -Math.PI / 2; m.position.set(1500, .35, 0); m.receiveShadow = true; sc.add(m);
  const sh = new THREE.Mesh(new THREE.PlaneGeometry(3120, 84), new THREE.MeshStandardMaterial({ color: 0x7d7566, roughness: 1 })); sh.rotation.x = -Math.PI / 2; sh.position.set(1500, .2, 0); sh.receiveShadow = true; sc.add(sh);
  const L = [], LM = (col, list) => { const im = new THREE.InstancedMesh(new THREE.SphereGeometry(.45, 8, 6), new THREE.MeshBasicMaterial({ color: col, toneMapped: false }), list.length); list.forEach((p, i) => { M.makeTranslation(p[0], 1, p[1]); im.setMatrixAt(i, M); }); im.frustumCulled = false; sc.add(im); };
  for (let x = 0; x <= 3000; x += 60) L.push([x, 32], [x, -32]); LM(0xfff3d0, L); LM(0x46e08a, [...Array(14)].map((_, i) => [-2, -29 + i * 4.5]));
  LM(0xffffff, [...Array(4)].map((_, i) => [330, -46 - i * 9]).slice(0, 2)); LM(0xff4030, [...Array(4)].map((_, i) => [330, -46 - i * 9]).slice(2));
}
const roads = new THREE.Mesh(og, om); roads.receiveShadow = true; roads.renderOrder = 1; if (op.length) sc.add(roads);
if (cars.length) {
  const paint = a => a;
  const prof = new THREE.Shape([[-2.1, .35], [2.1, .35], [2.15, .8], [1.2, .95], [.6, 1.42], [-1.1, 1.45], [-1.9, .98], [-2.15, .9]].map(p => new THREE.Vector2(...p)));
  const body = new THREE.ExtrudeGeometry(prof, { depth: 1.6, bevelEnabled: true, bevelSize: .08, bevelThickness: .08, bevelSegments: 1 }); body.translate(0, 0, -.8);
  const gsh = new THREE.Shape([[-1.75, 1.0], [1.1, 1.0], [.58, 1.36], [-1.05, 1.38]].map(p => new THREE.Vector2(...p)));
  const gls = new THREE.ExtrudeGeometry(gsh, { depth: 1.8, bevelEnabled: false }); gls.translate(0, 0, -.9);
  const put = ([x, y, th, s, z]) => { M.compose(V(x, y, .15 + z), Q.setFromAxisAngle(UP, th), new THREE.Vector3(1, 1, 1)); C.setRGB(...(s < .45 ? [.8, .8, .78] : s < .62 ? [.32, .33, .35] : s < .75 ? [.03, .03, .035] : s < .85 ? [.35, .03, .03] : s < .94 ? [.05, .09, .2] : LON ? [.03, .03, .03] : [.6, .42, .06])); };
  inst(paint(body), new THREE.MeshStandardMaterial({ roughness: .35, metalness: .2 }), cars, put);
  inst(paint(gls), new THREE.MeshStandardMaterial({ roughness: .1 }), cars, e => { put(e); C.setRGB(.03, .035, .04); });
}
// ------------------------------------------------ trees
if (S.trees) {
  const blob = (R, x, y, z, seed) => { const g = new THREE.IcosahedronGeometry(R, 2), p = g.attributes.position; for (let i = 0; i < p.count; i++) { const v = new THREE.Vector3().fromBufferAttribute(p, i), k = 1 + .20 * Math.sin(v.x * 5.1 / R + seed) * Math.sin(v.y * 4.3 / R + seed * 2) + .14 * Math.sin(v.z * 8.7 / R + v.x * 7 / R + seed); v.multiplyScalar(k); p.setXYZ(i, v.x + x, v.y * .82 + y, v.z + z); } return g; };
  const g = mergeGeometries([blob(.72, 0, 1.25, 0, 1), blob(.55, .55, 1.0, .2, 2), blob(.5, -.45, 1.05, -.35, 3), blob(.45, .05, 1.0, .6, 4)]); g.deleteAttribute('normal'); g.deleteAttribute('uv');
  const n = new THREE.Float32BufferAttribute(new Float32Array(g.attributes.position.count * 3), 3), p = g.attributes.position; for (let i = 0; i < p.count; i++) { const v = new THREE.Vector3(p.getX(i), p.getY(i) - .75, p.getZ(i)).normalize(); n.setXYZ(i, v.x, v.y, v.z); } g.setAttribute('normal', n);
  const L = []; for (let i = 0; i < trees.length; i += 3) if (near(trees[i], trees[i + 1], S.trees)) L.push([trees[i], trees[i + 1], trees[i + 2]]);
  const tm = new THREE.MeshStandardMaterial({ roughness: 1 }); tm.onBeforeCompile = s => {
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vl;varying vec3 vw;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvl=position;vw=(instanceMatrix*vec4(position,1.)).xyz;');
    s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vl;varying vec3 vw;' + NOISE).replace('#include <color_fragment>', `#include <color_fragment>\nfloat lf=fbm(vw.xz*1.7+vw.y*1.3);diffuseColor.rgb*=(.45+1.15*lf)*mix(.45,1.15,smoothstep(.5,1.9,vl.y));`); };
  inst(g, tm, L, ([x, y, s]) => { M.compose(V(x, y, 0), Q.setFromAxisAngle(UP, rnd() * 6.3), new THREE.Vector3(s, s * (.8 + rnd() * .5), s)); const k = .7 + rnd() * .6; C.setRGB(.085 * k + .03 * rnd(), .135 * k, .045 * k); });
  window.nt = L.length;
}
// ------------------------------------------------ the jet
const jet = (await new GLTFLoader().loadAsync(S.gear ? 'data/jet_gear.glb' : 'data/jet.glb')).scene, env = new THREE.PMREMGenerator(r);
{ const es = new THREE.Scene(); es.add(new THREE.Mesh(new THREE.SphereGeometry(50, 32, 16), new THREE.ShaderMaterial({ side: THREE.BackSide, vertexShader: 'varying vec3 d;void main(){d=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}', fragmentShader: 'varying vec3 d;void main(){float h=normalize(d).y;gl_FragColor=vec4(h>0.?mix(vec3(.75,.83,.92),vec3(.2,.38,.72),pow(h,.5)):mix(vec3(.55,.52,.45),vec3(.3,.27,.22),-h),1.);}' }))); const e = env.fromScene(es).texture;
  jet.traverse(o => { if (o.isMesh) { o.material.envMap = e; o.material.envMapIntensity = .45; if (o.material.name.startsWith('Gloss')) o.material.color.setRGB(.62, .63, .64); o.material.side = THREE.DoubleSide; if (o.material.emissiveIntensity > 5) o.material.emissiveIntensity = 2; o.castShadow = o.receiveShadow = S.sh < 1500; } }); }
const pv = new THREE.Group(); pv.add(jet); pv.position.copy(J); pv.rotation.order = 'YZX'; pv.rotation.set(-S.bank * Math.PI / 180, yaw, S.pitch || .035); if (!S.inside) sc.add(pv);
r.render(sc, cam);
console.log('READY buildings ' + count + ' cars ' + cars.length + ' trees ' + (window.nt || 0) + ' tris ' + r.info.render.triangles + ' calls ' + r.info.render.calls);
document.title = 'ready';
