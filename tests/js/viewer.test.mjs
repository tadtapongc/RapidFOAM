import { test } from 'node:test';
import assert from 'node:assert/strict';

import { createDom, loadScript } from './harness.mjs';

/** Build a bare STLViewer instance without running the WebGL-heavy init(). */
function makeViewer(extraThree = {}) {
  const dom = createDom('<div id="viewer"></div><div id="scale-warning"></div>');
  const window = loadScript(dom, 'viewer.js');

  function makeDisposable(tag) {
    return {
      tag,
      geometry: { dispose() { this.disposed = true; } },
      material: { dispose() { this.disposed = true; } },
    };
  }

  class ArrowHelperStub {
    constructor() {
      this.line = makeDisposable('line');
      this.cone = makeDisposable('cone');
      this.visible = true;
      this.children = [this.line, this.cone];
    }
    traverse(fn) { this.children.forEach(fn); }
  }

  const THREE = {
    ...extraThree,
    Vector3: class {
      constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
      clone() { return new THREE.Vector3(this.x, this.y, this.z); }
      copy(v) { this.x = v.x; this.y = v.y; this.z = v.z; return this; }
      set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
      normalize() { return this; }
      length() { return Math.hypot(this.x, this.y, this.z); }
      multiplyScalar() { return this; }
    },
    ArrowHelper: ArrowHelperStub,
  };
  window.THREE = THREE;

  const viewer = Object.create(window.STLViewer.prototype);
  Object.assign(viewer, {
    container: null,
    scene: { children: [], add(o) { this.children.push(o); }, remove(o) { const i = this.children.indexOf(o); if (i >= 0) this.children.splice(i, 1); } },
    camera: null,
    controls: null,
    flowArrow: null,
    domainBoxGroup: null,
    domainMin: null,
    domainMax: null,
    symPlaneCoord: null,
    flowDirection: '-z',
    showFlow: true,
    showDomain: true,
  });
  viewer._window = window;
  return viewer;
}

// ---------------------------------------------------------------- Bug #6

function vec(viewer, x = 0, y = 0, z = -1) {
  return new viewer._window.THREE.Vector3(x, y, z);
}

test('updateFlowArrow disposes the previous arrow before replacing it', () => {
  const viewer = makeViewer();
  viewer.updateFlowArrow(vec(viewer), vec(viewer), 1);
  const first = viewer.flowArrow;
  viewer.updateFlowArrow(vec(viewer), vec(viewer), 1);
  assert.notEqual(viewer.flowArrow, first);
  assert.equal(first.line.geometry.disposed, true);
  assert.equal(first.line.material.disposed, true);
  assert.equal(first.cone.geometry.disposed, true);
  assert.equal(first.cone.material.disposed, true);
});

test('updateFlowArrow removes the old arrow from the scene', () => {
  const viewer = makeViewer();
  viewer.updateFlowArrow(vec(viewer), vec(viewer), 1);
  const first = viewer.flowArrow;
  viewer.updateFlowArrow(vec(viewer), vec(viewer), 1);
  assert.ok(!viewer.scene.children.includes(first));
});

// ---------------------------------------------------------------- Bug #10

test('updateDomainBox(null, null) clears stale domain state', () => {
  const viewer = makeViewer();
  viewer.domainMin = [-1, -1, -1];
  viewer.domainMax = [1, 1, 1];
  viewer.symPlaneCoord = 0.0;
  viewer.updateDomainBox(null, null);
  assert.equal(viewer.domainMin, null);
  assert.equal(viewer.domainMax, null);
  assert.equal(viewer.symPlaneCoord, null);
});

// ---------------------------------------------------------------- Bug #2

