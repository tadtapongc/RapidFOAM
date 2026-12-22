import { test } from 'node:test';
import assert from 'node:assert/strict';

import { createDom, loadAppScripts, loadScript, createApp, installChartStub } from './harness.mjs';

async function makeApp(bodyHtml = '') {
  const dom = createDom(bodyHtml);
  const window = await loadAppScripts(dom);
  installChartStub(window);
  const app = createApp(window);
  app._window = window;
  return app;
}

// ---------------------------------------------------------------- Bug #7

test('escapeHtml neutralises HTML metacharacters', async () => {
  const app = await makeApp();
  assert.equal(
    app.escapeHtml('<img src=x onerror=alert(1)>.stl'),
    '&lt;img src=x onerror=alert(1)&gt;.stl',
  );
  assert.equal(app.escapeHtml(`"'&`), '&quot;&#39;&amp;');
  assert.equal(app.escapeHtml(null), '');
  assert.equal(app.escapeHtml(undefined), '');
  assert.equal(app.escapeHtml(42), '42');
});

test('renderActiveSTLChips escapes the filename', async () => {
  const app = await makeApp('<div id="stl-chip-list"></div><span id="active-stl-count"></span>');
  app.viewer = null;
  app.renderActiveSTLChips(['<img src=x onerror=alert(1)>.stl']);
  const html = app._window.document.getElementById('stl-chip-list').innerHTML;
  assert.ok(!html.includes('<img'), 'raw tag must not survive');
  assert.ok(html.includes('&lt;img'));
});

test('renderQueueTable escapes SLURM job fields', async () => {
  const app = await makeApp('<table><tbody id="slurm-queue-tbody"></tbody></table>');
  app.renderQueueTable([
    {
      job_id: '1', name: '<script>alert(1)</script>', partition: 'cpu',
      state: 'RUNNING', time_used: '0:01', time_limit: '1:00', nodes: '1',
    },
  ]);
  const html = app._window.document.getElementById('slurm-queue-tbody').innerHTML;
  assert.ok(!html.includes('<script>'), 'script tag must not survive');
  assert.ok(html.includes('&lt;script&gt;'));
});

test('renderDownloads escapes the case name in text and title', async () => {
  const app = await makeApp('<div id="download-progress-overlay"></div><div id="download-progress-list"></div>');
  app.downloadStates = new Map([
    ['evil" onmouseover="x', { case_name: 'evil" onmouseover="x', bytes: 0, total_bytes: 0 }],
  ]);
  app.renderDownloads();
  const html = app._window.document.getElementById('download-progress-list').innerHTML;
  assert.ok(!html.includes('onmouseover="x"'), 'attribute injection must not survive');
});

test('showToast escapes the message', async () => {
  const app = await makeApp('<div id="toast-container"></div>');
  app.showToast('<b>x</b>', 'info');
  const html = app._window.document.getElementById('toast-container').innerHTML;
  assert.ok(!html.includes('<b>'));
  assert.ok(html.includes('&lt;b&gt;'));
});

// ---------------------------------------------------------------- Bug #4 / #13

test('solver badge does not report Healthy when continuity is null', async () => {
  const app = await makeApp('<span id="solver-health-badge"></span>');
  app.renderSolverHealth({
    latest_continuity_global: null,
    latest_linear_iters: 7,
    iterations_per_second: null,
    elapsed_seconds: 10,
    eta_seconds: null,
  });
  const badge = app._window.document.getElementById('solver-health-badge').textContent;
  assert.ok(badge.startsWith('No continuity data'), badge);
});

test('solver badge classifies real continuity values', async () => {
  const app = await makeApp('<span id="solver-health-badge"></span>');
  app.renderSolverHealth({ latest_continuity_global: 1e-6, latest_linear_iters: 3 });
  assert.ok(app._window.document.getElementById('solver-health-badge').textContent.startsWith('Healthy'));
  app.renderSolverHealth({ latest_continuity_global: -1e-3, latest_linear_iters: 3 });
  assert.ok(app._window.document.getElementById('solver-health-badge').textContent.startsWith('Fair'));
  app.renderSolverHealth({ latest_continuity_global: 0.5, latest_linear_iters: 3 });
  assert.ok(app._window.document.getElementById('solver-health-badge').textContent.startsWith('High continuity error'));
});

test('a real 0 iterations_per_second is displayed, not "--"', async () => {
  const app = await makeApp('<span id="solver-iter-rate"></span>');
  app.renderSolverHealth({ iterations_per_second: 0, latest_continuity_global: null });
  assert.equal(app._window.document.getElementById('solver-iter-rate').textContent, '0.000 it/s');
});

test('missing iterations_per_second shows "--"', async () => {
  const app = await makeApp('<span id="solver-iter-rate"></span>');
  app.renderSolverHealth({ iterations_per_second: null, latest_continuity_global: null });
  assert.equal(app._window.document.getElementById('solver-iter-rate').textContent, '--');
});

// ---------------------------------------------------------------- Bug #3

test('beginTelemetryCaseSwitch clears the in-flight flag', async () => {
  const app = await makeApp();
  app.telemetryInFlight = true;
  const before = app.telemetryRequestId;
  app.beginTelemetryCaseSwitch('case_a');
  assert.equal(app.telemetryInFlight, false);
  assert.equal(app.telemetryRequestId, before + 1);
});

// ---------------------------------------------------------------- Bug #1

test('validateCurrentConfig sends generate_locally:false', async () => {
  const app = await makeApp();
  let body = null;
  app._window.fetch = async (url, options) => {
    body = JSON.parse(options.body);
    return { ok: true, json: async () => ({ warnings: [] }) };
  };
  app.buildConfigFromVisualForm = () => {};
  app.showToast = () => {};
  await app.validateCurrentConfig();
  assert.equal(body.generate_locally, false);
  assert.equal(body.upload_to_cluster, false);
  assert.equal(body.generate_remotely, false);
  assert.equal(body.submit_slurm, false);
});

// ---------------------------------------------------------------- Bug #5

test('pollTelemetry surfaces a non-ok forces response instead of rendering empty data', async () => {
  const app = await makeApp(`
    <select id="telemetry-case-select"><option value="case_a" selected>case_a</option></select>
    <div id="telemetry-error-banner" style="display:none"></div>
    <div id="telemetry-convergence-pill"><span class="pill-text"></span></div>
  `);
  const calls = [];
  app._window.fetch = async (url) => {
    calls.push(url);
    if (String(url).includes('/api/telemetry/forces')) {
      return { ok: false, status: 500, json: async () => ({ detail: 'boom' }) };
    }
    return { ok: true, json: async () => ({ has_data: false }) };
  };
  // The forces fetch is wrapped in its own try/catch that logs; pollTelemetry
  // itself must not reject, but must not treat the error body as empty data.
  const originalError = app._window.console.error;
  const logged = [];
  app._window.console.error = (...args) => logged.push(args.join(' '));
  try {
    await app.pollTelemetry();
  } finally {
    app._window.console.error = originalError;
  }
  assert.ok(calls.some((u) => String(u).includes('/api/telemetry/forces')));
  assert.ok(logged.some((line) => line.includes('Forces telemetry poll failed')));
  const banner = app._window.document.getElementById('telemetry-error-banner');
  assert.equal(banner.style.display, 'block');
  assert.ok(banner.textContent.includes('Forces request failed (HTTP 500)'));
  const pill = app._window.document.getElementById('telemetry-convergence-pill');
  assert.ok(pill.className.includes('error'));
});

test('a slow cluster read keeps the screen and never shows a verdict', async () => {
  const app = await makeApp(`
    <select id="telemetry-case-select"><option value="case_a" selected>case_a</option></select>
    <div id="telemetry-error-banner" style="display:none"></div>
    <div id="telemetry-convergence-pill"><span class="pill-text"></span></div>
    <span id="kpi-iter"></span><span id="trust-verdict"></span><ul id="trust-checks"></ul>
  `);
  const doc = app._window.document;
  const text = (id) => doc.getElementById(id).textContent;
  const calls = [];
  const slow = { ok: false, transient: true, held: false, reason: 'still reading', message: 'Cluster connection is slow: still loading this case.' };
  let forces = { has_data: false, remote_status: slow };
  let trust = { verdict: 'unavailable', usable: null, checks: [], message: slow.message };
  app._window.fetch = async (url) => {
    const name = String(url).replace(/^.*\/api\/telemetry\/(\w+).*$/, '$1');
    calls.push(name);
    const body = { forces, trust }[name] || { has_data: false };
    return { ok: true, json: async () => body };
  };
  app.fetchLogTail = async () => {};

  await app.pollTelemetry(); // nothing loaded yet
  assert.equal(text('telemetry-error-banner'), slow.message);
  assert.ok(doc.getElementById('telemetry-error-banner').className.includes('alert-warning'));
  assert.equal(doc.querySelector('.pill-text').textContent, 'Waiting for the cluster');
  assert.equal(text('trust-verdict'), '--');
  assert.deepEqual([...calls].sort(), ['forces', 'trust']); // the other panels would wait for the same read

  forces = { has_data: true, latest_iteration: 1319, remote_status: { ok: true } };
  trust = { verdict: 'usable', checks: [] };
  await app.pollTelemetry(); // loaded: the verdict is asked again at once, not three polls later
  assert.equal(text('trust-verdict'), 'Usable');
  assert.equal(text('kpi-iter'), '1319');
  assert.equal(doc.getElementById('telemetry-error-banner').style.display, 'none');

  forces = { has_data: false, remote_status: { ...slow, reason: 'not connected', message: 'Not connected.' } };
  trust = { verdict: 'unavailable', checks: [], message: 'Not connected.' };
  app._trustPollCount = 0;
  await app.pollTelemetry(); // lost: everything stays
  assert.equal(text('kpi-iter'), '1319');
  assert.equal(text('trust-verdict'), 'Usable');
  assert.equal(text('telemetry-error-banner'), 'Not connected. Showing the last data received.');
});

test('switching cases clears the surface, per-part and run summary of the previous case', async () => {
  const app = await makeApp(`
    <span id="surface-triangles">144</span><span id="surface-quality-badge">Bad</span>
    <table><tbody id="per-part-tbody"><tr><td>wing 12 N</td></tr></tbody></table>
    <div id="telemetry-run-strip" style="display: flex"><span id="run-summary-recipe">Cores 32</span>
    <span id="run-summary-timing">Mesh 13m</span></div>
  `);
  const doc = app._window.document;
  app.clearTelemetryView('case_b');
  assert.equal(doc.getElementById('surface-triangles').textContent, '--');
  assert.equal(doc.getElementById('surface-quality-badge').textContent, '--');
  assert.equal(doc.getElementById('per-part-tbody').textContent, 'Loading…');
  assert.equal(doc.getElementById('telemetry-run-strip').style.display, 'none');
});

test('clearTelemetryError hides the banner', async () => {
  const app = await makeApp('<div id="telemetry-error-banner" style="display:block">Telemetry unavailable: x</div>');
  app.clearTelemetryError();
  const banner = app._window.document.getElementById('telemetry-error-banner');
  assert.equal(banner.style.display, 'none');
  assert.equal(banner.textContent, '');
});

// ---------------------------------------------------------------- Bug #9 / #11

test('createSTLViewer returns null for a half-initialised viewer', async () => {
  const app = await makeApp();
  app._window.STLViewer = class { constructor() { this.available = false; } };
  const originalWarn = app._window.console.warn;
  app._window.console.warn = () => {};
  try {
    assert.equal(app.createSTLViewer('stl-viewer-container'), null);
  } finally {
    app._window.console.warn = originalWarn;
  }
});

test('createSTLViewer returns a usable viewer when available', async () => {
  const app = await makeApp();
  const fake = { available: true };
  app._window.STLViewer = class { constructor() { return fake; } };
  assert.equal(app.createSTLViewer('stl-viewer-container'), fake);
});

test('disposeTelemetryViewer disposes and clears the telemetry viewer', async () => {
  const app = await makeApp();
  let disposed = false;
  let cleared = false;
  app.telemetryLayer = { clear() { cleared = true; } };
  app.telemetryViewer = { dispose() { disposed = true; } };
  app.telemetry3dCase = 'case_a';
  app.disposeTelemetryViewer();
  assert.equal(disposed, true);
  assert.equal(cleared, true);
  assert.equal(app.telemetryViewer, null);
  assert.equal(app.telemetryLayer, null);
  assert.equal(app.telemetry3dCase, null);
});

test('destroy clears timers and disposes both viewers', async () => {
  const app = await makeApp();
  let mainDisposed = false;
  let telemetryDisposed = false;
  app.pollInterval = setInterval(() => {}, 100000);
  app.viewer = { dispose() { mainDisposed = true; } };
  app.telemetryViewer = { dispose() { telemetryDisposed = true; } };
  app.destroy();
  assert.equal(mainDisposed, true);
  assert.equal(telemetryDisposed, true);
  assert.equal(app.viewer, null);
  assert.equal(app.pollInterval, null);
});

// ------------------------------------------------- Feature-based auto-sizing

test('renderAutoSizePreview summarises the detected feature and refinement', async () => {
  const app = await makeApp('<span id="cfg-auto-size-preview"></span>');
  app.renderAutoSizePreview({
    small_feature_m: 0.00154,
    finest_surface_cell_m: 0.00026,
    surface_level: [4, 7],
    feature_percentile: 5,
    capped: false,
  });
  const text = app._window.document.getElementById('cfg-auto-size-preview').textContent;
  assert.ok(text.includes('1.54 mm'), text);
  assert.ok(text.includes('0.26 mm'), text);
  assert.ok(text.includes('level 7'), text);
  assert.ok(!text.includes('capped'), text);
});

test('renderAutoSizePreview flags a capped result', async () => {
  const app = await makeApp('<span id="cfg-auto-size-preview"></span>');
  app.renderAutoSizePreview({
    small_feature_m: 0.0005,
    finest_surface_cell_m: 0.0001,
    surface_level: [4, 8],
    feature_percentile: 5,
    capped: true,
    max_surface_level: 8,
  });
  const text = app._window.document.getElementById('cfg-auto-size-preview').textContent;
  assert.ok(text.includes('capped at level 8'), text);
});

test('renderAutoSizePreview clears when there is no auto-size info', async () => {
  const app = await makeApp('<span id="cfg-auto-size-preview">stale</span>');
  app.renderAutoSizePreview(null);
  assert.equal(app._window.document.getElementById('cfg-auto-size-preview').textContent, '');
});

test('renderLayerPreview shows auto-size text even without a resolved first layer', async () => {
  const app = await makeApp('<span id="cfg-layer-preview"></span><span id="cfg-auto-size-preview"></span>');
  app.renderLayerPreview({
    mode: 'relative',
    first_layer_thickness: null,
    auto_size: {
      small_feature_m: 0.0062,
      finest_surface_cell_m: 0.0034,
      surface_level: [4, 5],
      feature_percentile: 5,
      capped: false,
    },
  });
  const auto = app._window.document.getElementById('cfg-auto-size-preview').textContent;
  assert.ok(auto.includes('6.20 mm'), auto);
});

// ------------------------------------- Config form -> JSON merge (no rebuild)

function installFormStubs(app) {
  // Minimal getVal/getCheck so buildConfigFromVisualForm can run with a DOM
  // that only carries the fields each test cares about.
  app.getVal = (id) => {
    const el = app._window.document.getElementById(id);
    return el ? el.value : '';
  };
  app.getCheck = (id) => {
    const el = app._window.document.getElementById(id);
    return el ? !!el.checked : false;
  };
  app.syncConfigToJsonDrawer = () => {};
  app.updateDomainBoxVisualization = () => {};
}

const CONFIG_STUB_IDS = [
  'cfg-case-name', 'cfg-flow-velocity-ms', 'cfg-flow-direction', 'cfg-flow-ground-mode',
  'cfg-outputs-drag', 'cfg-outputs-downforce', 'cfg-domain-box', 'cfg-symmetry-plane',
  'cfg-ground-style', 'cfg-ground-clearance', 'cfg-ground-plane',
  'cfg-face-neg-x', 'cfg-face-pos-x', 'cfg-face-neg-y', 'cfg-face-pos-y',
  'cfg-face-pos-z', 'cfg-face-neg-z', 'cfg-parallel-procs', 'cfg-parallel-method',
  'cfg-slurm-qos', 'cfg-slurm-partition', 'cfg-slurm-time', 'cfg-slurm-mem',
  'cfg-slurm-source', 'cfg-slurm-modules', 'cfg-override-feature-angle',
  'cfg-slurm-cpus', 'cfg-slurm-exclude', 'cfg-slurm-nodelist', 'cfg-override-layer-twopass', 'cfg-override-layer-yplusfit',
  'cfg-override-layer-minratio',
  'cfg-patch-inlet', 'cfg-patch-outlet', 'cfg-patch-ground', 'cfg-patch-walls', 'cfg-patch-symmetry',
  'cfg-surface-enabled', 'cfg-surface-enforce', 'cfg-surface-selfintersection', 'cfg-surface-allowopen',
  'cfg-surface-maxillegal', 'cfg-surface-maxparts',
  'cfg-vehicle-wheelbase', 'cfg-vehicle-frontpct',
  'cfg-override-grading', 'cfg-override-grading-ratio',
  'cfg-override-solver-endtime', 'cfg-override-solver-reconstruct',
  'cfg-override-monitor-threshold', 'cfg-override-monitor-window',
  'cfg-override-monitor-miniters', 'cfg-override-monitor-faildiv',
  'cfg-override-autosize', 'cfg-override-autogap',
  'cfg-override-groundgap', 'cfg-override-groundgap-level', 'cfg-override-groundgap-parts',
  'cfg-domain-blockage',
];

function buildStubBody() {
  return CONFIG_STUB_IDS.map((id) => `<input id="${id}">`).join('');
}

function seedForm(app) {
  const doc = app._window.document;
  const set = (id, value) => { const el = doc.getElementById(id); if (el) el.value = value; };
  set('cfg-case-name', 'my_case');
  set('cfg-flow-velocity-ms', '16.67');
  set('cfg-flow-direction', '-z');
  set('cfg-outputs-drag', '-z');
  set('cfg-outputs-downforce', '-y');
  set('cfg-ground-style', 'none');
  set('cfg-face-neg-x', 'symmetry');
  set('cfg-face-pos-x', 'farField');
  set('cfg-face-neg-y', 'ground');
  set('cfg-face-pos-y', 'farField');
  set('cfg-face-pos-z', 'inlet');
  set('cfg-face-neg-z', 'outlet');
  set('cfg-parallel-procs', '32');
  set('cfg-parallel-method', 'scotch');
  set('cfg-slurm-cpus', '1');
}

test('buildConfigFromVisualForm preserves unknown and comment keys', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = {
    case_name: 'old',
    _README: 'keep me',
    _section_domain: '--- domain ---',
    feature_extract: { extractionMethod: 'extractFromSurface', includedAngle: 140 },
    something_future: { nested: true },
  };
  app.buildConfigFromVisualForm();
  const cfg = JSON.parse(JSON.stringify(app.activeConfig));
  assert.equal(cfg._README, 'keep me');
  assert.equal(cfg._section_domain, '--- domain ---');
  assert.equal(cfg.something_future.nested, true);
  assert.equal(cfg.case_name, 'my_case');
  // feature_extract is form-owned: a blank input resets includedAngle, while
  // the non-owned extractionMethod survives.
  assert.equal(cfg.feature_extract.includedAngle, undefined);
  assert.equal(cfg.feature_extract.extractionMethod, 'extractFromSurface');
});

test('buildConfigFromVisualForm updates a form-owned field without dropping siblings', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = { case_name: 'old', fidelity: 'standard', _note: 'x' };
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.fidelity, 'standard');
  assert.equal(app.activeConfig._note, 'x');
});

test('buildConfigFromVisualForm preserves untouched override sections', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = {
    case_name: 'c',
    overrides: { force_refs: { Aref: 2.0, _comment: 'keep' } },
  };
  app.buildConfigFromVisualForm();
  // The form-owned numeric key is blank so it clears, but the comment key the
  // form does not own survives.
  assert.deepEqual(
    JSON.parse(JSON.stringify(app.activeConfig.overrides.force_refs)),
    { _comment: 'keep' },
  );
});

test('buildConfigFromVisualForm emits cpus_per_task', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app._window.document.getElementById('cfg-slurm-cpus').value = '4';
  app.activeConfig = { case_name: 'c' };
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.slurm.cpus_per_task, 4);
});

test('buildConfigFromVisualForm defaults cpus_per_task when blank', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app._window.document.getElementById('cfg-slurm-cpus').value = '';
  app.activeConfig = { case_name: 'c' };
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.slurm.cpus_per_task, 1);
});

test('buildConfigFromVisualForm emits feature_extract includedAngle', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app._window.document.getElementById('cfg-override-feature-angle').value = '120';
  app.activeConfig = { case_name: 'c' };
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.feature_extract.includedAngle, 120);
});

test('buildConfigFromVisualForm preserves feature_extract siblings', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app._window.document.getElementById('cfg-override-feature-angle').value = '120';
  app.activeConfig = {
    case_name: 'c',
    feature_extract: { extractionMethod: 'extractFromSurface', includedAngle: 140 },
  };
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.feature_extract.includedAngle, 120);
  assert.equal(app.activeConfig.feature_extract.extractionMethod, 'extractFromSurface');
});

test('buildConfigFromVisualForm drops a section whose active inputs are blank', async () => {
  const app = await makeApp(
    buildStubBody() + '<input id="cfg-override-ref-aref"><input id="cfg-override-solver-endtime">',
  );
  installFormStubs(app);
  seedForm(app);
  app._window.document.getElementById('cfg-override-solver-endtime').value = '1500';
  app.activeConfig = {
    case_name: 'c',
    // Aref blank in the form -> force_refs dropped; end_time present -> kept.
    overrides: { force_refs: { Aref: 2.0 }, solver: { end_time: 999 } },
  };
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.overrides.force_refs, undefined);
  assert.deepEqual(
    JSON.parse(JSON.stringify(app.activeConfig.overrides.solver)),
    { end_time: 1500 },
  );
});

