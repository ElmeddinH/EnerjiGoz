// Voltİz — 3D Rəqəmsal Əkiz görünüşü (three.js r186, oflayn: /static/vendor/three/).
// Yalnız çəkir: rəqəmlər və mətnlər app.js-dən (API-dən) gəlir. Bina parametrikdir, yük simulyasiyadır.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

const LOAD_STOPS = [
  [0.0, new THREE.Color("#2E7D4F")],
  [0.5, new THREE.Color("#E3B341")],
  [1.0, new THREE.Color("#B8502F")],
];
const IDLE_ZONE = new THREE.Color("#D5DED1");
const HILITE = new THREE.Color("#CDF26B");
const PULSE = new THREE.Color("#B8502F"); // T13-2: canlı təkrarda aktiv tapıntının sistemi
const SHELL = new Set(["fasad", "dam", "nuve", "zirzemi"]);
const XRAY_OPACITY = { fasad: 0.13, dam: 0.12, nuve: 0.3, zirzemi: 0.45 };

export function loadColor(t) {
  const x = Math.max(0, Math.min(1, t));
  for (let i = 1; i < LOAD_STOPS.length; i++) {
    const [p1, c1] = LOAD_STOPS[i];
    const [p0, c0] = LOAD_STOPS[i - 1];
    if (x <= p1) return c0.clone().lerp(c1, (x - p0) / (p1 - p0));
  }
  return LOAD_STOPS[LOAD_STOPS.length - 1][1].clone();
}

