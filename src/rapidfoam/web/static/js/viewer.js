/**
 * 3D Geometry & Wind Tunnel Inspector using Three.js
 */

// One colour per STL file, in a fixed order: the validated dark categorical palette
// (blue, orange, aqua, yellow, magenta, green, violet, red). Keep in step with STL_CHIP_COLORS in app.js.
const STL_PALETTE = [
  0x338ced, 0xe76624, 0x00a888, 0xd28e05,
  0xe24d8b, 0x0aac23, 0x9887ef, 0xeb6263,
];

class STLViewer {
  constructor(containerId) {
    // `available` distinguishes a usable viewer from a half-initialised one:
    // callers should treat the instance as unusable unless this is true.
    this.available = false;
    this.disposed = false;
    this._rafId = null;
    this._onWindowResize = null;
    this.resizeObserver = null;

    this.container = document.getElementById(containerId);
    if (!this.container) {
      console.warn(`STLViewer: container '${containerId}' not found; 3D viewer unavailable.`);
      return;
    }

    this.scene = null;
    this.camera = null;
    this.renderer = null;
    this.controls = null;
    this.stlGroup = null;
    this.stlMeshes = new Map(); // filename -> THREE.Mesh
    this.hiddenSTLs = new Set(); // filenames toggled invisible via the geometry eye button
    this.mirrorSpec = null; // half model shown mirrored: { axis, coord, keep }
    this.mirrorMeshes = [];
    this.mirrorCoord = null;
    this.bboxHelper = null;
    this.domainBoxGroup = null;
    this.regionGroup = null; // refinement boxes (wake boxes, ground gap, user boxes)
    this.regionObjects = new Map(); // region name -> { edges, fill, label, color }
    this.showRegions = true;
    this.highlightedRegion = null;
    this.groundGrid = null;
    this.flowArrow = null;
    this.originAxesGroup = null;
    this.gizmoScene = null;
    this.gizmoCamera = null;

    this.showBounds = true;
    this.showDomain = true;
    this.showGround = true;
    this.showFlow = true;
    this.showAxes = true;

    this.currentFocusTarget = 'domain'; // 'domain' or 'model'
    this.domainMin = null;
    this.domainMax = null;
    this.flowDirection = '-z';
    this.symPlaneCoord = null;
    // Case frame for the camera presets: flow direction, up (opposite to downforce) and lateral.
    // Default is RapidFOAM's frame (flow -z, up +y); a DrivAer-style case is flow +x, up +z.
    this.frame = STLViewer.frameVectors('-z', '+y');

    this.init();
  }

  // Unit vectors {flow, up, lat} for a flow direction ('+x') and an up axis ('+z'); lat = flow x up,
  // so the side view shows the flow running left to right in every frame.
  static frameVectors(flowDirection, upAxis) {
    const vec = (s, fallback) => {
      const t = String(s || fallback).trim().toLowerCase();
      const name = t.replace(/[^xyz]/g, '') || fallback.replace(/[^xyz]/g, '');
      const v = [0, 0, 0];
      v['xyz'.indexOf(name)] = t.startsWith('-') ? -1 : 1;
      return v;
    };
    const flow = vec(flowDirection, '-z');
    let up = vec(upAxis, '+y');
    if (flow.findIndex((c) => c !== 0) === up.findIndex((c) => c !== 0)) up = flow[1] ? [0, 0, 1] : [0, 1, 0];
    const lat = [
      flow[1] * up[2] - flow[2] * up[1],
      flow[2] * up[0] - flow[0] * up[2],
      flow[0] * up[1] - flow[1] * up[0],
    ];
    return { flow, up, lat };
  }

  _makeControls() {
    if (typeof THREE === 'undefined' || typeof THREE.OrbitControls === 'undefined' || !this.renderer) return;
    const old = this.controls;
    const controls = new THREE.OrbitControls(this.camera, this.renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.05;
    controls.maxDistance = old ? old.maxDistance : 1500;
    if (old) {
      controls.target.copy(old.target);
      try { old.dispose(); } catch (err) { /* no-op */ }
    }
    this.controls = controls;
    controls.update();
  }

  setFrame(flowDirection, upAxis) {
    const next = STLViewer.frameVectors(flowDirection, upAxis);
    const changed = JSON.stringify(next) !== JSON.stringify(this.frame);
    this.frame = next;
    if (changed && this.camera) {
      this.camera.up.set(...next.up);
      // OrbitControls (r128) fixes its orbit axis from camera.up when it is built; rebuild it so a
      // mouse drag turns the model about the case's up axis, not world y.
      if (this.controls) this._makeControls();
    }
    if (this.groundGrid) {
      const upIdx = next.up.findIndex((c) => c !== 0);
      this.groundGrid.rotation.set(0, 0, 0);
      if (upIdx === 0) this.groundGrid.rotation.set(0, 0, -Math.PI / 2);
      else if (upIdx === 2) this.groundGrid.rotation.set(Math.PI / 2, 0, 0);
    }
    return changed;
  }

  // center + a*lat + b*up + c*(upstream), in the case frame.
  _framePoint(center, dist, a, b, c) {
    const { flow, up, lat } = this.frame;
    return new THREE.Vector3(
      center.x + dist * (a * lat[0] + b * up[0] - c * flow[0]),
      center.y + dist * (a * lat[1] + b * up[1] - c * flow[1]),
      center.z + dist * (a * lat[2] + b * up[2] - c * flow[2]),
    );
  }

  get currentMesh() {
    // Backward compatibility: return first loaded mesh
    return this.stlMeshes.values().next().value || null;
  }

  init() {
    if (!this.container) return;
    if (typeof THREE === 'undefined') {
      console.warn('Three.js not loaded. 3D viewer unavailable.');
      return;
    }

    const width = this.container.clientWidth || 600;
    const height = this.container.clientHeight || 480;

    // 1. Scene (transparent clear lets the subtle monochrome studio gradient show behind geometry)
    this.scene = new THREE.Scene();
    this.scene.background = null;

    this.stlGroup = new THREE.Group();
    this.scene.add(this.stlGroup);

    // 2. Camera (Wide view distance so 50m domain fits comfortably)
    this.camera = new THREE.PerspectiveCamera(45, width / height, 0.05, 2000);
    this.camera.position.set(15, 12, 28);

    // 3. Renderer
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    if (typeof this.renderer.setClearColor === 'function') {
      this.renderer.setClearColor(0x000000, 0);
    }
    this.renderer.setSize(width, height);
    this.renderer.setPixelRatio(window.devicePixelRatio);
    this.renderer.shadowMap.enabled = true;
    this.renderer.autoClear = false;

    // Clean container and attach
    const emptyMsg = document.getElementById('viewer-empty-msg');
    if (emptyMsg) emptyMsg.style.display = 'none';
    this.container.appendChild(this.renderer.domElement);

    // 4. Controls
    this.camera.up.set(...this.frame.up);
    this._makeControls();

    // 5. Lighting
    const ambientLight = new THREE.AmbientLight(0xffffff, 0.45);
    this.scene.add(ambientLight);

    const hemiLight = new THREE.HemisphereLight(0xffffff, 0x272a2f, 0.75);
    this.scene.add(hemiLight);

    const dirLight1 = new THREE.DirectionalLight(0xffffff, 0.6);
    dirLight1.position.set(20, 30, 25);
    this.scene.add(dirLight1);

    const dirLight2 = new THREE.DirectionalLight(0xffffff, 0.55);
    dirLight2.position.set(-20, 15, -25);
    this.scene.add(dirLight2);

    // 6. Ground Grid (Spans 60m to encompass complete wind tunnel)
    this.createGroundGrid();

    // 7. Flow Vector Arrow (default -Z)
    this.updateFlowArrow(new THREE.Vector3(0, 0, -1), new THREE.Vector3(0, 1.2, 8.0), 3.0);

    // 8. 3D Origin Axes Triad (at CAD origin 0,0,0)
    this.createOriginAxes(1.5);

    // 9. Corner Orientation Trihedron Gizmo (synchronous camera tracking)
    this.initGizmo();

    // Handle Resize (window and container observer)
    this._onWindowResize = () => this.onResize();
    window.addEventListener('resize', this._onWindowResize);
    if (window.ResizeObserver && this.container) {
      this.resizeObserver = new ResizeObserver(() => this.onResize());
      this.resizeObserver.observe(this.container);
    }

    this.available = true;

    // Animation Loop
    this.animate();
  }

  /**
   * Tear down the RAF loop, listeners, resize observer and WebGL context.
   * Safe to call multiple times. After disposal the instance must not be used.
   */
  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    this.available = false;

    if (this._rafId !== null) {
      window.cancelAnimationFrame(this._rafId);
      this._rafId = null;
    }
    if (this._onWindowResize) {
      window.removeEventListener('resize', this._onWindowResize);
      this._onWindowResize = null;
    }
    if (this.resizeObserver) {
      try { this.resizeObserver.disconnect(); } catch (err) { /* already gone */ }
      this.resizeObserver = null;
    }

    if (this.controls && typeof this.controls.dispose === 'function') {
      try { this.controls.dispose(); } catch (err) { /* no-op */ }
    }

    [this.stlGroup, this.domainBoxGroup, this.originAxesGroup].forEach((group) => {
      if (group) this.disposeGroup(group);
    });
    [this.bboxHelper, this.groundGrid, this.flowArrow].forEach((obj) => {
      if (obj) {
        this.scene?.remove(obj);
        this.disposeObject(obj);
      }
    });
    this.bboxHelper = null;
    this.groundGrid = null;
    this.flowArrow = null;
    this.domainBoxGroup = null;
    this.originAxesGroup = null;
    this.stlMeshes.clear();

    if (this.renderer) {
      try { this.renderer.dispose(); } catch (err) { /* no-op */ }
      const canvas = this.renderer.domElement;
      if (canvas && canvas.parentNode) canvas.parentNode.removeChild(canvas);
      this.renderer = null;
    }
    this.scene = null;
    this.camera = null;
    this.controls = null;
    this.stlGroup = null;
  }