// ------------------------------------------- Patches / surface / vehicle / grading
test('buildConfigFromVisualForm writes patches, surface_check, vehicle and grading', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  const doc = app._window.document;
  doc.getElementById('cfg-patch-walls').value = 'carShell';
  doc.getElementById('cfg-surface-enforce').checked = true;
  doc.getElementById('cfg-vehicle-wheelbase').value = '1.6';
  doc.getElementById('cfg-vehicle-frontpct').value = '45';
  doc.getElementById('cfg-override-grading').value = 'core';
  doc.getElementById('cfg-override-grading-ratio').value = '4';

  app.activeConfig = { case_name: 'c' };
  app.buildConfigFromVisualForm();

  assert.equal(app.activeConfig.patches.walls, 'carShell');
  assert.equal(app.activeConfig.patches.inlet, 'inlet');
  assert.equal(app.activeConfig.surface_check.enforce, true);
  assert.equal(app.activeConfig.surface_check.enabled, false); // stub checkbox unchecked
  assert.equal(app.activeConfig.vehicle.wheelbase, 1.6);
  assert.equal(app.activeConfig.vehicle.front_weight_pct, 45);
  assert.equal(app.activeConfig.overrides.mesh_params.grading, 'core');
  assert.equal(app.activeConfig.overrides.mesh_params.grading_ratio, 4);
});

test('core background grading survives a load and save through the form', async () => {
  // Regression: an unknown grading mode loaded as default and was dropped on save,
  // so a config with grading 'core' lost it in the Studio.
  const app = await makeApp(`
    <div id="custom-domain-container" style="display:none"></div>
    <div id="group-ground-relative" style="display:none"></div>
    <div id="group-ground-absolute" style="display:none"></div>
  ` + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = { case_name: 'c', overrides: { mesh_params: { grading: 'core' } } };
  app.updateVisualFormFromConfig(app.activeConfig);
  assert.equal(app._window.document.getElementById('cfg-override-grading').value, 'core');
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.overrides.mesh_params.grading, 'core');
});

test('legacy JSON grading modes (auto or vector) survive untouched form saves and clear on reset', async () => {
  const app = await makeApp(`
    <div id="custom-domain-container" style="display:none"></div>
    <div id="group-ground-relative" style="display:none"></div>
    <div id="group-ground-absolute" style="display:none"></div>
  ` + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.updateLayerModeUI = () => {};
  app.showToast = () => {};

  app.activeConfig = { case_name: 'c', overrides: { mesh_params: { grading: 'auto' } } };
  app.updateVisualFormFromConfig(app.activeConfig);
  assert.equal(app._window.document.getElementById('cfg-override-grading').value, 'uniform');
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.overrides.mesh_params.grading, 'auto');

  app.clearAllOverrides();
  assert.equal(app.activeConfig.overrides?.mesh_params?.grading, undefined);
});

test('buildConfigFromVisualForm omits vehicle when both fields are blank', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = { case_name: 'c' };
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.vehicle, undefined);
});

// ------------------------------------------- SLURM preset governance
test('buildConfigFromVisualForm omits slurm time/mem unless pinned (preset governs)', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = { case_name: 'c' };
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.slurm.time, undefined);
  assert.equal(app.activeConfig.slurm.mem_per_cpu, undefined);

  app._window.document.getElementById('cfg-slurm-time').value = '04:00:00';
  app._window.document.getElementById('cfg-slurm-mem').value = '4G';
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.slurm.time, '04:00:00');
  assert.equal(app.activeConfig.slurm.mem_per_cpu, '4G');
});

// ------------------------------------------- Two-pass layering
test('buildConfigFromVisualForm emits two_pass on/off/auto', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  const sel = app._window.document.getElementById('cfg-override-layer-twopass');

  sel.value = 'on';
  app.activeConfig = { case_name: 'c' };
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.overrides.layers.two_pass, true);

  sel.value = 'off';
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.overrides.layers.two_pass, false);

  sel.value = 'auto';
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.overrides?.layers?.two_pass, undefined);
});

// ------------------------------------------- y+ fit
test('buildConfigFromVisualForm emits y_plus_fit on/off/auto', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  const sel = app._window.document.getElementById('cfg-override-layer-yplusfit');

  sel.value = 'on';
  app.activeConfig = { case_name: 'c' };
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.overrides.layers.y_plus_fit, true);

  sel.value = 'off';
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.overrides.layers.y_plus_fit, false);

  sel.value = 'auto';
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.overrides?.layers?.y_plus_fit, undefined);
});

// ------------------------------------------- Diagnostic field outputs
test('buildConfigFromVisualForm writes field_outputs from the checkboxes', async () => {
  const app = await makeApp(buildStubBody() + `
    <input type="checkbox" id="cfg-field-wall-shear" checked>
    <input type="checkbox" id="cfg-field-yplus" checked>
    <input type="checkbox" id="cfg-field-minmax">
    <input type="checkbox" id="cfg-field-vorticity" checked>
  `);
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = { case_name: 'c' };
  app.buildConfigFromVisualForm();
  assert.deepEqual(JSON.parse(JSON.stringify(app.activeConfig.field_outputs)), {
    wall_shear_stress: true,
    y_plus: true,
    field_min_max: false,
    vorticity: true,
  });
});
test('buildConfigFromVisualForm leaves field_outputs untouched without the controls', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = { case_name: 'c', field_outputs: { vorticity: true } };
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.field_outputs.vorticity, true);
});

test('renderLayerPreview reports an applied y+ fit', async () => {
  const app = await makeApp('<span id="cfg-layer-preview"></span>');
  installFormStubs(app);
  app.renderLayerPreview({
    u_tau: 0.65,
    first_layer_thickness: 0.001,
    y_plus_effective: 30,
    stack: 0.01,
    fit_applied: true,
    fit_ratio: 0.69,
    fit_level: 4,
  });
  const text = app._window.document.getElementById('cfg-layer-preview').textContent;
  assert.ok(text.includes('y+ fit'), text);
  assert.ok(text.includes('0.69'), text);
});

test('renderLayerPreview shows the effective layer controls', async () => {
  const app = await makeApp('<span id="cfg-layer-preview"></span><span id="cfg-effective-layers"></span>');
  installFormStubs(app);
  app.renderLayerPreview({
    first_layer_thickness: 0.001,
    y_plus_effective: 30,
    stack: 0.01,
    n_layers: 8,
    expansion_ratio: 1.15,
    maxFaceThicknessRatio: 0.7,
    min_thickness_ratio: 0.35,
    two_pass: true,
    y_plus_fit: false,
  });
  const text = app._window.document.getElementById('cfg-effective-layers').textContent;
  assert.ok(text.includes('Effective layers'), text);
  assert.ok(text.includes('n_layers 8'), text);
  assert.ok(text.includes('expansion 1.15'), text);
  assert.ok(text.includes('maxFaceThicknessRatio 0.7'), text);
  assert.ok(text.includes('min_thickness_ratio 0.35'), text);
  assert.ok(text.includes('two_pass on'), text);
  assert.ok(text.includes('y+ fit off'), text);
});

// ------------------------------------------- Per-surface refinement
test('renderPerSurface renders the table and marks sources', async () => {
  const app = await makeApp(`
    <table><tbody id="cfg-per-surface-tbody"></tbody></table>
    <select id="cfg-region-stem"></select>
  `);
  installFormStubs(app);
  app.renderPerSurface({
    wing: { surface_level: [4, 7], edge_level: 8, n_layers: 12, source: 'auto' },
    body: { surface_level: [4, 5], edge_level: 6, n_layers: 8, source: 'manual' },
  });
  const rows = app._window.document.getElementById('cfg-per-surface-tbody').innerHTML;
  assert.ok(rows.includes('wing'));
  assert.ok(rows.includes('4–7'));
  assert.ok(rows.includes('auto'));
  assert.ok(rows.includes('manual'));
  const opts = app._window.document.getElementById('cfg-region-stem').innerHTML;
  assert.ok(opts.includes('wing') && opts.includes('body'));
});

test('applyMeshRegionOverride writes overrides.mesh_regions', async () => {
  const app = await makeApp(`
    <select id="cfg-region-stem"><option value="wing">wing</option></select>
    <input id="cfg-region-layers"><input id="cfg-region-surfmin"><input id="cfg-region-surfmax"><input id="cfg-region-edge">
  `);
  installFormStubs(app);
  app.syncConfigToJsonDrawer = () => {};
  app.updateDomainBoxVisualization = () => {};
  app.activeConfig = { case_name: 'c' };
  app.setVal('cfg-region-stem', 'wing');
  app.setVal('cfg-region-layers', '0');
  app.setVal('cfg-region-surfmin', '4');
  app.setVal('cfg-region-surfmax', '6');
  app.applyMeshRegionOverride();
  assert.deepEqual(
    JSON.parse(JSON.stringify(app.activeConfig.overrides.mesh_regions.wing)),
    { n_layers: 0, surface_level: [4, 6] },
  );
  app.clearMeshRegionOverride('wing');
  assert.equal(app.activeConfig.overrides, undefined);
});

// ------------------------------------------- Symmetry (full car)
test('buildConfigFromVisualForm omits symmetry_plane for a blank field (full car)', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app._window.document.getElementById('cfg-symmetry-plane').value = '';
  app.activeConfig = { case_name: 'c' };
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.symmetry_plane, undefined);

  app._window.document.getElementById('cfg-symmetry-plane').value = '0.5';
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.symmetry_plane, 0.5);
});

// ------------------------------------------- Fidelity cards (data-driven)

test('updateFidelityCards shows the preset settings, not cell/time estimates', async () => {
  const app = await makeApp(`
    <label class="fidelity-card" data-fidelity="fast">
      <span class="card-cells">stale</span><span class="card-time">stale</span>
    </label>
    <label class="fidelity-card" data-fidelity="standard">
      <span class="card-cells">stale</span><span class="card-time">stale</span>
    </label>
    <select id="cfg-study-base-preset">
      <option value="fast">stale fast</option>
      <option value="standard">stale std</option>
    </select>
  `);
  app.fidelityPresets = {
    fast: {
      cell_estimate: '~3-5M cells', runtime_estimate: '~10-20 min',
      mesh: { cells_per_length: 20 }, layers: { n_layers: 5, y_plus_target: 50 }, solver: { end_time: 800 },
    },
    standard: {
      cell_estimate: '~9-13M cells',
      mesh: { cells_per_length: 37.5 }, layers: { n_layers: 20, y_plus_target: 1 }, solver: { end_time: 2500 },
    },
  };
  app.updateFidelityCards();
  const doc = app._window.document;
  const fast = doc.querySelector('.fidelity-card[data-fidelity="fast"]');
  assert.equal(fast.querySelector('.card-cells').textContent, 'Base cell L/20 · 5 layers');
  assert.equal(fast.querySelector('.card-time').textContent, 'y+ ≈ 50 · 800 iterations');
  const std = doc.querySelector('.fidelity-card[data-fidelity="standard"]');
  assert.equal(std.querySelector('.card-cells').textContent, 'Base cell L/37.5 · 20 layers');
  assert.equal(
    doc.querySelector('#cfg-study-base-preset option[value="fast"]').textContent,
    'Fast (y+ ~50, 5 layers, 800 iters)',
  );
  assert.equal(
    doc.querySelector('#cfg-study-base-preset option[value="standard"]').textContent,
    'Standard (y+ ~1, 20 layers, 2500 iters)',
  );
  assert.ok(!doc.body.textContent.includes('M cells'));
});

test('updateFidelityCards is a no-op without presets', async () => {
  const app = await makeApp(
    '<label class="fidelity-card" data-fidelity="fast"><span class="card-cells">keep</span></label>',
  );
  app.fidelityPresets = null;
  app.updateFidelityCards();
  assert.equal(
    app._window.document.querySelector('.card-cells').textContent,
    'keep',
  );
});

test('preset calibration modal renders provenance, highlights active fidelity, and escapes HTML', async () => {
  const app = await makeApp(`
    <button id="btn-open-preset-info"></button>
    <div id="preset-info-modal" style="display:none">
      <div id="preset-info-backdrop"></div>
      <button id="btn-close-preset-info"></button>
      <div id="preset-calibration-list"></div>
      <button id="btn-done-preset-info"></button>
    </div>
  `);
  app.activeConfig = { fidelity: 'fast' };
  app.fidelityPresets = {
    fast: {
      mesh: { cells_per_length: 28, surface_level: [3, 4], edge_level: 4 },
      layers: { n_layers: 8, y_plus_target: 30, expansion_ratio: 1.15 },
      solver: { end_time: 1600 },
      domain: { upstream_factor: 4, downstream_factor: 8, lateral_factor: 4, top_factor: 4 },
      calibration: {
        status: 'validated',
        status_label: 'Validated · search_fast_r2 (c09)',
        budget: '3–5 M half-car cells · ≤ 1 h on 32 cores',
        method: 'LHS <script>alert(1)</script>',
        evidence: 'Tuning 12.89, held-back 12.93',
        source: 'benchmarks/sensitivity/archive/results/search_fast_r2.json',
      },
    },
    standard: {
      calibration: { status: 'legacy', status_label: 'Legacy · rebuild pending' },
    },
    fine: {
      calibration: { status: 'legacy', status_label: 'Legacy · rebuild pending' },
    },
  };
  app.bindPresetInfoModal();
  const doc = app._window.document;
  doc.getElementById('btn-open-preset-info').click();
  assert.equal(doc.getElementById('preset-info-modal').style.display, 'flex');
  const fastCard = doc.querySelector('.preset-cal-card[data-cal-fidelity="fast"]');
  assert.ok(fastCard.classList.contains('is-active'));
  assert.ok(fastCard.textContent.includes('Validated · search_fast_r2 (c09)'));
  assert.ok(fastCard.textContent.includes('domain 4L/8L/4H/4W'));
  assert.ok(!fastCard.innerHTML.includes('<script>'));
  doc.getElementById('btn-done-preset-info').click();
  assert.equal(doc.getElementById('preset-info-modal').style.display, 'none');
});

// ------------------------------------------------- Studio mesh-quality panel

const MESH_BODY = `
  <span id="mesh-quality-badge"></span>
  <span id="mesh-cells"></span>
  <span id="mesh-nonortho"></span>
  <span id="mesh-skewness"></span>
  <span id="mesh-aspect"></span>
  <table><tbody id="mesh-metrics-tbody"></tbody></table>
  <table><tbody id="mesh-layer-tbody"></tbody></table>
  <table><tbody id="mesh-patch-tbody"></tbody></table>
  <table><tbody id="mesh-celltype-tbody"></tbody></table>
  <p id="mesh-quality-note-yplus"></p>
  <p id="mesh-quality-note"></p>
`;

test('renderMeshQuality shows metrics, coverage and an OK badge', async () => {
  const app = await makeApp(MESH_BODY);
  app.renderMeshQuality({
    ok: true,
    verdict: 'good',
    verdict_label: 'Good',
    stats: { cells: 9008844, max_non_ortho: 45.2, avg_non_ortho: 3.1, max_skewness: 1.2, max_aspect_ratio: 12.5 },
    metrics: [
      { key: 'max_non_ortho', label: 'Max non-orthogonality', value: 45.2, limit_text: '<= 65', pass: true, level: 'good' },
      { key: 'concave_cells', label: 'Concave cells', value: 0, limit_text: '== 0', pass: true, level: 'good', integer: true },
    ],
    layers: { geometry: { layers: 2, coverage: 1.0, thickness_fraction: 0.9 } },
    patches: { geometry: { faces: 124862, closed: true, closure: 'closed singly connected' } },
    cell_types: { hexahedra: { count: 8881583, fraction: 0.9859 } },
    y_plus: { available: true, target: 40, patches: { geometry: { average: 42.0, min: 12.0, max: 118.0 } }, missed: [], note: 'all patches within 50% of target' },
    target_layers: 2,
    issues: [],
    note: 'mesh quality OK',
  });
  const doc = app._window.document;
  assert.equal(doc.getElementById('mesh-cells').textContent, (9008844).toLocaleString());
  assert.equal(doc.getElementById('mesh-nonortho').textContent, '45.20 / 3.10');
  const badge = doc.getElementById('mesh-quality-badge');
  assert.ok(badge.className.includes('mesh-quality-badge-ok'));
  assert.equal(badge.textContent, 'Good');
  const rows = doc.getElementById('mesh-layer-tbody').innerHTML;
  assert.ok(rows.includes('geometry'));
  assert.ok(rows.includes('2/2'));
  assert.ok(rows.includes('100%'));
  assert.ok(rows.includes('90%'), 'thickness coverage column');
  assert.ok(rows.includes('42.0 / 40'), 'realised y+ vs target');
  assert.ok(rows.includes('12.0 – 118.0'), 'y+ min–max range');
  assert.ok(doc.getElementById('mesh-quality-note-yplus').textContent.includes('all patches'));
  // metrics table
  const metrics = doc.getElementById('mesh-metrics-tbody').innerHTML;
  assert.ok(metrics.includes('Max non-orthogonality'));
  assert.ok(metrics.includes('mesh-metric-pass'));
  // patch table
  const patch = doc.getElementById('mesh-patch-tbody').innerHTML;
  assert.ok(patch.includes('closed singly connected'));
  // cell types
  const ct = doc.getElementById('mesh-celltype-tbody').innerHTML;
  assert.ok(ct.includes('hexahedra'));
  assert.ok(ct.includes('98.6%'));
});

test('renderMeshQuality surfaces field diagnostics (max y+ location)', async () => {
  const app = await makeApp(MESH_BODY);
  app.renderMeshQuality({
    ok: true,
    verdict: 'good',
    verdict_label: 'Good',
    stats: { cells: 10 },
    metrics: [],
    layers: {},
    patches: {},
    cell_types: {},
    y_plus: { available: true, target: 50, patches: {}, missed: [], note: 'all patches met' },
    field_min_max: { yPlus: { max: 242.0, location: [1.0, 0.2, -0.3] } },
    note: 'mesh quality OK',
  });
  const text = app._window.document.getElementById('mesh-quality-note-yplus').textContent;
  assert.ok(text.includes('Field diagnostics'), text);
  assert.ok(text.includes('max y+ 242.0'), text);
  assert.ok(text.includes('(1.00, 0.20, -0.30)'), text);
});

test('renderMeshQuality surfaces failed-check detail', async () => {
  const app = await makeApp(MESH_BODY);
  app.renderMeshQuality({
    ok: false,
    verdict: 'bad',
    verdict_label: 'Bad',
    stats: { cells: 10 },
    metrics: [],
    layers: {},
    patches: {},
    cell_types: {},
    failures: ['17 non-orthogonality error(s)', '5 cell(s) with small determinant'],
    note: 'failed',
  });
  const text = app._window.document.getElementById('mesh-quality-note').textContent;
  assert.ok(text.includes('failed checks'), text);
  assert.ok(text.includes('17 non-orthogonality'), text);
  assert.ok(text.includes('5 cell(s) with small determinant'), text);
});

test('renderTelemetryAnalysis renders the per-part build-up table', async () => {
  const app = await makeApp(`
    <table><tbody id="coeff-summary-tbody"></tbody></table>
    <span id="coeff-source-badge"></span><span id="ref-source-badge"></span>
    <table><tbody id="component-breakdown-tbody"></tbody></table>
    <table><tbody id="per-part-tbody"></tbody></table>
    <span id="reference-conditions"></span>
    <input id="ref-aref"><input id="ref-lref"><input id="ref-rho"><input id="ref-velocity">
    <input id="ref-cofr-x"><input id="ref-cofr-y"><input id="ref-cofr-z">
  `);
  app.renderTelemetryAnalysis({
    coefficients: { summary: {}, source: 'forceCoeffs' },
    components: {},
    reference: {},
    per_part: { front_wing: { drag: 5.0, downforce: 60.0, ld: 12.0 } },
  });
  const rows = app._window.document.getElementById('per-part-tbody').innerHTML;
  assert.ok(rows.includes('front_wing'), rows);
  assert.ok(rows.includes('5.00'), rows);
  assert.ok(rows.includes('60.00'), rows);
  assert.ok(rows.includes('12.00'), rows);
});

test('renderMeshQuality flags concerns and escapes the patch name', async () => {
  const app = await makeApp(MESH_BODY);
  app.renderMeshQuality({
    ok: false,
    verdict: 'bad',
    verdict_label: 'Bad',
    stats: { cells: 10, max_non_ortho: 68.3 },
    metrics: [
      { key: 'max_non_ortho', label: 'Max non-orthogonality', value: 68.3, limit_text: '<= 65', pass: false, level: 'usable' },
      { key: 'concave_cells', label: 'Concave cells', value: 42, limit_text: '== 0', pass: false, level: 'marginal', integer: true },
    ],
    layers: { 'a<b>': { layers: 1, coverage: 0.5 } },
    patches: { 'body<x>': { faces: 10, closed: false, closure: 'non-closed singly connected' } },
    target_layers: 2,
    issues: ['max non-orthogonality 68.3 > limit 65', 'boundary-layer dropout'],
    note: '2 concerns',
  });
  const doc = app._window.document;
  const badge = doc.getElementById('mesh-quality-badge');
  assert.ok(badge.className.includes('mesh-quality-badge-bad'));
  assert.equal(badge.textContent, 'Bad · 2 concerns');
  const rows = doc.getElementById('mesh-layer-tbody').innerHTML;
  assert.ok(!rows.includes('<b>'), 'raw tag must not survive');
  assert.ok(rows.includes('&lt;b&gt;'));
  assert.ok(rows.includes('50%'));
  const metrics = doc.getElementById('mesh-metrics-tbody').innerHTML;
  assert.ok(metrics.includes('mesh-metric-usable'), 'caution band');
  assert.ok(metrics.includes('CAUTION'));
  assert.ok(metrics.includes('mesh-metric-fail'), 'fail band');
  const patch = doc.getElementById('mesh-patch-tbody').innerHTML;
  assert.ok(!patch.includes('<x>'), 'patch tag must not survive');
  assert.ok(patch.includes('non-closed'));
});

test('renderMeshQuality counts y+ misses as concerns and flags the row', async () => {
  const app = await makeApp(MESH_BODY);
  app.renderMeshQuality({
    ok: true,
    verdict: 'usable',
    verdict_label: 'Usable',
    stats: {},
    metrics: [],
    layers: { geometry: { layers: 2, coverage: 1.0 } },
    patches: {},
    target_layers: 2,
    y_plus: { available: true, target: 100, patches: { geometry: { average: 9.0, ok: false } }, missed: ['geometry'] },
    issues: [],
    note: 'usable',
  });
  const doc = app._window.document;
  const badge = doc.getElementById('mesh-quality-badge');
  assert.equal(badge.textContent, 'Usable · 1 concern');
  const rows = doc.getElementById('mesh-layer-tbody').innerHTML;
  assert.ok(rows.includes('9.0 / 100'));
  assert.ok(rows.includes('mesh-metric-fail'), 'missed y+ row is flagged');
});

