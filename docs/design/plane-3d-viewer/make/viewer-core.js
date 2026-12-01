import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
// 機体の3D を表示する小さな仕組み（画面案用）。尾翼の色の材質（0.84,0.16,0.24）を会社の色に塗り替える
export function makeViewer(canvas, opt = {}) {
  const r = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
  r.setPixelRatio(opt.dpr || Math.min(2, window.devicePixelRatio || 1));
  r.outputColorSpace = THREE.SRGBColorSpace; r.toneMapping = THREE.ACESFilmicToneMapping; r.toneMappingExposure = 1.05;
  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xffffff, 0x9aa3ad, 1.6));
  const sun = new THREE.DirectionalLight(0xffffff, 2.2); sun.position.set(30, 60, 40); scene.add(sun);
  const fill = new THREE.DirectionalLight(0xdfe8f5, 0.8); fill.position.set(-40, 20, -30); scene.add(fill);
  const cam = new THREE.PerspectiveCamera(28, 1, 0.5, 2000);
  const st = { az: opt.az ?? 0.75, el: opt.el ?? 0.32, dist: 1, model: null, size: 60, accents: [], dims: null, auto: false };
  const shadow = new THREE.Mesh(new THREE.CircleGeometry(1, 48), new THREE.MeshBasicMaterial({ color: 0x0f1b2d, transparent: true, opacity: opt.shadow ?? 0.07, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2; scene.add(shadow);
  const loader = new GLTFLoader(); loader.setMeshoptDecoder(MeshoptDecoder);
  function resize() { const w = canvas.clientWidth || canvas.width, h = canvas.clientHeight || canvas.height; r.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix(); }
  function place() {
    const k = Math.tan(14*Math.PI/180)/Math.tan(cam.fov/2*Math.PI/180); const d = (st.fixSize || st.size) * 1.9 * k / st.zoomK(); const y = st.cy;
    cam.position.set(Math.cos(st.el) * Math.sin(st.az) * d, y + Math.sin(st.el) * d, Math.cos(st.el) * Math.cos(st.az) * d);
    cam.lookAt(0, y, 0);
  }
  st.zoom = 1; st.zoomK = () => st.zoom; st.cy = 0;
  function render() { place(); r.render(scene, cam); }
  async function load(buf) {
    const g = await new Promise((ok, ng) => loader.parse(buf, '', ok, ng));
    if (st.model) scene.remove(st.model);
    st.model = g.scene; st.accents = [];
    st.model.traverse(o => { if (o.isMesh) { const ms = Array.isArray(o.material) ? o.material : [o.material]; for (const m of ms) { const c = m.color; if (c && Math.abs(c.r - 0.84) < .03 && Math.abs(c.g - 0.16) < .03 && Math.abs(c.b - 0.24) < .03 || (c && m.userData.acc)) { m.userData.acc = true; st.accents.push(m); } } } });
    // 色は sRGB の 0.84,0.16,0.24 として読まれているので線形で比べる：見つからなければ近い色で
    if (!st.accents.length) st.model.traverse(o => { if (o.isMesh) { const m = o.material; const c = m.color.clone().convertLinearToSRGB(); if (Math.abs(c.r - 0.84) < .04 && Math.abs(c.g - 0.16) < .04 && Math.abs(c.b - 0.24) < .04) { m.userData.acc = true; st.accents.push(m); } } });
    const box = new THREE.Box3().setFromObject(st.model); const s = box.getSize(new THREE.Vector3()), c = box.getCenter(new THREE.Vector3());
    st.model.position.sub(new THREE.Vector3(c.x, box.min.y, c.z)); st.dims = s; st.size = Math.max(s.x, s.z); st.cy = s.y * 0.42;
    shadow.scale.set(s.x * 0.36, s.z * 0.30, 1); shadow.position.y = 0.02;
    scene.add(st.model); render(); return s;
  }
  function paint(hex) { for (const m of st.accents) { m.color.set(hex); m.needsUpdate = true; } render(); }
  function rect() { const b = new THREE.Box3().setFromObject(st.model); const w = canvas.clientWidth, h = canvas.clientHeight; let x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;
    for (const x of [b.min.x,b.max.x]) for (const y of [b.min.y,b.max.y]) for (const z of [b.min.z,b.max.z]) { const v = new THREE.Vector3(x,y,z).project(cam); const px=(v.x+1)/2*w, py=(1-v.y)/2*h; x0=Math.min(x0,px);x1=Math.max(x1,px);y0=Math.min(y0,py);y1=Math.max(y1,py); }
    return [x0,y0,x1,y1]; }
  function showShadow(v){ shadow.visible = v; }
  resize();
  return { rect, showShadow, r, scene, cam, st, load, paint, render, resize };
}
window.makeViewer = makeViewer;