test('recomputeOverallBoundingBox scales far plane and maxDistance for large models', () => {
  const dom = createDom('<div id="viewer"></div>');
  const window = loadScript(dom, 'viewer.js');

  class Box3Stub {
    constructor() {
      this.min = { x: 0, y: 0, z: 0 };
      this.max = { x: 0, y: 0, z: 0 };
    }
    union(other) { this.min = other.min; this.max = other.max; return this; }
    getSize(target) {
      target.x = this.max.x - this.min.x;
      target.y = this.max.y - this.min.y;
      target.z = this.max.z - this.min.z;
      return target;
    }
  }

  const THREE = {
    Box3: Box3Stub,
    Box3Helper: class { constructor() { this.visible = true; } },
    Vector3: class {
      constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
      set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
      length() { return Math.hypot(this.x, this.y, this.z); }
    },
  };
  window.THREE = THREE;

  const viewer = Object.create(window.STLViewer.prototype);
  Object.assign(viewer, {
    scene: { children: [], add() {}, remove() {} },
    camera: { far: 2000, updateProjectionMatrix() { this.updated = true; } },
    controls: { maxDistance: 1500 },
    stlMeshes: new Map(),
    bboxHelper: null,
    showBounds: true,
    domainMin: null,
    groundGrid: null,
  });

  // A 650 mm model (maxDim > 20 triggers the mm warning) extends far beyond the
  // default 2000 far plane / 1500 maxDistance framing distance.
  const geometry = {
    boundingBox: new Box3Stub(),
    computeBoundingBox() {},
  };
  geometry.boundingBox.min = { x: 0, y: 0, z: 0 };
  geometry.boundingBox.max = { x: 650, y: 300, z: 200 };
  viewer.stlMeshes.set('big.stl', { geometry });

  const info = viewer.recomputeOverallBoundingBox();
  assert.equal(info.isLikelyMM, true);
  assert.ok(viewer.camera.far > 2000, `far should grow, got ${viewer.camera.far}`);
  assert.ok(viewer.controls.maxDistance > 1500, `maxDistance should grow, got ${viewer.controls.maxDistance}`);
  assert.equal(viewer.camera.updated, true);
});

// ---------------------------------------------------------------- Bug #9

test('constructor marks the viewer unavailable when the container is missing', () => {
  const dom = createDom('<div id="something-else"></div>');
  const window = loadScript(dom, 'viewer.js');
  const originalWarn = window.console.warn;
  window.console.warn = () => {};
  try {
    const viewer = new window.STLViewer('does-not-exist');
    assert.equal(viewer.available, false);
    assert.equal(viewer.scene, undefined);
  } finally {
    window.console.warn = originalWarn;
  }
});

test('constructor marks the viewer unavailable when THREE is absent', () => {
  const dom = createDom('<div id="viewer"></div>');
  const window = loadScript(dom, 'viewer.js');
  delete window.THREE;
  const originalWarn = window.console.warn;
  window.console.warn = () => {};
  try {
    const viewer = new window.STLViewer('viewer');
    assert.equal(viewer.available, false);
  } finally {
    window.console.warn = originalWarn;
  }
});

// ---------------------------------------------------------------- Bug #11

test('dispose cancels the RAF loop, removes listeners and disposes the renderer', () => {
  const viewer = makeViewer();
  viewer._window.requestAnimationFrame = () => 1234;
  viewer._window.cancelAnimationFrame = (id) => { viewer._window._cancelled = id; };
  const listenerRemovals = [];
  viewer._window.removeEventListener = (name) => listenerRemovals.push(name);
  const windowListener = () => {};
  viewer._onWindowResize = windowListener;
  let disconnected = false;
  viewer.resizeObserver = { disconnect() { disconnected = true; } };
  let rendererDisposed = false;
  viewer.renderer = {
    domElement: { parentNode: { removeChild() {} } },
    dispose() { rendererDisposed = true; },
  };
  viewer.stlGroup = { children: [], traverse() {}, remove() {} };
  viewer.stlMeshes = new Map();
  viewer._rafId = 42;

  viewer.dispose();

  assert.equal(viewer.disposed, true);
  assert.equal(viewer.available, false);
  assert.equal(viewer._rafId, null);
  assert.equal(viewer._window._cancelled, 42);
  assert.equal(disconnected, true);
  assert.equal(rendererDisposed, true);
  assert.ok(listenerRemovals.includes('resize'));
});

test('animate() stops rescheduling after dispose()', () => {
  const viewer = makeViewer();
  let calls = 0;
  viewer._window.requestAnimationFrame = () => { calls += 1; return calls; };
  viewer.container = { clientWidth: 0, clientHeight: 0 };
  viewer.disposed = true;
  viewer.animate();
  assert.equal(calls, 0);
});

// ---------------------------------------------------------------- Case frame (notchback axis report)