test('resetMeshQuality clears the panel and shows a message', async () => {
  const app = await makeApp(MESH_BODY);
  app.renderMeshQuality({ ok: true, stats: { cells: 5 }, layers: {}, note: 'x' });
  app.resetMeshQuality('no logs');
  const doc = app._window.document;
  assert.equal(doc.getElementById('mesh-cells').textContent, '--');
  assert.equal(doc.getElementById('mesh-quality-note').textContent, 'no logs');
  const badge = doc.getElementById('mesh-quality-badge');
  assert.equal(badge.textContent, '--');
  assert.ok(!badge.className.includes('mesh-quality-badge-ok'));
  assert.ok(doc.getElementById('mesh-metrics-tbody').innerHTML.includes('No metrics'));
});

test('pollTelemetry fetches and renders the mesh-quality endpoint', async () => {
  const app = await makeApp(`
    <select id="telemetry-case-select"><option value="case_a" selected>case_a</option></select>
    <span id="telemetry-error-banner"></span>
    <div id="telemetry-convergence-pill"><span class="pill-text"></span></div>
    ${MESH_BODY}
  `);
  const calls = [];
  app._window.console.error = () => {};
  app._window.fetch = async (url) => {
    calls.push(String(url));
    const target = String(url);
    if (target.includes('/api/telemetry/forces')) {
      return { ok: false, status: 500, json: async () => ({ detail: 'boom' }) };
    }
    if (target.includes('/api/telemetry/mesh')) {
      return {
        ok: true,
        json: async () => ({
          has_data: true, ok: true, stats: { cells: 7 }, layers: {}, issues: [],
        }),
      };
    }
    return { ok: true, json: async () => ({ has_data: false }) };
  };
  await app.pollTelemetry();
  assert.ok(calls.some((u) => u.includes('/api/telemetry/mesh')));
  assert.equal(
    app._window.document.getElementById('mesh-cells').textContent,
    (7).toLocaleString(),
  );
});

// ------------------------------------------------- Studio surface-integrity panel

const SURFACE_BODY = `
  <span id="surface-quality-badge"></span>
  <span id="surface-triangles"></span>
  <span id="surface-closed"></span>
  <span id="surface-illegal"></span>
  <span id="surface-self"></span>
  <span id="surface-parts"></span>
  <table><tbody id="surface-region-tbody"></tbody></table>
  <p id="surface-quality-note"></p>
`;

test('renderSurfaceQuality shows a Good badge for a clean surface', async () => {
  const app = await makeApp(SURFACE_BODY);
  app.renderSurfaceQuality({
    ok: true,
    verdict: 'good',
    verdict_label: 'Good',
    has_symmetry: false,
    closed: true,
    stats: {
      triangles: 21000,
      illegal_triangles: 0,
      self_intersection_checked: true,
      self_intersecting: false,
      unconnected_parts: 1,
      regions: { body: 21000 },
    },
    issues: [],
    warnings: [],
    note: 'surface integrity OK',
  });
  const doc = app._window.document;
  assert.equal(doc.getElementById('surface-triangles').textContent, (21000).toLocaleString());
  assert.equal(doc.getElementById('surface-closed').textContent, 'closed');
  assert.equal(doc.getElementById('surface-illegal').textContent, '0');
  assert.equal(doc.getElementById('surface-self').textContent, 'no');
  assert.equal(doc.getElementById('surface-parts').textContent, '1');
  const badge = doc.getElementById('surface-quality-badge');
  assert.ok(badge.className.includes('mesh-quality-badge-ok'));
  assert.equal(badge.textContent, 'Good');
  assert.ok(doc.getElementById('surface-region-tbody').innerHTML.includes('body'));
  assert.ok(doc.getElementById('surface-quality-note').textContent.includes('OK'));
});

test('renderSurfaceQuality flags a bad surface and escapes the region name', async () => {
  const app = await makeApp(SURFACE_BODY);
  app.renderSurfaceQuality({
    ok: false,
    verdict: 'bad',
    verdict_label: 'Bad',
    has_symmetry: false,
    closed: false,
    stats: {
      triangles: 10,
      illegal_triangles: 2,
      self_intersection_checked: false,
      unconnected_parts: 1,
      regions: { '<img src=x onerror=alert(1)>': 10 },
    },
    issues: ['3 illegal (degenerate/duplicate) triangle(s)'],
    warnings: [],
    note: '[Bad] 1 surface defect(s): x',
  });
  const doc = app._window.document;
  const badge = doc.getElementById('surface-quality-badge');
  assert.ok(badge.className.includes('mesh-quality-badge-bad'));
  assert.ok(badge.textContent.includes('Bad'));
  assert.ok(badge.textContent.includes('1 concern'));
  assert.equal(doc.getElementById('surface-closed').textContent, 'open');
  assert.equal(doc.getElementById('surface-self').textContent, '--');
  assert.ok(!doc.getElementById('surface-region-tbody').innerHTML.includes('<img'));
});

test('renderSurfaceQuality labels a symmetry half model open surface', async () => {
  const app = await makeApp(SURFACE_BODY);
  app.renderSurfaceQuality({
    ok: true, verdict: 'good', verdict_label: 'Good', has_symmetry: true, closed: false,
    stats: {}, issues: [], warnings: [], note: 'surface integrity OK',
  });
  assert.equal(
    app._window.document.getElementById('surface-closed').textContent,
    'open (symmetry)',
  );
});

test('resetSurfaceQuality clears the panel and shows a message', async () => {
  const app = await makeApp(SURFACE_BODY);
  app.renderSurfaceQuality({
    ok: true, verdict: 'good', stats: { triangles: 5 }, regions: {},
    issues: [], warnings: [], note: 'x',
  });
  app.resetSurfaceQuality('no logs');
  const doc = app._window.document;
  assert.equal(doc.getElementById('surface-triangles').textContent, '--');
  assert.equal(doc.getElementById('surface-quality-note').textContent, 'no logs');
  assert.ok(!doc.getElementById('surface-quality-badge').className.includes('mesh-quality-badge-ok'));
});

test('pollTelemetry fetches and renders the surface-integrity endpoint', async () => {
  const app = await makeApp(`
    <select id="telemetry-case-select"><option value="case_a" selected>case_a</option></select>
    <span id="telemetry-error-banner"></span>
    <div id="telemetry-convergence-pill"><span class="pill-text"></span></div>
    ${SURFACE_BODY}
  `);
  const calls = [];
  app._window.console.error = () => {};
  app._window.fetch = async (url) => {
    calls.push(String(url));
    if (String(url).includes('/api/telemetry/surface')) {
      return {
        ok: true,
        json: async () => ({
          has_data: true, ok: true, verdict: 'good', verdict_label: 'Good', closed: true,
          stats: {
            triangles: 7, illegal_triangles: 0, self_intersection_checked: true,
            self_intersecting: false, unconnected_parts: 1,
          },
          issues: [], warnings: [], note: 'ok',
        }),
      };
    }
    return { ok: true, json: async () => ({ has_data: false }) };
  };
  await app.pollTelemetry();
  assert.ok(calls.some((u) => u.includes('/api/telemetry/surface')));
  assert.equal(
    app._window.document.getElementById('surface-triangles').textContent,
    (7).toLocaleString(),
  );
});

test('updateDomainBoxVisualization refreshes the auto-size preview from the payload', async () => {
  const app = await makeApp('<span id="cfg-layer-preview"></span><span id="cfg-auto-size-preview"></span>');
  let updated = false;
  app.viewer = { updateDomainBox() { updated = true; } };
  app.currentSTLBounds = { min: [0, 0, 0], max: [1, 1, 1] };
  app._window.fetch = async () => ({
    ok: true,
    json: async () => ({
      domain_box: { min: [-1, -1, -1], max: [2, 2, 2] },
      layer_preview: {
        first_layer_thickness: null,
        mode: 'relative',
        auto_size: {
          small_feature_m: 0.0095,
          finest_surface_cell_m: 0.004,
          surface_level: [4, 6],
          feature_percentile: 5,
          capped: false,
        },
      },
    }),
  });
  await app.updateDomainBoxVisualization(true);
  assert.equal(updated, true);
  const auto = app._window.document.getElementById('cfg-auto-size-preview').textContent;
  assert.ok(auto.includes('9.50 mm'), auto);
  assert.ok(auto.includes('level 6'), auto);
});

// ------------------------------------------- Grid independence
test('runGridStudy renders the fidelity table and verdict', async () => {
  const app = await makeApp(`
    <table><tbody id="grid-tbody"></tbody></table>
    <p id="grid-verdict"></p>
    <p id="grid-richardson"></p>
    <div id="grid-metric-badges"></div>
    <table><thead><tr><th id="grid-level-head">Level</th></tr></thead></table>
    <input id="grid-base-input">
    <select id="telemetry-case-select"><option value="wing_standard" selected>wing_standard</option></select>
  `);
  installFormStubs(app);
  app.fidelityPresets = {
    fast: { mesh: { cells_per_length: 20 } },
    fine: { mesh: { cells_per_length: 37.5 } },
  };
  app._window.fetch = async (url) => {
    assert.ok(url.includes('base=wing'), url);
    return { ok: true, json: async () => ({
      verdict: 'grid-independent',
      converged: true,
      refinement_ratio: 1.5,
      deltas: { cd_std_fine_pct: 1.33, cl_std_fine_pct: 0.71, ld_std_fine_pct: 0.35 },
      richardson: { p: 1.886, cd_extrapolated: 0.2958, cl_extrapolated: 1.385 },
      gci: { safety_factor: 1.25, cd_pct: 0.42, cl_pct: 0.31 },
      step_deltas: { fine: { cd_pct: 0.2, cl_pct: 0.1 } },
      per_metric: {
        cd: { verdict: 'independent', step_pct: 1.33, gci_pct: 0.96, monotonic: true },
        cl: { verdict: 'independent', step_pct: 0.71, gci_pct: 0.30, monotonic: true },
      },
      note: 'std->fine close',
      per_fidelity: {
        fast: { available: true, cd: 0.312, cl: 1.44, ld: 4.615, cd_pct: 0.4, cl_pct: 0.3, cells: 4000000, mesh_cells: 8000000 },
        fine: { available: true, cd: 0.297, cl: 1.39, ld: 4.680, cd_pct: 0.2, cl_pct: 0.1, cells: 20000000, mesh_cells: 41000000 },
      },
    }) };
  };
  await app.runGridStudy();
  const doc = app._window.document;
  assert.equal(doc.getElementById('grid-level-head').textContent, 'Cells / length');
  const rows = doc.getElementById('grid-tbody').innerHTML;
  assert.ok(rows.includes('fast') && rows.includes('0.31200'), rows);
  assert.ok(rows.includes('>20<'), rows);
  assert.ok(rows.includes('4.615'), rows);            // L/D column
  assert.ok(rows.includes('0.20'), rows);             // per-step ΔCd% for fine
  assert.ok(rows.includes('20,000,000'), rows);       // block cells
  assert.ok(rows.includes('41,000,000'), rows);       // realised mesh cells
  const verdict = doc.getElementById('grid-verdict').textContent;
  assert.ok(verdict.includes('grid-independent'), verdict);
  const rich = doc.getElementById('grid-richardson').textContent;
  assert.ok(rich.includes('CD∞') && rich.includes('0.2958'), rich);
  assert.ok(rich.includes('GCI(Cd) ±0.42%'), rich);
  const badges = doc.getElementById('grid-metric-badges').textContent;
  assert.ok(badges.includes('Cd: independent') && badges.includes('Cl: independent'), badges);
});

test('runGridStudy strips a refinement-study cpl suffix from the default base', async () => {
  const app = await makeApp(`
    <table><tbody id="grid-tbody"></tbody></table>
    <p id="grid-verdict"></p>
    <input id="grid-base-input">
    <select id="telemetry-case-select"><option value="wing_cpl30" selected>wing_cpl30</option></select>
  `);
  installFormStubs(app);
  let requested = null;
  app._window.fetch = async (url) => {
    requested = url;
    return { ok: true, json: async () => ({
      verdict: 'insufficient-data', converged: false, per_fidelity: {},
    }) };
  };
  await app.runGridStudy();
  assert.ok(requested.includes('base=wing'), requested);
  assert.ok(!requested.includes('wing_cpl30'), requested);
});

test('runGridStudy shows refinement mode, level header and pinned note', async () => {
  const app = await makeApp(`
    <table><tbody id="grid-tbody"></tbody></table>
    <p id="grid-verdict"></p>
    <p id="grid-richardson"></p>
    <div id="grid-metric-badges"></div>
    <p id="grid-pinned-note"></p>
    <span id="grid-mode-badge"></span>
    <table><thead><tr><th id="grid-level-head">Level</th></tr></thead></table>
    <input id="grid-base-input" value="wing">
  `);
  installFormStubs(app);
  app._window.fetch = async () => ({ ok: true, json: async () => ({
    mode: 'refinement',
    verdict: 'not-converged',
    converged: false,
    pinned_consistent: true,
    refinement_ratio: 1.4931,
    deltas: { cd_std_fine_pct: 1.554, cl_std_fine_pct: 4.868 },
    richardson: { p: 1.729, cd_extrapolated: 0.00561, cl_extrapolated: 0.05488 },
    gci: { safety_factor: 1.25, cd_pct: 1.974, cl_pct: null },
    monotonic: { cd: true, cl: true },
    per_metric: {
      cd: { verdict: 'independent', step_pct: 1.554, gci_pct: 1.974, monotonic: true },
      cl: { verdict: 'not-converged', step_pct: 4.868, gci_pct: null, monotonic: true },
    },
    per_fidelity: {
      cpl20: { available: true, cd: 0.00597, cl: 0.06359, cells: 68500 },
      cpl45: { available: true, cd: 0.00570, cl: 0.05784, cells: 758912 },
    },
  }) });
  await app.runGridStudy();
  const doc = app._window.document;
  assert.equal(doc.getElementById('grid-mode-badge').textContent, 'Refinement ladder');
  assert.equal(doc.getElementById('grid-level-head').textContent, 'Cells / length');
  const gridRows = doc.getElementById('grid-tbody').innerHTML;
  assert.ok(gridRows.includes('cpl20') && gridRows.includes('>20<'), gridRows);
  assert.ok(doc.getElementById('grid-pinned-note').textContent.includes('pinned and consistent'));
  assert.ok(doc.getElementById('grid-richardson').textContent.includes('GCI(Cd) ±1.974%'));
  const badges = doc.getElementById('grid-metric-badges').textContent;
  assert.ok(badges.includes('Cd: independent'), badges);
  assert.ok(badges.includes('Cl: not-converged'), badges);
});

test('runGridStudy flags a non-uniform refinement ladder', async () => {
  const app = await makeApp(`
    <table><tbody id="grid-tbody"></tbody></table>
    <p id="grid-verdict"></p>
    <p id="grid-richardson"></p>
    <div id="grid-metric-badges"></div>
    <input id="grid-base-input" value="u">
  `);
  installFormStubs(app);
  app._window.fetch = async () => ({ ok: true, json: async () => ({
    mode: 'refinement',
    verdict: 'grid-independent',
    converged: true,
    refinement_uniform: false,
    refinement_ratio: 1.58,
    richardson: { p: 1.9, cd_extrapolated: 0.299, cl_extrapolated: 1.38 },
    per_fidelity: {
      cpl20: { available: true, cd: 0.31, cl: 1.44, cells: 8000 },
      cpl50: { available: true, cd: 0.29, cl: 1.39, cells: 125000 },
    },
  }) });
  await app.runGridStudy();
  const rich = app._window.document.getElementById('grid-richardson').textContent;
  assert.ok(rich.includes('non-uniform'), rich);
});

test('runGridStudy flags a partial refinement ladder', async () => {
  const app = await makeApp(`
    <table><tbody id="grid-tbody"></tbody></table>
    <p id="grid-verdict"></p>
    <p id="grid-pinned-note"></p>
    <span id="grid-mode-badge"></span>
    <input id="grid-base-input" value="wing">
  `);
  installFormStubs(app);
  app._window.fetch = async () => ({ ok: true, json: async () => ({
    mode: 'refinement',
    verdict: 'insufficient-data',
    converged: false,
    pinned_consistent: false,
    per_fidelity: {
      cpl20: { available: true, cd: 0.312, cl: 1.44, cells: 4000000 },
      cpl30: { available: false, note: 'no force/coefficient data' },
      cpl45: { available: true, cd: 0.297, cl: 1.39, cells: 20000000 },
    },
  }) });
  await app.runGridStudy();
  const doc = app._window.document;
  const verdict = doc.getElementById('grid-verdict').textContent;
  assert.ok(verdict.includes('2/3 levels have solver output'), verdict);
  assert.ok(doc.getElementById('grid-tbody').innerHTML.includes('no force/coefficient data'));
  assert.ok(doc.getElementById('grid-pinned-note').textContent.includes('not strictly valid'));
});

test('switching case clears a stale Grid Independence verdict', async () => {
  const app = await makeApp(`
    <table><tbody id="grid-tbody"><tr><td>stale</td></tr></tbody></table>
    <p id="grid-verdict">Verdict: grid-independent</p>
    <p id="grid-richardson">Richardson: p 1.8</p>
    <div id="grid-metric-badges">Cd: independent</div>
    <p id="grid-pinned-note">settings pinned</p>
    <span id="grid-mode-badge">Refinement ladder</span>
    <th id="grid-level-head">Cells / length</th>
  `);
  app.clearTelemetryView('other');
  const doc = app._window.document;
  assert.equal(doc.getElementById('grid-verdict').textContent, '');
  assert.equal(doc.getElementById('grid-richardson').textContent, '');
  assert.equal(doc.getElementById('grid-metric-badges').innerHTML, '');
  assert.equal(doc.getElementById('grid-pinned-note').textContent, '');
  assert.equal(doc.getElementById('grid-mode-badge').style.display, 'none');
  assert.ok(doc.getElementById('grid-tbody').innerHTML.includes('Run a study'));
});

// ------------------------------------------- Run mode / grid study
test('setRunMode toggles the grid-study settings and hint', async () => {
  const app = await makeApp(`
    <div id="fidelity-cards-group">
      <label class="fidelity-card" data-fidelity="fast"><input type="radio" name="cfg-fidelity" value="fast"></label>
      <label class="fidelity-card selected" data-fidelity="standard"><input type="radio" name="cfg-fidelity" value="standard" checked></label>
      <label class="fidelity-card" data-fidelity="fine"><input type="radio" name="cfg-fidelity" value="fine"></label>
      <label class="fidelity-card" data-mode="grid"><input type="radio" name="cfg-fidelity" value="grid"></label>
    </div>
    <div id="grid-study-settings" style="display:none;"></div>
    <span id="cfg-run-mode-hint"></span>
    <input id="cfg-study-levels" value="20, 30, 45">
    <span id="cfg-study-preview"></span>
  `);
  installFormStubs(app);
  app.activeConfig = { case_name: 'wing' };
  app.setRunMode('grid');
  assert.equal(app._window.document.getElementById('grid-study-settings').style.display, 'block');
  assert.ok(app._window.document.getElementById('cfg-run-mode-hint').textContent.includes('Grid study'));
  assert.ok(app._window.document.getElementById('cfg-study-preview').textContent.includes('wing_cpl20'));
  const grid = app._window.document.querySelector('.fidelity-card[data-mode="grid"]');
  assert.ok(grid.classList.contains('selected'));
  assert.ok(!app._window.document.querySelector('.fidelity-card[data-fidelity="standard"]').classList.contains('selected'));
  app.setRunMode('normal');
  assert.equal(app._window.document.getElementById('grid-study-settings').style.display, 'none');
  assert.ok(app._window.document.querySelector('.fidelity-card[data-fidelity="standard"]').classList.contains('selected'));
});

test('grid mode uses the study Base Preset for the pinned fidelity', async () => {
  const app = await makeApp(`
    <div id="fidelity-cards-group">
      <label class="fidelity-card selected" data-fidelity="standard"><input type="radio" name="cfg-fidelity" value="standard" checked></label>
      <label class="fidelity-card" data-mode="grid"><input type="radio" name="cfg-fidelity" value="grid"></label>
    </div>
    <div id="grid-study-settings" style="display:none;">
      <select id="cfg-study-base-preset"><option value="fast">f</option><option value="standard" selected>s</option><option value="fine">x</option></select>
    </div>
    <span id="cfg-run-mode-hint"></span>
    <input id="cfg-study-levels" value="20, 30, 45">
    <span id="cfg-study-preview"></span>
  `);
  installFormStubs(app);
  app.activeConfig = { case_name: 'wing', fidelity: 'standard' };
  app.setRunMode('grid');
  app._window.document.getElementById('cfg-study-base-preset').value = 'fine';
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.fidelity, 'fine');
  app.setRunMode('normal');
  assert.ok(app._window.document.querySelector('.fidelity-card[data-fidelity="standard"]').classList.contains('selected'));
});

test('Launch on Cluster delegates to the grid study in grid mode', async () => {
  const app = await makeApp(`
    <div id="fidelity-cards-group">
      <label class="fidelity-card selected" data-fidelity="standard"></label>
      <label class="fidelity-card" data-mode="grid"></label>
    </div>
    <div id="grid-study-settings"></div>
    <span id="cfg-run-mode-hint"></span>
    <input id="cfg-study-levels" value="20, 30, 45">
    <span id="cfg-study-preview"></span>
    <span id="grid-study-result"></span>
  `);
  installFormStubs(app);
  app.activeConfig = { case_name: 'wing', fidelity: 'standard' };
  app.runMode = 'grid';
  let calledWith = null;
  app.generateRefinementStudy = (submit) => { calledWith = submit; };
  await app.saveCurrentConfig(true);
  assert.equal(calledWith, true);
  await app.generateCaseLocally();
  assert.equal(calledWith, false);
});