  disposeObject(obj) {
    if (!obj) return;
    if (obj.geometry) {
      obj.geometry.dispose();
    }
    if (obj.material) {
      if (Array.isArray(obj.material)) {
        obj.material.forEach((m) => {
          if (m.map) m.map.dispose();
          m.dispose();
        });
      } else {
        if (obj.material.map) obj.material.map.dispose();
        obj.material.dispose();
      }
    }
  }

  disposeGroup(group) {
    if (!group) return;
    group.traverse((child) => {
      this.disposeObject(child);
    });
    while (group.children && group.children.length > 0) {
      group.remove(group.children[0]);
    }
  }

  createGroundGrid() {
    if (this.groundGrid) this.scene.remove(this.groundGrid);
    this.groundGrid = new THREE.GridHelper(60, 60, 0x35383f, 0x1f2126);
    this.groundGrid.position.set(0, 0, 0);
    this.groundGrid.visible = this.showGround;
    this.scene.add(this.groundGrid);
  }

  // Small text label for a domain face. Plain text on a dark chip, sized to the text.
  /**
   * A refinement-box label: a pill sized to its text, drawn at twice its largest on-screen size and
   * drawn over the geometry, so a box under the car still shows its name. Its on-screen size is set
   * every frame by sizeRegionLabel (it shrinks with the scene, within limits).
   */
  createRegionLabel(text, color) {
    const px = 2; // canvas pixels per screen pixel at the largest size, for a sharp label on high-DPI screens
    const fontPx = 14;
    const padX = 8;
    const heightPx = STLViewer.REGION_LABEL_PX.max;
    const font = `500 ${fontPx * px}px Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif`;
    const canvas = document.createElement('canvas');
    let ctx = canvas.getContext('2d');
    ctx.font = font;
    const textPx = ctx.measureText ? ctx.measureText(text).width / px : text.length * fontPx * 0.6;
    const widthPx = Math.ceil(textPx + 2 * padX + 2);
    canvas.width = widthPx * px;
    canvas.height = heightPx * px;
    ctx = canvas.getContext('2d'); // resizing resets the context state
    ctx.fillStyle = 'rgba(17, 18, 20, 0.85)';
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(0, 0, canvas.width, canvas.height, 5 * px);
    else ctx.rect(0, 0, canvas.width, canvas.height);
    ctx.fill();
    ctx.strokeStyle = color;
    ctx.globalAlpha = 0.6;
    ctx.lineWidth = px;
    ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.font = font;
    ctx.fillStyle = color;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, canvas.width / 2, canvas.height / 2 + px);

