/* Lightweight Three.js scene behind the landing hero: a drifting particle
   "route network" with glowing glass shapes. Fails silently if WebGL or the
   CDN is unavailable — the CSS illustration still shows. */
import * as THREE from "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js";

const canvas = document.getElementById("hero-canvas");
if (canvas && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
  try { init(); } catch (e) { canvas.remove(); }
}

function init() {
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(55, 1, 0.1, 200);
  camera.position.set(0, 0, 32);

  // Particles
  const COUNT = window.innerWidth < 768 ? 260 : 600;
  const pos = new Float32Array(COUNT * 3);
  const col = new Float32Array(COUNT * 3);
  const palette = [new THREE.Color("#2563eb"), new THREE.Color("#4f46e5"), new THREE.Color("#9333ea"), new THREE.Color("#38bdf8")];
  for (let i = 0; i < COUNT; i++) {
    pos[i * 3] = (Math.random() - 0.5) * 80;
    pos[i * 3 + 1] = (Math.random() - 0.5) * 46;
    pos[i * 3 + 2] = (Math.random() - 0.5) * 40;
    const c = palette[i % palette.length];
    col.set([c.r, c.g, c.b], i * 3);
  }
  const pGeo = new THREE.BufferGeometry();
  pGeo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  pGeo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  const points = new THREE.Points(pGeo, new THREE.PointsMaterial({ size: 0.22, vertexColors: true, transparent: true, opacity: 0.75 }));
  scene.add(points);

  // Connecting "route" lines between nearby particles
  const linePos = [];
  for (let i = 0; i < COUNT; i += 3) {
    for (let j = i + 3; j < COUNT; j += 7) {
      const dx = pos[i * 3] - pos[j * 3], dy = pos[i * 3 + 1] - pos[j * 3 + 1], dz = pos[i * 3 + 2] - pos[j * 3 + 2];
      if (dx * dx + dy * dy + dz * dz < 30) linePos.push(pos[i * 3], pos[i * 3 + 1], pos[i * 3 + 2], pos[j * 3], pos[j * 3 + 1], pos[j * 3 + 2]);
    }
  }
  const lGeo = new THREE.BufferGeometry();
  lGeo.setAttribute("position", new THREE.Float32BufferAttribute(linePos, 3));
  const lines = new THREE.LineSegments(lGeo, new THREE.LineBasicMaterial({ color: 0x6366f1, transparent: true, opacity: 0.14 }));
  scene.add(lines);

  // Floating glass shapes
  scene.add(new THREE.AmbientLight(0xffffff, 0.9));
  const light = new THREE.PointLight(0xa78bfa, 120, 100);
  light.position.set(10, 12, 20);
  scene.add(light);
  const shapes = [];
  const mk = (geo, color, x, y, z, s) => {
    const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color, roughness: 0.25, metalness: 0.35, transparent: true, opacity: 0.55 }));
    m.position.set(x, y, z); m.scale.setScalar(s);
    const w = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.5 }));
    m.add(w); scene.add(m); shapes.push(m);
  };
  if (window.innerWidth >= 992) {
    mk(new THREE.IcosahedronGeometry(1.6, 0), 0x6366f1, -26, 14, -10, 1);
    mk(new THREE.TorusGeometry(1.4, 0.45, 12, 40), 0x9333ea, 24, -13, -8, 1);
    mk(new THREE.OctahedronGeometry(1.3, 0), 0x38bdf8, 6, 13, -10, 1);
  }

  let mx = 0, my = 0;
  window.addEventListener("mousemove", (e) => { mx = e.clientX / innerWidth - 0.5; my = e.clientY / innerHeight - 0.5; }, { passive: true });

  function resize() {
    const r = canvas.parentElement.getBoundingClientRect();
    renderer.setSize(r.width, r.height, false);
    camera.aspect = r.width / r.height;
    camera.updateProjectionMatrix();
  }
  resize();
  window.addEventListener("resize", resize);

  let visible = true;
  new IntersectionObserver(([en]) => (visible = en.isIntersecting)).observe(canvas);

  const clock = new THREE.Clock();
  (function loop() {
    requestAnimationFrame(loop);
    if (!visible || document.hidden) return;
    const t = clock.getElapsedTime();
    points.rotation.y = t * 0.03 + mx * 0.3;
    points.rotation.x = my * 0.2;
    lines.rotation.copy(points.rotation);
    shapes.forEach((s, i) => {
      s.rotation.x = t * (0.2 + i * 0.1);
      s.rotation.y = t * (0.25 + i * 0.05);
      s.position.y += Math.sin(t * 0.8 + i) * 0.006;
    });
    renderer.render(scene, camera);
  })();
}