test('footer action buttons relabel for grid mode', async () => {
  const app = await makeApp(`
    <div id="fidelity-cards-group">
      <label class="fidelity-card selected" data-fidelity="standard"></label>
      <label class="fidelity-card" data-mode="grid"></label>
    </div>
    <div id="grid-study-settings"></div>
    <span id="cfg-run-mode-hint"></span>
    <input id="cfg-study-levels" value="20, 30, 45">
    <span id="cfg-study-preview"></span>
    <button id="btn-generate-local">Generate Locally</button>
    <button id="btn-submit-case">Launch Simulation on Cluster</button>
  `);
  installFormStubs(app);
  app.activeConfig = { case_name: 'wing' };
  app.setRunMode('grid');
  assert.equal(app._window.document.getElementById('btn-generate-local').textContent, 'Generate grid study (3 cases)');
  assert.equal(app._window.document.getElementById('btn-submit-case').textContent, 'Launch grid study (3 jobs)');
  app.setRunMode('normal');
  assert.equal(app._window.document.getElementById('btn-generate-local').textContent, 'Generate locally');
  assert.equal(app._window.document.getElementById('btn-submit-case').textContent, 'Launch simulation on cluster');
});

test('study preview follows the live case-name field', async () => {
  const app = await makeApp(`
    <input id="cfg-case-name" value="wing">
    <input id="cfg-study-levels" value="20, 30, 45">
    <span id="cfg-study-preview"></span>
  `);
  installFormStubs(app);
  app.activeConfig = { case_name: 'stale_name' };
  app.renderStudyPreview();
  assert.ok(app._window.document.getElementById('cfg-study-preview').textContent.includes('wing_cpl20'));
  app._window.document.getElementById('cfg-case-name').value = 'front_wing';
  app.renderStudyPreview();
  assert.ok(app._window.document.getElementById('cfg-study-preview').textContent.includes('front_wing_cpl45'));
  assert.ok(!app._window.document.getElementById('cfg-study-preview').textContent.includes('stale_name'));
});