export function createTwin3D(host, opts = {}) {
  const canvas = document.createElement("canvas");
  canvas.className = "twin3d-canvas";
  host.prepend(canvas);
  const labelLayer = document.createElement("div");
  labelLayer.className = "twin3d-labels";
  host.appendChild(labelLayer);

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;

  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xf4f8f0, 0xaeb9a8, 1.35));
  const sun = new THREE.DirectionalLight(0xfff4e2, 2.1);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.bias = -0.0004;
  scene.add(sun, sun.target);
  const fill = new THREE.DirectionalLight(0xe6eeff, 0.55);
  scene.add(fill);

  const camera = new THREE.PerspectiveCamera(30, 1, 0.5, 4000);
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.maxPolarAngle = Math.PI * 0.495;
  controls.screenSpacePanning = true;
  // Təkər tələsi yoxdur: adi təkər səhifəni sürüşdürür, zoom yalnız Ctrl + təkər (toxunuşda iki barmaq)
  controls.enableZoom = false;
  host.addEventListener("wheel", (ev) => { controls.enableZoom = ev.ctrlKey; }, { capture: true, passive: true });
  host.addEventListener("touchstart", () => { controls.enableZoom = true; }, { capture: true, passive: true });
  const hint = document.createElement("div");
  hint.className = "twin3d-hint";
  hint.textContent = "Ctrl + təkər: yaxınlaşdır";
  host.appendChild(hint);

  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  const nodes = new Map(); // node adı → { obj, meshes: [], extras }
  let bina = null;
  let homePose = null;
  let tween = null;
  let xray = true;
  let filterSys = "all";
  let focusSys = null; // Set — tapıntının sistemləri (SIMUL_HC: soyutma + isitmə)
  let pulseSys = null; // Set — canlı təkrarda həmin saatda aktiv tapıntıların sistemləri (kamera hərəkət etmir)
  let span = 50;
  const bubbles = new Map(); // avadanlıq id → yük qabarcığı (ölçü və rəng saatın yükünə mütənasib)
  let labels = [];
  let disposed = false;
  let lastHoverKey = "";

  function resize() {
    const w = host.clientWidth || 1;
    const h = host.clientHeight || 1;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  const ro = new ResizeObserver(resize);
  ro.observe(host);
  resize();

  function eachMesh(name, fn) {
    const n = nodes.get(name);
    if (n) n.meshes.forEach(fn);
  }

  function applyShell() {
    for (const [name, n] of nodes) {
      if (!SHELL.has(name)) continue;
      n.meshes.forEach((m) => {
        const mat = m.material;
        const isGlass = mat.name === "glass";
        mat.transparent = xray;
        mat.opacity = xray ? (isGlass ? 0.1 : XRAY_OPACITY[name]) : 1;
        mat.depthWrite = !xray;
        m.castShadow = !xray || name === "nuve";
        mat.needsUpdate = true;
      });
    }
    eachMesh("zirzemi", (m) => (m.visible = xray));
    nodes.forEach((n, name) => {
      if (name.startsWith("mertebe_")) n.meshes.forEach((m) => (m.visible = xray));
    });
  }

  function addGround(outline) {
    const s = new THREE.Shape();
    const R = 900;
    s.moveTo(-R, -R); s.lineTo(R, -R); s.lineTo(R, R); s.lineTo(-R, R); s.lineTo(-R, -R);
    const hole = new THREE.Path();
    outline.forEach(([x, z], i) => (i ? hole.lineTo(x, -z) : hole.moveTo(x, -z)));
    hole.closePath();
    s.holes.push(hole);
    const ground = new THREE.Mesh(
      new THREE.ShapeGeometry(s),
      new THREE.MeshStandardMaterial({ color: 0xe4ebe0, roughness: 1 })
    );
    ground.rotation.x = -Math.PI / 2;
    ground.receiveShadow = true;
    scene.add(ground);
  }

  function frame(binaMeta) {
    const bb = binaMeta.olculer.bbox;
    const cx = (bb.x[0] + bb.x[1]) / 2;
    const cz = (bb.z[0] + bb.z[1]) / 2;
    span = Math.max(bb.x[1] - bb.x[0], bb.z[1] - bb.z[0], bb.y[1] * 1.4);
    const dist = (span / (2 * Math.tan((camera.fov * Math.PI) / 360))) * 0.92;
    const dir = new THREE.Vector3(0.62, 0.5, 1.0).normalize();
    const target = new THREE.Vector3(cx, bb.y[1] * 0.38, cz);
    homePose = { target, position: target.clone().addScaledVector(dir, dist) };
    camera.position.copy(homePose.position);
    controls.target.copy(target);
    controls.minDistance = span * 0.25;
    controls.maxDistance = span * 4;
    camera.near = Math.max(0.5, span / 400);
    camera.far = span * 20;
    camera.updateProjectionMatrix();
    controls.update();
    sun.position.set(cx + span * 0.6, span * 1.1, cz + span * 0.8);
    sun.target.position.set(cx, 0, cz);
    const half = span * 0.9;
    Object.assign(sun.shadow.camera, { left: -half, right: half, top: half, bottom: -half, near: 1, far: span * 4 });
    sun.shadow.camera.updateProjectionMatrix();
    fill.position.set(cx - span, span * 0.6, cz - span);
  }

  function goTo(pose, ms = 900) {
    if (!pose) return;
    tween = {
      fromPos: camera.position.clone(), toPos: pose.position.clone(),
      fromT: controls.target.clone(), toT: pose.target.clone(),
      start: performance.now(), ms,
    };
  }

  async function load(glbUrl, binaMeta) {
    bina = binaMeta;
    const gltf = await new GLTFLoader().loadAsync(glbUrl);
    const root = gltf.scene;
    scene.add(root);
    for (const name of binaMeta.nodes || []) {
      const obj = root.getObjectByName(name);
      if (!obj) continue;
      const meshes = [];
      obj.traverse((o) => {
        if (o.isMesh) {
          o.material = o.material.clone(); // node-a xas rəng/şəffaflıq
          o.material.userData.baseColor = o.material.color.clone();
          o.castShadow = true;
          o.receiveShadow = true;
          meshes.push(o);
        }
      });
      nodes.set(name, { obj, meshes, extras: obj.userData || {} });
    }
    addGround(binaMeta.olculer.kontur_xz);
    frame(binaMeta);
    applyShell();
    host.dataset.loaded = "true";
  }

  // loads: { floors: [{floor, kw}], peak, equipment: [{id, kw, peak}] } — dəyərlər API-dən
  function setLoads(loads) {
    if (!bina) return;
    const peak = loads.peak > 0 ? loads.peak : 1;
    for (const f of loads.floors) {
      const name = `mertebe_${String(f.floor).padStart(2, "0")}`;
      const c = f.kw === null ? IDLE_ZONE : loadColor(f.kw / peak);
      eachMesh(name, (m) => {
        m.material.color.copy(c);
        m.material.userData.baseColor = c.clone();
        m.material.transparent = true;
        m.material.opacity = f.kw === null ? 0.35 : 0.82;
        m.material.depthWrite = f.kw !== null;
        m.material.emissive.copy(c).multiplyScalar(0.12);
      });
    }
    // Avadanlıq: parıltı və qabarcıq bu saatda ən böyük qurğuya nisbətdə (enerjinin harada olduğu görünsün)
    const eqs = loads.equipment || [];
    const maxKw = Math.max(1e-9, ...eqs.map((e) => e.kw || 0));
    const anchors = new Map((bina.avadanliq || []).map((a) => [a.id, a.anchor]));
    for (const e of eqs) {
      const t = Math.max(0, e.kw || 0) / maxKw;
      eachMesh(e.id, (m) => {
        m.material.emissive.copy(loadColor(t)).multiplyScalar(0.04 + 0.5 * t);
      });
      if (!anchors.has(e.id)) continue;
      let b = bubbles.get(e.id);
      if (!b) {
        b = new THREE.Mesh(
          new THREE.SphereGeometry(1, 24, 16),
          new THREE.MeshBasicMaterial({ transparent: true, depthWrite: false })
        );
        b.position.set(...anchors.get(e.id));
        b.renderOrder = 2;
        scene.add(b);
        bubbles.set(e.id, b);
      }
      b.userData.r = span * 0.075 * (0.18 + 0.82 * Math.sqrt(t));
      b.userData.system = e.system;
      b.material.color.copy(loadColor(t));
      b.material.opacity = 0.16 + 0.34 * t;
      b.visible = (e.kw || 0) > 0;
    }
  }

  function setFilter(sys) {
    filterSys = sys || "all";
    for (const b of bubbles.values()) b.userData.dim = !(filterSys === "all" || b.userData.system === filterSys);
    for (const [name, n] of nodes) {
      const s = n.extras.system;
      if (!s) continue;
      const on = filterSys === "all" || s === filterSys;
      n.meshes.forEach((m) => {
        m.material.transparent = !on;
        m.material.opacity = on ? 1 : 0.18;
        m.material.depthWrite = on;
      });
    }
  }

  function focusSystem(sys) {
    const list = Array.isArray(sys) ? sys : sys ? [sys] : [];
    focusSys = list.length ? new Set(list) : null;
    if (!focusSys || !bina) return;
    const box = new THREE.Box3();
    for (const n of nodes.values()) if (focusSys.has(n.extras.system)) box.expandByObject(n.obj);
    if (box.isEmpty()) return;
    const c = box.getCenter(new THREE.Vector3());
    const size = box.getSize(new THREE.Vector3()).length();
    const dir = camera.position.clone().sub(controls.target).normalize();
    const dist = Math.max(size * 1.6, 45);
    goTo({ target: c, position: c.clone().addScaledVector(dir, dist) });
  }

  function setXray(on) {
    xray = !!on;
    applyShell();
    setFilter(filterSys);
  }

  function setSimple(on) {
    renderer.shadowMap.enabled = !on;
    renderer.setPixelRatio(on ? 1 : Math.min(window.devicePixelRatio || 1, 1.5));
    scene.traverse((o) => { if (o.material) o.material.needsUpdate = true; });
    resize();
  }

  // labels: [{id, text, cls}] — mövqe bina.json → avadanliq[].anchor
  function setLabels(list) {
    labelLayer.innerHTML = "";
    const anchors = new Map((bina && bina.avadanliq ? bina.avadanliq : []).map((a) => [a.id, a.anchor]));
    labels = list
      .filter((l) => anchors.has(l.id))
      .map((l) => {
        const el = document.createElement("div");
        el.className = `twin3d-label ${l.cls || ""}`;
        el.dataset.sys = l.system || "";
        el.textContent = l.text;
        labelLayer.appendChild(el);
        return { el, pos: new THREE.Vector3(...anchors.get(l.id)), system: l.system };
      });
  }

  function placeLabels() {
    const w = host.clientWidth;
    const h = host.clientHeight;
    const v = new THREE.Vector3();
    const shown = [];
    for (const l of labels) {
      v.copy(l.pos).project(camera);
      const hidden = v.z > 1 || (filterSys !== "all" && l.system !== filterSys) || (focusSys && !focusSys.has(l.system));
      l.el.style.display = hidden ? "none" : "";
      if (!hidden) shown.push({ l, x: ((v.x + 1) / 2) * w, y: ((1 - v.y) / 2) * h, lw: l.el.offsetWidth, lh: l.el.offsetHeight });
    }
    // Üst-üstə düşən etiketləri yuxarı sürüşdür (aşağıdan yuxarı)
    shown.sort((a, b) => b.y - a.y);
    const placed = [];
    for (const s of shown) {
      let top = s.y - s.lh * 1.2;
      for (let guard = 0; guard < 12; guard++) {
        const clash = placed.find((p) => Math.abs(p.x - s.x) < (p.lw + s.lw) / 2 + 4 && top < p.top + p.lh + 3 && top + s.lh + 3 > p.top);
        if (!clash) break;
        top = clash.top - s.lh - 4;
      }
      placed.push({ x: s.x, top, lw: s.lw, lh: s.lh });
      s.l.el.style.transform = `translate(${s.x - s.lw / 2}px, ${top}px)`;
    }
  }

  function pick(ev) {
    const r = canvas.getBoundingClientRect();
    pointer.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
    raycaster.setFromCamera(pointer, camera);
    const targets = [];
    for (const [name, n] of nodes) {
      if (SHELL.has(name) && xray) continue;
      if (name.startsWith("mertebe_") && !xray) continue;
      n.meshes.forEach((m) => m.visible && targets.push(m));
    }
    const hit = raycaster.intersectObjects(targets, false)[0];
    if (!hit) return null;
    let o = hit.object;
    while (o && !nodes.has(o.name)) o = o.parent;
    if (!o) return null;
    const ex = nodes.get(o.name).extras;
    if (o.name.startsWith("mertebe_")) return { kind: "floor", floor: ex.floor, key: o.name };
    if (ex.system) return { kind: "equipment", id: o.name, system: ex.system, key: o.name };
    return null;
  }

  canvas.addEventListener("pointermove", (ev) => {
    if (!opts.onHover) return;
    const info = pick(ev);
    const key = info ? info.key : "";
    if (key !== lastHoverKey || info) opts.onHover(info, ev.clientX, ev.clientY);
    lastHoverKey = key;
  });
  // T13-1: klik (sürükləmə deyil) → "Bu rəqəm necə alındı?"
  let downAt = null;
  canvas.addEventListener("pointerdown", (ev) => { downAt = [ev.clientX, ev.clientY]; });
  canvas.addEventListener("pointerup", (ev) => {
    if (!downAt || !opts.onPick) return;
    const moved = Math.hypot(ev.clientX - downAt[0], ev.clientY - downAt[1]);
    downAt = null;
    if (moved < 6) opts.onPick(pick(ev));
  });
  canvas.addEventListener("pointerleave", () => {
    lastHoverKey = "";
    if (opts.onHover) opts.onHover(null);
  });

  function animate(now) {
    if (disposed) return;
    requestAnimationFrame(animate);
    if (!host.offsetParent) return; // bölmə gizlidirsə çəkmə
    if (tween) {
      const t = Math.min(1, (now - tween.start) / tween.ms);
      const e = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      camera.position.lerpVectors(tween.fromPos, tween.toPos, e);
      controls.target.lerpVectors(tween.fromT, tween.toT, e);
      if (t === 1) tween = null;
    }
    if (focusSys) {
      const k = 0.35 + 0.35 * Math.sin(now / 260);
      for (const n of nodes.values()) {
        if (!focusSys.has(n.extras.system)) continue;
        n.meshes.forEach((m) => m.material.emissive.copy(HILITE).multiplyScalar(k));
      }
    }
    if (pulseSys && pulseSys.size) {
      const k = 0.25 + 0.3 * (0.5 + 0.5 * Math.sin(now / 180));
      for (const n of nodes.values()) {
        if (!pulseSys.has(n.extras.system) || (focusSys && focusSys.has(n.extras.system))) continue;
        n.meshes.forEach((m) => m.material.emissive.copy(PULSE).multiplyScalar(k));
      }
    }
    const pulse = 1 + 0.05 * Math.sin(now / 420);
    for (const b of bubbles.values()) {
      b.scale.setScalar((b.userData.r || 1) * pulse);
      b.material.visible = !b.userData.dim && !(focusSys && !focusSys.has(b.userData.system));
    }
    controls.update();
    renderer.render(scene, camera);
    placeLabels();
  }
  requestAnimationFrame(animate);

  return {
    load,
    setLoads,
    setFilter,
    focusSystem,
    clearFocus() {
      focusSys = null;
    },
    setPulse(list) {
      pulseSys = list && list.length ? new Set(list) : null;
    },
    setXray,
    setSimple,
    setLabels,
    home() {
      goTo(homePose);
    },
    resize,
    dispose() {
      disposed = true;
      bubbles.forEach((b) => { b.geometry.dispose(); b.material.dispose(); });
      ro.disconnect();
      renderer.dispose();
    },
  };
}