const plain = (v) => Array.from(v, (c) => c + 0); // drop -0 so deepEqual compares values

test('frameVectors default frame keeps the old camera layout (flow -z, up +y, lateral +x)', () => {
  const viewer = makeViewer();
  const f = viewer._window.STLViewer.frameVectors('-z', '+y');
  assert.deepEqual(plain(f.flow), [0, 0, -1]);
  assert.deepEqual(plain(f.up), [0, 1, 0]);
  assert.deepEqual(plain(f.lat), [1, 0, 0]);
});

test('frameVectors follows a z-up, +x-flow case such as DrivAer', () => {
  const viewer = makeViewer();
  const f = viewer._window.STLViewer.frameVectors('+x', '+z');
  assert.deepEqual(plain(f.flow), [1, 0, 0]);
  assert.deepEqual(plain(f.up), [0, 0, 1]);
  assert.deepEqual(plain(f.lat), [0, -1, 0]);
});

test('frameVectors picks a different up when it is given the flow axis', () => {
  const viewer = makeViewer();
  const f = viewer._window.STLViewer.frameVectors('-y', 'y');
  assert.notEqual(f.up.findIndex((c) => c !== 0), 1);
});

test('setFrame rebuilds the orbit controls about the new up axis', () => {
  const built = [];
  class OrbitControlsStub {
    constructor(camera) {
      this.upAtBuild = [camera.up.x, camera.up.y, camera.up.z];
      this.target = new viewer._window.THREE.Vector3();
      this.maxDistance = 0;
      built.push(this);
    }
    update() {}
    dispose() { this.disposed = true; }
  }
  const viewer = makeViewer({ OrbitControls: OrbitControlsStub });
  viewer.frame = viewer._window.STLViewer.frameVectors('-z', '+y');
  viewer.renderer = { domElement: {} };
  viewer.camera = { up: new viewer._window.THREE.Vector3(0, 1, 0) };
  viewer._makeControls();
  const first = viewer.controls;
  first.target.set(1, 2, 3);

  assert.equal(viewer.setFrame('+x', '+z'), true);
  assert.notEqual(viewer.controls, first);
  assert.equal(first.disposed, true);
  assert.deepEqual(Array.from(viewer.controls.upAtBuild), [0, 0, 1]);
  assert.deepEqual([viewer.controls.target.x, viewer.controls.target.y, viewer.controls.target.z], [1, 2, 3]);

  assert.equal(viewer.setFrame('+x', '+z'), false); // same frame: keep the controls
  assert.equal(built.length, 2);
});

// ---------------------------------------------------------------- Half-model mirror (Ahmed: 2 of 4 stilts)

function mirrorViewer() {
  class V3 {
    constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
    getComponent(i) { return [this.x, this.y, this.z][i]; }
    setComponent(i, v) { this['xyz'[i]] = v; return this; }
  }
  class Plane { constructor(normal, constant) { this.normal = normal; this.constant = constant; } }
  class Mesh {
    constructor(geometry, material) {
      this.geometry = geometry; this.material = material;
      this.scale = new V3(1, 1, 1); this.position = new V3();
    }
  }
  const viewer = makeViewer({ Plane, Mesh });
  viewer._window.THREE.Vector3 = V3;
  const children = [];
  viewer.stlGroup = { children, add(o) { children.push(o); }, remove(o) { const i = children.indexOf(o); if (i >= 0) children.splice(i, 1); } };
  viewer.stlMeshes = new Map();
  viewer.mirrorSpec = null;
  viewer.mirrorMeshes = [];
  const material = () => ({
    clippingPlanes: null,
    color: { k: 1, multiplyScalar(f) { this.k *= f; } },
    clone() { const m = material(); m.cloned = true; return m; },
    dispose() { this.disposed = true; },
  });
  viewer.addPart = (name, minX, maxX) => {
    const mesh = new Mesh({ boundingBox: { min: new V3(minX, 0, 0), max: new V3(maxX, 1, 1) } }, material());
    mesh.name = name;
    viewer.stlMeshes.set(name, mesh);
    viewer.stlGroup.add(mesh);
    return mesh;
  };
  return viewer;
}