test('changing the study base preset clears shadowing layer/solver overrides', async () => {
  const app = await makeApp(`
    <input id="cfg-case-name" value="wing">
    <div id="fidelity-cards-group"><label class="fidelity-card selected" data-fidelity="standard"></label></div>
    <select id="cfg-study-base-preset"><option value="fast">f</option><option value="standard" selected>s</option><option value="fine">x</option></select>
    <input id="cfg-override-solver-endtime" value="1500">
    <input id="cfg-override-layer-nlayers" value="8">
    <input id="cfg-override-layer-yplus" value="30">
    <input id="cfg-override-layer-expansion" value="1.15">
  ` + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = { case_name: 'wing', fidelity: 'standard', overrides: {} };
  app.runMode = 'grid';
  app.bindConfigFormInputs();
  const el = app._window.document.getElementById('cfg-study-base-preset');
  el.value = 'fast';
  el.dispatchEvent(new app._window.Event('change'));
  assert.equal(app._window.document.getElementById('cfg-override-solver-endtime').value, '');
  assert.equal(app._window.document.getElementById('cfg-override-layer-nlayers').value, '');
  assert.equal(app._window.document.getElementById('cfg-override-layer-yplus').value, '');
  assert.equal(app._window.document.getElementById('cfg-override-layer-expansion').value, '');
});

test('override placeholders follow the study base preset in grid mode', async () => {
  const app = await makeApp(`
    <div id="fidelity-cards-group"><label class="fidelity-card selected" data-fidelity="standard"></label></div>
    <select id="cfg-study-base-preset"><option value="fast">f</option><option value="standard" selected>s</option><option value="fine">x</option></select>
    <select id="cfg-domain-box"><option value="auto" selected>auto</option><option value="custom">custom</option></select>
    <input id="cfg-slurm-time">
    <input id="cfg-slurm-mem">
    <input id="cfg-override-solver-endtime">
    <input id="cfg-override-layer-nlayers">
    <input id="cfg-override-layer-yplus">
  ` + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = { case_name: 'wing', fidelity: 'standard' };
  app.fidelityPresets = null;
  app.runMode = 'grid';
  app.updateOverridePlaceholders('standard');
  assert.ok(app._window.document.getElementById('cfg-override-solver-endtime').placeholder.includes('2500'));
  assert.equal(
    app._window.document.querySelector('#cfg-domain-box option[value="auto"]').textContent,
    'Auto: 4L upstream, 8L downstream, 4H above, 4W to the side',
  );
  app._window.document.getElementById('cfg-study-base-preset').value = 'fast';
  app.updateOverridePlaceholders('standard');
  assert.ok(app._window.document.getElementById('cfg-override-solver-endtime').placeholder.includes('1600'));
  assert.ok(app._window.document.getElementById('cfg-override-layer-nlayers').placeholder.includes('8'));
  assert.ok(app._window.document.getElementById('cfg-override-layer-yplus').placeholder.includes('30'));
  assert.equal(
    app._window.document.querySelector('#cfg-domain-box option[value="auto"]').textContent,
    'Auto: 4L upstream, 8L downstream, 4H above, 4W to the side',
  );
  app._window.document.getElementById('cfg-study-base-preset').value = 'fine';
  app.updateOverridePlaceholders('standard');
  assert.equal(
    app._window.document.querySelector('#cfg-domain-box option[value="auto"]').textContent,
    'Auto: 4L upstream, 8L downstream, 4H above, 4W to the side',
  );
  assert.equal(app._window.document.getElementById('cfg-slurm-time').placeholder, 'Auto / preset (14:00:00)');
  assert.equal(app._window.document.getElementById('cfg-slurm-mem').placeholder, 'Auto / preset (4G)');
});

test('grid study warns when variant case names already exist and cancels', async () => {
  const app = await makeApp(`
    <input id="cfg-case-name" value="wing">
    <div id="fidelity-cards-group"><label class="fidelity-card selected" data-fidelity="standard"></label></div>
    <select id="cfg-study-base-preset"><option value="standard" selected>s</option></select>
    <input id="cfg-study-levels" value="20, 30, 45">
    <select id="cfg-study-corefine"><option value="off" selected>off</option></select>
  ` + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = { case_name: 'wing', fidelity: 'standard' };
  app.runMode = 'grid';
  app.clusterConnected = false;
  app.buildConfigFromVisualForm = () => { app.activeConfig.case_name = 'wing'; };
  // cpl30 exists already
  app.checkCaseNameExists = async (n) => ({ exists: n === 'wing_cpl30', is_running: false });
  const seen = [];
  app.showConfirmDialog = async (opts) => { seen.push(opts.title); return { action: 'cancel' }; };
  let posted = false;
  app.fetchWithTimeout = async () => { posted = true; return { ok: true, json: async () => ({}) }; };
  app.showToast = () => {};
  await app.generateRefinementStudy(false);
  assert.ok(seen.some((t2) => t2.includes('Study cases already exist')));
  assert.equal(posted, false, 'must not POST when the user cancels');
});

test('grid study proceeds when names are free', async () => {
  const app = await makeApp(`
    <input id="cfg-case-name" value="wing">
    <div id="fidelity-cards-group"><label class="fidelity-card selected" data-fidelity="standard"></label></div>
    <select id="cfg-study-base-preset"><option value="standard" selected>s</option></select>
    <input id="cfg-study-levels" value="20, 30, 45">
    <select id="cfg-study-corefine"><option value="off" selected>off</option></select>
  ` + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = { case_name: 'wing', fidelity: 'standard' };
  app.runMode = 'grid';
  app.buildConfigFromVisualForm = () => { app.activeConfig.case_name = 'wing'; };
  app.checkCaseNameExists = async () => ({ exists: false, is_running: false });
  let confirmCount = 0;
  app.showConfirmDialog = async () => { confirmCount += 1; return { action: 'confirm' }; };
  let posted = false;
  app.fetchWithTimeout = async () => { posted = true; return { ok: true, json: async () => ({ variants: [] }) }; };
  app.loadCasesArchive = () => {};
  app.showToast = () => {};
  await app.generateRefinementStudy(false);
  assert.equal(confirmCount, 1, 'only the study confirm dialog is shown');
  assert.equal(posted, true);
});

test('submitting a grid study refreshes the SLURM queue', async () => {
  const app = await makeApp(`
    <input id="cfg-case-name" value="wing">
    <div id="fidelity-cards-group"><label class="fidelity-card selected" data-fidelity="standard"></label></div>
    <select id="cfg-study-base-preset"><option value="standard" selected>s</option></select>
    <input id="cfg-study-levels" value="20, 30, 45">
    <select id="cfg-study-corefine"><option value="off" selected>off</option></select>
  ` + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = { case_name: 'wing', fidelity: 'standard' };
  app.runMode = 'grid';
  app.clusterConnected = true;
  app.buildConfigFromVisualForm = () => { app.activeConfig.case_name = 'wing'; };
  app.checkCaseNameExists = async () => ({ exists: false, is_running: false });
  app.showConfirmDialog = async () => ({ action: 'confirm' });
  app.loadCasesArchive = () => {};
  app.showToast = () => {};
  const registered = [];
  app.addTelemetryCase = (n) => registered.push(n);
  let queueRefreshed = 0;
  app.refreshQueue = () => { queueRefreshed += 1; };
  app.fetchWithTimeout = async () => ({
    ok: true,
    json: async () => ({
      base: 'wing',
      variants: ['wing_cpl20', 'wing_cpl30', 'wing_cpl45'].map((n) => ({
        case_name: n, ok: true, result: { cluster_actions: { slurm_submit: { job_id: '1' } } },
      })),
    }),
  });
  await app.generateRefinementStudy(true);
  assert.equal(queueRefreshed, 1, 'queue must be refreshed after a study submit');
  assert.deepEqual(registered, ['wing_cpl20', 'wing_cpl30', 'wing_cpl45']);
});

test('form sync keeps the grid study card selected in grid mode', async () => {
  const app = await makeApp(`
    <div id="custom-domain-container" style="display:none"></div>
    <div id="group-ground-relative" style="display:none"></div>
    <div id="group-ground-absolute" style="display:none"></div>
    <div id="fidelity-cards-group">
      <label class="fidelity-card" data-fidelity="fast"><input type="radio" name="cfg-fidelity" value="fast"></label>
      <label class="fidelity-card selected" data-fidelity="standard"><input type="radio" name="cfg-fidelity" value="standard" checked></label>
      <label class="fidelity-card" data-fidelity="fine"><input type="radio" name="cfg-fidelity" value="fine"></label>
      <label class="fidelity-card" data-mode="grid"><input type="radio" name="cfg-fidelity" value="grid"></label>
    </div>
  ` + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.runMode = 'grid';
  app.updateVisualFormFromConfig({ case_name: 'wing', fidelity: 'standard' });
  const doc = app._window.document;
  const grid = doc.querySelector('.fidelity-card[data-mode="grid"]');
  const std = doc.querySelector('.fidelity-card[data-fidelity="standard"]');
  assert.ok(grid.classList.contains('selected'), 'grid card stays selected');
  assert.ok(!std.classList.contains('selected'), 'fidelity card must not steal the highlight');
  app.runMode = 'normal';
  app.updateVisualFormFromConfig({ case_name: 'wing', fidelity: 'standard' });
  assert.ok(doc.querySelector('.fidelity-card[data-fidelity="standard"]').classList.contains('selected'));
  assert.ok(!grid.classList.contains('selected'));
});

// ---------------------------------------------- First-layer coverage metric

const MESH_PANEL_BODY = `
  <span id="mesh-cells"></span><span id="mesh-nonortho"></span>
  <span id="mesh-skewness"></span><span id="mesh-aspect"></span>
  <span id="mesh-quality-badge"></span>
  <table><tbody id="mesh-metrics-tbody"></tbody></table>
  <table><tbody id="mesh-layer-tbody"></tbody></table>
  <table><tbody id="mesh-patch-tbody"></tbody></table>
  <table><tbody id="mesh-celltype-tbody"></tbody></table>
  <div id="mesh-quality-note-yplus"></div>
  <div id="mesh-quality-note"></div>
`;

test('renderMeshQuality reports the first-layer coverage note', async () => {
  const app = await makeApp(MESH_PANEL_BODY);
  app.renderMeshQuality({
    stats: { cells: 100 },
    layers: {},
    y_plus: { available: false },
    first_layer: { available: true, body: { faces: 878693, coverage: 0.58 } },
    note: 'mesh quality OK',
  });
  const note = app._window.document.getElementById('mesh-quality-note-yplus').textContent;
  assert.ok(note.includes('First layer: 58%'), note);
  assert.ok(note.includes('wetted faces'), note);
});

test('renderMeshQuality omits the first-layer note when unavailable', async () => {
  const app = await makeApp(MESH_PANEL_BODY);
  app.renderMeshQuality({
    stats: { cells: 100 },
    layers: {},
    y_plus: { available: false },
    first_layer: { available: false, note: 'no snappy layer field preserved' },
    note: 'mesh quality OK',
  });
  const note = app._window.document.getElementById('mesh-quality-note-yplus').textContent;
  assert.ok(!note.includes('First layer'), note);
});

test('renderMeshQuality explains layer coverage skipped for a large cluster case', async () => {
  const app = await makeApp(MESH_PANEL_BODY);
  app.renderMeshQuality({
    stats: { cells: 100 },
    layers: {},
    y_plus: { available: false },
    first_layer: {
      available: false,
      remote_bytes: 147849216,
      note: 'first-layer coverage not fetched: the layer fields on the cluster are 141 MB',
    },
    note: 'mesh quality OK',
  });
  const note = app._window.document.getElementById('mesh-quality-note-yplus').textContent;
  assert.ok(note.includes('First layer: first-layer coverage not fetched'), note);
  assert.ok(note.includes('141 MB'), note);
});

test('renderMeshQuality surfaces per-patch first-layer coverage and thickness', async () => {
  const app = await makeApp(MESH_PANEL_BODY);
  app.renderMeshQuality({
    stats: { cells: 100 },
    target_layers: 8,
    layers: { body: { layers: 4, coverage: 0.5, thickness_fraction: 0.33, overall_thickness: 0.0063 } },
    y_plus: { available: false },
    first_layer: {
      available: true,
      body: { faces: 1000, coverage: 0.58, histogram: { 0: 420, 8: 580 } },
      patches: { body: { faces: 1000, coverage: 0.58 } },
    },
    note: 'mesh quality OK',
  });
  const html = app._window.document.getElementById('mesh-layer-tbody').innerHTML;
  assert.ok(html.includes('58%'), html);
  assert.ok(html.includes('6.3mm'), html);
  const note = app._window.document.getElementById('mesh-quality-note-yplus').textContent;
  assert.ok(note.includes('hist 0:42% 8:58%'), note);
});

// ---------------------------------------------- Solver per-equation diagnostics

test('renderSolverHealth renders the per-equation table', async () => {
  const app = await makeApp('<table><tbody id="solver-equations-tbody"></tbody></table>');
  app.renderSolverHealth({
    latest_continuity_global: 1e-5,
    latest_linear_iters: 13,
    equations: {
      Ux: { final: 1e-5, iters: 2, converged: true, solver: 'DILUPBiCGStab' },
      p: { final: 1e-4, iters: 5, converged: false, solver: 'GAMG' },
    },
  });
  const html = app._window.document.getElementById('solver-equations-tbody').innerHTML;
  assert.ok(html.includes('DILUPBiCGStab'), html);
  assert.ok(html.includes('GAMG'), html);
  assert.ok(html.includes('1.00e-4'), html);
  assert.ok(html.includes('OK'), html);
  assert.ok(html.includes('CAUTION'), html);
});

test('renderSolverHealth shows an empty state without equations', async () => {
  const app = await makeApp('<table><tbody id="solver-equations-tbody"></tbody></table>');
  app.renderSolverHealth({ latest_continuity_global: null, latest_linear_iters: null });
  const html = app._window.document.getElementById('solver-equations-tbody').innerHTML;
  assert.ok(html.includes('No per-equation data'), html);
});

// ---------------------------------------------- Surface quantitative stats

test('renderSurfaceQuality shows the quantitative stats line', async () => {
  const app = await makeApp('<div id="surface-stats-note"></div>');
  app.renderSurfaceQuality({
    stats: {
      triangles: 100, vertices: 50,
      min_quality: 0.35, max_quality: 1.0,
      min_edge: 0.0012, max_edge: 0.045,
    },
    closed: true,
    note: 'surface integrity OK',
  });
  const text = app._window.document.getElementById('surface-stats-note').textContent;
  assert.ok(text.includes('vertices 50'), text);
  assert.ok(text.includes('triangle quality 0.350–1.000'), text);
  assert.ok(text.includes('edges 1.20–45.0 mm'), text);
});

// ---------------------------------------------- Component history chart

test('the residual chart names the turbulence line after the variable solved', async () => {
  const dom = createDom('<canvas id="chart-residuals"></canvas>');
  const window = await loadAppScripts(dom);
  window.Chart = function Chart(ctx, config) {
    return { data: config.data, update() {}, resize() {}, destroy() {} };
  };
  const charts = new window.TelemetryCharts();
  const lines = () => Object.fromEntries(charts.residualsChart.data.datasets.map((d) => [d.label, d.data]));
  charts.updateResiduals([1, 2], { k: [1, 2], epsilon: [3, 4] });
  assert.deepEqual(lines().epsilon, [3, 4]);
  assert.ok(!('omega' in lines()));
  charts.updateResiduals([1], { k: [1], omega: [5] });
  assert.deepEqual(lines().omega, [5], 'the next case is named by its own variable');
});

test('updateComponentHistory maps force and moment series onto datasets', async () => {
  const dom = createDom('<canvas id="chart-component-history"></canvas>');
  const window = await loadAppScripts(dom);
  window.Chart = function Chart(ctx, config) {
    return { data: config.data, update() {}, resize() {}, destroy() {} };
  };
  const charts = new window.TelemetryCharts();
  charts.updateComponentHistory(
    { iterations: [1, 2], series: { pressure_x: [1, 2] } },
    { iterations: [1, 2], series: { pressure_x: [5, 6], viscous_x: [7, 8] } },
  );
  const chart = charts.componentHistoryChart;
  assert.deepEqual(chart.data.labels, [1, 2]);
  const byLabel = Object.fromEntries(chart.data.datasets.map((d) => [d.label, d.data]));
  assert.deepEqual(byLabel['F pressure x'], [1, 2]);
  assert.deepEqual(byLabel['M pressure x'], [5, 6]);
  assert.deepEqual(byLabel['M viscous x'], [7, 8]);
  // Not provided: left empty (cross-realm array, compare by length).
  assert.equal(byLabel['F pressure y'].length, 0);
});

// ---------------------------------------------- New robustness form controls

test('Studio form round-trips flow.ground_mode, solver.reconstruct, mesh_params.auto_gap, and standard 2500 placeholder', async () => {
  const app = await makeApp(`
    <div id="custom-domain-container" style="display:none"></div>
    <div id="group-ground-relative" style="display:none"></div>
    <div id="group-ground-absolute" style="display:none"></div>
  ` + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  const doc = app._window.document;

  // Placeholder fallback reflects standard 2500 iterations
  app.updateOverridePlaceholders('standard');
  assert.equal(doc.getElementById('cfg-override-solver-endtime').placeholder, 'Auto / preset (2500)');

  // Populate from form -> activeConfig
  doc.getElementById('cfg-flow-ground-mode').value = 'fixed';
  doc.getElementById('cfg-override-solver-reconstruct').value = 'none';
  doc.getElementById('cfg-override-autogap').value = 'on';
  app.buildConfigFromVisualForm();

  assert.equal(app.activeConfig.flow.ground_mode, 'fixed');
  assert.equal(app.activeConfig.flow.ground, undefined);
  assert.equal(app.activeConfig.overrides.solver.reconstruct, 'none');
  assert.equal(app.activeConfig.overrides.mesh_params.auto_gap, true);

  // Returning to 'moving' / 'auto' updates flow.ground_mode and removes optional overrides cleanly
  doc.getElementById('cfg-flow-ground-mode').value = 'moving';
  doc.getElementById('cfg-override-solver-reconstruct').value = 'auto';
  doc.getElementById('cfg-override-autogap').value = 'auto';
  app.buildConfigFromVisualForm();

  assert.equal(app.activeConfig.flow.ground_mode, 'moving');
  assert.equal(app.activeConfig.flow.ground, undefined);
  assert.equal(app.activeConfig.overrides?.solver?.reconstruct, undefined);
  assert.equal(app.activeConfig.overrides?.mesh_params?.auto_gap, undefined);

  // Loading a legacy config with flow.ground: false maps cleanly into 'slip' and strips flow.ground on save
  app.activeConfig = { flow: { velocity: 16.67, direction: '-z', ground: false } };
  app.updateVisualFormFromConfig(app.activeConfig);
  assert.equal(doc.getElementById('cfg-flow-ground-mode').value, 'slip');
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.flow.ground_mode, 'slip');
  assert.equal(app.activeConfig.flow.ground, undefined);
});

test('Studio form round-trips slurm.exclude and overrides.monitor controls', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  const doc = app._window.document;

  doc.getElementById('cfg-slurm-exclude').value = 'cpu-dx360m4-[01-02]';
  doc.getElementById('cfg-slurm-nodelist').value = ' cpu-sr850-01 ';
  doc.getElementById('cfg-override-monitor-threshold').value = '0.25';
  doc.getElementById('cfg-override-monitor-window').value = '250';
  doc.getElementById('cfg-override-monitor-miniters').value = '500';
  doc.getElementById('cfg-override-monitor-faildiv').value = 'off';
  app.buildConfigFromVisualForm();

  assert.equal(app.activeConfig.slurm.exclude, 'cpu-dx360m4-[01-02]');
  assert.equal(app.activeConfig.slurm.nodelist, 'cpu-sr850-01');
  assert.equal(app.activeConfig.overrides.monitor.threshold, 0.25);
  assert.equal(app.activeConfig.overrides.monitor.window, 250);
  assert.equal(app.activeConfig.overrides.monitor.min_iters, 500);
  assert.equal(app.activeConfig.overrides.monitor.fail_on_divergence, false);

  // Clearing returns fields to omitted defaults cleanly
  doc.getElementById('cfg-slurm-exclude').value = '';
  doc.getElementById('cfg-slurm-nodelist').value = '';
  doc.getElementById('cfg-override-monitor-threshold').value = '';
  doc.getElementById('cfg-override-monitor-window').value = '';
  doc.getElementById('cfg-override-monitor-miniters').value = '';
  doc.getElementById('cfg-override-monitor-faildiv').value = 'auto';
  app.buildConfigFromVisualForm();

  assert.equal(app.activeConfig.slurm.exclude, undefined);
  assert.equal(app.activeConfig.slurm.nodelist, undefined);
  assert.equal(app.activeConfig.overrides?.monitor, undefined);
});

test('Studio keeps a null slurm.openfoam_module null instead of filling team modules', async () => {
  const app = await makeApp(`
    <div id="custom-domain-container" style="display:none"></div>
    <div id="group-ground-relative" style="display:none"></div>
    <div id="group-ground-absolute" style="display:none"></div>
  ` + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  const doc = app._window.document;

  app.activeConfig = { slurm: { qos: 'normal', partition: 'cpu', openfoam_module: null } };
  app.updateVisualFormFromConfig(app.activeConfig);
  assert.equal(doc.getElementById('cfg-slurm-modules').value, '');
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.slurm.openfoam_module, null);

  // A configured list still round-trips.
  app.activeConfig = { slurm: { qos: 'normal', partition: 'cpu', openfoam_module: ['GCC/12', 'OpenMPI/5'] } };
  app.updateVisualFormFromConfig(app.activeConfig);
  app.buildConfigFromVisualForm();
  assert.deepEqual([...app.activeConfig.slurm.openfoam_module], ['GCC/12', 'OpenMPI/5']);
});

// ------------------------------------------------- Trust card, trend, clipping

const TRUST_BODY = '<span id="trust-verdict"></span><ul id="trust-checks"></ul>';

test('renderTrust shows the verdict and every check with a text state', async () => {
  const app = await makeApp(TRUST_BODY);
  app.renderTrust({
    verdict: 'usable_with_warnings',
    checks: [
      { name: 'Run outcome', state: 'ok', detail: 'forces converged' },
      { name: 'Downforce average', state: 'warn', detail: 'trend +4.29 %' },
      { name: 'Mesh', state: 'na', detail: 'no checkMesh report' },
    ],
  });
  const doc = app._window.document;
  const badge = doc.getElementById('trust-verdict');
  assert.equal(badge.textContent, 'Usable, with warnings');
  assert.ok(badge.className.includes('mesh-quality-badge-warn'));
  const items = [...doc.querySelectorAll('#trust-checks li')].map((li) => li.textContent);
  assert.deepEqual(items, [
    'OKRun outcomeforces converged',
    'WARNDownforce averagetrend +4.29 %',
    'N/AMeshno checkMesh report',
  ]);
});

test('renderTrust escapes check text and maps unknown states to N/A', async () => {
  const app = await makeApp(TRUST_BODY);
  app.renderTrust({ verdict: 'not_usable', checks: [{ name: '<b>x</b>', state: 'bogus', detail: '<img>' }] });
  const list = app._window.document.getElementById('trust-checks');
  assert.equal(list.querySelector('b'), null);
  assert.equal(list.querySelector('img'), null);
  assert.ok(list.textContent.startsWith('N/A'));
  assert.equal(app._window.document.getElementById('trust-verdict').textContent, 'Not usable');
});

test('formatTrend marks a drift of 2 % or more and shows the spread', async () => {
  const app = await makeApp();
  assert.equal(
    app.formatTrend({ available: true, drift_pct: -3.46, span: 1000, level: 'warn', direction: 'falling', spread_pct: 5.36 }),
    'drifting −3.46%/1000 it · spread ±5.36%',
  );
  assert.equal(
    app.formatTrend({ available: true, drift_pct: 0.2, span: 300, level: 'ok', direction: 'steady', spread_pct: 0.1 }),
    'steady +0.20%/300 it · spread ±0.10%',
  );
  assert.equal(app.formatTrend({ available: false, note: 'needs at least 400 iterations (12 so far)' }),
    'Trend: needs at least 400 iterations (12 so far)');
  assert.equal(app.formatTrend(undefined), '');
});

test('formatBounding distinguishes persistent, start-up only and none', async () => {
  const app = await makeApp();
  assert.equal(app.formatBounding({ available: true, persistent: true, recent_iterations_with_bounding: 71, recent_window: 100 }),
    '71/100 recent it');
  assert.equal(app.formatBounding({ available: true, persistent: false, last_iteration: 44 }), 'start-up only (≤ 44)');
  assert.equal(app.formatBounding({ available: true, persistent: false, last_iteration: null, partial: true, log_first_iteration: 300 }),
    'none since 300');
  assert.equal(app.formatBounding({ available: false }), '--');
});

test('renderSolverHealth fills the clipping stat', async () => {
  const app = await makeApp('<span id="solver-clipping"></span>');
  app.renderSolverHealth({
    latest_continuity_global: 1e-6,
    bounding: { available: true, persistent: true, recent_iterations_with_bounding: 100, recent_window: 100 },
  });
  assert.equal(app._window.document.getElementById('solver-clipping').textContent, '100/100 recent it');
});

test('runStatusDisplay does not call a finished, unconverged run "Solving"', async () => {
  const app = await makeApp();
  const finished = app.runStatusDisplay({ run_status: 'completed', latest_iteration: 2500 });
  assert.equal(finished.status, 'Finished — not converged');
  assert.equal(finished.pill, 'Finished, not converged (iteration 2500)');
  assert.equal(finished.pillClass, 'stopped');
  assert.equal(app.runStatusDisplay({ run_status: 'diverged', latest_iteration: 812 }).pill, 'Diverged (iteration 812)');
  assert.equal(app.runStatusDisplay({ run_status: 'converged', monitor_threshold: 1 }).pill, 'Converged (±1%)');
  assert.equal(app.runStatusDisplay({ run_status: 'incomplete', latest_iteration: 40 }).status, 'Solving');
  // Older server without run_status: fall back to the converged flag.
  assert.equal(app.runStatusDisplay({ converged: true }).status, 'Converged');
});

// ---------------------------------------------------------------- Header

const CONN_BODY = `
  <button id="btn-open-ssh-modal" class="conn-control">
    <span class="status-dot disconnected"></span><span class="status-text">Disconnected</span>
    <span class="conn-action">Connect</span>
  </button>`;

test('cluster control says the state in words and hides Connect once connected', async () => {
  const app = await makeApp(CONN_BODY);
  const btn = app._window.document.getElementById('btn-open-ssh-modal');
  app.updateClusterStatusBadge(true, 'user1', 'chula.example.ac.th');
  assert.equal(btn.querySelector('.status-text').textContent, 'Connected to chula');
  assert.ok(btn.classList.contains('is-connected'));
  assert.ok(btn.querySelector('.status-dot').classList.contains('connected'));
  assert.ok(btn.title.includes('user1@chula.example.ac.th'));
  app.updateClusterStatusBadge(false);
  assert.equal(btn.querySelector('.status-text').textContent, 'Disconnected');
  assert.ok(!btn.classList.contains('is-connected'));
});

test('switching tabs moves aria-selected with the active tab', async () => {
  const app = await makeApp(`
    <nav role="tablist">
      <button class="nav-tab active" data-tab="a-tab" role="tab" aria-selected="true">A</button>
      <button class="nav-tab" data-tab="b-tab" role="tab" aria-selected="false">B</button>
    </nav>
    <section class="tab-pane active" id="a-tab"></section><section class="tab-pane" id="b-tab"></section>`);
  const doc = app._window.document;
  app.bindNavigation();
  const [a, b] = doc.querySelectorAll('.nav-tab');
  b.click();
  assert.equal(b.getAttribute('aria-selected'), 'true');
  assert.equal(a.getAttribute('aria-selected'), 'false');
  assert.ok(doc.getElementById('b-tab').classList.contains('active'));
});

// --------------------------------------------- Telemetry geometry comes from the case folder

test('2D telemetry loads STLs from the case and names the folders when none are found', async () => {
  const app = await makeApp(`
    <div id="telemetry-2d-empty" style="display:none"><div id="telemetry-2d-empty-desc"></div></div>
  `);
  const urls = [];
  app._window.fetch = async (url) => { urls.push(url); return { ok: false }; };
  app._window.THREE = { STLLoader: class { parse() { return { attributes: { position: { array: [] } } }; } } };
  app.telemetry2dCase = 'bench_zerihan_double_datum_h0395';
  app.telemetry2dView = { setGeometry() {} };
  await app.loadTelemetry2DGeometry(['wing.stl', 'flap.stl']);
  assert.equal(urls[0], '/api/stl/case/bench_zerihan_double_datum_h0395/wing.stl');
  assert.equal(urls[1], '/api/stl/case/bench_zerihan_double_datum_h0395/flap.stl');
  const doc = app._window.document;
  assert.equal(doc.getElementById('telemetry-2d-empty').style.display, 'flex');
  const text = doc.getElementById('telemetry-2d-empty-desc').textContent;
  assert.ok(text.includes('cases/bench_zerihan_double_datum_h0395/constant/triSurface/'), text);
  assert.ok(!text.includes('cluster-only'), text);
});

// ---------------------------------------------------------------- Case frame and lift labels

test('upFromDownforce flips the sign of the downforce axis', async () => {
  const app = await makeApp();
  const C = app._window.CFDApp;
  assert.equal(C.upFromDownforce('-y'), '+y');
  assert.equal(C.upFromDownforce('-z'), '+z');
  assert.equal(C.upFromDownforce('+z'), '-z');
  assert.equal(C.upFromDownforce(undefined), '+y');
  assert.equal(C.upFromDownforce('bogus'), '+y');
});

test('liftWord calls a negative downforce lift', async () => {
  const app = await makeApp();
  const C = app._window.CFDApp;
  assert.equal(C.liftWord(120.4), 'Downforce 120 N');
  assert.equal(C.liftWord(-145.5), 'Lift 146 N');
});

test('mirrorSpec mirrors half models only, using the server cut when given', async () => {
  const app = await makeApp();
  const C = app._window.CFDApp;
  assert.equal(C.mirrorSpec({ is_symmetry: false }), null);
  const given = C.mirrorSpec({ is_symmetry: true, symmetry: { axis: 'y', coord: 0.2, keep: -1 } });
  assert.deepEqual([given.axis, given.coord, given.keep], ['y', 0.2, -1]);
  // Older server without the cut: the lateral axis is neither flow nor up.
  const guessed = C.mirrorSpec({ is_symmetry: true, drag_axis: '+x', downforce_axis: '-z' });
  assert.deepEqual([guessed.axis, guessed.coord, guessed.keep], ['y', null, 1]);
});

test('2D view is hidden by default and loads its geometry only when shown', async () => {
  const app = await makeApp(
    '<div class="panel telemetry-2d-panel collapsed" id="telemetry-2d-panel"></div>'
    + '<button id="td2-toggle">Show 2D</button><select id="telemetry-case-select"><option value="caseA" selected>caseA</option></select>',
  );
  app._telemetry2dGeomCache = new Map();
  app.initTelemetry2D = () => {};
  const loads = [];
  app.loadTelemetry2DGeometry = (files) => loads.push(files);

  assert.ok(!app.telemetry2dExpanded);
  app.ensureTelemetry2D('caseA', ['a.stl']);
  assert.equal(loads.length, 0); // nothing fetched while hidden
  app.applyTelemetry2DPanelState();
  const doc = app._window.document;
  assert.ok(doc.getElementById('telemetry-2d-panel').classList.contains('collapsed'));
  assert.equal(doc.getElementById('td2-toggle').textContent, 'Show 2D');

  app.telemetry2dExpanded = true;
  app.applyTelemetry2DPanelState();
  assert.equal(doc.getElementById('telemetry-2d-panel').classList.contains('collapsed'), false);
  assert.equal(doc.getElementById('td2-toggle').textContent, 'Hide 2D');
  assert.deepEqual(loads.map((f) => Array.from(f)), [['a.stl']]);
});

test('pollTelemetry asks for the trust verdict first, not after the other five requests', async () => {
  const app = await makeApp(`
    <select id="telemetry-case-select"><option value="case_a" selected>case_a</option></select>
    <span id="telemetry-error-banner"></span>
    <div id="telemetry-convergence-pill"><span class="pill-text"></span></div>
  `);
  app._window.console.error = () => {};
  const calls = [];
  let releaseForces;
  const forcesHeld = new Promise((resolve) => { releaseForces = resolve; });
  app._window.fetch = async (url) => {
    const target = String(url);
    calls.push(target.replace(/^.*\/api\/telemetry\/(\w+).*$/, '$1'));
    if (target.includes('/api/telemetry/forces')) {
      await forcesHeld; // a slow forces read must not hold up the verdict
      return { ok: true, json: async () => ({ has_data: false }) };
    }
    if (target.includes('/api/telemetry/trust')) {
      return { ok: true, json: async () => ({ status: 'usable' }) };
    }
    return { ok: true, json: async () => ({ has_data: false }) };
  };
  const rendered = [];
  app.renderTrust = (data) => rendered.push(data.status);
  app.fetchLogTail = async () => {};

  const poll = app.pollTelemetry();
  for (let i = 0; i < 20; i += 1) await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(calls.slice(0, 2).sort(), ['forces', 'trust']);
  assert.deepEqual(rendered, ['usable']); // drawn while forces is still loading
  releaseForces();
  await poll;
  assert.equal(calls.filter((c) => c === 'trust').length, 1);

  await app.pollTelemetry(); // second poll: the verdict is refreshed every third poll only
  assert.equal(calls.filter((c) => c === 'trust').length, 1);
});

// ---------------------------------------------------------------- Large STL upload (DrivAer froze the page)

test('parseBoundsHeader reads the exact bounds of a display copy', async () => {
  const app = await makeApp();
  const C = app._window.CFDApp;
  const b = C.parseBoundsHeader('-0.8,-1.0,0.0,3.8,1.0,1.4');
  assert.deepEqual([Array.from(b.min), Array.from(b.max)], [[-0.8, -1, 0], [3.8, 1, 1.4]]);
  assert.equal(C.parseBoundsHeader(null), null);
  assert.equal(C.parseBoundsHeader('1,2,3'), null);
  assert.equal(C.parseBoundsHeader('a,b,c,d,e,f'), null);
});

test('a large STL is uploaded and shown from the display copy, never parsed in the page', async () => {
  const app = await makeApp();
  app.activeConfig = { stl_files: [] };
  app.isGenericPlaceholder = () => false;
  app.renderActiveSTLChips = () => {};
  app.syncConfigToJsonDrawer = () => {};
  app.updateDomainBoxVisualization = async () => {};
  app.showToast = () => {};
  const added = [];
  app.viewer = {
    addSTLFromArrayBuffer: (buf, name, opts) => added.push({ name, bounds: opts && opts.bounds }),
    getCombinedBoundingBox: () => null,
  };
  const urls = [];
  app._window.fetch = async (url) => {
    urls.push(String(url));
    if (String(url).includes('check-exists')) return { ok: true, json: async () => ({ exists: false }) };
    if (String(url).includes('/api/stl/upload')) return { ok: true, json: async () => ({ success: true }) };
    return {
      ok: true,
      headers: { get: (h) => (h === 'X-RapidFOAM-Bounds' ? '0,0,0,4.6,2,1.4' : null) },
      arrayBuffer: async () => new ArrayBuffer(8),
    };
  };
  let parsedInPage = false;
  const big = {
    name: 'drivaer_body.stl',
    size: 650 * 1024 * 1024,
    arrayBuffer: async () => { parsedInPage = true; return new ArrayBuffer(8); },
  };
  await app.handleSTLFiles([big]);

  assert.equal(parsedInPage, false);
  const upload = urls.findIndex((u) => u.includes('/api/stl/upload'));
  const display = urls.findIndex((u) => u.includes('/api/stl/file/drivaer_body.stl'));
  assert.ok(upload >= 0 && display > upload, urls.join(' '));
  assert.equal(added.length, 1);
  assert.deepEqual(Array.from(added[0].bounds.max), [4.6, 2, 1.4]);
  assert.deepEqual(Array.from(app.activeConfig.stl_files), ['drivaer_body.stl']);
});

// ------------------------------- Domain-box refresh: no duplicate or stale requests

test('a velocity slider drag rebuilds the config once per input event', async () => {
  const app = await makeApp(`
    <form id="case-config-form">
      <input type="range" id="slider-velocity" value="60">
      <input type="number" id="cfg-flow-velocity-kmh" value="60.0">
      <input type="number" id="cfg-flow-velocity-ms" value="16.67">
    </form>`);
  let builds = 0;
  app.buildConfigFromVisualForm = () => { builds += 1; };
  app.bindConfigFormInputs();
  const { document, Event } = app._window;
  const slider = document.getElementById('slider-velocity');
  slider.value = '90';
  slider.dispatchEvent(new Event('input', { bubbles: true }));
  assert.equal(builds, 1, 'the slider and the form must not both rebuild');
  assert.equal(document.getElementById('cfg-flow-velocity-kmh').value, '90.0');
  assert.equal(document.getElementById('cfg-flow-velocity-ms').value, '25.00');
});

test('form edits coalesce into one domain-box refresh', async () => {
  const app = await makeApp();
  let refreshes = 0;
  const fits = [];
  app.updateDomainBoxVisualization = (autoFit = false) => { refreshes += 1; fits.push(autoFit); };
  app.scheduleDomainBoxRefresh();
  app.scheduleLayerPreview();
  app.scheduleDomainBoxRefresh();
  await new Promise((r) => setTimeout(r, app._window.CFDApp.DOMAIN_BOX_DEBOUNCE_MS + 50));
  assert.equal(refreshes, 1);
  assert.equal(app.layerPreviewTimer, null);
});

test('a late domain-box reply never overwrites a newer one, and its fit carries over', async () => {
  const app = await makeApp();
  const drawn = [];
  let fitted = 0;
  app.viewer = {
    updateDomainBox(min) { drawn.push(min[0]); },
    fitView() { fitted += 1; },
  };
  app.currentSTLBounds = { min: [0, 0, 0], max: [1, 1, 1] };
  app.activeConfig = { ...app.activeConfig, stl_files: ['body.stl'] };
  const pending = [];
  app._window.fetch = (url, opts) => new Promise((resolve, reject) => {
    opts.signal?.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })));
    pending.push(resolve);
  });
  const reply = (x) => ({ ok: true, json: async () => ({ domain_box: { min: [x, 0, 0], max: [2, 2, 2] } }) });

  const first = app.updateDomainBoxVisualization(true); // asks for a fit
  const second = app.updateDomainBoxVisualization(false);
  pending[1](reply(2));
  pending[0](reply(1)); // too late: already aborted and superseded
  await Promise.all([first, second]);
  assert.deepEqual(drawn, [2]);
  assert.equal(fitted, 1, 'the superseded request asked for a fit; the newer one must do it');
});

// ------------------------------------------- STL loads: one per selection

test('loading the same STL set twice at once downloads it once and shows it once', async () => {
  const app = await makeApp();
  const added = [];
  let clears = 0;
  app.viewer = {
    clearSTLs() { clears += 1; added.length = 0; },
    addSTLFromArrayBuffer(_buf, name) { added.push(name); },
    getCombinedBoundingBox() { return { min: [0, 0, 0], max: [1, 1, 1] }; },
  };
  app.availableSTLs = [{ filename: 'body.stl' }, { filename: 'wing.stl' }];
  app.activeConfig = { stl_files: ['body.stl', 'wing.stl'] };
  app.updateDomainBoxVisualization = async () => {};
  const fetched = [];
  app.fetchStlForViewer = async (url) => {
    fetched.push(url);
    await new Promise((r) => setTimeout(r, 5));
    return { buffer: new ArrayBuffer(8), bounds: null };
  };
  await Promise.all([app.loadAllActiveSTLsFromServer(true), app.loadAllActiveSTLsFromServer(true)]);
  assert.equal(fetched.length, 2);
  assert.deepEqual(added, ['body.stl', 'wing.stl']);
  assert.equal(clears, 1);
});

test('a superseded STL load does not touch the viewer', async () => {
  const app = await makeApp();
  const added = [];
  app.viewer = {
    clearSTLs() { added.length = 0; },
    addSTLFromArrayBuffer(_buf, name) { added.push(name); },
    getCombinedBoundingBox() { return null; },
  };
  app.availableSTLs = [{ filename: 'old.stl' }, { filename: 'new.stl' }];
  app.updateDomainBoxVisualization = async () => {};
  app.fetchStlForViewer = async (url) => {
    await new Promise((r) => setTimeout(r, url.includes('old') ? 30 : 5));
    return { buffer: new ArrayBuffer(8), bounds: null };
  };
  app.activeConfig = { stl_files: ['old.stl'] };
  const first = app.loadAllActiveSTLsFromServer(true);
  app.activeConfig = { stl_files: ['new.stl'] };
  const second = app.loadAllActiveSTLsFromServer(true);
  await Promise.all([first, second]);
  assert.deepEqual(added, ['new.stl']);
});

test('startup loads the STLs once, through the default config', async () => {
  const run = async (configLoaded) => {
    const app = await makeApp();
    const calls = [];
    app.createSTLViewer = () => ({});
    for (const name of ['bindNavigation', 'bindSubtabs', 'bindConfigFormInputs', 'bindJsonDrawer',
      'bindSTLUpload', 'bindSSHModal', 'bindTelemetryEvents', 'initTelemetryHelp',
      'applyTelemetry3DPanelState', 'initTelemetry2D', 'applyTelemetry2DPanelState',
      'bindCasesArchiveEvents']) {
      app[name] = () => {};
    }
    for (const name of ['loadLocalClusterConfig', 'checkClusterStatus', 'loadTemplatesList',
      'loadFidelityPresets', 'loadCasesArchive', 'resumeActiveDownloads']) {
      app[name] = async () => {};
    }
    app.loadExistingSTLs = async (loadViewer = true) => { calls.push(`list:${loadViewer}`); };
    app.loadConfigFile = async () => { calls.push('config'); return configLoaded; };
    app.loadAllActiveSTLsFromServer = async () => { calls.push('stls'); };
    await app.init();
    app._window.clearInterval(app.pollInterval);
    return calls;
  };
  // The config load brings in its STLs (counted in the loader tests above).
  assert.deepEqual(await run(true), ['list:false', 'config']);
  // Without a default config the library selection is still shown.
  assert.deepEqual(await run(false), ['list:false', 'config', 'stls']);
});

// ------------------------------------------- Telemetry 2D: silhouette and resize

function recordingContext() {
  const ctx = { fills: [], tris: [], current: [] };
  Object.assign(ctx, {
    setTransform() {},
    beginPath() { ctx.current = []; },
    moveTo(x, y) { ctx.current.push([[x, y]]); },
    lineTo(x, y) { ctx.current[ctx.current.length - 1].push([x, y]); },
    closePath() {},
    fill(rule) { ctx.fills.push(rule); ctx.tris.push(...ctx.current); ctx.current = []; },
    drawImage(src, x, y) { ctx.selfDraws.push([src === ctx.canvas, x, y]); },
  });
  ctx.selfDraws = [];
  return ctx;
}

test('the 2D silhouette is filled in batches of same-wound triangles', async () => {
  const dom = createDom();
  await loadAppScripts(dom);
  const window = loadScript(dom, 'telemetry2d.js', ['Aero2DView']);
  const ctx = recordingContext();
  window.HTMLCanvasElement.prototype.getContext = function getContext() { ctx.canvas = this; return ctx; };
  const { Aero2DView } = window;
  Aero2DView.SILHOUETTE_BATCH = 2;
  // Front and back face of a quad (opposite winding) plus a degenerate triangle.
  const positions = [
    0, 0, 0, 1, 0, 0, 1, 1, 0,
    0, 0, 0, 1, 1, 0, 1, 0, 0,
    0, 0, 0, 1, 0, 0, 2, 0, 0,
  ];
  // flow along x (index 0), up along y (index 1)
  Aero2DView.prototype._buildSilhouette.call({ contentScale: 1 }, 100, 100, positions, 0, 1);
  assert.deepEqual(ctx.fills, ['nonzero'], 'two triangles fit one batch: one fill call');
  assert.equal(ctx.tris.length, 2, 'the degenerate triangle is skipped');
  for (const [[x0, y0], [x1, y1], [x2, y2]] of ctx.tris) {
    assert.ok((x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0) > 0, 'every triangle wound the same way');
  }
  // Seams between separately anti-aliased batches are made opaque by self-drawing.
  assert.deepEqual(ctx.selfDraws, Array(Aero2DView.SILHOUETTE_SOLID_PASSES).fill([true, 0, 0]));
  assert.ok(Aero2DView.SILHOUETTE_SOLID_PASSES >= 1);
  ctx.fills.length = 0;
  ctx.tris.length = 0;
  ctx.selfDraws.length = 0;
  Aero2DView.SILHOUETTE_BATCH = 1;
  Aero2DView.prototype._buildSilhouette.call({ contentScale: 1 }, 100, 100, positions, 0, 1);
  assert.equal(ctx.fills.length, 2, 'a full batch is flushed before the next starts');
  assert.equal(ctx.tris.length, 2);
});

test('window resizes redraw the 2D view once, and destroy() removes the listener', async () => {
  const app = await makeApp();
  let resizes = 0;
  app.telemetry2dView = { resize() { resizes += 1; } };
  app.bindTelemetryEvents();
  const window = app._window;
  for (let i = 0; i < 5; i += 1) window.dispatchEvent(new window.Event('resize'));
  await new Promise((r) => setTimeout(r, window.CFDApp.RESIZE_DEBOUNCE_MS + 50));
  assert.equal(resizes, 1);
  app.disposeTelemetryViewer = () => {};
  app.destroy();
  window.dispatchEvent(new window.Event('resize'));
  await new Promise((r) => setTimeout(r, window.CFDApp.RESIZE_DEBOUNCE_MS + 50));
  assert.equal(resizes, 1, 'no redraw after destroy()');
});

// ------------------------------------------------- Cluster & jobs: node, reason, resources

const CLUSTER_DOM = `
  <table><tbody id="slurm-queue-tbody"></tbody></table>
  <div id="qos-usage" hidden></div>
  <div id="node-fit" hidden></div>
  <table><tbody id="node-capacity-tbody"></tbody></table>`;

const RESOURCES = {
  connected: true,
  jobs: {
    101: { cpus: 32, mem_mb: 131072, qos: 'cu_hpc' },
    102: { cpus: 16, mem_mb: 32768, qos: 'cu_hpc', reason: 'Waiting for free cores or memory on an allowed node: needs 16 cores · 32 GB; best is cpu-sr850-01 with 16 cores · 29 GB free' },
  },
  usage: { qos: 'cu_hpc', cpus: 80, mem_mb: 294912, max_cpus: 192, max_mem_mb: 524288 },
  nodes: [
    { name: 'cpu-sr850-01', cpus_free: 16, cpus_total: 88, mem_free_mb: 29664, mem_total_mb: 300000, fits: false,
      speed: { core_us: 21.7, runs: 22, relative: 1.0 } },
    { name: '<b>x3850</b>', cpus_free: 22, cpus_total: 80, mem_free_mb: 409200, mem_total_mb: 515696, fits: true,
      speed: { core_us: 35.5, runs: 14, relative: 1.64 } },
  ],
  request: { cores: 16, mem_mb: 32768, mem_per_cpu: '2G', fits_on: ['<b>x3850</b>'], within_qos: true },
};

const QUEUE = [
  { job_id: '101', name: 'running_case', partition: 'cpu', state: 'RUNNING', time_used: '1:00', time_limit: '1-00:00:00', nodes: '1', reason: 'cpu-sr850-01' },
  { job_id: '102', name: 'waiting_case', partition: 'cpu', state: 'PENDING', time_used: '0:00', time_limit: '12:00:00', nodes: '1', reason: '(Resources)' },
];

test('the queue shows where a job runs, or in words why it waits', async () => {
  const app = await makeApp(CLUSTER_DOM);
  app.renderQueueTable(QUEUE);
  const rows = [...app._window.document.querySelectorAll('#slurm-queue-tbody tr')].map((tr) => tr.textContent);
  assert.match(rows[0], /cpu-sr850-01/);
  assert.match(rows[1], /Waiting for free cores or memory on an allowed node/);
  assert.ok(!rows[1].includes('(Resources)'));
  assert.match(rows[0], /—/, 'no cores/memory until the resource picture arrives');
  assert.equal(CFDApp_pending(app, '(QOSMaxCpuPerUserLimit)'), 'Your running jobs already use the QoS core limit');
  assert.equal(CFDApp_pending(app, '(SomethingNew)'), 'SomethingNew');
});

function CFDApp_pending(app, raw) {
  return app._window.CFDApp.pendingReasonText(raw);
}

test('the resource picture adds cores, memory, QoS usage and free capacity per node', async () => {
  const app = await makeApp(CLUSTER_DOM);
  app.clusterConnected = true;
  app.activeConfig = { case_name: 'wing', parallel: { n_procs: 16 } };
  const calls = [];
  app._window.fetch = async (url, options) => {
    calls.push({ url, body: JSON.parse(options.body) });
    return { ok: true, json: async () => RESOURCES };
  };
  app.renderQueueTable(QUEUE);
  await app.refreshResources(true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, '/api/cluster/resources');
  assert.deepEqual(calls[0].body.config, app.activeConfig, 'sends the active config so the request is resolved as generation does');

  const doc = app._window.document;
  const rows = [...doc.querySelectorAll('#slurm-queue-tbody tr')].map((tr) => tr.textContent);
  assert.match(rows[0], /32 cores · 128 GB/);
  assert.match(rows[1], /best is cpu-sr850-01 with 16 cores · 29 GB free/);

  const usage = doc.getElementById('qos-usage');
  assert.equal(usage.hidden, false);
  assert.match(usage.textContent, /80 \/ 192 cores/);
  assert.match(usage.textContent, /288 GB \/ 512 GB/);

  const fit = doc.getElementById('node-fit');
  assert.match(fit.textContent, /16 cores · 32 GB \(2G per core\): fits now on <b>x3850<\/b>/);
  assert.ok(!fit.innerHTML.includes('<b>'), 'node names are escaped');

  const nodeRows = [...doc.querySelectorAll('#node-capacity-tbody tr')];
  assert.equal(nodeRows.length, 2);
  assert.match(nodeRows[0].textContent, /16\s*\/ 88/);
  assert.match(nodeRows[0].textContent, /29 GB\s*\/ 293 GB/);
  assert.match(nodeRows[0].textContent, /fastest/);
  assert.match(nodeRows[0].textContent, /not enough memory/);
  assert.match(nodeRows[1].textContent, /1\.6× slower per iteration \(14 runs\)/);
  assert.match(nodeRows[1].textContent, /fits/);
  assert.ok(!doc.getElementById('node-capacity-tbody').innerHTML.includes('<b>'));
});

test('a case pinned to one node says so, and other nodes show as not pinned', async () => {
  const app = await makeApp(CLUSTER_DOM);
  app.clusterConnected = true;
  const pinnedRes = {
    ...RESOURCES,
    nodes: [
      { ...RESOURCES.nodes[0], pinned: true, fits: false },
      { ...RESOURCES.nodes[1], pinned: false, fits: false },
    ],
    request: { ...RESOURCES.request, nodelist: ['cpu-sr850-01'], fits_on: [] },
  };
  app._window.fetch = async () => ({ ok: true, json: async () => pinnedRes });
  await app.refreshResources(true);
  const doc = app._window.document;
  const fit = doc.getElementById('node-fit').textContent;
  assert.match(fit, /pinned to cpu-sr850-01: would wait: cpu-sr850-01 does not have 16 cores and 32 GB free/);
  const rows = [...doc.querySelectorAll('#node-capacity-tbody tr')].map((tr) => tr.textContent);
  assert.match(rows[0], /not enough memory/);
  assert.match(rows[1], /not pinned/);
});

test('a case over several whole nodes is compared with its share of each node', async () => {
  const app = await makeApp(CLUSTER_DOM);
  app.clusterConnected = true;
  const request = {
    ...RESOURCES.request, cores: 40, mem_mb: 81920, nodes: 2, exclusive: true,
    cores_per_node: 20, mem_mb_per_node: 40960, fits_on: [],
  };
  app._window.fetch = async () => ({ ok: true, json: async () => ({ ...RESOURCES, request }) });
  await app.refreshResources(true);
  const doc = app._window.document;
  const fit = doc.getElementById('node-fit').textContent;
  assert.match(fit, /40 cores · 80 GB \(2G per core\) over 2 nodes, no other jobs on the node/);
  assert.match(fit, /fewer than 2 allowed nodes have 20 cores and 40 GB free with no other jobs on it/);
  const rows = [...doc.querySelectorAll('#node-capacity-tbody tr')].map((tr) => tr.textContent);
  assert.match(rows[0], /not enough cores and memory/, '16 free cores is short of the 20 per node');
});

test('the resource picture is fetched at most every 30 s unless forced, and says when the QoS limit blocks', async () => {
  const app = await makeApp(CLUSTER_DOM);
  app.clusterConnected = true;
  let n = 0;
  const overLimit = { ...RESOURCES, request: { ...RESOURCES.request, fits_on: [], within_qos: false } };
  app._window.fetch = async () => {
    n += 1;
    return { ok: true, json: async () => overLimit };
  };
  await app.refreshResources();
  await app.refreshResources();
  assert.equal(n, 1, 'the 5 s poll does not repeat the SSH round trip within 30 s');
  await app.refreshResources(true);
  assert.equal(n, 2, 'opening the tab or Refresh fetches at once');
  assert.match(app._window.document.getElementById('node-fit').textContent, /over the QoS limit \(80 \+ 16 of 192 cores/);

  app.clusterConnected = false;
  await app.refreshResources(true);
  assert.equal(n, 2, 'nothing is asked while disconnected');
});

// ------------------------------------------------- clearAllOverrides coverage

test('clearAllOverrides resets grading, grading ratio and feature angle', async () => {
  // Regression: these three were left set, so "Clear all overrides" still
  // changed the background grading and feature extraction of the next mesh.
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  app.updateLayerModeUI = () => {};
  app.buildConfigFromVisualForm = () => {};
  app.showToast = () => {};
  const doc = app._window.document;
  // Replace the stub <input> with a real <select> so setSelectValue is exercised.
  const grading = doc.getElementById('cfg-override-grading');
  const sel = doc.createElement('select');
  sel.id = 'cfg-override-grading';
  ['uniform', 'core'].forEach((v) => {
    const o = doc.createElement('option'); o.value = v; o.textContent = v; sel.appendChild(o);
  });
  grading.replaceWith(sel);
  sel.value = 'core';
  doc.getElementById('cfg-override-grading-ratio').value = '5';
  doc.getElementById('cfg-override-feature-angle').value = '120';

  app.clearAllOverrides();

  assert.equal(doc.getElementById('cfg-override-grading').value, 'uniform');
  assert.equal(doc.getElementById('cfg-override-grading-ratio').value, '');
  assert.equal(doc.getElementById('cfg-override-feature-angle').value, '');
});

test('loadCasesArchive escapes the error message', async () => {
  const app = await makeApp('<table><tbody id="archive-tbody"></tbody></table>');
  app._window.fetch = async () => { throw new Error('<img src=x onerror=alert(1)>'); };
  await app.loadCasesArchive();
  const html = app._window.document.getElementById('archive-tbody').innerHTML;
  assert.ok(!html.includes('<img'), 'raw tag must not survive');
  assert.ok(html.includes('&lt;img'));
});

// ---------------------------------------------------------------- Idle SSH disconnect

const CLUSTER_BADGE_HTML = `
  <button id="btn-open-ssh-modal" class="conn-control">
    <span class="status-dot disconnected"></span><span class="status-text">Disconnected</span>
    <span class="conn-action">Connect</span>
  </button>
  <span id="disp-slurm-status"></span>
  <table><tbody id="slurm-queue-tbody"></tbody></table>`;

function stubStatus(app, data) {
  app._window.fetch = async () => ({ ok: true, json: async () => data });
}

test('queue poll shows a lost connection instead of going quiet, then recovers', async () => {
  const app = await makeApp(CLUSTER_BADGE_HTML);
  const toasts = [];
  app.showToast = (msg, kind) => toasts.push([msg, kind]);
  const doc = app._window.document;
  app.updateClusterStatusBadge(true, 'u', 'hpc.example');

  stubStatus(app, { connected: false, auto_reconnect: true, active_jobs: [] });
  await app.refreshQueue();
  assert.equal(app.clusterConnected, false);
  assert.equal(app.clusterLost, true, 'polling continues while lost');
  assert.equal(doc.querySelector('.status-text').textContent, 'Connection lost — reconnecting');
  assert.equal(doc.querySelector('.conn-action').textContent, 'Reconnect');
  assert.equal(doc.querySelector('.status-dot').className, 'status-dot lost');
  assert.equal(toasts.length, 1);

  await app.refreshQueue(); // still lost: no repeat toast
  assert.equal(toasts.length, 1);

  stubStatus(app, { connected: true, username: 'u', host: 'hpc.example', active_jobs: [] });
  await app.refreshQueue();
  assert.equal(app.clusterConnected, true);
  assert.equal(app.clusterLost, false);
  assert.equal(doc.querySelector('.status-text').textContent, 'Connected to hpc');
  assert.equal(toasts.at(-1)[1], 'success');
});

test('a lost password session asks the user to reconnect', async () => {
  const app = await makeApp(CLUSTER_BADGE_HTML);
  app.showToast = () => {};
  app.updateClusterStatusBadge(true, 'u', 'hpc');
  stubStatus(app, { connected: false, auto_reconnect: false, active_jobs: [] });
  await app.checkClusterStatus();
  const doc = app._window.document;
  assert.equal(doc.querySelector('.status-text').textContent, 'Connection lost');
  assert.equal(doc.querySelector('.conn-action').textContent, 'Reconnect');
  assert.equal(doc.getElementById('disp-slurm-status').textContent, 'Connection lost');
});

test('a never-connected Studio stays plainly disconnected', async () => {
  const app = await makeApp(CLUSTER_BADGE_HTML);
  stubStatus(app, { connected: false, auto_reconnect: false });
  await app.checkClusterStatus();
  assert.equal(app.clusterLost, false);
  assert.equal(app._window.document.querySelector('.status-text').textContent, 'Disconnected');
});

test('destroy removes the visibilitychange listener', async () => {
  const app = await makeApp();
  let removed = null;
  const handler = () => {};
  app._onVisibilityChange = handler;
  const doc = app._window.document;
  const orig = doc.removeEventListener.bind(doc);
  doc.removeEventListener = (type, fn) => { if (type === 'visibilitychange') removed = fn; orig(type, fn); };
  app.disposeTelemetryViewer = () => {};
  app.destroy();
  assert.equal(removed, handler);
  assert.equal(app._onVisibilityChange, null);
});

// ------------------------------------------- Refinement boxes editor

const REFBOX_HTML = `
  <table><tbody id="cfg-refbox-tbody"></tbody></table><span id="cfg-refbox-shells"></span>
  <input id="cfg-refbox-name"><input id="cfg-refbox-level">
  <input id="cfg-refbox-min-x"><input id="cfg-refbox-min-y"><input id="cfg-refbox-min-z">
  <input id="cfg-refbox-max-x"><input id="cfg-refbox-max-y"><input id="cfg-refbox-max-z">
  <span id="cfg-refbox-status"></span><span id="cfg-domain-blockage-preview"></span>
`;

function fillBox(app, name, level, min, max) {
  app.setVal('cfg-refbox-name', name);
  app.setVal('cfg-refbox-level', String(level));
  ['x', 'y', 'z'].forEach((a, i) => {
    app.setVal(`cfg-refbox-min-${a}`, String(min[i]));
    app.setVal(`cfg-refbox-max-${a}`, String(max[i]));
  });
}

async function makeRefBoxApp() {
  const app = await makeApp(REFBOX_HTML);
  installFormStubs(app);
  let refreshes = 0;
  app.updateDomainBoxVisualization = () => { refreshes += 1; };
  app.refreshes = () => refreshes;
  const drawn = [];
  app.viewer = {
    updateRefinementRegions(list) { drawn.push(JSON.parse(JSON.stringify(list))); },
    highlightRegion(name) { this.highlighted = name; },
  };
  app.drawn = drawn;
  app.activeConfig = { case_name: 'c' };
  return app;
}

test('a new refinement box is saved to overrides.mesh_params and refreshes the preview', async () => {
  const app = await makeRefBoxApp();
  fillBox(app, 'rearWingBox', 4, [-0.5, 0.8, 1.0], [0.5, 1.2, 1.6]);
  app.saveRefBox();
  assert.deepEqual(
    JSON.parse(JSON.stringify(app.activeConfig.overrides.mesh_params.extra_refinement_regions)),
    [{ name: 'rearWingBox', min: [-0.5, 0.8, 1.0], max: [0.5, 1.2, 1.6], level: 4 }],
  );
  assert.equal(app.refreshes(), 1);
  assert.equal(app.getVal('cfg-refbox-name'), ''); // fields cleared after saving
});

test('editing a box keeps its gap settings and where the config keeps it; removing the last one cleans up', async () => {
  const app = await makeRefBoxApp();
  app.activeConfig = {
    case_name: 'c',
    mesh_params: { extra_refinement_regions: [
      { name: 'wingBox', min: [0, 0, 0], max: [1, 1, 1], level: 3, gap_level: [4, 0, 6] },
    ] },
  };
  app.editRefBox('wingBox');
  assert.equal(app.getVal('cfg-refbox-level'), '3');
  app.setVal('cfg-refbox-level', '5');
  app.saveRefBox();
  const saved = app.activeConfig.mesh_params.extra_refinement_regions[0];
  assert.equal(saved.level, 5);
  assert.deepEqual(JSON.parse(JSON.stringify(saved.gap_level)), [4, 0, 6]);
  assert.equal(app.activeConfig.overrides, undefined);
  app.removeRefBox('wingBox');
  assert.equal(app.activeConfig.mesh_params, undefined);
});

test('the box editor refuses bad names, inverted corners, clashes and RapidFOAM box names', async () => {
  const app = await makeRefBoxApp();
  app.renderRefinementRegions({ base_cell_size: 0.1, regions: [
    { name: 'nearWakeBox', min: [0, 0, 0], max: [1, 1, 1], level: 2, cell_size: 0.025, source: 'auto' },
  ], distance_shells: [] });
  const status = () => app._window.document.getElementById('cfg-refbox-status').textContent;
  fillBox(app, 'has space', 3, [0, 0, 0], [1, 1, 1]);
  app.saveRefBox();
  assert.match(status(), /Name/);
  fillBox(app, 'boxA', 3, [0, 2, 0], [1, 1, 1]);
  app.saveRefBox();
  assert.match(status(), /min must be below max on y/);
  fillBox(app, 'nearWakeBox', 3, [0, 0, 0], [1, 1, 1]);
  app.saveRefBox();
  assert.match(status(), /RapidFOAM's own/);
  fillBox(app, 'boxA', 3, [0, 0, 0], [1, 1, 1]);
  app.saveRefBox();
  fillBox(app, 'boxA', 2, [0, 0, 0], [2, 2, 2]);
  app.saveRefBox();
  assert.match(status(), /already exists/);
  assert.equal(app.activeConfig.overrides.mesh_params.extra_refinement_regions.length, 1);
});

test('the table lists every box with its cell size, and only user boxes can be edited', async () => {
  const app = await makeRefBoxApp();
  app.renderRefinementRegions({ base_cell_size: 0.1, regions: [
    { name: 'farWakeBox', min: [0, 0, 0], max: [2, 1, 6], level: 1, cell_size: 0.05, source: 'auto' },
    { name: 'wing<b>', min: [0, 0, 0], max: [1, 1, 1], level: 5, cell_size: 0.003125, source: 'user' },
  ], distance_shells: [{ distance: 0.05, level: 4, cell_size: 0.00625 }] });
  const html = app._window.document.getElementById('cfg-refbox-tbody').innerHTML;
  assert.ok(html.includes('50 mm') && html.includes('3.1 mm'));
  assert.ok(html.includes('2.00 × 1.00 × 6.00'));
  assert.equal(app._window.document.querySelector('#cfg-refbox-tbody b'), null, 'names are escaped');
  assert.equal((html.match(/data-refbox-edit/g) || []).length, 1);
  assert.match(app._window.document.getElementById('cfg-refbox-shells').textContent, /L4 within 0\.050 m/);
  assert.equal(app.drawn.at(-1).length, 2);
});

test('typing in the box editor draws a draft box before it is saved', async () => {
  const app = await makeRefBoxApp();
  app.renderRefinementRegions({ base_cell_size: 0.2, regions: [], distance_shells: [] });
  fillBox(app, 'draftBox', 2, [0, 0, 0], [1, 1, 1]);
  app.previewDraftRefBox();
  const last = app.drawn.at(-1);
  assert.equal(last.length, 1);
  assert.equal(last[0].name, 'draftBox');
  assert.equal(last[0].cell_size, 0.05);
  assert.equal(app.viewer.highlighted, 'draftBox');
  assert.equal(app.activeConfig.overrides, undefined, 'a draft is not saved');
});

test('new box around geometry pads the bounds by 10 % and picks a free name', async () => {
  const app = await makeRefBoxApp();
  app.currentSTLBounds = { min: [0, 0, 0], max: [1, 2, 4] };
  app.activeConfig = { case_name: 'c', overrides: { mesh_params: { extra_refinement_regions: [
    { name: 'userBox1', min: [0, 0, 0], max: [1, 1, 1], level: 1 },
  ] } } };
  app.newRefBoxAroundGeometry();
  assert.equal(app.getVal('cfg-refbox-name'), 'userBox2');
  assert.equal(app.getVal('cfg-refbox-min-z'), '-0.4');
  assert.equal(app.getVal('cfg-refbox-max-y'), '2.2');
});

test('the blockage readout shows the previewed blockage', async () => {
  const app = await makeRefBoxApp();
  app.renderBlockage({ target: 0.005, blockage: 0.00499, frontal_area: 1.0861, preview: true });
  assert.match(app._window.document.getElementById('cfg-domain-blockage-preview').textContent,
    /Blockage 0\.50 % \(target 0\.50 %\), frontal area ≈ 1\.0861 m²/);
  app.renderBlockage(null);
  assert.equal(app._window.document.getElementById('cfg-domain-blockage-preview').textContent, '');
});

test('the ground-gap fields load and save mesh_params.ground_gap, keeping JSON-only keys', async () => {
  const app = await makeApp(`
    <div id="custom-domain-container" style="display:none"></div>
    <div id="group-ground-relative" style="display:none"></div>
    <div id="group-ground-absolute" style="display:none"></div>
  ` + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  const doc = app._window.document;
  app.activeConfig = { case_name: 'c', overrides: { mesh_params: {
    ground_gap: { enabled: true, level: 5, parts: ['body', 'floor'], max_gap_ratio: 0.3 },
  } } };
  app.updateVisualFormFromConfig(app.activeConfig);
  assert.equal(doc.getElementById('cfg-override-groundgap').value, 'on');
  assert.equal(doc.getElementById('cfg-override-groundgap-level').value, '5');
  assert.equal(doc.getElementById('cfg-override-groundgap-parts').value, 'body, floor');

  doc.getElementById('cfg-override-groundgap-level').value = '';
  doc.getElementById('cfg-override-groundgap-parts').value = ' body ,, ';
  app.buildConfigFromVisualForm();
  assert.deepEqual(JSON.parse(JSON.stringify(app.activeConfig.overrides.mesh_params.ground_gap)),
    { enabled: true, parts: ['body'], max_gap_ratio: 0.3 });

  doc.getElementById('cfg-override-groundgap').value = 'auto';
  doc.getElementById('cfg-override-groundgap-parts').value = '';
  app.buildConfigFromVisualForm();
  assert.deepEqual(JSON.parse(JSON.stringify(app.activeConfig.overrides.mesh_params.ground_gap)),
    { max_gap_ratio: 0.3 });

  app.activeConfig = { case_name: 'c' };
  app.updateVisualFormFromConfig(app.activeConfig);
  assert.equal(doc.getElementById('cfg-override-groundgap').value, 'auto');
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.overrides?.mesh_params?.ground_gap, undefined);
});

test('the refinement panel warns about ground-gap parts that are not loaded', async () => {
  const app = await makeRefBoxApp();
  app.renderRefinementRegions({ base_cell_size: 0.1, regions: [], distance_shells: [],
    ground_gap_missing_parts: ['stilts'] });
  const el = app._window.document.getElementById('cfg-refbox-shells');
  assert.match(el.textContent, /not among the loaded STLs: stilts/);
  assert.ok(el.classList.contains('text-danger'));
});

const DOMAIN_FORM_HTML = `
  <div id="custom-domain-container" style="display:none"></div>
  <div id="group-ground-relative" style="display:none"></div>
  <div id="group-ground-absolute" style="display:none"></div>
  <div id="group-domain-blockage" style="display:none"></div>
  <input id="cfg-domain-min"><input id="cfg-domain-max">
`;

test('a config with domain.blockage opens on the blockage option with its percent', async () => {
  const app = await makeApp(DOMAIN_FORM_HTML + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  const doc = app._window.document;
  app.activeConfig = { case_name: 'c', domain: { upstream_factor: 5, blockage: 0.005 } };
  app.updateVisualFormFromConfig(app.activeConfig);
  assert.equal(doc.getElementById('cfg-domain-box').value, 'blockage');
  assert.equal(doc.getElementById('cfg-domain-blockage').value, '0.5');
  assert.equal(doc.getElementById('group-domain-blockage').style.display, '');
  assert.equal(doc.getElementById('custom-domain-container').style.display, 'none');

  doc.getElementById('cfg-domain-blockage').value = '0.7';
  app.buildConfigFromVisualForm();
  assert.deepEqual(JSON.parse(JSON.stringify(app.activeConfig.domain)), { upstream_factor: 5, blockage: 0.007 });
  assert.equal(app.activeConfig.domain_box, 'auto');
});

test('switching the domain option to auto or custom drops the blockage target', async () => {
  const app = await makeApp(DOMAIN_FORM_HTML + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  const doc = app._window.document;
  app.activeConfig = { case_name: 'c', domain: { upstream_factor: 5, blockage: 0.005 } };
  app.updateVisualFormFromConfig(app.activeConfig);

  doc.getElementById('cfg-domain-box').value = 'auto';
  app.buildConfigFromVisualForm();
  assert.deepEqual(JSON.parse(JSON.stringify(app.activeConfig.domain)), { upstream_factor: 5 });

  app.activeConfig = { case_name: 'c', domain: { blockage: 0.005 } };
  app.updateVisualFormFromConfig(app.activeConfig);
  doc.getElementById('cfg-domain-box').value = 'custom';
  doc.getElementById('cfg-domain-min').value = '[0, 0, 0]';
  doc.getElementById('cfg-domain-max').value = '[1, 1, 1]';
  app.buildConfigFromVisualForm();
  assert.equal(app.activeConfig.domain, undefined, 'an emptied domain section is removed');
  assert.deepEqual(JSON.parse(JSON.stringify(app.activeConfig.domain_box)), { min: [0, 0, 0], max: [1, 1, 1] });
});

test('picking the blockage option fills in 0.5 % and shows only its own field', async () => {
  const app = await makeApp(`
    <select id="cfg-domain-box"><option value="auto">a</option><option value="blockage">b</option><option value="custom">c</option></select>
    <div id="group-domain-blockage" style="display:none"></div><div id="custom-domain-container" style="display:none"></div>
    <input id="cfg-domain-blockage">
  `);
  installFormStubs(app);
  app.activeConfig = { case_name: 'c' };
  app.bindConfigFormInputs();
  const doc = app._window.document;
  const sel = doc.getElementById('cfg-domain-box');
  sel.value = 'blockage';
  sel.dispatchEvent(new app._window.Event('change', { bubbles: true }));
  assert.equal(doc.getElementById('cfg-domain-blockage').value, '0.5');
  assert.equal(doc.getElementById('group-domain-blockage').style.display, '');
  sel.value = 'custom';
  sel.dispatchEvent(new app._window.Event('change', { bubbles: true }));
  assert.equal(doc.getElementById('group-domain-blockage').style.display, 'none');
  assert.equal(doc.getElementById('custom-domain-container').style.display, 'block');
});

test('a custom domain box wins over a blockage target when loading', async () => {
  const app = await makeApp(DOMAIN_FORM_HTML + buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.activeConfig = { case_name: 'c', domain: { blockage: 0.005 }, domain_box: { min: [0, 0, 0], max: [1, 1, 1] } };
  app.updateVisualFormFromConfig(app.activeConfig);
  assert.equal(app._window.document.getElementById('cfg-domain-box').value, 'custom');
  assert.equal(app._window.document.getElementById('group-domain-blockage').style.display, 'none');
});

test('without a target the readout still shows the blockage of the drawn domain', async () => {
  const app = await makeRefBoxApp();
  app.renderBlockage({ target: null, blockage: 0.0274, frontal_area: 0.0315, preview: true });
  assert.match(app._window.document.getElementById('cfg-domain-blockage-preview').textContent,
    /Blockage of this domain ≈ 2\.74 % .*No target set/);
});

test('the domain option labels show the factors in use and the blockage target', async () => {
  const app = await makeApp(`<select id="cfg-domain-box"><option value="auto"></option>
    <option value="blockage"></option><option value="custom"></option></select>`);
  const doc = app._window.document;
  const text = (v) => doc.querySelector(`#cfg-domain-box option[value="${v}"]`).textContent;
  app.activeConfig = { case_name: 'c' };
  app.updateAutoDomainLabel();
  assert.equal(text('auto'), 'Auto: 4L upstream, 8L downstream, 4H above, 4W to the side');
  assert.equal(text('blockage'), 'Auto + blockage target: 4L upstream, 8L downstream, sides and top for the target');
  app.activeConfig = { case_name: 'c', domain: { upstream_factor: 5, downstream_factor: 10, blockage: 0.005 } };
  app.updateAutoDomainLabel();
  assert.equal(text('auto'), 'Auto: 5L upstream, 10L downstream, 4H above, 4W to the side');
  assert.equal(text('blockage'), 'Auto + blockage target: 5L upstream, 10L downstream, sides and top for ≤ 0.5 %');
});

test('a config with no STLs starts with none selected instead of the first library file', async () => {
  const app = await makeApp(buildStubBody());
  installFormStubs(app);
  seedForm(app);
  app.availableSTLs = [{ filename: 'huge_car.stl' }, { filename: 'wing.stl' }];
  app.activeConfig = { case_name: 'c', stl_files: [] };
  app.updateVisualFormFromConfig(app.activeConfig);
  assert.deepEqual([...app.activeConfig.stl_files], []);

  app.activeConfig = { case_name: 'c', stl_files: ['geometry.stl'] };
  app.updateVisualFormFromConfig(app.activeConfig);
  assert.deepEqual([...app.activeConfig.stl_files], ['huge_car.stl'], 'the old placeholder still falls back');
});

test('with no STL selected the domain preview is cleared, not drawn around a stand-in car', async () => {
  const app = await makeApp();
  const calls = [];
  app.viewer = {
    updateDomainBox(min, max) { calls.push([min, max]); },
    updateRefinementRegions() {},
    fitView() {},
  };
  app._window.fetch = async () => ({ ok: true, json: async () => ({ domain_box: { min: [-2, 0, -9], max: [2, 5, 40] } }) });
  app.activeConfig = { case_name: 'c', stl_files: [] };
  await app.updateDomainBoxVisualization(true);
  assert.deepEqual(JSON.parse(JSON.stringify(calls)), [[null, null]]);

  calls.length = 0;
  app.activeConfig = { case_name: 'c', stl_files: [], domain_box: { min: [0, 0, 0], max: [1, 1, 1] } };
  await app.updateDomainBoxVisualization(false);
  assert.deepEqual(JSON.parse(JSON.stringify(calls[0])), [[-2, 0, -9], [2, 5, 40]], 'explicit coordinates are still drawn');
});

test('a frontal area still being measured shows as measuring and is asked for again', async () => {
  const app = await makeApp('<div id="cfg-domain-blockage-preview"></div><div id="viewer-domain-badge"></div>');
  const Cls = app.constructor;
  const saved = Cls.BLOCKAGE_RECHECK_MS;
  Cls.BLOCKAGE_RECHECK_MS = 5;
  try {
    const replies = [
      { domain_box: { min: [0, 0, -9], max: [2, 2, 9] }, domain_blockage: { pending: true, preview: true } },
      { domain_box: { min: [0, 0, -9], max: [2, 2, 9] }, domain_blockage: { pending: true, preview: true } },
      { domain_box: { min: [0, 0, -9], max: [2, 2, 9] },
        domain_blockage: { target: null, frontal_area: 0.55, blockage: 0.0248, preview: true } },
    ];
    let requests = 0;
    app._window.fetch = async () => ({ ok: true, json: async () => replies[Math.min(requests++, 2)] });
    app.viewer = null;
    app.activeConfig = { stl_files: ['car.stl'] };
    await app.updateDomainBoxVisualization(false);
    const readout = () => app._window.document.getElementById('cfg-domain-blockage-preview').textContent;
    assert.match(readout(), /Measuring the frontal area/);
    await new Promise((r) => setTimeout(r, 80));
    assert.equal(requests, 3, 'asked again while pending, then stopped');
    assert.match(readout(), /Blockage of this domain ≈ 2\.48 %/);

    // A newer request (the settings changed) takes over: the old recheck does not fire.
    requests = 0;
    app._window.fetch = async () => { requests += 1; return { ok: true, json: async () => replies[0] }; };
    await app.updateDomainBoxVisualization(false);
    app._domainBoxSeq += 1;
    await new Promise((r) => setTimeout(r, 40));
    assert.equal(requests, 1);
  } finally {
    Cls.BLOCKAGE_RECHECK_MS = saved;
    clearTimeout(app._blockageRecheck);
  }
});

function resetViewerStub(meshes) {
  const v = {
    stlMeshes: new Map(meshes.map((m) => [m, {}])),
    resets: 0,
    domainMin: null,
    removeSTL(f) { this.stlMeshes.delete(f); },
    clearSTLs() { this.stlMeshes.clear(); },
    resetToEmpty() { this.resets += 1; },
    getCombinedBoundingBox() { return this.stlMeshes.size ? { min: [0, 0, 0], max: [1, 1, 1] } : null; },
    updateDomainBox(min) { this.domainMin = min; },
    updateRefinementRegions() {},
    fitView() {},
  };
  return v;
}

test('removing the last STL chip resets the 3D view, even before its domain is drawn', async () => {
  const app = await makeApp('<div id="stl-chip-list"></div><span id="active-stl-count"></span>');
  app.syncConfigToJsonDrawer = () => {};
  app.showToast = () => {};
  app.updateDomainBoxVisualization = async () => {}; // the domain reply has not come back (slow server)
  app.viewer = resetViewerStub(['car.stl', 'wing.stl']);
  app.activeConfig = { stl_files: ['car.stl', 'wing.stl'] };
  app.renderActiveSTLChips(app.activeConfig.stl_files);
  const remove = (name) => [...app._window.document.querySelectorAll('#stl-chip-list .btn-remove')]
    .find((b) => b.closest('[data-filename], .stl-chip, div')?.textContent.includes(name)).click();

  remove('wing.stl');
  assert.equal(app.viewer.resets, 0, 'a model is still shown: the camera stays');
  assert.deepEqual([...app.viewer.stlMeshes.keys()], ['car.stl']);
  remove('car.stl');
  assert.equal(app.viewer.resets, 1, 'the last model is gone: back to the start view');
  assert.equal(app.viewer.stlMeshes.size, 0);
  assert.equal(app.currentSTLBounds, null);
});

test('loading a config with no STLs resets the view only if a model was shown', async () => {
  const app = await makeApp();
  app.updateDomainBoxVisualization = async () => {};
  app.viewer = resetViewerStub(['car.stl']);
  await app._loadSTLsIntoViewer([], {});
  assert.equal(app.viewer.resets, 1);
  await app._loadSTLsIntoViewer([], {});
  assert.equal(app.viewer.resets, 1, 'already empty: the camera is left where the user put it');
});

test('a domain reply with nothing loaded clears the box without moving the camera', async () => {
  const app = await makeApp();
  app.viewer = resetViewerStub([]);
  app.viewer.domainMin = [-10, 0, -20];
  app._window.fetch = async () => ({ ok: true, json: async () => ({ domain_box: { min: [-2, 0, -9], max: [2, 5, 40] } }) });
  app.activeConfig = { case_name: 'c', stl_files: [] };
  await app.updateDomainBoxVisualization(false);
  assert.equal(app.viewer.domainMin, null);
  assert.equal(app.viewer.resets, 0, 'the reset belongs to removing the geometry, not to this reply');
});

test('a large upload asks for the domain before its display copy arrives, without stale bounds', async () => {
  const app = await makeApp();
  app.activeConfig = { stl_files: ['old_wing.stl'] };
  app.currentSTLBounds = { min: [0, 0, 0], max: [0.5, 0.2, 0.3] }; // the previous geometry's
  app.isGenericPlaceholder = () => false;
  app.renderActiveSTLChips = () => {};
  app.syncConfigToJsonDrawer = () => {};
  app.showToast = () => {};
  app.viewer = { addSTLFromArrayBuffer() {}, getCombinedBoundingBox: () => ({ min: [0, 0, 0], max: [4.6, 2, 1.4] }) };
  const domainCalls = [];
  app.updateDomainBoxVisualization = async () => { domainCalls.push(app.currentSTLBounds); };
  let releaseCopy;
  const copyGate = new Promise((r) => { releaseCopy = r; });
  let domainBeforeCopy = null;
  app._window.fetch = async (url) => {
    const u = String(url);
    if (u.includes('check-exists')) return { ok: true, json: async () => ({ exists: false }) };
    if (u.includes('/api/stl/upload')) return { ok: true, json: async () => ({ success: true }) };
    domainBeforeCopy = domainCalls.length; // the display copy is being fetched now
    await copyGate;
    return { ok: true, headers: { get: () => '0,0,0,4.6,2,1.4' }, arrayBuffer: async () => new ArrayBuffer(8) };
  };
  const big = { name: 'car.stl', size: 223 * 1024 * 1024, arrayBuffer: async () => new ArrayBuffer(8) };
  const done = app.handleSTLFiles([big]);
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(domainBeforeCopy, 1, 'the domain was requested before the display copy was fetched');
  assert.equal(domainCalls[0], null, 'the early request lets the server use the exact cached bounds');
  releaseCopy();
  await done;
  assert.equal(domainCalls.length, 2, 'refreshed once more after the model is drawn');
  assert.deepEqual(JSON.parse(JSON.stringify(domainCalls[1])), { min: [0, 0, 0], max: [4.6, 2, 1.4] });
});

test('a small upload still asks for the domain once, after the model is drawn', async () => {
  const app = await makeApp();
  app.activeConfig = { stl_files: [] };
  app.isGenericPlaceholder = () => false;
  app.renderActiveSTLChips = () => {};
  app.syncConfigToJsonDrawer = () => {};
  app.showToast = () => {};
  app.viewer = { addSTLFromArrayBuffer() {}, getCombinedBoundingBox: () => ({ min: [0, 0, 0], max: [1, 1, 1] }) };
  let calls = 0;
  app.updateDomainBoxVisualization = async () => { calls += 1; };
  app._window.fetch = async (url) => (String(url).includes('check-exists')
    ? { ok: true, json: async () => ({ exists: false }) }
    : { ok: true, json: async () => ({ success: true }) });
  await app.handleSTLFiles([{ name: 'wing.stl', size: 2 * 1024 * 1024, arrayBuffer: async () => new ArrayBuffer(8) }]);
  assert.equal(calls, 1);
});

test('STL chip eye button toggles 3D part visibility without removing it from config', async () => {
  const app = await makeApp('<div id="stl-chip-list"></div><span id="active-stl-count"></span>');
  const hidden = new Set();
  app.viewer = {
    highlighted: [],
    highlightSTL(f) { this.highlighted.push(f); },
    isSTLVisible(f) { return !hidden.has(f); },
    setSTLVisibility(f, v) { if (v) hidden.delete(f); else hidden.add(f); },
  };
  app.activeConfig = { stl_files: ['body.stl', 'wing.stl'] };
  app.renderActiveSTLChips(app.activeConfig.stl_files);

  const chips = [...app._window.document.querySelectorAll('#stl-chip-list .stl-chip')];
  const eyeBtn = chips[0].querySelector('.btn-toggle-vis');
  eyeBtn.click();
  assert.equal(hidden.has('body.stl'), true);
  assert.ok(chips[0].classList.contains('is-hidden'));
  assert.deepEqual(app.activeConfig.stl_files, ['body.stl', 'wing.stl']);
  assert.deepEqual(app.viewer.highlighted, [], 'eye toggle does not trigger highlight');

  eyeBtn.click();
  assert.equal(hidden.has('body.stl'), false);
  assert.ok(!chips[0].classList.contains('is-hidden'));
});

test('updateOverrideSectionBadges counts active overrides per collapsible inspector section', async () => {
  const app = await makeApp(`
    <div id="overrides-controls-container">
      <span data-mod-badge="mesh"></span>
      <span data-mod-badge="layers"></span>
      <span data-mod-badge="solver"></span>
      <span data-mod-badge="outputs"></span>
      <div class="form-group">
        <label for="cfg-override-grading">Background grading</label>
        <select id="cfg-override-grading" class="input"><option value="uniform">Uniform</option><option value="core" selected>Core</option></select>
      </div>
      <div class="form-group">
        <label for="cfg-override-basecell">Base cell</label>
        <input id="cfg-override-basecell" class="input" value="">
      </div>
    </div>
  `);
  app.activeConfig = {
    overrides: {
      mesh_params: { grading: 'core', base_cell_size: 0.08 },
      layers: { n_layers: 10 },
      solver: {},
    },
    field_outputs: { wall_shear_stress: true, y_plus: true, field_min_max: true, vorticity: true },
  };
  app.updateOverrideSectionBadges();
  const doc = app._window.document;
  assert.equal(doc.querySelector('[data-mod-badge="mesh"]').textContent, '2 set');
  assert.ok(doc.querySelector('[data-mod-badge="mesh"]').classList.contains('has-mods'));
  assert.equal(doc.querySelector('[data-mod-badge="layers"]').textContent, '1 set');
  assert.equal(doc.querySelector('[data-mod-badge="solver"]').textContent, '');
  assert.ok(!doc.querySelector('[data-mod-badge="solver"]').classList.contains('has-mods'));
  assert.equal(doc.querySelector('[data-mod-badge="outputs"]').textContent, '1 set');
  assert.ok(doc.getElementById('cfg-override-grading').classList.contains('is-overridden'));
  assert.ok(doc.getElementById('cfg-override-grading').parentElement.classList.contains('is-overridden'));
  assert.ok(!doc.getElementById('cfg-override-basecell').classList.contains('is-overridden'));
});

test('initFieldTooltips converts static hints to info buttons and keeps live readout hints inline', async () => {
  const app = await makeApp(`
    <form id="case-config-form">
      <div class="form-group">
        <label for="a">Expansion ratio</label>
        <input id="a" type="number">
        <span class="field-hint">Growth (<span id="cfg-expansion-preset-hint">fast 1.15</span>).</span>
      </div>
      <div class="form-group">
        <label for="b">Live readout</label>
        <input id="b" type="text">
        <span class="field-hint" id="cfg-effective-layers">8 layers</span>
      </div>
    </form>
  `);
  app.initFieldTooltips();
  const doc = app._window.document;
  const staticHint = doc.querySelector('#a').parentElement.querySelector('.field-hint');
  const liveHint = doc.getElementById('cfg-effective-layers');
  const helpBtn = doc.querySelector('#a').parentElement.querySelector('.field-help-btn');

  assert.ok(staticHint.classList.contains('is-tooltip-source'), 'static hint hidden for tooltip');
  assert.ok(!liveHint.classList.contains('is-tooltip-source'), 'live readout stays inline');
  assert.ok(helpBtn, 'compact ? button added to static field label');
  assert.equal(doc.querySelector('#b').parentElement.querySelector('.field-help-btn'), null);

  // Live updates to nested preset spans appear automatically when tooltip opens
  doc.getElementById('cfg-expansion-preset-hint').textContent = 'standard 1.10';
  helpBtn.dispatchEvent(new app._window.Event('focus'));
  const tip = doc.getElementById('studio-tooltip');
  assert.ok(tip.classList.contains('is-visible'));
  assert.equal(tip.textContent, 'Growth (standard 1.10).');

  // Clicking pins the tooltip open across mouseleave until clicked again or Escape
  helpBtn.click();
  assert.ok(helpBtn.classList.contains('is-pinned'));
  assert.ok(tip.classList.contains('is-visible'));
  helpBtn.dispatchEvent(new app._window.Event('mouseleave'));
  assert.ok(tip.classList.contains('is-visible'), 'pinned tooltip stays open on mouseleave');
  helpBtn.click();
  assert.ok(!helpBtn.classList.contains('is-pinned'));
  assert.ok(!tip.classList.contains('is-visible'));

  app.destroy();
  assert.equal(doc.getElementById('studio-tooltip'), null, 'destroy removes floating tooltip');
});

test('About modal opens from the navbar brand button and closes on button or Escape', async () => {
  const app = await makeApp(`
    <button id="btn-open-about">RapidFOAM</button>
    <div id="about-modal" style="display: none;">
      <div id="about-modal-backdrop"></div>
      <button id="btn-close-about">x</button>
      <button id="btn-done-about">Close</button>
    </div>
  `);
  app.bindAboutModal();
  const doc = app._window.document;
  const modal = doc.getElementById('about-modal');
  assert.equal(modal.style.display, 'none');
  doc.getElementById('btn-open-about').click();
  assert.equal(modal.style.display, 'flex');
  doc.getElementById('btn-close-about').click();
  assert.equal(modal.style.display, 'none');
  doc.getElementById('btn-open-about').click();
  assert.equal(modal.style.display, 'flex');
  doc.dispatchEvent(new app._window.KeyboardEvent('keydown', { key: 'Escape' }));
  assert.equal(modal.style.display, 'none');
});

test('renderRunSummary populates recipe & timing chips and hides when unavailable', async () => {
  const app = await makeApp(`
    <div id="telemetry-run-strip" style="display: none;">
      <div id="run-summary-recipe"></div>
      <div id="run-summary-timing"></div>
    </div>
  `);
  const doc = app._window.document;
  app.renderRunSummary({
    available: true,
    fidelity: 'standard',
    n_procs: 16,
    turbulence_model: 'kOmegaSST',
    blockage_pct: 0.5,
    grading: 'core R=8',
    base_cell_m: 0.102,
    y_plus_target: 40,
    ground_mode: 'moving',
    div_u: 'limitedLinearV 1',
    timing: { mesh_seconds: 660, solver_seconds: 3600, core_hours: 18.93 },
  });
  assert.equal(doc.getElementById('telemetry-run-strip').style.display, 'flex');
  const recipeHtml = doc.getElementById('run-summary-recipe').innerHTML;
  const timingHtml = doc.getElementById('run-summary-timing').innerHTML;
  assert.ok(recipeHtml.includes('standard'), recipeHtml);
  assert.ok(recipeHtml.includes('0.5% · core R=8'), recipeHtml);
  assert.ok(recipeHtml.includes('102 mm'), recipeHtml);
  assert.ok(timingHtml.includes('18.93 core-h'), timingHtml);

  app.renderRunSummary(null);
  assert.equal(doc.getElementById('telemetry-run-strip').style.display, 'none');
});

test('renderTelemetryAnalysis shows per-part share and pressure/viscous drag split', async () => {
  const app = await makeApp(`
    <table><tbody id="coeff-summary-tbody"></tbody></table>
    <span id="coeff-source-badge"></span><span id="ref-source-badge"></span>
    <table><tbody id="component-breakdown-tbody"></tbody></table>
    <table><tbody id="per-part-tbody"></tbody></table>
    <span id="reference-conditions"></span>
    <input id="ref-aref"><input id="ref-lref"><input id="ref-rho"><input id="ref-velocity">
    <input id="ref-cofr-x"><input id="ref-cofr-y"><input id="ref-cofr-z">
  `);
  app.renderTelemetryAnalysis({
    coefficients: { summary: {}, source: 'forceCoeffs' },
    components: {},
    reference: {},
    per_part: {
      front_wing: {
        drag: 10.0,
        drag_share_pct: 25.0,
        drag_pressure: 8.0,
        drag_viscous: 2.0,
        downforce: 120.0,
        downforce_share_pct: 60.0,
        ld: 12.0,
      },
    },
  });
  const rows = app._window.document.getElementById('per-part-tbody').innerHTML;
  assert.ok(rows.includes('25.0%'), rows);
  assert.ok(rows.includes('8.00 / 2.00'), rows);
  assert.ok(rows.includes('60.0%'), rows);
});

test('renderMeshQuality renders inline layer histogram bar and Pass 2 illegal faces note', async () => {
  const app = await makeApp(MESH_BODY);
  app.renderMeshQuality({
    ok: true,
    verdict: 'good',
    verdict_label: 'Good',
    target_layers: 8,
    stats: { cells: 1000 },
    metrics: [],
    layers: { body: { layers: 6.2, coverage: 0.78 } },
    first_layer: {
      available: true,
      body: { coverage: 0.9, faces: 100, histogram: { 0: 10, 4: 40, 8: 50 } },
      patches: { body: { coverage: 0.9, faces: 100, histogram: { 0: 10, 4: 40, 8: 50 } } },
    },
    layering: { available: true, illegal_faces: 3, has_illegal: true },
    patches: {},
    cell_types: {},
    note: 'ok',
  });
  const layerHtml = app._window.document.getElementById('mesh-layer-tbody').innerHTML;
  assert.ok(layerHtml.includes('layer-hist-bar'), layerHtml);
  assert.ok(layerHtml.includes('width:50%'), layerHtml);
  assert.ok(layerHtml.includes('width:40%'), layerHtml);
  const note = app._window.document.getElementById('mesh-quality-note-yplus').textContent;
  assert.ok(note.includes('Layering pass: 3 illegal faces remaining'), note);
});

test('initTelemetryHelp supports focus/hover preview and click-to-pin across mouseleave', async () => {
  const app = await makeApp(`
    <section id="telemetry-tab">
      <div class="panel" data-help="mesh">
        <div class="panel-header"><div class="panel-header-actions"></div></div>
      </div>
    </section>
  `);
  app.initTelemetryHelp();
  const doc = app._window.document;
  const btn = doc.querySelector('.info-btn');
  const pop = doc.getElementById('telemetry-help-popover');
  assert.ok(btn, 'info button injected');

  // Focus preview opens popover
  btn.dispatchEvent(new app._window.Event('focus'));
  assert.equal(pop.style.display, 'block');
  assert.ok(pop.textContent.includes('Mesh quality'));

  // Click pins it open and mouseleave does not dismiss it
  btn.click();
  assert.ok(btn.classList.contains('is-pinned'));
  btn.dispatchEvent(new app._window.Event('mouseleave'));
  assert.equal(pop.style.display, 'block');

  // Second click unpins and closes
  btn.click();
  assert.ok(!btn.classList.contains('is-pinned'));
  assert.equal(pop.style.display, 'none');
});

test('renderUpdateState shows navbar pill and Install vs Download button appropriately', async () => {
  const app = await makeApp(`
    <button id="btn-update-pill" style="display: none;">Update</button>
    <span id="about-update-status">Up to date</span>
    <button id="btn-install-update" style="display: none;">Install</button>
    <a id="link-download-update" href="#" style="display: none;">Download</a>
  `);
  const doc = app._window.document;
  const pill = doc.getElementById('btn-update-pill');
  const status = doc.getElementById('about-update-status');
  const installBtn = doc.getElementById('btn-install-update');
  const dlLink = doc.getElementById('link-download-update');

  // Auto-installable Velopack update
  app.renderUpdateState({
    checked: true,
    available: true,
    current_version: '1.9.0',
    latest_version: '1.10.0',
    can_auto_install: true,
    release_url: 'https://github.com/tadtapongc/RapidFOAM/releases/tag/v1.10.0',
  });
  assert.equal(pill.style.display, '');
  assert.equal(pill.textContent, 'Update v1.10.0');
  assert.equal(installBtn.style.display, '');
  assert.equal(dlLink.style.display, 'none');
  assert.ok(status.textContent.includes('1.10.0'));

  // Manual download fallback (dev / portable)
  app.renderUpdateState({
    checked: true,
    available: true,
    current_version: '1.9.0',
    latest_version: '1.10.0',
    can_auto_install: false,
    release_url: 'https://github.com/tadtapongc/RapidFOAM/releases/tag/v1.10.0',
  });
  assert.equal(installBtn.style.display, 'none');
  assert.equal(dlLink.style.display, '');
  assert.ok(dlLink.href.includes('v1.10.0'));

  // Up to date hides pill and buttons
  app.renderUpdateState({
    checked: true,
    available: false,
    current_version: '1.9.0',
    latest_version: '1.9.0',
  });
  assert.equal(pill.style.display, 'none');
  assert.equal(installBtn.style.display, 'none');
  assert.equal(dlLink.style.display, 'none');

  // Background download shows live percentage and transitions to one-click Restart to update
  app.renderUpdateState({
    checked: true,
    available: true,
    current_version: '1.10.0',
    latest_version: '1.11.0',
    can_auto_install: true,
    state: 'downloading',
    progress: 64,
    ready_to_restart: false,
  });
  assert.equal(pill.style.display, '');
  assert.equal(pill.textContent, 'Updating v1.11.0 · 64%');
  assert.equal(installBtn.disabled, true);
  assert.ok(status.textContent.includes('64%'));

  app.renderUpdateState({
    checked: true,
    available: true,
    current_version: '1.10.0',
    latest_version: '1.11.0',
    can_auto_install: true,
    state: 'ready',
    progress: 100,
    ready_to_restart: true,
  });
  assert.equal(pill.textContent, 'Restart to update (v1.11.0)');
  assert.equal(installBtn.textContent, 'Restart to update');
  assert.equal(installBtn.disabled, false);
  assert.ok(status.textContent.includes('ready'));
  app.destroy();
});

test('Easy Cluster Connect parses ssh commands, switches auth tabs, exports credential-free profile, and guards teammate jobs', async () => {
  const app = await makeApp(`
    <input id="ssh-host" value="">
    <input id="ssh-port" value="22">
    <input id="ssh-username" value="">
    <input id="ssh-member" value="">
    <input id="ssh-password" value="supersecret">
    <input id="ssh-passphrase" value="secretpass">
    <input id="ssh-keypath" value="">
    <input id="ssh-basepath" value="">
    <input id="ssh-remotepath" value="">
    <span id="ssh-workspace-preview"></span>
    <span id="ssh-profile-hint"></span>
    <select id="cfg-slurm-qos"><option value="cu_hpc">cu_hpc</option><option value="normal" selected>normal</option></select>
    <input id="cfg-slurm-partition" value="cpu">
    <input id="cfg-slurm-exclude" value="">
    <input id="cfg-slurm-source" value="">
    <input id="cfg-slurm-modules" value="">
    <button class="ssh-auth-tab active" data-auth-tab="password" aria-selected="true">Password</button>
    <button class="ssh-auth-tab" data-auth-tab="key" aria-selected="false">Private Key</button>
    <div id="ssh-auth-password-panel"></div>
    <div id="ssh-auth-key-panel" style="display: none;"></div>
    <table><tbody id="slurm-queue-tbody"></tbody></table>
  `);
  const doc = app._window.document;

  // 1. Pasting `ssh user@host -p 2222` splits cleanly into host, username, port.
  doc.getElementById('ssh-host').value = 'ssh clubuser@hpc.example.edu -p 2222';
  app.applySmartHostParse();
  assert.equal(doc.getElementById('ssh-host').value, 'hpc.example.edu');
  assert.equal(doc.getElementById('ssh-username').value, 'clubuser');
  assert.equal(doc.getElementById('ssh-port').value, '2222');

  // 2. Importing a club profile fills fields, overlays Slurm defaults, and updates workspace preview.
  app.activeConfig = { case_name: 'my_case', slurm: { qos: 'normal', partition: 'cpu' } };
  app.importClusterProfile({
    schema: 'rapidfoam-cluster-profile/v1',
    name: 'Team Club',
    host: 'hpc.example.edu',
    port: 22,
    username: 'clubuser',
    remote_base_path: '/work/project/escience/cudr',
    slurm: {
      qos: 'cu_hpc',
      exclude: 'cpu-dx360m4-[01-02]',
      openfoam_source: '/work/project/escience/Rapidamente/software/OpenFOAM-v2606/etc/bashrc',
    },
  });
  assert.equal(app.activeConfig.slurm.qos, 'cu_hpc');
  assert.equal(app.activeConfig.slurm.exclude, 'cpu-dx360m4-[01-02]');
  assert.equal(
    app.activeConfig.slurm.openfoam_source,
    '/work/project/escience/Rapidamente/software/OpenFOAM-v2606/etc/bashrc',
  );
  assert.equal(doc.getElementById('cfg-slurm-qos').value, 'cu_hpc');
  assert.equal(doc.getElementById('cfg-slurm-exclude').value, 'cpu-dx360m4-[01-02]');
  assert.equal(
    doc.getElementById('cfg-slurm-source').value,
    '/work/project/escience/Rapidamente/software/OpenFOAM-v2606/etc/bashrc',
  );
  app.clusterMemberName = 'Somchai';
  app.updateWorkspacePreview();
  assert.equal(doc.getElementById('ssh-workspace-preview').textContent, 'Workspace: /work/project/escience/cudr/somchai');

  // 3. Exported profile must NEVER include passwords, passphrases, or key paths.
  const exported = app.buildClusterProfileObject();
  assert.equal(exported.host, 'hpc.example.edu');
  assert.equal(exported.remote_base_path, '/work/project/escience/cudr');
  assert.equal('password' in exported, false);
  assert.equal('passphrase' in exported, false);
  assert.equal('key_path' in exported, false);
  assert.equal('key_data' in exported, false);

  // 4. Auth tab switch toggles panels cleanly.
  app.setSSHAuthTab('key');
  assert.equal(doc.getElementById('ssh-auth-password-panel').style.display, 'none');
  assert.equal(doc.getElementById('ssh-auth-key-panel').style.display, '');

  // 5. Shared-account queue table tags own vs teammate jobs.
  app.clusterMemberName = 'somchai';
  app.renderQueueTable([
    { job_id: '101', name: 'somchai_wing', partition: 'cpu', state: 'RUNNING', time_used: '5:00', time_limit: '4:00:00', reason: 'node1' },
    { job_id: '102', name: 'ploy_diffuser', partition: 'cpu', state: 'PENDING', time_used: '0:00', time_limit: '4:00:00', reason: '(Priority)' },
  ]);
  const rows = doc.querySelectorAll('#slurm-queue-tbody tr');
  assert.equal(rows.length, 2);
  assert.ok(rows[0].textContent.includes('Yours'));
  assert.ok(rows[1].textContent.includes('Teammate'));

  app.destroy();
});

test('Member workspace dropdown lets users pick existing names or create a new member', async () => {
  const app = await makeApp(`
    <input id="ssh-member" list="ssh-member-datalist" value="">
    <datalist id="ssh-member-datalist"></datalist>
    <div id="ssh-post-connect" style="display: none;">
      <div id="ssh-health-badges"></div>
      <div id="ssh-member-switcher-row" style="display: none;">
        <select id="ssh-existing-member-select"></select>
        <input id="ssh-new-member-input" style="display: none;" value="">
        <button id="btn-switch-member">Switch</button>
      </div>
      <div id="ssh-key-upgrade-row" style="display: none;"></div>
    </div>
  `);
  const doc = app._window.document;

  app.renderSSHPostConnect({
    host: 'hpc.chula.ac.th',
    remote_host: 'login01',
    remote_base_path: '/work/project/escience/Rapidamente',
    member_name: 'somchai',
    workspace_ready: true,
    slurm_available: true,
    openfoam_found: true,
    auth_mode: 'key',
    existing_members: ['ploy', 'somchai'],
  });

  const select = doc.getElementById('ssh-existing-member-select');
  const newInput = doc.getElementById('ssh-new-member-input');
  const btn = doc.getElementById('btn-switch-member');
  const values = Array.from(select.options).map((o) => o.value);
  assert.deepEqual(values, ['ploy', 'somchai', '__new__']);
  assert.equal(select.value, 'somchai');
  assert.equal(newInput.style.display, 'none');
  assert.equal(btn.textContent, 'Switch');

  // Selecting "+ Create new member…" reveals the inline input and updates button label.
  select.value = '__new__';
  app.syncMemberSwitcherMode();
  assert.equal(newInput.style.display, '');
  assert.equal(btn.textContent, 'Create & switch');

  // Even when the club folder is empty (no members yet), the dropdown appears in create mode.
  app.renderSSHPostConnect({
    host: 'hpc.chula.ac.th',
    remote_base_path: '/work/project/escience/Rapidamente',
    member_name: '',
    workspace_ready: true,
    slurm_available: true,
    openfoam_found: true,
    auth_mode: 'password',
    existing_members: [],
  });
  assert.equal(doc.getElementById('ssh-member-switcher-row').style.display, '');
  assert.equal(select.value, '__new__');
  assert.equal(newInput.style.display, '');
  assert.equal(btn.textContent, 'Create & switch');

  app.destroy();
});

test('SSH modal stays open after key connect when shared base path has member switcher', async () => {
  const app = await makeApp(`
    <div id="ssh-modal" style="display:flex"></div>
    <input id="ssh-host" value="escience0.sc.chula.ac.th" />
    <input id="ssh-port" value="22" />
    <input id="ssh-username" value="tadtapongc" />
    <input id="ssh-keypath" value="C:/Users/me/.ssh/id_ed25519" />
    <input id="ssh-basepath" value="/work/project/escience/Rapidamente" />
    <input id="ssh-remotepath" value="" />
    <div id="ssh-error-alert" style="display:none"></div>
    <div id="ssh-success-alert" style="display:none"></div>
    <button id="btn-connect-ssh-submit">Connect</button>
    <button id="btn-cancel-ssh">Cancel</button>
    <div id="ssh-post-connect" style="display:none">
      <div id="ssh-health-badges"></div>
      <div id="ssh-member-switcher-row" style="display:none">
        <select id="ssh-existing-member-select"></select>
        <input id="ssh-new-member-input" style="display:none" />
        <button id="btn-switch-member">Switch</button>
      </div>
      <div id="ssh-key-upgrade-row" style="display:none"></div>
    </div>
  `);
  const doc = app._window.document;
  app.clusterMemberName = 'tadtapongc';
  app._sshAuthTab = 'key';
  app.refreshQueue = () => {};
  app.loadCasesArchive = () => {};
  app.showToast = () => {};
  let scheduledClose = false;
  const origSetTimeout = globalThis.setTimeout;
  app._window.setTimeout = (fn, ms) => { scheduledClose = true; return origSetTimeout(fn, ms); };
  app._window.fetch = async () => ({
    ok: true,
    json: async () => ({
      connected: true,
      remote_host: 'escience0.sc.chula.ac.th',
      remote_base_path: '/work/project/escience/Rapidamente',
      remote_repo_path: '/work/project/escience/Rapidamente/tadtapongc',
      member_name: 'tadtapongc',
      existing_members: ['ploy', 'tadtapongc'],
      workspace_ready: true,
      slurm_available: true,
      openfoam_found: true,
      auth_mode: 'key',
    }),
  });

  await app.submitSSHConnect();
  assert.equal(scheduledClose, false, 'modal must stay open so user can switch/create member');
  assert.equal(doc.getElementById('ssh-modal').style.display, 'flex');
  assert.equal(doc.getElementById('ssh-member-switcher-row').style.display, '');
  assert.equal(doc.getElementById('btn-cancel-ssh').textContent, 'Done');
  app.destroy();
});

test('Cases Archive renders Delete button enabled on finished cases and disabled while running', async () => {
  const app = await makeApp(`
    <span id="archive-count-badge"></span>
    <table><tbody id="archive-tbody"></tbody></table>
  `);
  const doc = app._window.document;
  app.archiveCases = [
    { name: 'somchai_done', status: 'Converged', converged: true, location: 'Cluster', modified: '2026-12-16' },
    { name: 'somchai_busy', status: 'Solving', converged: false, location: 'Cluster', modified: '2026-12-16' },
  ];
  app.renderCasesArchiveTable();

  const btns = doc.querySelectorAll('#archive-tbody .btn-delete-case');
  assert.equal(btns.length, 2);
  assert.equal(btns[0].disabled, false);
  assert.equal(btns[1].disabled, true);

  // Filtered-empty state uses dedicated centered empty row (not right-aligned actions cell).
  app.currentArchiveFilter = 'failed';
  app.renderCasesArchiveTable();
  assert.ok(doc.querySelector('#archive-tbody tr.archive-empty-row td.archive-empty-cell[colspan="7"]'));
  assert.match(doc.querySelector('#archive-tbody .archive-empty-title').textContent, /No matching/);

  // Truly empty archive shows onboarding hint.
  app.currentArchiveFilter = 'all';
  app.archiveCases = [];
  app.renderCasesArchiveTable();
  assert.match(doc.querySelector('#archive-tbody .archive-empty-title').textContent, /No simulation cases yet/);
  app.destroy();
});