    const texture = new THREE.CanvasTexture(canvas);
    texture.minFilter = THREE.LinearFilter;
    const material = new THREE.SpriteMaterial({
      map: texture, transparent: true, depthTest: false, depthWrite: false, sizeAttenuation: false,
    });
    const sprite = new THREE.Sprite(material);
    sprite.renderOrder = 10;
    sprite.center?.set?.(0.5, 0); // anchored at its bottom centre, on the top of its box
    sprite.userData.labelPx = { width: widthPx, height: heightPx };
    this.sizeRegionLabel(sprite);
    return sprite;
  }

  /**
   * World height of a box label: a fixed share of the domain size, like a sign in the scene. The
   * boxes arrive with the domain, so it is known whenever there are labels (10 m if not).
   */
  regionLabelWorldHeight() {
    const lo = this.domainMin;
    const hi = this.domainMax;
    const extent = lo && hi ? Math.max(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]) : 0;
    return (extent > 0 ? extent : 10) * STLViewer.REGION_LABEL_WORLD_FRACTION;
  }

  /**
   * On-screen height (px) of a box label at ``distance`` from the camera: the size its world height
   * projects to, held between REGION_LABEL_PX.min and .max so it shrinks as you zoom out but stays
   * readable, and never takes over the view when you zoom in.
   */
  regionLabelPixels(distance) {
    const viewPx = this.container?.clientHeight || 500;
    const fov = (this.camera?.fov || 45) * Math.PI / 180;
    const natural = distance > 0
      ? (this.regionLabelWorldHeight() / (2 * distance * Math.tan(fov / 2))) * viewPx
      : STLViewer.REGION_LABEL_PX.max;
    return Math.min(STLViewer.REGION_LABEL_PX.max, Math.max(STLViewer.REGION_LABEL_PX.min, natural));
  }

  /**
   * Scale a size-attenuation-free label to ``heightPx`` screen pixels tall (keeping its aspect):
   * such a sprite's scale is in units of the view height over 2·tan(fov/2).
   */
  sizeRegionLabel(sprite, heightPx) {
    const px = sprite?.userData?.labelPx;
    if (!px) return;
    const h = heightPx ?? (this.camera?.position && sprite.position
      ? this.regionLabelPixels(this.camera.position.distanceTo(sprite.position))
      : px.height);
    const viewPx = this.container?.clientHeight || 500;
    const fov = (this.camera?.fov || 45) * Math.PI / 180;
    const unit = (2 * Math.tan(fov / 2)) / viewPx;
    sprite.scale.set(px.width * (h / px.height) * unit, h * unit, 1);
  }

  /** Resize every box label for the current camera distance (called each frame while they show). */
  updateRegionLabelSizes() {
    if (!this.regionGroup?.visible) return;
    for (const obj of this.regionObjects?.values?.() || []) this.sizeRegionLabel(obj.label);
  }

  createCanvasTextSprite(text, color = '#b8bbc2', bgColor = 'rgba(17, 18, 20, 0.8)') {
    const canvas = document.createElement('canvas');
    canvas.width = 256;
    canvas.height = 64;
    const ctx = canvas.getContext('2d');
    const font = '500 26px Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
    ctx.font = font;
    const textWidth = Math.min(240, (ctx.measureText ? ctx.measureText(text).width : 120) + 28);
    const x0 = (256 - textWidth) / 2;

    ctx.fillStyle = bgColor;
    ctx.beginPath();
    if (ctx.roundRect) {
      ctx.roundRect(x0, 12, textWidth, 40, 6);
    } else {
      ctx.rect(x0, 12, textWidth, 40);
    }
    ctx.fill();

    ctx.font = font;
    ctx.fillStyle = color;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, 128, 33);

    const texture = new THREE.CanvasTexture(canvas);
    texture.minFilter = THREE.LinearFilter;
    const spriteMat = new THREE.SpriteMaterial({ map: texture, transparent: true, depthTest: true, depthWrite: false });
    const sprite = new THREE.Sprite(spriteMat);
    sprite.scale.set(2.0, 0.5, 1.0);
    return sprite;
  }

  parseFlowDirectionVector(dirStr = '-z') {
    const s = (dirStr || '-z').trim().toLowerCase();
    const sign = s.startsWith('-') ? -1 : 1;
    const axis = s.replace(/[^xyz]/g, '') || 'z';
    return new THREE.Vector3(
      axis === 'x' ? sign : 0,
      axis === 'y' ? sign : 0,
      axis === 'z' ? sign : 0
    );
  }

  updateFlowArrow(direction = new THREE.Vector3(0, 0, -1), origin = new THREE.Vector3(0, 1.2, 8.0), length = 3.0) {
    if (this.flowArrow) {
      this.scene.remove(this.flowArrow);
      // ArrowHelper owns a line geometry/material and a cone geometry/material;
      // removing it from the scene does not release GPU buffers.
      this.flowArrow.traverse((child) => this.disposeObject(child));
      this.flowArrow = null;
    }
    const color = 0xb8bbc2;
    const dirNorm = direction.clone().normalize();
    this.flowArrow = new THREE.ArrowHelper(dirNorm, origin, length, color, length * 0.25, length * 0.15);
    this.flowArrow.visible = this.showFlow;
    this.scene.add(this.flowArrow);
  }

  /**
   * A part's bounds. A large STL arrives as a simplified display copy whose own box is up to one grid
   * cell smaller than the original; the server then sends the original's exact bounds, kept here.
   */
  _partBox(mesh) {
    const exact = mesh.userData && mesh.userData.exactBounds;
    if (exact) {
      return new THREE.Box3(
        new THREE.Vector3(exact.min[0], exact.min[1], exact.min[2]),
        new THREE.Vector3(exact.max[0], exact.max[1], exact.max[2]),
      );
    }
    if (!mesh.geometry.boundingBox) mesh.geometry.computeBoundingBox();
    return mesh.geometry.boundingBox;
  }

  /** options.bounds: exact { min, max } of the original file when ``buffer`` is a display copy. */
  addSTLFromArrayBuffer(buffer, filename = 'geometry.stl', options = {}) {
    if (typeof THREE.STLLoader === 'undefined') {
      console.error('STLLoader not available.');
      return null;
    }

    const loader = new THREE.STLLoader();
    try {
      const geometry = loader.parse(buffer);
      geometry.computeVertexNormals();
      geometry.computeBoundingBox();

      // If mesh already loaded under this filename, replace it
      if (this.stlMeshes.has(filename)) {
        const oldMesh = this.stlMeshes.get(filename);
        this.stlGroup.remove(oldMesh);
        this.disposeObject(oldMesh);
        this.stlMeshes.delete(filename);
      }

      // Assign palette color by current count
      const colorIdx = this.stlMeshes.size % STL_PALETTE.length;
      const color = STL_PALETTE[colorIdx];

      // Material: DoubleSide so thin aero surfaces render from both sides
      const material = new THREE.MeshStandardMaterial({
        color: color,
        metalness: 0.35,
        roughness: 0.35,
        flatShading: false,
        side: THREE.DoubleSide,
      });

      const mesh = new THREE.Mesh(geometry, material);
      mesh.name = filename;
      mesh.userData = { filename, colorIdx, originalColor: color };
      if (options && options.bounds) mesh.userData.exactBounds = options.bounds;
      if (this.hiddenSTLs.has(filename)) {
        mesh.visible = false;
      }
      this.stlGroup.add(mesh);
      this.stlMeshes.set(filename, mesh);
      if (this.mirrorSpec) this._applyMirror();

      // Recompute combined bounding box of all active parts
      const info = this.recomputeOverallBoundingBox();

      return {
        ...info,
        filename,
        colorHex: `#${color.toString(16).padStart(6, '0')}`,
      };
    } catch (err) {
      console.error(`Failed to parse STL '${filename}':`, err);
      return null;
    }
  }

  removeSTL(filename) {
    if (this.stlMeshes.has(filename)) {
      const mesh = this.stlMeshes.get(filename);
      this.stlGroup.remove(mesh);
      this.disposeObject(mesh);
      this.stlMeshes.delete(filename);
      this.hiddenSTLs.delete(filename);
      if (this.mirrorSpec) this._applyMirror();
      return this.recomputeOverallBoundingBox();
    }
    return null;
  }

  clearSTLs() {
    this._clearMirrors();
    for (const mesh of this.stlMeshes.values()) {
      this.stlGroup.remove(mesh);
      this.disposeObject(mesh);
    }
    this.stlMeshes.clear();
    this.hiddenSTLs.clear();
    if (this.bboxHelper) {
      this.scene.remove(this.bboxHelper);
      this.disposeObject(this.bboxHelper);
      this.bboxHelper = null;
    }
  }

  recomputeOverallBoundingBox() {
    if (this.bboxHelper) {
      this.scene.remove(this.bboxHelper);
      this.disposeObject(this.bboxHelper);
      this.bboxHelper = null;
    }

    if (this.stlMeshes.size === 0) {
      const warnEl = document.getElementById('scale-warning');
      if (warnEl) warnEl.style.display = 'none';
      return null;
    }

    const combinedBBox = new THREE.Box3();
    for (const mesh of this.stlMeshes.values()) {
      combinedBBox.union(this._partBox(mesh));
    }

    const size = new THREE.Vector3();
    combinedBBox.getSize(size);

    // Add Model Bounding Box Helper (Warm Golden Amber for instant visual distinction)
    this.bboxHelper = new THREE.Box3Helper(combinedBBox, 0x9699a0);
    this.bboxHelper.visible = this.showBounds;
    this.scene.add(this.bboxHelper);

    // Check scale warning (mm vs m)
    const maxDim = Math.max(size.x, size.y, size.z);

    // Grow the view distance so large (e.g. millimetre-scale) models are not
    // clipped by the default far plane or clamped by the orbit maxDistance.
    if (this.camera && this.controls) {
      const radius = Math.max(size.length() / 2, maxDim) || 1;
      this.camera.far = Math.max(2000, radius * 20);
      this.camera.updateProjectionMatrix();
      this.controls.maxDistance = Math.max(1500, radius * 10);
    }

    const warnEl = document.getElementById('scale-warning');
    if (warnEl) {
      warnEl.style.display = maxDim > 20.0 ? 'block' : 'none';
    }

    // If domain not yet set, place ground grid at model bottom
    if (!this.domainMin && this.groundGrid) {
      this.groundGrid.position.set(0, combinedBBox.min.y, 0);
    }

    // Proportional origin axes scale
    this.updateOriginAxesScale(maxDim);

    return {
      bbox: {
        min: [combinedBBox.min.x, combinedBBox.min.y, combinedBBox.min.z],
        max: [combinedBBox.max.x, combinedBBox.max.y, combinedBBox.max.z],
      },
      size: [size.x, size.y, size.z],
      isLikelyMM: maxDim > 20.0,
      totalMeshes: this.stlMeshes.size,
    };
  }

  getCombinedBoundingBox() {
    if (this.stlMeshes.size === 0) return null;
    const combinedBBox = new THREE.Box3();
    for (const mesh of this.stlMeshes.values()) {
      combinedBBox.union(this._partBox(mesh));
    }
    return {
      min: [combinedBBox.min.x, combinedBBox.min.y, combinedBBox.min.z],
      max: [combinedBBox.max.x, combinedBBox.max.y, combinedBBox.max.z],
    };
  }

  getCombinedBoundingBoxVector3() {
    if (this.stlMeshes.size === 0) return null;
    const combinedBBox = new THREE.Box3();
    for (const mesh of this.stlMeshes.values()) {
      combinedBBox.union(this._partBox(mesh));
    }
    return combinedBBox;
  }

  /**
   * Show a half model as the full car the solver represents: clip each part to the meshed side of the
   * symmetry plane and add a darker mirror image of that side. ``spec`` is ``{ axis: 'x'|'y'|'z',
   * coord, keep: +1|-1 }`` (``coord`` null: taken from the geometry like the mesher does) or null to
   * show the STLs as they are. Parts are re-mirrored as they load.
   */
  setMirror(spec) {
    const next = spec && /^[xyz]$/.test(String(spec.axis))
      ? { axis: String(spec.axis), coord: spec.coord ?? null, keep: spec.keep < 0 ? -1 : 1 }
      : null;
    if (JSON.stringify(next) === JSON.stringify(this.mirrorSpec)) return; // telemetry polls repeat it
    this.mirrorSpec = next;
    this._applyMirror();
  }

  _clearMirrors() {
    for (const m of this.mirrorMeshes || []) {
      if (this.stlGroup) this.stlGroup.remove(m);
      if (m.material && m.material.dispose) m.material.dispose(); // the geometry is the original's
    }
    this.mirrorMeshes = [];
    this.mirrorCoord = null;
  }

  _applyMirror() {
    this._clearMirrors();
    for (const mesh of this.stlMeshes.values()) {
      mesh.material.clippingPlanes = null;
      mesh.material.needsUpdate = true;
    }
    const spec = this.mirrorSpec;
    const idx = spec ? 'xyz'.indexOf(spec.axis) : -1;
    if (idx < 0 || !this.stlGroup || !this.stlMeshes.size) return;

    const keep = spec.keep;
    let coord = Number(spec.coord);
    if (spec.coord === null || !Number.isFinite(coord)) {
      // As the mesher does with no plane given: 0 when the geometry starts there, else its edge.
      let edge = keep > 0 ? Infinity : -Infinity;
      for (const mesh of this.stlMeshes.values()) {
        const bb = mesh.geometry.boundingBox;
        if (!bb) continue;
        edge = keep > 0 ? Math.min(edge, bb.min.getComponent(idx)) : Math.max(edge, bb.max.getComponent(idx));
      }
      coord = !Number.isFinite(edge) || Math.abs(edge) < 0.05 ? 0 : edge;
    }
    this.mirrorCoord = coord;

    const n = [0, 0, 0];
    n[idx] = keep;
    // three.js keeps the side where normal . p + constant >= 0.
    const keptSide = new THREE.Plane(new THREE.Vector3(n[0], n[1], n[2]), -keep * coord);
    const mirrorSide = new THREE.Plane(new THREE.Vector3(-n[0], -n[1], -n[2]), keep * coord);
    if (this.renderer) this.renderer.localClippingEnabled = true;

    for (const mesh of this.stlMeshes.values()) {
      mesh.material.clippingPlanes = [keptSide];
      mesh.material.needsUpdate = true;
      const material = mesh.material.clone();
      material.clippingPlanes = [mirrorSide];
      material.color.multiplyScalar(0.6); // darker: this half is a reflection, not meshed geometry
      const mirror = new THREE.Mesh(mesh.geometry, material);
      mirror.scale.setComponent(idx, -1);
      mirror.position.setComponent(idx, 2 * coord); // p -> 2c - p
      mirror.name = `${mesh.name} (mirror)`;
      mirror.userData = { mirrorOf: mesh.name };
      mirror.visible = mesh.visible !== false;
      mirror.raycast = () => {}; // hover and picking act on the real part only
      this.stlGroup.add(mirror);
      this.mirrorMeshes.push(mirror);
    }
  }

  setSTLVisibility(filename, visible) {
    const show = Boolean(visible);
    if (!this.hiddenSTLs) this.hiddenSTLs = new Set();
    if (show) this.hiddenSTLs.delete(filename);
    else this.hiddenSTLs.add(filename);
    const mesh = this.stlMeshes?.get(filename);
    if (mesh) mesh.visible = show;
    for (const m of this.mirrorMeshes || []) {
      if (m.userData && m.userData.mirrorOf === filename) {
        m.visible = show;
      }
    }
  }

  isSTLVisible(filename) {
    return !(this.hiddenSTLs && this.hiddenSTLs.has(filename));
  }

  highlightSTL(filename) {
    const mesh = this.stlMeshes.get(filename);
    if (!mesh) return;

    const originalColor = mesh.userData.originalColor !== undefined
      ? mesh.userData.originalColor
      : mesh.material.color.getHex();

    mesh.material.color.setHex(0xffffff);
    mesh.material.emissive.setHex(0x1f4f85);
    mesh.material.emissiveIntensity = 0.6;

    setTimeout(() => {
      mesh.material.color.setHex(originalColor);
      mesh.material.emissive.setHex(0x000000);
      mesh.material.emissiveIntensity = 0;
    }, 500);
  }

  fitView(target = 'domain') {
    this.currentFocusTarget = target;
    const fov = this.camera.fov * (Math.PI / 180);
    this.camera.up.set(...this.frame.up);

    if (target === 'domain' && this.domainMin && this.domainMax) {
      const minVec = new THREE.Vector3(...this.domainMin);
      const maxVec = new THREE.Vector3(...this.domainMax);
      const center = new THREE.Vector3().addVectors(minVec, maxVec).multiplyScalar(0.5);
      const size = new THREE.Vector3().subVectors(maxVec, minVec);

      const maxDim = Math.max(size.x, size.y, size.z);
      // Framing distance with ample padding so all 40m tunnel boundaries and badges are visible
      const dist = Math.abs(maxDim / 2 / Math.tan(fov / 2)) * 1.35;

      this.camera.position.copy(this._framePoint(center, dist, 0.75, 0.48, 0.85));
      this.camera.lookAt(center);

      if (this.controls) {
        this.controls.target.copy(center);
        this.controls.update();
      }
    } else {
      const bbox = this.getCombinedBoundingBoxVector3();
      if (bbox) {
        const center = new THREE.Vector3();
        const size = new THREE.Vector3();
        bbox.getCenter(center);
        bbox.getSize(size);

        const maxDim = Math.max(size.x, size.y, size.z);
        const dist = Math.abs(maxDim / 2 / Math.tan(fov / 2)) * 1.8;

        this.camera.position.copy(this._framePoint(center, dist, 0.8, 0.6, 1.0));
        this.camera.lookAt(center);

        if (this.controls) {
          this.controls.target.copy(center);
          this.controls.update();
        }
      } else {
        this.camera.position.copy(this._framePoint(new THREE.Vector3(0, 0, 0), 1, 15, 12, 28));
        this.camera.lookAt(0, 0, 0);
        if (this.controls) {
          this.controls.target.set(0, 0, 0);
          this.controls.update();
        }
      }
    }
  }

  /**
   * Back to the page-load view once the last model is gone. The model, domain and refinement boxes are
   * cleared by their own calls; this undoes what they left sized, moved or aimed for the old geometry:
   * the case frame (and the grid's rotation), the grid's height, the origin axes' size, the flow arrow,
   * the camera and its view limits.
   */
  resetToEmpty() {
    this.currentFocusTarget = 'domain';
    this.setFrame('-z', '+y');
    if (this.groundGrid) this.groundGrid.position.set(0, 0, 0);
    if (this.originAxesGroup) this.originAxesGroup.scale.set(1, 1, 1);
    this.updateFlowArrow(new THREE.Vector3(0, 0, -1), new THREE.Vector3(0, 1.2, 8.0), 3.0);
    const warnEl = typeof document !== 'undefined' ? document.getElementById('scale-warning') : null;
    if (warnEl) warnEl.style.display = 'none';
    if (!this.camera) return;
    this.camera.far = 2000;
    this.camera.updateProjectionMatrix();
    this.camera.up.set(...this.frame.up);
    this.camera.position.set(15, 12, 28);
    this.camera.lookAt(0, 0, 0);
    if (this.controls) {
      this.controls.maxDistance = 1500;
      this.controls.target.set(0, 0, 0);
      this.controls.update();
    }
  }

  resetCamera(target = null) {
    this.fitView(target || this.currentFocusTarget || (this.domainMin ? 'domain' : 'model'));
  }

  setViewAngle(angle, target = null) {
    const activeTarget = target || this.currentFocusTarget || (this.domainMin ? 'domain' : 'model');
    const fov = this.camera.fov * (Math.PI / 180);

    let center = new THREE.Vector3(0, 0, 0);
    let dist = 20;

    if (activeTarget === 'domain' && this.domainMin && this.domainMax) {
      const minVec = new THREE.Vector3(...this.domainMin);
      const maxVec = new THREE.Vector3(...this.domainMax);
      center = new THREE.Vector3().addVectors(minVec, maxVec).multiplyScalar(0.5);
      const size = new THREE.Vector3().subVectors(maxVec, minVec);
      const maxDim = Math.max(size.x, size.y, size.z);
      dist = Math.abs(maxDim / 2 / Math.tan(fov / 2)) * 1.35;
    } else {
      const bbox = this.getCombinedBoundingBoxVector3();
      if (bbox) {
        bbox.getCenter(center);
        const size = new THREE.Vector3();
        bbox.getSize(size);
        const maxDim = Math.max(size.x, size.y, size.z);
        dist = Math.abs(maxDim / 2 / Math.tan(fov / 2)) * 1.8;
      }
    }

    // Presets in the case frame: top looks down the up axis with the flow pointing up the screen,
    // side looks along the lateral axis, front looks downstream at the nose.
    // camera.up stays on the case's up axis (the mouse orbit turns about it). Top is tilted a hair
    // upstream so the flow still points up the screen without changing camera.up.
    this.camera.up.set(...this.frame.up);
    if (angle === 'top') {
      this.camera.position.copy(this._framePoint(center, dist, 0, 1.25, 0.002));
    } else if (angle === 'side') {
      this.camera.position.copy(this._framePoint(center, dist, 1.25, 0, 0));
    } else if (angle === 'front') {
      this.camera.position.copy(this._framePoint(center, dist, 0, 0, 1.25));
    } else { // iso
      this.camera.position.copy(this._framePoint(center, dist, 0.75, 0.48, 0.85));
    }

    this.camera.lookAt(center);
    if (this.controls) {
      this.controls.target.copy(center);
      this.controls.update();
    }
  }

  orientPlaneToNormal(mesh, normalIdx) {
    // PlaneGeometry lies in local XY with normal +Z; rotate it onto a world axis.
    if (normalIdx === 0) {
      mesh.rotation.set(0, Math.PI / 2, 0);
    } else if (normalIdx === 1) {
      mesh.rotation.set(-Math.PI / 2, 0, 0);
    } else {
      mesh.rotation.set(0, 0, 0);
    }
  }

  planeExtentsForNormal(normalIdx) {
    // Returns [widthAxisIndex, heightAxisIndex] so a PlaneGeometry spans the
    // two in-plane world axes after orientPlaneToNormal() is applied.
    if (normalIdx === 0) return [2, 1];
    if (normalIdx === 1) return [0, 2];
    return [0, 1];
  }

  updateDomainBox(domainMin, domainMax, symPlane = null, flowDirection = '-z', upAxis = 'y', lateralAxis = 'x') {
    if (this.domainBoxGroup) {
      this.scene.remove(this.domainBoxGroup);
      this.disposeGroup(this.domainBoxGroup);
      this.domainBoxGroup = null;
    }

    if (!domainMin || !domainMax) {
      this.domainMin = null;
      this.domainMax = null;
      this.symPlaneCoord = null;
      const badge = typeof document !== 'undefined' ? document.getElementById('viewer-domain-badge') : null;
      if (badge) badge.style.display = 'none';
      return;
    }

    this.domainMin = domainMin;
    this.domainMax = domainMax;
    this.symPlaneCoord = symPlane;
    this.flowDirection = flowDirection || '-z';
    this.setFrame(this.flowDirection, /^[+-]/.test(upAxis || '') ? upAxis : `+${upAxis || 'y'}`);

    const axisToIdx = { x: 0, y: 1, z: 2 };
    const flowIdx = axisToIdx[(this.flowDirection || '-z').replace(/^[+-]/, '').toLowerCase()] ?? 2;
    const upIdx = axisToIdx[(upAxis || 'y').replace(/^[+-]/, '').toLowerCase()] ?? 1;
    let latIdx = axisToIdx[(lateralAxis || 'x').replace(/^[+-]/, '').toLowerCase()];
    if (latIdx === undefined || latIdx === flowIdx || latIdx === upIdx) {
      latIdx = [0, 1, 2].find((i) => i !== flowIdx && i !== upIdx) ?? 0;
    }

    this.domainBoxGroup = new THREE.Group();

    const minVec = new THREE.Vector3(domainMin[0], domainMin[1], domainMin[2]);
    const maxVec = new THREE.Vector3(domainMax[0], domainMax[1], domainMax[2]);
    const box3 = new THREE.Box3(minVec, maxVec);

    const size = new THREE.Vector3().subVectors(maxVec, minVec);
    const center = new THREE.Vector3().addVectors(minVec, maxVec).multiplyScalar(0.5);

    // Update origin axes scale according to domain scale
    this.updateOriginAxesScale(Math.max(size.x, size.y, size.z));

    // 1. Domain outline
    const wireHelper = new THREE.Box3Helper(box3, 0x868990);
    this.domainBoxGroup.add(wireHelper);

    // 2. Small markers on the domain corners
    const sphereRadius = Math.max(0.08, Math.min(size.x, size.y, size.z) * 0.018);
    const sphereGeo = new THREE.SphereGeometry(sphereRadius, 10, 10);
    const sphereMat = new THREE.MeshBasicMaterial({ color: 0x868990 });
    const corners = [
      new THREE.Vector3(minVec.x, minVec.y, minVec.z),
      new THREE.Vector3(maxVec.x, minVec.y, minVec.z),
      new THREE.Vector3(minVec.x, maxVec.y, minVec.z),
      new THREE.Vector3(maxVec.x, maxVec.y, minVec.z),
      new THREE.Vector3(minVec.x, minVec.y, maxVec.z),
      new THREE.Vector3(maxVec.x, minVec.y, maxVec.z),
      new THREE.Vector3(minVec.x, maxVec.y, maxVec.z),
      new THREE.Vector3(maxVec.x, maxVec.y, maxVec.z),
    ];
    corners.forEach((c) => {
      const sp = new THREE.Mesh(sphereGeo, sphereMat);
      sp.position.copy(c);
      this.domainBoxGroup.add(sp);
    });

    // 3. Translucent wind tunnel volume, neutral grey (blue marks the inlet only; double-sided so never back-culled)
    const boxGeo = new THREE.BoxGeometry(size.x, size.y, size.z);
    const boxMat = new THREE.MeshBasicMaterial({
      color: 0x868990,
      transparent: true,
      opacity: 0.08,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const boxMesh = new THREE.Mesh(boxGeo, boxMat);
    boxMesh.position.copy(center);
    this.domainBoxGroup.add(boxMesh);

    // 4. Dedicated Inlet and Outlet Faces aligned with active flow direction
    const flowVec = this.parseFlowDirectionVector(this.flowDirection);
    let flowAxis = 'z';
    let flowSign = -1;
    if (Math.abs(flowVec.x) > 0) { flowAxis = 'x'; flowSign = Math.sign(flowVec.x); }
    else if (Math.abs(flowVec.y) > 0) { flowAxis = 'y'; flowSign = Math.sign(flowVec.y); }
    else { flowAxis = 'z'; flowSign = Math.sign(flowVec.z); }

    let inletPos = new THREE.Vector3().copy(center);
    let outletPos = new THREE.Vector3().copy(center);
    let faceWidth = size.x, faceHeight = size.y;
    let planeRotation = new THREE.Euler(0, 0, 0);

    if (flowAxis === 'x') {
      faceWidth = size.z;
      faceHeight = size.y;
      planeRotation = new THREE.Euler(0, Math.PI / 2, 0);
      inletPos.x = flowSign < 0 ? maxVec.x : minVec.x;
      outletPos.x = flowSign < 0 ? minVec.x : maxVec.x;
    } else if (flowAxis === 'y') {
      faceWidth = size.x;
      faceHeight = size.z;
      planeRotation = new THREE.Euler(-Math.PI / 2, 0, 0);
      inletPos.y = flowSign < 0 ? maxVec.y : minVec.y;
      outletPos.y = flowSign < 0 ? minVec.y : maxVec.y;
    } else { // z
      faceWidth = size.x;
      faceHeight = size.y;
      planeRotation = new THREE.Euler(0, 0, 0);
      inletPos.z = flowSign < 0 ? maxVec.z : minVec.z;
      outletPos.z = flowSign < 0 ? minVec.z : maxVec.z;
    }

    const inletPlaneGeo = new THREE.PlaneGeometry(faceWidth, faceHeight);
    const inletMat = new THREE.MeshBasicMaterial({
      color: 0x338ced,
      transparent: true,
      opacity: 0.12,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const inletMesh = new THREE.Mesh(inletPlaneGeo, inletMat);
    inletMesh.rotation.copy(planeRotation);
    inletMesh.position.copy(inletPos);
    this.domainBoxGroup.add(inletMesh);

    const inletBadge = this.createCanvasTextSprite('Inlet');
    inletBadge.position.copy(inletPos);
    if (flowAxis === 'z') inletBadge.position.z += (flowSign < 0 ? 0.2 : -0.2);
    else if (flowAxis === 'x') inletBadge.position.x += (flowSign < 0 ? 0.2 : -0.2);
    else if (flowAxis === 'y') inletBadge.position.y += (flowSign < 0 ? 0.2 : -0.2);
    this.domainBoxGroup.add(inletBadge);

    const outletPlaneGeo = new THREE.PlaneGeometry(faceWidth, faceHeight);
    const outletMat = new THREE.MeshBasicMaterial({
      color: 0xe76624,
      transparent: true,
      opacity: 0.12,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const outletMesh = new THREE.Mesh(outletPlaneGeo, outletMat);
    outletMesh.rotation.copy(planeRotation);
    outletMesh.position.copy(outletPos);
    this.domainBoxGroup.add(outletMesh);

    const outletBadge = this.createCanvasTextSprite('Outlet');
    outletBadge.position.copy(outletPos);
    if (flowAxis === 'z') outletBadge.position.z += (flowSign < 0 ? -0.2 : 0.2);
    else if (flowAxis === 'x') outletBadge.position.x += (flowSign < 0 ? -0.2 : 0.2);
    else if (flowAxis === 'y') outletBadge.position.y += (flowSign < 0 ? -0.2 : 0.2);
    this.domainBoxGroup.add(outletBadge);

    // 6. Ground face on the domain's up axis
    const [groundW, groundH] = this.planeExtentsForNormal(upIdx);
    const groundPlaneGeo = new THREE.PlaneGeometry(size['xyz'[groundW]], size['xyz'[groundH]]);
    const groundMat = new THREE.MeshBasicMaterial({
      color: 0x111214,
      transparent: true,
      opacity: 0.65,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const groundMesh = new THREE.Mesh(groundPlaneGeo, groundMat);
    this.orientPlaneToNormal(groundMesh, upIdx);
    const groundPos = center.clone();
    groundPos['xyz'[upIdx]] = minVec['xyz'[upIdx]];
    groundMesh.position.copy(groundPos);
    this.domainBoxGroup.add(groundMesh);

    // Update ground grid position and orientation to sit flush with the floor
    if (this.groundGrid) {
      this.groundGrid.rotation.set(0, 0, 0);
      if (upIdx === 0) this.groundGrid.rotation.set(0, 0, -Math.PI / 2);
      else if (upIdx === 2) this.groundGrid.rotation.set(Math.PI / 2, 0, 0);
      this.groundGrid.position.copy(groundPos);
    }

    // 7. Symmetry Plane Indicator (plane normal to the lateral axis)
    if (symPlane !== null && symPlane !== undefined && isFinite(symPlane)) {
      const [symW, symH] = this.planeExtentsForNormal(latIdx);
      const symGeo = new THREE.PlaneGeometry(size['xyz'[symW]], size['xyz'[symH]]);
      const symMat = new THREE.MeshBasicMaterial({
        color: 0x868990,
        transparent: true,
        opacity: 0.1,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      const symMesh = new THREE.Mesh(symGeo, symMat);
      this.orientPlaneToNormal(symMesh, latIdx);
      const symPos = center.clone();
      symPos['xyz'[latIdx]] = symPlane;
      symMesh.position.copy(symPos);
      this.domainBoxGroup.add(symMesh);

      const symBadge = this.createCanvasTextSprite(`Symmetry, ${symPlane} m`);
      const symBadgePos = center.clone();
      symBadgePos['xyz'[latIdx]] = symPlane;
      symBadgePos['xyz'[upIdx]] = maxVec['xyz'[upIdx]] - 0.4;
      symBadge.position.copy(symBadgePos);
      this.domainBoxGroup.add(symBadge);
    }

    // 8. Update Flow Arrow position to point into wind tunnel from inlet
    const flowDirVec = this.parseFlowDirectionVector(this.flowDirection);
    const flowArrowLen = Math.min(3.5, Math.max(1.0, (flowAxis === 'x' ? size.x : flowAxis === 'y' ? size.y : size.z) * 0.1));
    const flowOrigin = inletPos.clone().addScaledVector(flowDirVec, flowArrowLen * 0.2);
    this.updateFlowArrow(flowDirVec, flowOrigin, flowArrowLen);

    this.domainBoxGroup.visible = this.showDomain;
    this.scene.add(this.domainBoxGroup);

    // Update Dimensions in UI (W = lateral, H = up, L = flow)
    const dimsBadge = document.getElementById('viewer-domain-badge');
    const dimsText = document.getElementById('domain-dims-text');
    if (dimsBadge && dimsText) {
      const latSize = size['xyz'[latIdx]];
      const upSize = size['xyz'[upIdx]];
      const flowSize = size['xyz'[flowIdx]];
      dimsText.textContent = `${latSize.toFixed(2)}m (W) × ${upSize.toFixed(2)}m (H) × ${flowSize.toFixed(2)}m (L)`;
      dimsBadge.style.display = 'flex';
    }
  }

  /** Colour of a refinement level: cool (coarse) to warm (fine), so nested boxes read at a glance. */
  static regionColor(level) {
    const palette = [0x5b8def, 0x3fb6c9, 0x45b97c, 0xa3c94a, 0xe0b23c, 0xe8853a, 0xe05a4f, 0xc8509a];
    const i = Math.max(0, Math.min(palette.length - 1, Math.round(Number(level) || 0)));
    return palette[i];
  }

  /** Label text for a region: name, level and cell size. */
  static regionLabel(region) {
    const cell = Number(region.cell_size);
    const size = Number.isFinite(cell) && cell > 0
      ? (cell >= 0.1 ? `${cell.toFixed(2)} m` : `${(cell * 1000).toFixed(cell >= 0.01 ? 0 : 1)} mm`)
      : '';
    return [region.name, `L${region.level}`, size].filter(Boolean).join(' · ');
  }

  /**
   * Draw the refinement boxes the mesher will use (from /api/geometry/domain-box):
   * a faint fill and an outline per box, coloured by level, labelled with name, level and
   * cell size. User-added boxes are drawn a little stronger. Passing an empty list clears them.
   */
  updateRefinementRegions(regions) {
    if (this.regionGroup) {
      this.scene.remove(this.regionGroup);
      this.disposeGroup(this.regionGroup);
      this.regionGroup = null;
    }
    this.regionObjects = new Map();
    const list = Array.isArray(regions) ? regions.filter((r) => Array.isArray(r?.min) && Array.isArray(r?.max)) : [];
    if (!list.length) return;
    this.regionGroup = new THREE.Group();
    for (const region of list) {
      const min = new THREE.Vector3(region.min[0], region.min[1], region.min[2]);
      const max = new THREE.Vector3(region.max[0], region.max[1], region.max[2]);
      const size = new THREE.Vector3().subVectors(max, min);
      if (!(size.x > 0 && size.y > 0 && size.z > 0)) continue;
      const color = STLViewer.regionColor(region.level);
      const user = region.source === 'user';
      const edges = new THREE.Box3Helper(new THREE.Box3(min, max), color);
      if (edges.material) {
        edges.material.transparent = true;
        edges.material.opacity = user ? 0.95 : 0.7;
      }
      const fill = new THREE.Mesh(
        new THREE.BoxGeometry(size.x, size.y, size.z),
        new THREE.MeshBasicMaterial({ color, transparent: true, opacity: user ? 0.1 : 0.05, depthWrite: false }),
      );
      fill.position.set((min.x + max.x) / 2, (min.y + max.y) / 2, (min.z + max.z) / 2);
      fill.renderOrder = 1;
      const hex = `#${color.toString(16).padStart(6, '0')}`;
      const label = this.createRegionLabel(STLViewer.regionLabel(region), hex);
      // Over the middle of the box's top: a label at a far corner runs off the view.
      const up = this.frame?.up || [0, 1, 0];
      const upIdx = Math.max(0, up.findIndex((c) => c !== 0));
      const centre = [(min.x + max.x) / 2, (min.y + max.y) / 2, (min.z + max.z) / 2];
      centre[upIdx] = up[upIdx] < 0 ? [min.x, min.y, min.z][upIdx] : [max.x, max.y, max.z][upIdx];
      label.position.set(centre[0], centre[1], centre[2]);
      this.regionGroup.add(edges, fill, label);
      this.regionObjects.set(region.name, { edges, fill, label, user });
    }
    this.regionGroup.visible = this.showRegions;
    this.scene.add(this.regionGroup);
    if (this.highlightedRegion) this.highlightRegion(this.highlightedRegion);
  }

  /** Emphasise one region (the one selected in the editor); null clears the emphasis. */
  highlightRegion(name) {
    this.highlightedRegion = name || null;
    for (const [key, obj] of this.regionObjects) {
      const on = key === this.highlightedRegion;
      if (obj.fill?.material) obj.fill.material.opacity = on ? 0.22 : (obj.user ? 0.1 : 0.05);
      if (obj.edges?.material) obj.edges.material.opacity = on ? 1.0 : (obj.user ? 0.95 : 0.7);
    }
  }

  toggleRegions(show) {
    this.showRegions = show;
    if (this.regionGroup) this.regionGroup.visible = show;
  }

  toggleDomain(show) {
    this.showDomain = show;
    if (this.domainBoxGroup) this.domainBoxGroup.visible = show;
    const badge = document.getElementById('viewer-domain-badge');
    if (badge && !show) badge.style.display = 'none';
    else if (badge && show && this.domainMin) badge.style.display = 'flex';
  }

  toggleBounds(show) {
    this.showBounds = show;
    if (this.bboxHelper) this.bboxHelper.visible = show;
  }

  toggleGround(show) {
    this.showGround = show;
    if (this.groundGrid) this.groundGrid.visible = show;
  }

  toggleFlow(show) {
    this.showFlow = show;
    if (this.flowArrow) this.flowArrow.visible = show;
  }

  toggleAxes(show) {
    this.showAxes = show;
    if (this.originAxesGroup) this.originAxesGroup.visible = show;
    const legend = document.getElementById('viewer-axes-legend');
    if (legend) legend.style.display = show ? 'flex' : 'none';
  }

  createAxisLabel(text, color, scale = 0.35, isSceneAxis = false) {
    const canvas = document.createElement('canvas');
    canvas.width = 128;
    canvas.height = 128;
    const ctx = canvas.getContext('2d');

    // Circular dark slate badge background
    ctx.fillStyle = 'rgba(17, 18, 20, 0.92)';
    ctx.beginPath();
    ctx.arc(64, 64, 54, 0, Math.PI * 2);
    ctx.fill();

    // Colored perimeter rim
    ctx.strokeStyle = color;
    ctx.lineWidth = 6;
    ctx.stroke();

    // Bold crisp typography
    ctx.font = 'bold 64px "JetBrains Mono", ui-monospace, monospace, sans-serif';
    ctx.fillStyle = color;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, 64, 66);

    const texture = new THREE.CanvasTexture(canvas);
    texture.minFilter = THREE.LinearFilter;
    texture.needsUpdate = true;

    const spriteMat = new THREE.SpriteMaterial({
      map: texture,
      transparent: true,
      depthTest: isSceneAxis ? true : false,
      depthWrite: false,
    });
    const sprite = new THREE.Sprite(spriteMat);
    sprite.scale.set(scale, scale, 1.0);
    return sprite;
  }

  createGizmoAxis(dir, hexColor, cssColor, label, shaftRadius, shaftLength, headRadius, headLength, labelScale = 0.45, isSceneAxis = false) {
    const group = new THREE.Group();
    const mat = new THREE.MeshLambertMaterial({ color: hexColor });

    const shaftGeo = new THREE.CylinderGeometry(shaftRadius, shaftRadius, shaftLength, 16);
    const shaft = new THREE.Mesh(shaftGeo, mat);

    const headGeo = new THREE.ConeGeometry(headRadius, headLength, 16);
    const head = new THREE.Mesh(headGeo, mat);

    if (dir.x !== 0) {
      const s = Math.sign(dir.x);
      shaft.rotation.z = -Math.PI / 2 * s;
      shaft.position.x = (shaftLength / 2) * s;
      head.rotation.z = -Math.PI / 2 * s;
      head.position.x = (shaftLength + headLength / 2) * s;
    } else if (dir.y !== 0) {
      const s = Math.sign(dir.y);
      shaft.position.y = (shaftLength / 2) * s;
      head.position.y = (shaftLength + headLength / 2) * s;
      if (s < 0) {
        shaft.rotation.z = Math.PI;
        head.rotation.z = Math.PI;
      }
    } else if (dir.z !== 0) {
      const s = Math.sign(dir.z);
      shaft.rotation.x = Math.PI / 2 * s;
      shaft.position.z = (shaftLength / 2) * s;
      head.rotation.x = Math.PI / 2 * s;
      head.position.z = (shaftLength + headLength / 2) * s;
    }

    group.add(shaft);
    group.add(head);

    // Label sprite at arrow tip
    const labelSprite = this.createAxisLabel(label, cssColor, labelScale, isSceneAxis);
    const labelDist = shaftLength + headLength + (isSceneAxis ? headLength * 0.5 : 0.22);
    labelSprite.position.set(dir.x * labelDist, dir.y * labelDist, dir.z * labelDist);
    group.add(labelSprite);

    return group;
  }

  createOriginAxes(axisLength = 1.5) {
    if (this.originAxesGroup) {
      this.scene.remove(this.originAxesGroup);
      this.originAxesGroup = null;
    }

    this.originAxesGroup = new THREE.Group();

    // Center origin sphere at (0, 0, 0)
    const centerGeo = new THREE.SphereGeometry(axisLength * 0.035, 16, 16);
    const centerMat = new THREE.MeshLambertMaterial({ color: 0x9699a0 });
    const centerMesh = new THREE.Mesh(centerGeo, centerMat);
    this.originAxesGroup.add(centerMesh);

    // Origin (0,0,0) subtle badge
    const originBadge = this.createAxisLabel('0', '#9699a0', axisLength * 0.18, true);
    originBadge.position.set(-axisLength * 0.08, -axisLength * 0.08, -axisLength * 0.08);
    this.originAxesGroup.add(originBadge);

    const shaftRadius = axisLength * 0.016;
    const headRadius = axisLength * 0.045;
    const headLength = axisLength * 0.18;
    const shaftLength = axisLength - headLength;

    // +X (Red - Lateral)
    const xGroup = this.createGizmoAxis(
      new THREE.Vector3(1, 0, 0),
      0xef4444,
      '#ef4444',
      'X',
      shaftRadius,
      shaftLength,
      headRadius,
      headLength,
      axisLength * 0.26,
      true
    );
    this.originAxesGroup.add(xGroup);

    // +Y (Green - Elevation)
    const yGroup = this.createGizmoAxis(
      new THREE.Vector3(0, 1, 0),
      0x10b981,
      '#10b981',
      'Y',
      shaftRadius,
      shaftLength,
      headRadius,
      headLength,
      axisLength * 0.26,
      true
    );
    this.originAxesGroup.add(yGroup);

    // +Z (Blue - Streamwise)
    const zGroup = this.createGizmoAxis(
      new THREE.Vector3(0, 0, 1),
      0x3b82f6,
      '#3b82f6',
      'Z',
      shaftRadius,
      shaftLength,
      headRadius,
      headLength,
      axisLength * 0.26,
      true
    );
    this.originAxesGroup.add(zGroup);

    this.originAxesGroup.visible = this.showAxes;
    this.scene.add(this.originAxesGroup);
  }

  initGizmo() {
    this.gizmoScene = new THREE.Scene();
    this.gizmoCamera = new THREE.OrthographicCamera(-1.8, 1.8, 1.8, -1.8, 0.1, 50);

    const ambient = new THREE.AmbientLight(0xffffff, 0.85);
    this.gizmoScene.add(ambient);
    const dirLight = new THREE.DirectionalLight(0xffffff, 0.9);
    dirLight.position.set(2, 4, 3);
    this.gizmoScene.add(dirLight);

    // Central hub
    const hubGeo = new THREE.SphereGeometry(0.12, 16, 16);
    const hubMat = new THREE.MeshLambertMaterial({ color: 0x868990 });
    const hub = new THREE.Mesh(hubGeo, hubMat);
    this.gizmoScene.add(hub);

    const length = 1.0;
    const shaftRadius = 0.045;
    const headRadius = 0.11;
    const headLength = 0.28;
    const shaftLength = length - headLength;

    // +X (Red)
    this.gizmoScene.add(this.createGizmoAxis(new THREE.Vector3(1, 0, 0), 0xef4444, '#ef4444', 'X', shaftRadius, shaftLength, headRadius, headLength, 0.45, false));
    // +Y (Green)
    this.gizmoScene.add(this.createGizmoAxis(new THREE.Vector3(0, 1, 0), 0x10b981, '#10b981', 'Y', shaftRadius, shaftLength, headRadius, headLength, 0.45, false));
    // +Z (Blue)
    this.gizmoScene.add(this.createGizmoAxis(new THREE.Vector3(0, 0, 1), 0x3b82f6, '#3b82f6', 'Z', shaftRadius, shaftLength, headRadius, headLength, 0.45, false));

    // Subtle negative axis lines (-X, -Y, -Z) for 3D depth perception
    const negMat = new THREE.LineBasicMaterial({ color: 0x35383f, transparent: true, opacity: 0.5 });
    const negGeoX = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(-0.45, 0, 0)]);
    const negGeoY = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, -0.45, 0)]);
    const negGeoZ = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 0, -0.45)]);
    this.gizmoScene.add(new THREE.Line(negGeoX, negMat));
    this.gizmoScene.add(new THREE.Line(negGeoY, negMat));
    this.gizmoScene.add(new THREE.Line(negGeoZ, negMat));
  }

  updateOriginAxesScale(dim) {
    if (!this.originAxesGroup || !dim || dim <= 0) return;
    const targetLength = Math.max(0.6, Math.min(4.5, dim * 0.22));
    const scale = targetLength / 1.5;
    this.originAxesGroup.scale.set(scale, scale, scale);
  }

  onResize() {
    if (!this.container || !this.renderer || !this.camera) return;
    const width = this.container.clientWidth;
    const height = this.container.clientHeight;
    if (!width || !height || width <= 0 || height <= 0) return;
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height);
    this.updateRegionLabelSizes(); // their pixel size depends on the view height
  }

  animate() {
    if (this.disposed) return;
    this._rafId = window.requestAnimationFrame(() => this.animate());
    if (!this.container || this.container.clientWidth <= 0 || this.container.clientHeight <= 0) {
      return; // Skip rendering when tab is hidden or 0 size
    }
    if (this.controls) this.controls.update();
    this.updateRegionLabelSizes();

    if (this.renderer && this.scene && this.camera) {
      const width = this.container.clientWidth || 600;
      const height = this.container.clientHeight || 480;

      // 1. Clear and render main 3D wind tunnel scene
      this.renderer.setViewport(0, 0, width, height);
      this.renderer.clear();
      this.renderer.render(this.scene, this.camera);

      // 2. Render Corner Orientation Trihedron Gizmo (synchronous camera tracking)
      if (this.showAxes && this.gizmoScene && this.gizmoCamera) {
        const dir = new THREE.Vector3();
        if (this.controls && this.controls.target) {
          dir.copy(this.camera.position).sub(this.controls.target);
        } else {
          dir.copy(this.camera.position);
        }
        dir.normalize().multiplyScalar(3.2);

        this.gizmoCamera.position.copy(dir);
        this.gizmoCamera.up.copy(this.camera.up);
        this.gizmoCamera.lookAt(0, 0, 0);

        // Position in bottom-right corner of the 3D viewport
        const gizmoSize = 80;
        const gizmoMargin = 10;
        const gizmoX = width - gizmoSize - gizmoMargin;
        const gizmoY = gizmoMargin; // WebGL Y is from bottom

        if (gizmoX > 0 && width > 140) {
          this.renderer.clearDepth();
          this.renderer.setScissorTest(true);
          this.renderer.setScissor(gizmoX, gizmoY, gizmoSize, gizmoSize);
          this.renderer.setViewport(gizmoX, gizmoY, gizmoSize, gizmoSize);
          this.renderer.render(this.gizmoScene, this.gizmoCamera);
          this.renderer.setScissorTest(false);
          this.renderer.setViewport(0, 0, width, height);
        }
      }
    }
  }
}

window.STLViewer = STLViewer;

// Box labels: world height as a share of the domain size, and the on-screen limits (px).
STLViewer.REGION_LABEL_WORLD_FRACTION = 0.015;
STLViewer.REGION_LABEL_PX = { min: 9, max: 14 };