test('setMirror clips parts to the meshed side and adds a reflected copy', () => {
  const viewer = mirrorViewer();
  const stilts = viewer.addPart('ahmed_stilts.stl', 0.148, 0.178);
  viewer.setMirror({ axis: 'x', coord: 0, keep: 1 });

  assert.equal(viewer.mirrorMeshes.length, 1);
  const mirror = viewer.mirrorMeshes[0];
  assert.equal(mirror.geometry, stilts.geometry); // shared, not copied
  assert.equal(mirror.scale.x, -1);
  assert.equal(mirror.position.x, 0);
  assert.ok(mirror.material.color.k < 1); // drawn darker
  const kept = stilts.material.clippingPlanes[0];
  assert.deepEqual([kept.normal.x, kept.constant + 0], [1, 0]); // keep x >= 0
  const reflected = mirror.material.clippingPlanes[0];
  assert.deepEqual([reflected.normal.x, reflected.constant + 0], [-1, 0]); // keep x <= 0
  assert.doesNotThrow(() => mirror.raycast());
});

test('setMirror reflects about a plane off the origin and on the negative side', () => {
  const viewer = mirrorViewer();
  viewer.addPart('wing.stl', -1.0, 0.25);
  viewer.setMirror({ axis: 'x', coord: 0.25, keep: -1 });
  const mirror = viewer.mirrorMeshes[0];
  assert.equal(mirror.position.x, 0.5); // p -> 2c - p
  const kept = viewer.stlMeshes.get('wing.stl').material.clippingPlanes[0];
  assert.deepEqual([kept.normal.x, kept.constant], [-1, 0.25]); // keep x <= 0.25
});

test('setMirror with no plane takes it from the geometry like the mesher', () => {
  const near = mirrorViewer();
  near.addPart('a.stl', 0.01, 0.4);
  near.setMirror({ axis: 'x', coord: null, keep: 1 });
  assert.equal(near.mirrorCoord, 0);
  const far = mirrorViewer();
  far.addPart('a.stl', 0.3, 0.9);
  far.setMirror({ axis: 'x', coord: null, keep: 1 });
  assert.equal(far.mirrorCoord, 0.3);
});

test('setMirror(null) removes the reflection and the clipping', () => {
  const viewer = mirrorViewer();
  const part = viewer.addPart('a.stl', 0, 1);
  viewer.setMirror({ axis: 'x', coord: 0, keep: 1 });
  const mirror = viewer.mirrorMeshes[0];
  viewer.setMirror(null);
  assert.equal(viewer.mirrorMeshes.length, 0);
  assert.equal(viewer.stlGroup.children.includes(mirror), false);
  assert.equal(mirror.material.disposed, true);
  assert.equal(part.material.clippingPlanes, null);
  viewer.setMirror({ axis: 'xy', coord: 0, keep: 1 }); // not an axis: no mirror
  assert.equal(viewer.mirrorMeshes.length, 0);
});

test('a display copy reports the original exact bounds, not its own smaller box', () => {
  const viewer = makeViewer();
  class V3 { constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; } }
  class Box3 {
    constructor(min = new V3(Infinity, Infinity, Infinity), max = new V3(-Infinity, -Infinity, -Infinity)) {
      this.min = min; this.max = max;
    }
    union(b) {
      this.min = new V3(Math.min(this.min.x, b.min.x), Math.min(this.min.y, b.min.y), Math.min(this.min.z, b.min.z));
      this.max = new V3(Math.max(this.max.x, b.max.x), Math.max(this.max.y, b.max.y), Math.max(this.max.z, b.max.z));
      return this;
    }
  }
  Object.assign(viewer._window.THREE, { Vector3: V3, Box3 });
  const copyBox = new Box3(new V3(0.01, 0.01, 0.01), new V3(4.59, 1.99, 1.39)); // one cell inside
  viewer.stlMeshes = new Map([
    ['body.stl', { geometry: { boundingBox: copyBox }, userData: { exactBounds: { min: [0, 0, 0], max: [4.6, 2, 1.4] } } }],
    ['small.stl', { geometry: { boundingBox: new Box3(new V3(-1, 0.5, 0.5), new V3(0, 1, 1)) }, userData: {} }],
  ]);
  const box = viewer.getCombinedBoundingBox();
  assert.deepEqual([Array.from(box.min), Array.from(box.max)], [[-1, 0, 0], [4.6, 2, 1.4]]);
});
