/**
 * OpenFOAM Case Generator Studio - Main Application Controller
 */

const TELEMETRY_HELP = {
  trust: {
    title: 'Can I trust this result?',
    html: `<p>One verdict from the checks below. <strong>Usable</strong> follows exactly the rule of the benchmark scoring
      (<code>evaluate_case</code>): not diverged, forces present, no fatal mesh defect, surface passed.</p>
      <ul>
        <li><strong>FAIL</strong> blocks use: divergence, a fatal mesh defect (open patches, negative volume, skewness &gt; 6,
          non-orthogonality &gt; 75) or a failed surfaceCheck.</li>
        <li><strong>WARN</strong> does not block but needs a look: not converged at endTime, a force still drifting 2 % or more,
          k/omega still clipped near the end of the run, y+ off target.</li>
        <li><strong>INFO</strong> is a slow drift (0.5–2 %), common in steady RANS.</li>
        <li>Refreshed every third telemetry poll (about 15 s).</li>
      </ul>`,
  },
  kpis: {
    title: 'KPI Metrics',
    html: `<p>Averaged over the last 200 iterations (not the final instant).</p>
      <ul>
        <li><strong>Downforce / Drag</strong> — force in Newtons on the configured axes; the sub-line is the ±% variation over the window.</li>
        <li><strong>Trend line</strong> — fitted drift of the force over the last 1000 iterations (at most half the run), and the spread of the averaged value between four blocks of the window. A run can pass the ±% criterion and still drift; <strong>drifting</strong> marks 2 % or more.</li>
        <li><strong>L/D</strong> — downforce ÷ drag (aero efficiency), higher is better.</li>
        <li><strong>Cd / Cl</strong> — speed-independent coefficients: <code>C = F / (0.5·ρ·V²·Aref)</code>.</li>
        <li><strong>Solver iteration</strong> — current iteration and status.</li>
      </ul>`,
  },
  forces: {
    title: 'Aerodynamic force history',
    html: `<p>Downforce (left axis, N) and Drag (right axis, N) versus iteration.</p>
      <ul>
        <li>Faint lines = every raw iteration; <strong>bold lines</strong> = 35-iteration moving average. Read the bold lines.</li>
        <li>The shaded band is the <strong>±0.5% convergence window</strong> around the average. Inside the band means forces are stable.</li>
        <li>Expect a fast rise/fall early, then a flat horizontal trend.</li>
      </ul>`,
  },
  coefficients: {
    title: 'Aerodynamic coefficients',
    html: `<p>Dimensionless force and moment coefficients versus iteration.</p>
      <ul>
        <li><strong>Cd</strong> drag, <strong>Cl</strong> lift/downforce, <strong>Cs</strong> side force.</li>
        <li><strong>CmPitch / CmRoll / CmYaw</strong> moment coefficients (click legend entries to show hidden ones).</li>
        <li>Values should flatten. Cs ≈ 0 for straight-line running; a non-zero value suggests asymmetry.</li>
      </ul>`,
  },
  components: {
    title: 'Pressure vs Viscous Breakdown',
    html: `<p>Latest iteration's split of each component into pressure and viscous parts.</p>
      <ul>
        <li>Bars: <code>Fx, Fy, Fz</code> in N and <code>Mx, My, Mz</code> in N·m (raw CAD axes).</li>
        <li><code>Total = Pressure + Viscous</code>. Moments are about <strong>CofR</strong>.</li>
        <li>Aerodynamic bodies are usually pressure-dominated; a large viscous share implies friction/separation.</li>
      </ul>`,
  },
  residuals: {
    title: 'Equation residuals',
    html: `<p>Initial residual of each equation per outer iteration (logarithmic scale).</p>
      <ul>
        <li>Lines: <code>p, Ux, Uy, Uz, k, omega</code>. Each gridline is 10×.</li>
        <li>Expect a downward trend flattening near <code>1e-5</code> or lower.</li>
        <li>A curve stuck high or rising means that equation is not converging.</li>
      </ul>`,
  },
  solver: {
    title: 'Solver health',
    html: `<p>Continuity, linear-solver effort, and timing from <code>log.simpleFoam</code>.</p>
      <ul>
        <li><strong>Continuity (global)</strong> — per-step mass imbalance (dimensionless, can be negative). Healthy is &lt; 1e-4; &gt; 1e-2 is high.</li>
        <li><strong>Linear Iterations / step</strong> — linear-solver iterations summed over p/U/k/omega. Steady and low is good; a jump means a harder system.</li>
        <li><strong>Iterations/sec, Elapsed, ETA</strong> — throughput and projected time to <code>endTime</code> (upper bound; the run may auto-stop earlier on convergence).</li>
      </ul>`,
  },
  'coeff-summary': {
    title: 'Coefficient summary',
    html: `<p>Tabular view of the coefficients.</p>
      <ul>
        <li><strong>Latest</strong> — last iteration value.</li>
        <li><strong>Window Avg</strong> — mean over the trailing 200 iterations (the value to quote).</li>
        <li><strong>Variation</strong> — relative standard deviation over that window; below ~0.5% means converged.</li>
        <li>The subtitle shows the source: solver <code>forceCoeffs</code>, recomputed from your reference overrides, or computed from config refs.</li>
      </ul>`,
  },
  'component-table': {
    title: 'Force & Moment Breakdown',
    html: `<p>Numerical version of the breakdown chart, averaged over the trailing 200 iterations (same basis as the KPI cards).</p>
      <ul>
        <li>Rows: <code>Fx, Fy, Fz</code> (N) and <code>Mx, My, Mz</code> (N·m).</li>
        <li><code>Total = Pressure + Viscous</code>.</li>
        <li>The subtitle lists the reference conditions (ρ, U, Aref, dynamic pressure) used for coefficients.</li>
      </ul>`,
  },
  references: {
    title: 'Reference values (post-run)',
    html: `<p>Recalculate coefficients without re-running the solver.</p>
      <ul>
        <li>Edit <code>Aref</code>, <code>lRef</code>, <code>ρ</code>, <code>V</code>, or <code>CofR</code>, then Apply.</li>
        <li>Coefficients are recomputed from raw forces: <code>C = F / (0.5·ρ·V²·Aref)</code>; moments use <code>lRef</code> and a parallel-axis shift for <code>CofR</code>.</li>
        <li>Blank fields use the case config; <strong>Reset</strong> returns to the solver's values.</li>
      </ul>`,
  },
  logs: {
    title: 'Solver & Meshing Log Console',
    html: `<p>Raw tail of an OpenFOAM log file selected with the dropdown.</p>
      <ul>
        <li>Use it for continuity errors, mesh-quality warnings, <code>FOAM FATAL ERROR</code>, or why a run stopped.</li>
        <li><strong>Tail Latest</strong> refreshes; <strong>Copy</strong> copies the console text.</li>
      </ul>`,
  },
  aero3d: {
    title: '3D Aero Load',
    html: `<p>Force and moment vectors drawn on the model at <strong>CofR</strong>.</p>
      <ul>
        <li><strong>Force</strong> — resultant aerodynamic force; <strong>Components</strong> splits it into drag / downforce / side on your configured axes.</li>
        <li><strong>Moment</strong> — resultant moment about CofR (pitch/roll/yaw).</li>
        <li><strong>Scale</strong> adjusts arrow length; values are proportional (auto-normalized to the model size).</li>
        <li>Arrows and vectors use the case's CAD axes, so they align with the geometry.</li>
      </ul>`,
  },
  aero2d: {
    title: '2D Aero Load (Side View)',
    html: `<p>Free-body side view of the car at <strong>CofR</strong>.</p>
      <ul>
        <li><strong>Drag</strong> (red, horizontal) and <strong>Downforce</strong> (cyan, vertical) arrows on the flow–vertical plane.</li>
        <li><strong>Pitch</strong> (violet arc) — the pitching moment about the lateral axis [N·m]; direction shows the rotation sense.</li>
        <li>The silhouette is the actual STL projected onto the side plane; the blue dot is CofR.</li>
        <li><strong>CoP / Aero balance</strong> (amber line): enter the <em>wheelbase</em> and <em>static front weight %</em> (or set them in the case config) to compute the center of pressure and the front/rear aero load split. Assumes CofR is at the CoG.</li>
        <li>Forces are full-car (symmetry-corrected). Use <strong>Scale</strong> to resize the arrows.</li>
      </ul>`,
  },
  'run-summary': {
    title: 'Run summary & stage timing',
    html: `<p>Snapshot of how this case was configured and how long each stage took.</p>
      <ul>
        <li><strong>Left (recipe)</strong> — fidelity preset, MPI cores, turbulence model, domain blockage &amp; background grading (<code>core R=N</code> or <code>uniform</code>), base cell size, target <code>y+</code>, ground BC, and momentum convection scheme from <code>case_config.json</code>.</li>
        <li><strong>Right (timing)</strong> — wall-clock mesh time, solve time, and total compute cost (<code>wall × cores</code> in core-hours) read from <code>log.timing</code>.</li>
      </ul>`,
  },
  'per-part': {
    title: 'Build-up by component',
    html: `<p>Per-part trailing-window aerodynamic contribution from each <code>forces_&lt;part&gt;</code> function object (multi-part STLs only).</p>
      <ul>
        <li><strong>% Drag / % DF</strong> — share of the case's total window-averaged drag and downforce (negative % means that part opposes the net force).</li>
        <li><strong>Drag P / V</strong> — pressure vs viscous (skin-friction) drag split in N. Pressure-dominated drag indicates separation or induced drag.</li>
        <li><strong>L/D</strong> — component aerodynamic efficiency (<code>|Downforce / Drag|</code>).</li>
      </ul>`,
  },
  surface: {
    title: 'Surface integrity',
    html: `<p>Pre-meshing geometry check from OpenFOAM's <code>surfaceCheck</code> (report-only unless <em>Enforce</em> is enabled).</p>
      <ul>
        <li><strong>Surface</strong> — whether the STL is watertight (<code>closed</code>). Symmetry half-models are expected to be open along the cut plane.</li>
        <li><strong>Illegal triangles / Self-intersections</strong> — degenerate or overlapping CAD triangles that can stall snapping or layer addition.</li>
        <li><strong>Unconnected parts</strong> — separate closed shells detected inside the STL(s).</li>
      </ul>`,
  },
  mesh: {
    title: 'Mesh quality',
    html: `<p>Final mesh health from <code>checkMesh</code>, <code>snappyHexMesh</code>, <code>first_layer.json</code>, and <code>yPlus</code>.</p>
      <ul>
        <li><strong>checkMesh metrics</strong> — non-orthogonality, skewness, aspect ratio, determinant, interpolation weight, volume ratio, and concave cells graded against the case's quality limits.</li>
        <li><strong>Boundary layers</strong> — mean layers achieved vs target, <strong>First layer</strong> % of wetted faces carrying ≥ 1 prism layer (bar: light = full target, grey = partial, dark = 0 layers), thickness fraction, and realised <code>y+</code> vs target.</li>
        <li><strong>Layering pass note</strong> — reports whether Pass 2 finished with <code>0 illegal faces</code> or left illegal faces behind.</li>
      </ul>`,
  },
  gridstudy: {
    title: 'Grid independence',
    html: `<p>Compares three meshes of a case to check the forces are mesh-converged.</p>
      <ul>
        <li>Enter the case <strong>base</strong> name (e.g. <code>wing</code>) and Run. It first looks for a <strong>refinement ladder</strong> (<code>wing_cpl20</code>, <code>wing_cpl30</code>, <code>wing_cpl45</code>) — a valid ladder where only mesh density varies — and otherwise for the fidelity cases <code>wing_fast</code> / <code>wing_standard</code> / <code>wing_fine</code>.</li>
        <li>Local cases and, when the cluster is connected, cluster-only levels are both included — a submitted study can be analysed without downloading it first.</li>
        <li>The mode badge shows which was found. The table lists the trailing-window Cd/Cl and cell count per level, the standard→fine deltas, and a Richardson order <em>p</em>.</li>
        <li>Verdict: <strong>grid-independent</strong> when Cd changes &lt; 3% and Cl &lt; 5% between the two finest levels.</li>
        <li>Levels with no solver output yet are shown as awaiting data, and the verdict degrades to <strong>insufficient-data</strong> until three levels have run. For a refinement ladder, that the pinned near-wall/solver settings agree is reported below the verdict.</li>
      </ul>`,
  },
};

// STLs above this size are not parsed in the page: the server sends a display copy (routers/stl.py,
// PREVIEW_MIN_BYTES).
const LARGE_STL_BYTES = 40 * 1024 * 1024;

class CFDApp {
  /** Signed up direction of a case: opposite to its downforce axis ('-y' -> '+y', '-z' -> '+z'). */
  static upFromDownforce(downforceAxis) {
    const m = /^([+-]?)([xyz])$/i.exec(String(downforceAxis || '-y').trim());
    if (!m) return '+y';
    return `${m[1] === '+' ? '-' : '+'}${m[2].toLowerCase()}`;
  }

  /** Label a force along the downforce axis: positive is downforce, negative is lift. */
  static liftWord(value) {
    return value >= 0 ? `Downforce ${value.toFixed(0)} N` : `Lift ${(-value).toFixed(0)} N`;
  }

  constructor() {
    this.viewer = null;
    this.charts = null;
    this.clusterConnected = false;
    // The session was up and the server now reports it down: keep polling so it can come back.
    this.clusterLost = false;
    this.pollInterval = null;
    this.telemetryPollingActive = true;
    this.telemetryRefOverrides = {};
    this.balanceOverrides = {};
    this.telemetryRequestId = 0;
    this.telemetryInFlight = false;
    this._telemetryInFlightTimer = null;
    this._queueRefreshInFlight = false;
    // Cluster & jobs: cores/memory per job, QoS usage and free capacity per node (POST /api/cluster/resources).
    this._resources = null;
    this._resourcesAt = 0;
    this._resourcesInFlight = false;
    this._lastQueueJobs = [];
    this.telemetryViewer = null;
    this.telemetryLayer = null;
    this.telemetry3dCase = null;
    this.telemetry3dModelSize = 1;
    this._telemetry3dPayload = null;
    this._telemetry3dStlFiles = [];
    this.telemetry3dExpanded = false;
    try {
      this.telemetry3dExpanded = window.localStorage.getItem('rapidfoam.telemetry3d') === '1';
    } catch (err) { /* storage unavailable */ }
    this.telemetry2dExpanded = false; // hidden by default, like the 3D view
    try {
      this.telemetry2dExpanded = window.localStorage.getItem('rapidfoam.telemetry2d') === '1';
    } catch (err) { /* storage unavailable */ }
    this._telemetry2dData = null;
    this._telemetry2dPendingCase = null;
    this.telemetry2dView = null;
    this.telemetry2dCase = null;
    this._telemetry2dStlFiles = [];
    this._telemetry2dGeomCache = new Map();
    this.archiveCases = [];
    this.currentArchiveFilter = 'all';
    this.archiveSearchTerm = '';
    this.isSyncingFromJson = false;
    this.currentSTLName = null;
    this.downloadStates = new Map();
    this.downloadPollTimer = null;
    this.fidelityPresets = null;
    this.gridStudyDefaults = null;
    this.runMode = 'normal';
    this.layerPreviewTimer = null;

    this.activeConfig = {
      case_name: "my_case",
      stl_files: ["geometry.stl"],
      stl_dir: "stl",
      case_dir: "cases",
      fidelity: "standard",
      flow: {
        velocity: 16.67,
        direction: "-z",
        ground_mode: "moving",
      },
      outputs: {
        drag_axis: "-z",
        downforce_axis: "-y",
      },
      domain_box: "auto",
      symmetry_plane: 0.0,
      ground_clearance: 0.035,
      domain_faces: {
        "-x": "symmetry",
        "+x": "farField",
        "-y": "ground",
        "+y": "farField",
        "+z": "inlet",
        "-z": "outlet",
      },
      parallel: {
        n_procs: 32,
        method: "scotch",
      },
      slurm: {
        qos: "cu_hpc",
        partition: "cpu",
        exclude: "cpu-dx360m4-[01-02]",
        nodes: 1,
        openfoam_module: [
          "GCC/11.3.0",
          "OpenMPI/4.1.4-GCC-11.3.0"
        ],
        openfoam_source: "$HOME/OpenFOAM/OpenFOAM-v2606/etc/bashrc",
      },
      _comment_overrides: "Expert overrides — all fields below have built-in defaults in fidelity presets. Uncomment only if manual tuning is needed.",
      _optional_overrides_example: {
        solver: {
          _end_time: 2500,
          _write_interval: 500,
          _purge_write: 2,
          _reconstruct: "latest",
        },
        force_refs: {
          _Aref: 1.0,
          _lRef: 1.0,
          _CofR: [0.0, 0.0, 0.0],
        },
        mesh_params: {
          _base_cell_size: 0.10,
          _surface_level: [4, 5],
          _edge_level: 6,
          _near_wake_level: 3,
          _far_wake_level: 1,
          _auto_size: false,
          _auto_gap: true,
          _feature_cells: 4,
          _max_surface_level: 7,
        },
        layers: {
          _n_layers: 8,
          _expansion_ratio: 1.1,
          _first_layer_thickness: 0.3,
          _min_thickness: 0.05,
        },
        fluid: {
          _rho: 1.225,
          _nu: 1.516e-5,
        },
        turbulence: {
          _model: "kOmegaSST",
          _intensity: 0.005,
          _nut_ratio: 10,
        },
      }
    };

    this.init();
  }

  /**
   * Build an STLViewer only if it initialised fully. A half-initialised
   * viewer (missing container or unavailable Three.js) has null scene/camera
   * fields, so returning null here keeps every `if (this.viewer)` guard honest.
   */
  createSTLViewer(containerId) {
    if (typeof STLViewer === 'undefined') return null;
    const viewer = new STLViewer(containerId);
    if (!viewer || !viewer.available) {
      console.warn(`3D viewer '${containerId}' unavailable (Three.js or container missing).`);
      return null;
    }
    return viewer;
  }

  showViewerUnavailableWarning() {
    const msg = document.getElementById('viewer-empty-msg');
    if (msg) {
      msg.style.display = 'block';
      msg.innerHTML = '<p>3D viewer unavailable — Three.js could not be loaded. '
        + 'Geometry setup still works; only the interactive preview is disabled.</p>';
    }
    this.showToast('3D viewer unavailable (Three.js failed to load).', 'warning');
  }

  async init() {
    // 1. Initialize components
    this.viewer = this.createSTLViewer('stl-viewer-container');
    if (!this.viewer) this.showViewerUnavailableWarning();
    this.charts = new TelemetryCharts();

    // 2. Bind UI event listeners
    this.bindNavigation();
    this.bindSubtabs();
    this.bindConfigFormInputs();
    this.initFieldTooltips();
    this.bindJsonDrawer();
    this.bindSTLUpload();
    this.bindSSHModal();
    this.bindPresetInfoModal();
    this.bindAboutModal();
    this.bindTelemetryEvents();
    this.initTelemetryHelp();
    this.applyTelemetry3DPanelState();
    this.initTelemetry2D();
    this.applyTelemetry2DPanelState();
    this.bindCasesArchiveEvents();

    // 3. Load initial data from backend
    const savedClusterCfg = await this.loadLocalClusterConfig();
    await this.checkClusterStatus();
    if (
      !this.clusterConnected
      && savedClusterCfg
      && savedClusterCfg.auto_connect !== false
      && savedClusterCfg.host
      && savedClusterCfg.username
      && (savedClusterCfg.key_path || savedClusterCfg.has_saved_password)
    ) {
      this.tryAutoConnectCluster();
    }
    await this.loadTemplatesList();
    // List the library only: the default config below picks and loads the STLs,
    // so loading them here as well would download and parse every file twice.
    await this.loadExistingSTLs(false);
    await this.loadFidelityPresets();
    // Automatically load configs/config.json as the default config
    const configLoaded = await this.loadConfigFile('config.json', true);
    if (!configLoaded) await this.loadAllActiveSTLsFromServer(true);
    this.applyClusterSlurmDefaults();
    await this.loadCasesArchive();
    await this.resumeActiveDownloads();
    this.loadAppInfo();
    this._updateCheckTimer = setTimeout(() => { this.checkForUpdates(false); }, 3000);

    // 5. Start background queue polling
    this.pollInterval = setInterval(() => {
      if (this.clusterConnected || this.clusterLost) {
        this.refreshQueue();
      }
      const activeTab = document.querySelector('.nav-tab.active');
      if (this.clusterConnected && activeTab && activeTab.dataset.tab === 'cluster-tab') {
        this.refreshResources();
      }
      if (this.telemetryPollingActive && !this.telemetryInFlight && activeTab && activeTab.dataset.tab === 'telemetry-tab') {
        this.pollTelemetry();
      }
    }, 5000);

    // 6. Browsers throttle timers in hidden tabs: check the session once when the tab is shown again.
    this._onVisibilityChange = () => {
      if (document.visibilityState === 'visible') this.checkClusterStatus();
    };
    document.addEventListener('visibilitychange', this._onVisibilityChange);

    // 7. Release WebGL contexts / timers when the page goes away.
    window.addEventListener('beforeunload', () => this.destroy());
  }

  // -------------------------------------------------------------
  // Navigation & Sub-Tabs
  // -------------------------------------------------------------
  bindNavigation() {
    const tabs = document.querySelectorAll('.nav-tab');
    tabs.forEach((tab) => {
      tab.addEventListener('click', () => {
        tabs.forEach((t) => {
          t.classList.remove('active');
          t.setAttribute('aria-selected', 'false');
        });
        tab.classList.add('active');
        tab.setAttribute('aria-selected', 'true');

        const targetId = tab.dataset.tab;
        document.querySelectorAll('.tab-pane').forEach((p) => p.classList.remove('active'));
        const pane = document.getElementById(targetId);
        if (pane) pane.classList.add('active');

        if (targetId === 'cluster-tab') this.refreshResources(true);
        if (targetId === 'config-tab' && this.viewer) {
          setTimeout(() => this.viewer.onResize(), 50);
        } else if (targetId === 'telemetry-tab') {
          if (this.telemetry3dExpanded) this.initTelemetryViewer();
          this.pollTelemetry();
          setTimeout(() => {
            ['forcesChart', 'coefficientsChart', 'componentsChart', 'residualsChart', 'solverHealthChart'].forEach((name) => {
              this.charts?.[name]?.resize();
            });
            this.telemetryViewer?.onResize();
            this.telemetry2dView?.resize();
          }, 60);
        } else if (targetId === 'cases-tab') {
          this.loadCasesArchive();
        }
      });
    });
  }

  bindSubtabs() {
    const subtabs = document.querySelectorAll('.sub-tab');
    subtabs.forEach((st) => {
      st.addEventListener('click', () => {
        subtabs.forEach((s) => s.classList.remove('active'));
        st.classList.add('active');

        const targetId = st.dataset.subtab;
        document.querySelectorAll('.subtab-content').forEach((sc) => sc.classList.remove('active'));
        const content = document.getElementById(targetId);
        if (content) content.classList.add('active');
      });
    });
  }

  // -------------------------------------------------------------
  // Bidirectional Config Synchronization
  // -------------------------------------------------------------
  bindConfigFormInputs() {
    // Fidelity cards (skip the grid-study card, which is handled as a run mode)
    const fidelityCards = document.querySelectorAll('#fidelity-cards-group .fidelity-card');
    fidelityCards.forEach((card) => {
      card.addEventListener('click', () => {
        if (card.dataset.mode === 'grid') {
          this.setRunMode('grid');
          return;
        }
        fidelityCards.forEach((c) => c.classList.remove('selected'));
        card.classList.add('selected');
        this._lastFidelityCard = card;
        const radio = card.querySelector('input[type="radio"]');
        if (radio) radio.checked = true;
        const fidelity = card.dataset.fidelity || 'standard';
        this.setRunMode('normal');
        this.updateOverridePlaceholders(fidelity);
        this.buildConfigFromVisualForm();
        this.scheduleLayerPreview();
      });
    });

    // Velocity slider <-> km/h <-> m/s dual-sync
    const sliderVel = document.getElementById('slider-velocity');
    const inputKmh = document.getElementById('cfg-flow-velocity-kmh');
    const inputMs = document.getElementById('cfg-flow-velocity-ms');

    if (sliderVel && inputKmh && inputMs) {
      sliderVel.addEventListener('input', (e) => {
        const kmh = parseFloat(e.target.value);
        inputKmh.value = kmh.toFixed(1);
        inputMs.value = (kmh / 3.6).toFixed(2);
      });

      inputKmh.addEventListener('input', (e) => {
        const kmh = parseFloat(e.target.value) || 0;
        sliderVel.value = Math.min(Math.max(kmh, 5), 150);
        inputMs.value = (kmh / 3.6).toFixed(2);
      });

      inputMs.addEventListener('input', (e) => {
        const ms = parseFloat(e.target.value) || 0;
        const kmh = ms * 3.6;
        inputKmh.value = kmh.toFixed(1);
        sliderVel.value = Math.min(Math.max(kmh, 5), 150);
      });
    }

    // Domain selector: auto, auto + blockage target, or custom coordinates. Picking the blockage
    // option with an empty target fills in the usual 0.5 % before the form is read (this listener
    // runs before the form-wide one the event bubbles to).
    const domainBoxSel = document.getElementById('cfg-domain-box');
    if (domainBoxSel) {
      domainBoxSel.addEventListener('change', () => {
        if (domainBoxSel.value === 'blockage' && !this.getVal('cfg-domain-blockage')) {
          this.setVal('cfg-domain-blockage', CFDApp.DEFAULT_BLOCKAGE_PCT);
        }
        this.updateDomainModeUI();
      });
    }

    // Overrides clear all button & inspector expand/collapse toggle
    document.getElementById('btn-clear-all-overrides')?.addEventListener('click', () => {
      this.clearAllOverrides();
    });
    const toggleAllBtn = document.getElementById('btn-toggle-all-overrides');
    if (toggleAllBtn) {
      toggleAllBtn.addEventListener('click', () => {
        const sections = Array.from(document.querySelectorAll('#overrides-controls-container details.inspector-section'));
        if (!sections.length) return;
        const anyClosed = sections.some((el) => !el.open);
        sections.forEach((el) => { el.open = anyClosed; });
        toggleAllBtn.textContent = anyClosed ? 'Collapse all' : 'Expand all';
      });
    }

    // Refinement boxes: editor buttons, live draft preview, row actions.
    document.getElementById('cfg-refbox-save')?.addEventListener('click', () => this.saveRefBox());
    document.getElementById('cfg-refbox-new')?.addEventListener('click', () => this.newRefBoxAroundGeometry());
    document.getElementById('cfg-refbox-cancel')?.addEventListener('click', () => this.clearRefBoxForm());
    CFDApp.REFBOX_FIELDS.forEach((id) => {
      document.getElementById(id)?.addEventListener('input', () => this.previewDraftRefBox());
    });
    document.getElementById('cfg-refbox-tbody')?.addEventListener('click', (e) => {
      const edit = e.target.closest('[data-refbox-edit]');
      if (edit) { this.editRefBox(edit.getAttribute('data-refbox-edit')); return; }
      const del = e.target.closest('[data-refbox-remove]');
      if (del) { this.removeRefBox(del.getAttribute('data-refbox-remove')); return; }
      const row = e.target.closest('tr[data-refbox]');
      if (row) this.viewer?.highlightRegion?.(row.getAttribute('data-refbox'));
    });

    // Per-surface mesh_regions override: apply button + delegated clear buttons.
    document.getElementById('cfg-region-add')?.addEventListener('click', () => {
      this.applyMeshRegionOverride();
    });
    document.getElementById('cfg-per-surface-tbody')?.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-clear-region]');
      if (btn) this.clearMeshRegionOverride(btn.getAttribute('data-clear-region'));
    });

    // Ground level style selector (2 + 1 styles)
    const groundStyleSelect = document.getElementById('cfg-ground-style');
    groundStyleSelect?.addEventListener('change', (e) => {
      const val = e.target.value;
      const groupRel = document.getElementById('group-ground-relative');
      const groupAbs = document.getElementById('group-ground-absolute');
      if (groupRel) groupRel.style.display = val === 'relative' ? 'block' : 'none';
      if (groupAbs) groupAbs.style.display = val === 'absolute' ? 'block' : 'none';
    });

    // Boundary-layer near-wall target selector
    document.getElementById('cfg-override-layer-mode')?.addEventListener('change', () => {
      this.updateLayerModeUI();
      this.scheduleLayerPreview();
    });

    // Generic input change listeners on all visual inputs. These are the only
    // form-wide listeners: the controls above update their sibling inputs and let
    // the event bubble here, and buildConfigFromVisualForm schedules the (debounced)
    // domain-box refresh, which also renders the layer preview.
    const form = document.getElementById('case-config-form');
    if (form) {
      form.addEventListener('input', () => this.buildConfigFromVisualForm());
      form.addEventListener('change', () => this.buildConfigFromVisualForm());
    }

    // Action buttons
    document.getElementById('btn-validate-config')?.addEventListener('click', () => this.validateCurrentConfig());
    document.getElementById('btn-save-config')?.addEventListener('click', () => this.saveCurrentConfig(false));
    document.getElementById('btn-generate-local')?.addEventListener('click', () => this.generateCaseLocally());
    document.getElementById('cfg-study-levels')?.addEventListener('input', () => this.renderStudyPreview());
    document.getElementById('cfg-case-name')?.addEventListener('input', () => this.renderStudyPreview());
    document.getElementById('cfg-study-corefine')?.addEventListener('change', () => this.renderStudyPreview());
    document.getElementById('cfg-study-base-preset')?.addEventListener('change', () => {
      const base = this.getVal('cfg-study-base-preset');
      if (base) this.activeConfig.fidelity = base;
      // The preset governs the pinned near-wall layers and end time for the
      // study. Clear any layer/solver override fields that would otherwise
      // shadow the newly selected preset in the generated overrides block.
      const shadowed = [
        'cfg-override-solver-endtime',
        'cfg-override-layer-nlayers',
        'cfg-override-layer-yplus',
        'cfg-override-layer-expansion',
      ];
      shadowed.forEach((id) => this.setVal(id, ''));
      this.updateOverridePlaceholders(base || 'standard');
    });
    document.getElementById('btn-submit-case')?.addEventListener('click', () => this.saveCurrentConfig(true));

    document.getElementById('btn-reset-defaults')?.addEventListener('click', async () => {
      const res = await this.showConfirmDialog({
        title: 'Reset configuration',
        message: 'Reset all fields to configs/config.json? Any unsaved edits in the form will be replaced.',
        confirmText: 'Reset',
        confirmClass: 'btn-warning',
      });
      if (res.action !== 'cancel') {
        await this.loadConfigFile('config.json');
        this.showToast('Reset to configs/config.json', 'info');
      }
    });

    // Template loader (auto-loads on change)
    const selectTemplate = document.getElementById('select-template');
    selectTemplate?.addEventListener('change', async (e) => {
      if (e.target.value) {
        await this.loadConfigFile(e.target.value);
      }
    });
    document.getElementById('btn-load-template')?.addEventListener('click', async () => {
      if (selectTemplate && selectTemplate.value) {
        await this.loadConfigFile(selectTemplate.value);
      }
    });

    // Auto symmetry plane shortcut in Domain & Ground form
    document.getElementById('btn-auto-sym-inline')?.addEventListener('click', () => this.autoSymmetryPlaneCenter());
  }

  updateVisualFormFromConfig(cfg) {
    if (!cfg) return;

    // General
    this.setVal('cfg-case-name', cfg.case_name || 'my_case');

    const fidelity = cfg.fidelity || 'standard';
    document.querySelectorAll('#fidelity-cards-group .fidelity-card').forEach((card) => {
      const isGridCard = card.dataset.mode === 'grid';
      // In grid mode the Grid Study card stays selected; the base preset only
      // governs the pinned values, it must not steal the card highlight.
      const match = this.runMode === 'grid'
        ? isGridCard
        : (!isGridCard && card.dataset.fidelity === fidelity);
      card.classList.toggle('selected', match);
      const r = card.querySelector('input');
      if (r) r.checked = match;
    });

    // Flow
    const flow = cfg.flow || {};
    const velMs = flow.velocity !== undefined ? flow.velocity : 16.67;
    this.setVal('cfg-flow-velocity-ms', velMs);
    const kmh = velMs * 3.6;
    this.setVal('cfg-flow-velocity-kmh', kmh.toFixed(1));
    this.setVal('slider-velocity', Math.min(Math.max(kmh, 5), 150));
    this.setSelectValue('cfg-flow-direction', flow.direction || '-z');
    const rawGroundMode = (typeof flow.ground_mode === 'string' && flow.ground_mode.trim())
      ? flow.ground_mode.trim().toLowerCase()
      : (flow.ground === false ? 'slip' : 'moving');
    const flowGroundMode = (rawGroundMode === 'moving' || rawGroundMode === 'fixed' || rawGroundMode === 'slip')
      ? rawGroundMode
      : 'moving';
    this.setSelectValue('cfg-flow-ground-mode', flowGroundMode);

    // Outputs
    const outputs = cfg.outputs || {};
    this.setSelectValue('cfg-outputs-drag', outputs.drag_axis || '-z');
    this.setSelectValue('cfg-outputs-downforce', outputs.downforce_axis || '-y');

    // Domain & Boundaries: custom coordinates win (generation ignores blockage then); otherwise a
    // domain.blockage target selects the blockage option. The fraction is shown as percent.
    const blockage = Number(cfg.domain?.blockage);
    const hasBlockage = cfg.domain?.blockage != null && Number.isFinite(blockage) && blockage > 0;
    this.setVal('cfg-domain-blockage', hasBlockage ? Number((blockage * 100).toPrecision(10)) : '');
    if (typeof cfg.domain_box === 'object' && cfg.domain_box !== null) {
      this.setSelectValue('cfg-domain-box', 'custom');
      this.setVal('cfg-domain-min', JSON.stringify(cfg.domain_box.min || []));
      this.setVal('cfg-domain-max', JSON.stringify(cfg.domain_box.max || []));
    } else {
      this.setSelectValue('cfg-domain-box', hasBlockage ? 'blockage' : 'auto');
    }
    this.updateDomainModeUI();

    const sym = cfg.symmetry_plane !== undefined ? cfg.symmetry_plane : cfg._symmetry_plane;
    this.setVal('cfg-symmetry-plane', (sym === null || sym === undefined) ? '' : sym);

    // Ground Level Specification (2 + 1 Styles)
    const groupRel = document.getElementById('group-ground-relative');
    const groupAbs = document.getElementById('group-ground-absolute');

    if (cfg.ground_clearance !== undefined && cfg.ground_clearance !== null) {
      // Style 1: Relative Ride Height
      this.setSelectValue('cfg-ground-style', 'relative');
      this.setVal('cfg-ground-clearance', cfg.ground_clearance);
      if (groupRel) groupRel.style.display = 'block';
      if (groupAbs) groupAbs.style.display = 'none';
    } else if (cfg.ground_plane !== undefined && cfg.ground_plane !== null) {
      // Style 2: Absolute CAD Ground Plane
      this.setSelectValue('cfg-ground-style', 'absolute');
      this.setVal('cfg-ground-plane', cfg.ground_plane);
      if (groupRel) groupRel.style.display = 'none';
      if (groupAbs) groupAbs.style.display = 'block';
    } else {
      // Style 0 / None (Default in config.json): Touching CAD Bottom
      this.setSelectValue('cfg-ground-style', 'none');
      this.setVal('cfg-ground-clearance', cfg._ground_clearance !== undefined ? cfg._ground_clearance : 0.035);
      this.setVal('cfg-ground-plane', cfg._ground_plane !== undefined ? cfg._ground_plane : 0.0);
      if (groupRel) groupRel.style.display = 'none';
      if (groupAbs) groupAbs.style.display = 'none';
    }

    const faces = cfg.domain_faces || {};
    this.setSelectValue('cfg-face-neg-x', faces['-x'] || 'symmetry');
    this.setSelectValue('cfg-face-pos-x', faces['+x'] || 'farField');
    this.setSelectValue('cfg-face-neg-y', faces['-y'] || 'ground');
    this.setSelectValue('cfg-face-pos-y', faces['+y'] || 'farField');
    this.setSelectValue('cfg-face-pos-z', faces['+z'] || 'inlet');
    this.setSelectValue('cfg-face-neg-z', faces['-z'] || 'outlet');

    // Boundary patch names (fall back to defaults for display)
    const patches = cfg.patches || {};
    this.setVal('cfg-patch-inlet', patches.inlet ?? '');
    this.setVal('cfg-patch-outlet', patches.outlet ?? '');
    this.setVal('cfg-patch-ground', patches.ground ?? '');
    this.setVal('cfg-patch-walls', patches.walls ?? '');
    this.setVal('cfg-patch-symmetry', patches.symmetry ?? '');

    // Surface integrity check
    const surface = cfg.surface_check || {};
    this.setCheck('cfg-surface-enabled', surface.enabled !== false);
    this.setCheck('cfg-surface-enforce', surface.enforce === true);
    this.setCheck('cfg-surface-selfintersection', surface.check_self_intersection !== false);
    this.setCheck('cfg-surface-allowopen', surface.allow_open === true);
    this.setVal('cfg-surface-maxillegal', surface.max_illegal_triangles ?? '');
    this.setVal('cfg-surface-maxparts', surface.max_unconnected_parts ?? '');

    // Vehicle geometry
    const vehicle = cfg.vehicle || {};
    this.setVal('cfg-vehicle-wheelbase', vehicle.wheelbase ?? '');
    this.setVal('cfg-vehicle-frontpct', vehicle.front_weight_pct ?? '');

    // Parallel & SLURM
    const par = cfg.parallel || {};
    this.setSelectValue('cfg-parallel-procs', par.n_procs || 32);
    this.setSelectValue('cfg-parallel-method', par.method || 'scotch');

    const slurm = cfg.slurm || {};
    this.setSelectValue('cfg-slurm-qos', slurm.qos || 'cu_hpc');
    this.setVal('cfg-slurm-partition', slurm.partition || 'cpu');
    this.setVal('cfg-slurm-time', slurm.time ?? '');
    this.setVal('cfg-slurm-mem', slurm.mem_per_cpu ?? '');
    this.setVal('cfg-slurm-cpus', slurm.cpus_per_task ?? 1);
    const excludeText = Array.isArray(slurm.exclude)
      ? slurm.exclude.join(',')
      : (slurm.exclude ?? '');
    this.setVal('cfg-slurm-exclude', excludeText);
    const nodelistText = Array.isArray(slurm.nodelist)
      ? slurm.nodelist.join(',')
      : (slurm.nodelist ?? '');
    this.setVal('cfg-slurm-nodelist', nodelistText);
    this.setVal('cfg-slurm-source', slurm.openfoam_source || '$HOME/OpenFOAM/OpenFOAM-v2606/etc/bashrc');
    
    if (Array.isArray(slurm.openfoam_module)) {
      this.setVal('cfg-slurm-modules', slurm.openfoam_module.join(', '));
    } else if (slurm.openfoam_module) {
      this.setVal('cfg-slurm-modules', slurm.openfoam_module);
    } else {
      // null / absent means "load no modules": keep it that way on save.
      this.setVal('cfg-slurm-modules', '');
    }



    // Overrides handling: populate only overridden fields, leave others blank for preset fallback
    const overrides = cfg.overrides || {};
    const solver = overrides.solver || null;
    const monitor = overrides.monitor || cfg.monitor || null;
    const refs = overrides.force_refs || null;
    const meshParams = overrides.mesh_params || null;
    const layers = overrides.layers || null;
    const fluid = overrides.fluid || null;
    const turb = overrides.turbulence || null;

    // 1. Solver & Iterations (Priority 1: Most frequently adjusted)
    this.setVal('cfg-override-solver-endtime', solver?.end_time ?? '');
    this.setVal('cfg-override-solver-writeinterval', solver?.write_interval ?? '');
    this.setVal('cfg-override-solver-purgewrite', solver?.purge_write ?? '');
    const reconstructMode = (typeof solver?.reconstruct === 'string' && solver.reconstruct.trim())
      ? solver.reconstruct.trim().toLowerCase()
      : 'auto';
    this.setSelectValue('cfg-override-solver-reconstruct', reconstructMode);
    this.setVal('cfg-override-monitor-threshold', monitor?.threshold ?? '');
    this.setVal('cfg-override-monitor-window', monitor?.window ?? '');
    this.setVal('cfg-override-monitor-miniters', monitor?.min_iters ?? '');
    const failDivMode = monitor?.fail_on_divergence === true
      ? 'on'
      : (monitor?.fail_on_divergence === false ? 'off' : 'auto');
    this.setSelectValue('cfg-override-monitor-faildiv', failDivMode);

    // 2. Force References (Priority 2: Geometry scale & moment centers)
    this.setVal('cfg-override-ref-aref', refs?.Aref ?? '');
    this.setVal('cfg-override-ref-lref', refs?.lRef ?? '');
    if (Array.isArray(refs?.CofR) && refs.CofR.length >= 3) {
      this.setVal('cfg-override-ref-cofr-x', refs.CofR[0]);
      this.setVal('cfg-override-ref-cofr-y', refs.CofR[1]);
      this.setVal('cfg-override-ref-cofr-z', refs.CofR[2]);
    } else {
      this.setVal('cfg-override-ref-cofr-x', '');
      this.setVal('cfg-override-ref-cofr-y', '');
      this.setVal('cfg-override-ref-cofr-z', '');
    }

    // 3. Mesh Params (Priority 3: Discretization & wake boxes)
    this.setVal('cfg-override-basecell', meshParams?.base_cell_size ?? '');
    if (Array.isArray(meshParams?.surface_level) && meshParams.surface_level.length >= 2) {
      this.setVal('cfg-override-surf-min', meshParams.surface_level[0]);
      this.setVal('cfg-override-surf-max', meshParams.surface_level[1]);
    } else {
      this.setVal('cfg-override-surf-min', '');
      this.setVal('cfg-override-surf-max', '');
    }
    this.setVal('cfg-override-edge', meshParams?.edge_level ?? '');
    this.setVal('cfg-override-nearwake', meshParams?.near_wake_level ?? '');
    this.setVal('cfg-override-farwake', meshParams?.far_wake_level ?? '');
    const autoSizeMode = meshParams?.auto_size === true ? 'on' : (meshParams?.auto_size === false ? 'off' : 'auto');
    this.setSelectValue('cfg-override-autosize', autoSizeMode);
    const autoGapMode = meshParams?.auto_gap === true ? 'on' : (meshParams?.auto_gap === false ? 'off' : 'auto');
    this.setSelectValue('cfg-override-autogap', autoGapMode);
    this.setVal('cfg-override-featurecells', meshParams?.feature_cells ?? '');
    this.setVal('cfg-override-maxsurflevel', meshParams?.max_surface_level ?? '');
    const rawGrading = meshParams?.grading;
    this._preservedGrading = (rawGrading === 'auto' || Array.isArray(rawGrading)) ? rawGrading : null;
    this.setSelectValue('cfg-override-grading', rawGrading === 'core' ? 'core' : 'uniform');
    this.setVal('cfg-override-grading-ratio', meshParams?.grading_ratio ?? '');
    const groundGap = meshParams?.ground_gap && typeof meshParams.ground_gap === 'object' ? meshParams.ground_gap : {};
    this.setSelectValue('cfg-override-groundgap',
      groundGap.enabled === true ? 'on' : (groundGap.enabled === false ? 'off' : 'auto'));
    this.setVal('cfg-override-groundgap-level', groundGap.level ?? '');
    this.setVal('cfg-override-groundgap-parts', Array.isArray(groundGap.parts) ? groundGap.parts.join(', ') : '');

    // Feature extraction sits outside the overrides block: only show a value
    // when the loaded config actually differs from the default.
    const featureExtract = cfg.feature_extract || {};
    this.setVal('cfg-override-feature-angle', featureExtract.includedAngle ?? '');

    // 4. Boundary Layer Overrides (Priority 4: Wall y+ & inflation)
    let layerMode = 'auto';
    if (layers?.y_plus_target !== undefined && layers?.y_plus_target !== null) {
      layerMode = 'yplus';
    } else if (layers?.relativeSizes === false) {
      layerMode = 'absolute';
    } else if (layers?.first_layer_thickness !== undefined) {
      layerMode = 'relative';
    }
    this.setSelectValue('cfg-override-layer-mode', layerMode);
    const groundMode = layers?.ground_layers === true ? 'on' : (layers?.ground_layers === false ? 'off' : 'auto');
    this.setSelectValue('cfg-override-layer-ground', groundMode);
    const twoPassMode = layers?.two_pass === true ? 'on' : (layers?.two_pass === false ? 'off' : 'auto');
    this.setSelectValue('cfg-override-layer-twopass', twoPassMode);
    const yPlusFitValue = layers?.y_plus_fit;
    const yPlusFitMode = yPlusFitValue === true ? 'on' : (yPlusFitValue === false ? 'off' : 'auto');
    this.setSelectValue('cfg-override-layer-yplusfit', yPlusFitMode);
    this.setVal('cfg-override-layer-yplus', layers?.y_plus_target ?? '');
    this.setVal('cfg-override-layer-nlayers', layers?.n_layers ?? '');
    this.setVal('cfg-override-layer-expansion', layers?.expansion_ratio ?? '');
    this.setVal('cfg-override-layer-firstlayer', layers?.first_layer_thickness ?? '');
    this.setVal('cfg-override-layer-minthickness', layers?.min_thickness ?? '');
    this.setVal('cfg-override-layer-minratio', layers?.min_thickness_ratio ?? '');
    this.updateLayerModeUI();

    // 5. Fluid Properties (Priority 5: Ambient medium)
    this.setVal('cfg-override-fluid-rho', fluid?.rho ?? '');
    this.setVal('cfg-override-fluid-nu', fluid?.nu ?? '');

    // 6. Turbulence Modeling (Priority 6: Closure model)
    this.setSelectValue('cfg-override-turb-model', turb?.model ?? '');
    this.setVal('cfg-override-turb-intensity', turb?.intensity ?? '');
    this.setVal('cfg-override-turb-nut-ratio', turb?.nut_ratio ?? '');

    // 7. Diagnostic field outputs
    const fieldOut = cfg.field_outputs || {};
    this.setCheck('cfg-field-wall-shear', fieldOut.wall_shear_stress !== false);
    this.setCheck('cfg-field-yplus', fieldOut.y_plus !== false);
    this.setCheck('cfg-field-minmax', fieldOut.field_min_max !== false);
    this.setCheck('cfg-field-vorticity', fieldOut.vorticity === true);

    this.updateOverridePlaceholders(fidelity);

    // Render active STL chips (reconcile placeholders with available server geometries)
    const newStls = cfg.stl_files || [];
    if (this.availableSTLs && this.availableSTLs.length > 0) {
      const availableNames = new Set(this.availableSTLs.map((s) => s.filename));
      const validActive = newStls.filter((f) => availableNames.has(f));
      if (validActive.length > 0) {
        this.activeConfig.stl_files = validActive;
      } else if (newStls.length === 0) {
        // No geometry chosen yet (the shipped config): start empty rather than loading
        // whichever library file sorts first, which may be hundreds of MB.
        this.activeConfig.stl_files = [];
      } else if (!newStls.includes('geometry.stl')) {
        this.activeConfig.stl_files = newStls;
      } else {
        // Fall back to first available geometry if config uses a generic placeholder (e.g. geometry.stl)
        this.activeConfig.stl_files = [this.availableSTLs[0].filename];
      }
    } else {
      this.activeConfig.stl_files = newStls;
    }
    this.renderActiveSTLChips(this.activeConfig.stl_files);
    this.loadAllActiveSTLsFromServer(true);
    this.scheduleLayerPreview();
    this.updateOverrideSectionBadges();
  }

  cloneConfig(value) {
    if (typeof structuredClone === 'function') {
      try {
        return structuredClone(value);
      } catch {
        // Fall through to the JSON clone for values structuredClone rejects.
      }
    }
    return JSON.parse(JSON.stringify(value));
  }

  buildConfigFromVisualForm() {
    if (this.isSyncingFromJson) return;
    // Merge over a deep clone of the loaded config so every key the form does
    // not own — including unknown future fields and "_" comment keys — is
    // preserved. The visual form only ever assigns, never rebuilds the object.
    const cfg = this.cloneConfig(this.activeConfig);

    // General
    cfg.case_name = this.getVal('cfg-case-name') || 'my_case';

    const selectedFidelityCard = document.querySelector('#fidelity-cards-group .fidelity-card[data-fidelity].selected');
    // In grid-study mode the Base Preset governs the pinned fidelity.
    const studyPreset = (this.runMode === 'grid') ? this.getVal('cfg-study-base-preset') : '';
    cfg.fidelity = studyPreset || (selectedFidelityCard ? selectedFidelityCard.dataset.fidelity : 'standard');

    // Flow
    const rawGroundMode = (this.getVal('cfg-flow-ground-mode') || 'moving').trim().toLowerCase();
    const flowGroundMode = (rawGroundMode === 'moving' || rawGroundMode === 'fixed' || rawGroundMode === 'slip')
      ? rawGroundMode
      : 'moving';
    cfg.flow = {
      ...(cfg.flow || {}),
      velocity: parseFloat(this.getVal('cfg-flow-velocity-ms')) || 16.67,
      direction: this.getVal('cfg-flow-direction') || '-z',
      ground_mode: flowGroundMode,
    };
    delete cfg.flow.ground;

    // Outputs
    cfg.outputs = {
      drag_axis: this.getVal('cfg-outputs-drag') || '-z',
      downforce_axis: this.getVal('cfg-outputs-downforce') || '-y',
    };

    // Domain
    const domainChoice = this.getVal('cfg-domain-box');
    if (domainChoice === 'custom') {
      try {
        cfg.domain_box = {
          min: JSON.parse(this.getVal('cfg-domain-min')),
          max: JSON.parse(this.getVal('cfg-domain-max')),
        };
      } catch {
        cfg.domain_box = 'auto';
      }
    } else {
      cfg.domain_box = 'auto';
    }
    // Blockage target, only with the blockage option: percent in the form, a fraction in the config
    // (an empty or invalid field means the usual 0.5 %). Other domain.* keys are kept.
    const domainSection = cfg.domain && typeof cfg.domain === 'object' ? { ...cfg.domain } : {};
    if (domainChoice === 'blockage') {
      const raw = this.getVal('cfg-domain-blockage');
      const pct = raw === '' || raw === null || raw === undefined ? NaN : Number(raw);
      const use = Number.isFinite(pct) && pct > 0 ? pct : Number(CFDApp.DEFAULT_BLOCKAGE_PCT);
      domainSection.blockage = Number((use / 100).toPrecision(10));
    } else {
      delete domainSection.blockage;
    }
    if (Object.keys(domainSection).length) cfg.domain = domainSection;
    else delete cfg.domain;

    // A blank symmetry field means "full car" — omit symmetry_plane rather than
    // coercing it to 0.0, which would make a full-car case look like a half model.
    const symRaw = this.getVal('cfg-symmetry-plane');
    const symPlane = parseFloat(symRaw);
    if (symRaw === null || symRaw === undefined || String(symRaw).trim() === '' || isNaN(symPlane)) {
      delete cfg.symmetry_plane;
    } else {
      cfg.symmetry_plane = symPlane;
    }

    // Ground placement is mutually exclusive: at most one of ground_clearance /
    // ground_plane may be set. Comment ("_") keys are already carried by the
    // clone, so only the two active keys are managed here.
    const groundStyle = this.getVal('cfg-ground-style');
    if (groundStyle === 'relative') {
      const gClear = parseFloat(this.getVal('cfg-ground-clearance'));
      cfg.ground_clearance = isNaN(gClear) ? 0.035 : gClear;
      delete cfg.ground_plane;
    } else if (groundStyle === 'absolute') {
      const gPlane = parseFloat(this.getVal('cfg-ground-plane'));
      cfg.ground_plane = isNaN(gPlane) ? 0.0 : gPlane;
      delete cfg.ground_clearance;
    } else {
      // Style 0 / None: touching CAD bottom.
      delete cfg.ground_clearance;
      delete cfg.ground_plane;
    }

    cfg.domain_faces = {
      "-x": this.getVal('cfg-face-neg-x'),
      "+x": this.getVal('cfg-face-pos-x'),
      "-y": this.getVal('cfg-face-neg-y'),
      "+y": this.getVal('cfg-face-pos-y'),
      "+z": this.getVal('cfg-face-pos-z'),
      "-z": this.getVal('cfg-face-neg-z'),
    };

    // Parallel (preserve untouched keys such as the decomposition method)
    const prevParallel = this.activeConfig.parallel || {};
    cfg.parallel = {
      ...prevParallel,
      n_procs: parseInt(this.getVal('cfg-parallel-procs'), 10) || 32,
      method: this.getVal('cfg-parallel-method') || prevParallel.method || 'scotch',
    };

    // SLURM
    const modStr = this.getVal('cfg-slurm-modules');
    const modules = modStr ? modStr.split(',').map((s) => s.trim()).filter(Boolean) : null;

    const prevSlurm = this.activeConfig.slurm || {};
    cfg.slurm = {
      ...prevSlurm,
      qos: this.getVal('cfg-slurm-qos'),
      partition: this.getVal('cfg-slurm-partition'),
      nodes: prevSlurm.nodes !== undefined ? prevSlurm.nodes : 1,
      cpus_per_task: parseInt(this.getVal('cfg-slurm-cpus'), 10) || prevSlurm.cpus_per_task || 1,
      openfoam_module: modules,
      openfoam_source: this.getVal('cfg-slurm-source'),
    };
    // Walltime and memory follow the fidelity preset unless the user pins them:
    // blank fields are omitted so the generator applies fast/standard/fine.
    const slurmTime = (this.getVal('cfg-slurm-time') || '').trim();
    if (slurmTime !== '') cfg.slurm.time = slurmTime; else delete cfg.slurm.time;
    const slurmMem = (this.getVal('cfg-slurm-mem') || '').trim();
    if (slurmMem !== '') cfg.slurm.mem_per_cpu = slurmMem; else delete cfg.slurm.mem_per_cpu;
    const slurmExclude = (this.getVal('cfg-slurm-exclude') || '').trim();
    if (slurmExclude !== '') cfg.slurm.exclude = slurmExclude; else delete cfg.slurm.exclude;
    const slurmNodelist = (this.getVal('cfg-slurm-nodelist') || '').trim();
    if (slurmNodelist !== '') cfg.slurm.nodelist = slurmNodelist; else delete cfg.slurm.nodelist;

    // Selective Overrides handling:
    // Only include fields that have a value entered. Blank fields follow presets / universal defaults.
    const getOptionalStr = (id) => {
      const v = this.getVal(id);
      return (v !== null && v !== undefined && String(v).trim() !== '') ? String(v).trim() : null;
    };
    const getOptionalFloat = (id) => {
      const v = getOptionalStr(id);
      if (v === null) return null;
      const parsed = parseFloat(v);
      return isNaN(parsed) ? null : parsed;
    };
    const getOptionalInt = (id) => {
      const v = getOptionalStr(id);
      if (v === null) return null;
      const parsed = parseInt(v, 10);
      return isNaN(parsed) ? null : parsed;
    };

    // Start from any overrides already present so unknown/comment keys survive.
    const overrides = (cfg.overrides && typeof cfg.overrides === 'object')
      ? cfg.overrides
      : {};

    // Only the fields a form control owns are assigned; existing values for a
    // section that the user cleared are removed from that section alone.

    // 1. Solver (Priority 1)
    const solverOverrides = overrides.solver || {};
    const endTime = getOptionalInt('cfg-override-solver-endtime');
    if (endTime !== null) solverOverrides.end_time = endTime; else delete solverOverrides.end_time;
    const writeInterval = getOptionalInt('cfg-override-solver-writeinterval');
    if (writeInterval !== null) solverOverrides.write_interval = writeInterval; else delete solverOverrides.write_interval;
    const purgeWrite = getOptionalInt('cfg-override-solver-purgewrite');
    if (purgeWrite !== null) solverOverrides.purge_write = purgeWrite; else delete solverOverrides.purge_write;
    const reconstructVal = (this.getVal('cfg-override-solver-reconstruct') || 'auto').trim().toLowerCase();
    if (reconstructVal === 'latest' || reconstructVal === 'all' || reconstructVal === 'none') {
      solverOverrides.reconstruct = reconstructVal;
    } else {
      delete solverOverrides.reconstruct;
    }
    if (Object.keys(solverOverrides).length > 0) overrides.solver = solverOverrides;
    else delete overrides.solver;

    // 1b. Convergence monitor overrides
    const monitorOverrides = overrides.monitor || {};
    const monThreshold = getOptionalFloat('cfg-override-monitor-threshold');
    if (monThreshold !== null) monitorOverrides.threshold = monThreshold; else delete monitorOverrides.threshold;
    const monWindow = getOptionalInt('cfg-override-monitor-window');
    if (monWindow !== null) monitorOverrides.window = monWindow; else delete monitorOverrides.window;
    const monMinIters = getOptionalInt('cfg-override-monitor-miniters');
    if (monMinIters !== null) monitorOverrides.min_iters = monMinIters; else delete monitorOverrides.min_iters;
    const monFailDiv = (this.getVal('cfg-override-monitor-faildiv') || 'auto').trim().toLowerCase();
    if (monFailDiv === 'on') monitorOverrides.fail_on_divergence = true;
    else if (monFailDiv === 'off') monitorOverrides.fail_on_divergence = false;
    else delete monitorOverrides.fail_on_divergence;
    if (Object.keys(monitorOverrides).length > 0) overrides.monitor = monitorOverrides;
    else delete overrides.monitor;

    // 2. Force Refs (Priority 2)
    const refsOverrides = overrides.force_refs || {};
    const Aref = getOptionalFloat('cfg-override-ref-aref');
    if (Aref !== null) refsOverrides.Aref = Aref; else delete refsOverrides.Aref;
    const lRef = getOptionalFloat('cfg-override-ref-lref');
    if (lRef !== null) refsOverrides.lRef = lRef; else delete refsOverrides.lRef;
    const cofrX = getOptionalFloat('cfg-override-ref-cofr-x');
    const cofrY = getOptionalFloat('cfg-override-ref-cofr-y');
    const cofrZ = getOptionalFloat('cfg-override-ref-cofr-z');
    if (cofrX !== null || cofrY !== null || cofrZ !== null) {
      refsOverrides.CofR = [cofrX ?? 0.0, cofrY ?? 0.0, cofrZ ?? 0.0];
    }
    if (Object.keys(refsOverrides).length > 0) overrides.force_refs = refsOverrides;
    else delete overrides.force_refs;

    // 3. Mesh Params (Priority 3)
    const meshOverrides = overrides.mesh_params || {};
    const baseCell = getOptionalFloat('cfg-override-basecell');
    if (baseCell !== null) meshOverrides.base_cell_size = baseCell; else delete meshOverrides.base_cell_size;
    const surfMin = getOptionalInt('cfg-override-surf-min');
    const surfMax = getOptionalInt('cfg-override-surf-max');
    if (surfMin !== null || surfMax !== null) {
      meshOverrides.surface_level = [surfMin ?? 4, surfMax ?? 5];
    } else {
      delete meshOverrides.surface_level;
    }
    const edgeLevel = getOptionalInt('cfg-override-edge');
    if (edgeLevel !== null) meshOverrides.edge_level = edgeLevel; else delete meshOverrides.edge_level;
    const nearWake = getOptionalInt('cfg-override-nearwake');
    if (nearWake !== null) meshOverrides.near_wake_level = nearWake; else delete meshOverrides.near_wake_level;
    const farWake = getOptionalInt('cfg-override-farwake');
    if (farWake !== null) meshOverrides.far_wake_level = farWake; else delete meshOverrides.far_wake_level;
    const autoSizeMode = this.getVal('cfg-override-autosize') || 'auto';
    if (autoSizeMode === 'on') meshOverrides.auto_size = true;
    else if (autoSizeMode === 'off') meshOverrides.auto_size = false;
    else delete meshOverrides.auto_size;
    const autoGapMode = this.getVal('cfg-override-autogap') || 'auto';
    if (autoGapMode === 'on') meshOverrides.auto_gap = true;
    else if (autoGapMode === 'off') meshOverrides.auto_gap = false;
    else delete meshOverrides.auto_gap;
    const featureCells = getOptionalFloat('cfg-override-featurecells');
    if (featureCells !== null) meshOverrides.feature_cells = featureCells; else delete meshOverrides.feature_cells;
    const maxSurfLevel = getOptionalInt('cfg-override-maxsurflevel');
    if (maxSurfLevel !== null) meshOverrides.max_surface_level = maxSurfLevel; else delete meshOverrides.max_surface_level;
    const gradingMode = this.getVal('cfg-override-grading') || 'uniform';
    if (gradingMode === 'core') {
      this._preservedGrading = null;
      meshOverrides.grading = 'core';
    } else if (this._preservedGrading !== null && this._preservedGrading !== undefined) {
      meshOverrides.grading = this._preservedGrading;
    } else {
      delete meshOverrides.grading;
    }
    const gradingRatio = getOptionalFloat('cfg-override-grading-ratio');
    if (gradingRatio !== null) meshOverrides.grading_ratio = gradingRatio; else delete meshOverrides.grading_ratio;
    // Ground-gap box: the form owns enabled, level and parts; other keys set in JSON
    // (max_gap_ratio, height_cap_ratio, grid) are kept.
    const groundGap = { ...(meshOverrides.ground_gap && typeof meshOverrides.ground_gap === 'object' ? meshOverrides.ground_gap : {}) };
    const groundGapMode = this.getVal('cfg-override-groundgap') || 'auto';
    if (groundGapMode === 'on') groundGap.enabled = true;
    else if (groundGapMode === 'off') groundGap.enabled = false;
    else delete groundGap.enabled;
    const groundGapLevel = getOptionalInt('cfg-override-groundgap-level');
    if (groundGapLevel !== null) groundGap.level = groundGapLevel; else delete groundGap.level;
    const groundGapParts = String(this.getVal('cfg-override-groundgap-parts') || '')
      .split(',').map((p) => p.trim()).filter(Boolean);
    if (groundGapParts.length) groundGap.parts = groundGapParts; else delete groundGap.parts;
    if (Object.keys(groundGap).length) meshOverrides.ground_gap = groundGap; else delete meshOverrides.ground_gap;
    if (Object.keys(meshOverrides).length > 0) overrides.mesh_params = meshOverrides;
    else delete overrides.mesh_params;

    // 3b. Feature extraction (surfaceFeatureExtract included angle)
    const featureExtract = cfg.feature_extract || {};
    const featureAngle = getOptionalFloat('cfg-override-feature-angle');
    if (featureAngle !== null) featureExtract.includedAngle = featureAngle;
    else delete featureExtract.includedAngle;
    if (Object.keys(featureExtract).length > 0) cfg.feature_extract = featureExtract;
    else delete cfg.feature_extract;

    // 4. Boundary Layers (Priority 4)
    const layersOverrides = overrides.layers || {};
    const layerMode = this.getVal('cfg-override-layer-mode') || 'auto';
    const nLayers = getOptionalInt('cfg-override-layer-nlayers');
    if (nLayers !== null) layersOverrides.n_layers = nLayers; else delete layersOverrides.n_layers;
    const expansionRatio = getOptionalFloat('cfg-override-layer-expansion');
    if (expansionRatio !== null) layersOverrides.expansion_ratio = expansionRatio; else delete layersOverrides.expansion_ratio;
    if (layerMode === 'yplus') {
      const yPlus = getOptionalFloat('cfg-override-layer-yplus');
      if (yPlus !== null) {
        layersOverrides.y_plus_target = yPlus;
        layersOverrides.relativeSizes = false;
      } else {
        delete layersOverrides.y_plus_target;
      }
      delete layersOverrides.first_layer_thickness;
    } else if (layerMode === 'absolute' || layerMode === 'relative') {
      const firstLayer = getOptionalFloat('cfg-override-layer-firstlayer');
      if (firstLayer !== null) {
        layersOverrides.first_layer_thickness = firstLayer;
        layersOverrides.relativeSizes = layerMode === 'relative';
      } else {
        delete layersOverrides.first_layer_thickness;
      }
      delete layersOverrides.y_plus_target;
    }
    const minThickness = getOptionalFloat('cfg-override-layer-minthickness');
    if (minThickness !== null) layersOverrides.min_thickness = minThickness; else delete layersOverrides.min_thickness;
    const minRatio = getOptionalFloat('cfg-override-layer-minratio');
    if (minRatio !== null) layersOverrides.min_thickness_ratio = minRatio; else delete layersOverrides.min_thickness_ratio;
    const groundMode = this.getVal('cfg-override-layer-ground') || 'auto';
    if (groundMode === 'on') layersOverrides.ground_layers = true;
    else if (groundMode === 'off') layersOverrides.ground_layers = false;
    else delete layersOverrides.ground_layers;
    const twoPassMode = this.getVal('cfg-override-layer-twopass') || 'auto';
    if (twoPassMode === 'on') layersOverrides.two_pass = true;
    else if (twoPassMode === 'off') layersOverrides.two_pass = false;
    else delete layersOverrides.two_pass;
    const yPlusFitMode = this.getVal('cfg-override-layer-yplusfit') || 'auto';
    if (yPlusFitMode === 'on') layersOverrides.y_plus_fit = true;
    else if (yPlusFitMode === 'off') layersOverrides.y_plus_fit = false;
    else delete layersOverrides.y_plus_fit;
    if (Object.keys(layersOverrides).length > 0) overrides.layers = layersOverrides;
    else delete overrides.layers;

    // 5. Fluid (Priority 5)
    const fluidOverrides = overrides.fluid || {};
    const rho = getOptionalFloat('cfg-override-fluid-rho');
    if (rho !== null) fluidOverrides.rho = rho; else delete fluidOverrides.rho;
    const nu = getOptionalFloat('cfg-override-fluid-nu');
    if (nu !== null) fluidOverrides.nu = nu; else delete fluidOverrides.nu;
    if (Object.keys(fluidOverrides).length > 0) overrides.fluid = fluidOverrides;
    else delete overrides.fluid;

    // 6. Turbulence (Priority 6)
    const turbOverrides = overrides.turbulence || {};
    const turbModel = getOptionalStr('cfg-override-turb-model');
    if (turbModel) turbOverrides.model = turbModel; else delete turbOverrides.model;
    const turbIntensity = getOptionalFloat('cfg-override-turb-intensity');
    if (turbIntensity !== null) turbOverrides.intensity = turbIntensity; else delete turbOverrides.intensity;
    const nutRatio = getOptionalFloat('cfg-override-turb-nut-ratio');
    if (nutRatio !== null) turbOverrides.nut_ratio = nutRatio; else delete turbOverrides.nut_ratio;
    if (Object.keys(turbOverrides).length > 0) overrides.turbulence = turbOverrides;
    else delete overrides.turbulence;

    if (Object.keys(overrides).length > 0) {
      cfg.overrides = overrides;
    } else {
      // No active overrides: keep the section absent (the loader tolerates it)
      // and leave any "_" comment keys the clone carried untouched.
      delete cfg.overrides;
    }

    // 7. Boundary patch names (optional rename; blank keeps the default/loaded name)
    const patchDefaults = { inlet: 'inlet', outlet: 'outlet', ground: 'ground', walls: 'farField', symmetry: 'symmetry' };
    const prevPatches = (cfg.patches && typeof cfg.patches === 'object') ? cfg.patches : {};
    const patchesOut = {};
    Object.entries(patchDefaults).forEach(([role, fallback]) => {
      const entered = (this.getVal(`cfg-patch-${role}`) || '').trim();
      patchesOut[role] = entered !== '' ? entered : (prevPatches[role] || fallback);
    });
    cfg.patches = patchesOut;

    // 8. Surface integrity check (report-only unless enforce)
    cfg.surface_check = {
      enabled: this.getCheck('cfg-surface-enabled'),
      enforce: this.getCheck('cfg-surface-enforce'),
      check_self_intersection: this.getCheck('cfg-surface-selfintersection'),
      allow_open: this.getCheck('cfg-surface-allowopen'),
      max_illegal_triangles: getOptionalInt('cfg-surface-maxillegal') ?? 0,
      max_unconnected_parts: getOptionalInt('cfg-surface-maxparts') ?? 1,
    };

    // 9. Vehicle geometry (aero balance), persisted to the case config
    const wheelbase = getOptionalFloat('cfg-vehicle-wheelbase');
    const frontPct = getOptionalFloat('cfg-vehicle-frontpct');
    if (wheelbase !== null || frontPct !== null) {
      cfg.vehicle = { ...(cfg.vehicle || {}), wheelbase, front_weight_pct: frontPct };
    } else {
      delete cfg.vehicle;
    }

    // 10. Diagnostic field outputs (top-level; defaulted in DEFAULT_CONFIG)
    if (document.getElementById('cfg-field-wall-shear')) {
      cfg.field_outputs = {
        wall_shear_stress: this.getCheck('cfg-field-wall-shear'),
        y_plus: this.getCheck('cfg-field-yplus'),
        field_min_max: this.getCheck('cfg-field-minmax'),
        vorticity: this.getCheck('cfg-field-vorticity'),
      };
    }

    this.activeConfig = cfg;
    this.syncConfigToJsonDrawer();
    this.updateAutoDomainLabel();
    this.updateOverrideSectionBadges();
    this.scheduleDomainBoxRefresh();
  }

  /**
   * Show a compact count badge on each collapsible Overrides inspector section
   * whenever one or more fields inside it differ from preset/default values.
   */
  updateOverrideSectionBadges() {
    const container = document.getElementById('overrides-controls-container');
    if (!container) return;
    const cfg = this.activeConfig || {};
    const ovr = cfg.overrides || {};
    const mp = ovr.mesh_params || {};
    const layers = ovr.layers || {};
    const solver = ovr.solver || {};
    const mon = ovr.monitor || {};
    const refs = ovr.force_refs || {};
    const veh = cfg.vehicle || {};
    const fluid = ovr.fluid || {};
    const turb = ovr.turbulence || {};
    const fo = cfg.field_outputs || {};

    const countKeys = (obj, keys) => keys.reduce(
      (n, k) => n + (obj[k] !== undefined && obj[k] !== null && obj[k] !== '' ? 1 : 0), 0,
    );
    const gg = mp.ground_gap && typeof mp.ground_gap === 'object' ? mp.ground_gap : {};
    const meshCount = countKeys(mp, [
      'base_cell_size', 'surface_level', 'edge_level', 'near_wake_level',
      'far_wake_level', 'feature_cells', 'max_surface_level', 'grading', 'grading_ratio',
    ]) + (cfg.feature_extract?.includedAngle !== undefined ? 1 : 0);
    const layerCount = countKeys(layers, [
      'y_plus_target', 'n_layers', 'expansion_ratio', 'first_layer_thickness',
      'min_thickness', 'min_thickness_ratio', 'ground_layers', 'two_pass', 'y_plus_fit',
    ]);
    const perSurfCount = countKeys(mp, ['auto_size', 'auto_gap'])
      + (ovr.mesh_regions && typeof ovr.mesh_regions === 'object' ? Object.keys(ovr.mesh_regions).length : 0);
    const refBoxCount = (Array.isArray(mp.extra_refinement_regions) ? mp.extra_refinement_regions.length : 0)
      + (gg.enabled !== undefined ? 1 : 0)
      + (gg.level !== undefined && gg.level !== null ? 1 : 0)
      + (Array.isArray(gg.parts) && gg.parts.length ? 1 : 0);
    const solverCount = countKeys(solver, ['end_time', 'write_interval', 'purge_write', 'reconstruct'])
      + countKeys(mon, ['threshold', 'window', 'min_iters', 'fail_on_divergence']);
    const refsCount = countKeys(refs, ['Aref', 'lRef', 'CofR']) + countKeys(veh, ['wheelbase', 'front_weight_pct']);
    const physicsCount = countKeys(fluid, ['rho', 'nu']) + countKeys(turb, ['model', 'intensity', 'nut_ratio']);
    const outputsCount = (fo.wall_shear_stress === false ? 1 : 0)
      + (fo.y_plus === false ? 1 : 0)
      + (fo.field_min_max === false ? 1 : 0)
      + (fo.vorticity === true ? 1 : 0);

    const counts = {
      mesh: meshCount,
      layers: layerCount,
      'per-surface': perSurfCount,
      refboxes: refBoxCount,
      solver: solverCount,
      refs: refsCount,
      physics: physicsCount,
      outputs: outputsCount,
    };
    Object.entries(counts).forEach(([sec, count]) => {
      const badge = container.querySelector(`[data-mod-badge="${sec}"]`);
      if (!badge) return;
      if (count > 0) {
        badge.textContent = `${count} set`;
        badge.classList.add('has-mods');
      } else {
        badge.textContent = '';
        badge.classList.remove('has-mods');
      }
    });

    // Highlight individual overridden controls + their labels inside Overrides.
    const defaultSelectVal = {
      'cfg-override-grading': 'uniform',
      'cfg-override-layer-mode': 'auto',
      'cfg-override-layer-ground': 'auto',
      'cfg-override-layer-twopass': 'auto',
      'cfg-override-layer-yplusfit': 'auto',
      'cfg-override-autosize': 'auto',
      'cfg-override-autogap': 'auto',
      'cfg-override-groundgap': 'auto',
      'cfg-override-solver-reconstruct': 'auto',
      'cfg-override-monitor-faildiv': 'auto',
      'cfg-override-turb-model': '',
    };
    const defaultCheckVal = {
      'cfg-field-wall-shear': true,
      'cfg-field-yplus': true,
      'cfg-field-minmax': true,
      'cfg-field-vorticity': false,
    };
    container.querySelectorAll('.form-group').forEach((group) => {
      const controls = Array.from(group.querySelectorAll('input, select')).filter(
        (el) => el.id && !el.id.startsWith('cfg-region-') && !el.id.startsWith('cfg-refbox-'),
      );
      if (!controls.length) return;
      let anyOverridden = false;
      controls.forEach((el) => {
        let modified = false;
        if (el.type === 'checkbox') {
          modified = Object.prototype.hasOwnProperty.call(defaultCheckVal, el.id)
            ? el.checked !== defaultCheckVal[el.id]
            : false;
        } else if (el.tagName === 'SELECT') {
          const def = Object.prototype.hasOwnProperty.call(defaultSelectVal, el.id)
            ? defaultSelectVal[el.id]
            : '';
          modified = (el.value !== def) || (el.id === 'cfg-override-grading' && Boolean(this._preservedGrading));
        } else {
          modified = String(el.value ?? '').trim() !== '';
        }
        el.classList.toggle('is-overridden', modified);
        if (modified) anyOverridden = true;
      });
      group.classList.toggle('is-overridden', anyOverridden);
    });
  }

  /**
   * The auto-domain option text: the factors actually used (the config's domain.*_factor over the
   * preset's) and the blockage target when one is set, so it never shows stale preset defaults.
   */
  updateAutoDomainLabel() {
    const opt = document.querySelector('#cfg-domain-box option[value="auto"]');
    const optBlockage = document.querySelector('#cfg-domain-box option[value="blockage"]');
    if (!opt && !optBlockage) return;
    const preset = this._presetDomainFactors || { up: 4, down: 8, lat: 4, top: 4 };
    const domain = this.activeConfig?.domain && typeof this.activeConfig.domain === 'object'
      ? this.activeConfig.domain : {};
    const pick = (key, fallback) => {
      const v = Number(domain[key]);
      return domain[key] != null && Number.isFinite(v) && v > 0 ? v : fallback;
    };
    const f = {
      up: pick('upstream_factor', preset.up),
      down: pick('downstream_factor', preset.down),
      top: pick('top_factor', preset.top),
      lat: pick('lateral_factor', preset.lat),
    };
    if (opt) opt.textContent = `Auto: ${f.up}L upstream, ${f.down}L downstream, ${f.top}H above, ${f.lat}W to the side`;
    if (optBlockage) {
      const blockage = Number(domain.blockage);
      const target = domain.blockage != null && Number.isFinite(blockage) && blockage > 0
        ? `≤ ${Number((blockage * 100).toPrecision(6))} %` : 'the target';
      optBlockage.textContent = `Auto + blockage target: ${f.up}L upstream, ${f.down}L downstream, sides and top for ${target}`;
    }
  }

  syncConfigToJsonDrawer() {
    const editor = document.getElementById('raw-json-editor');
    if (editor && document.activeElement !== editor) {
      editor.value = JSON.stringify(this.activeConfig, null, 4);
      this.setJsonStatus('JSON valid & synced', true);
    }
  }

  bindJsonDrawer() {
    const drawer = document.getElementById('json-drawer');
    const toggleBtn = document.getElementById('btn-toggle-json-drawer');
    const closeBtn = document.getElementById('btn-close-drawer');
    const copyBtn = document.getElementById('btn-copy-json');
    const applyBtn = document.getElementById('btn-apply-json');
    const editor = document.getElementById('raw-json-editor');

    toggleBtn?.addEventListener('click', () => drawer?.classList.toggle('open'));
    closeBtn?.addEventListener('click', () => drawer?.classList.remove('open'));

    copyBtn?.addEventListener('click', () => {
      if (editor) {
        navigator.clipboard.writeText(editor.value);
        this.showToast('JSON copied to clipboard', 'info');
      }
    });

    applyBtn?.addEventListener('click', () => this.applyJsonFromDrawer(true));

    // Real-time live auto-sync: automatically update visual form as user edits JSON
    let debounceTimer = null;
    editor?.addEventListener('input', () => {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        this.applyJsonFromDrawer(false); // live sync without popup toast spam
      }, 250);
    });

    // Immediate sync on blur (e.g. clicking outside or switching focus)
    editor?.addEventListener('blur', () => {
      clearTimeout(debounceTimer);
      this.applyJsonFromDrawer(false);
    });
  }

  applyJsonFromDrawer(showToast = false) {
    const editor = document.getElementById('raw-json-editor');
    if (!editor) return;

    try {
      const parsed = JSON.parse(editor.value);
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        throw new Error('Config root must be a JSON object');
      }

      this.isSyncingFromJson = true;
      this.activeConfig = parsed;
      this.updateVisualFormFromConfig(parsed);
      this.updateDomainBoxVisualization();
      this.isSyncingFromJson = false;

      this.setJsonStatus('Synced with the form', true);
      if (showToast) {
        // Pretty-format valid JSON on manual click
        editor.value = JSON.stringify(parsed, null, 4);
        this.showToast('Visual form updated from JSON', 'success');
      }
    } catch (err) {
      this.isSyncingFromJson = false;
      this.setJsonStatus(`Syntax error: ${err.message}`, false);
      if (showToast) {
        this.showToast(`Invalid JSON: ${err.message}`, 'error');
      }
    }
  }

  setJsonStatus(text, ok) {
    const el = document.getElementById('json-parse-status');
    if (el) {
      el.textContent = text;
      el.className = `json-status ${ok ? 'ok' : 'error'}`;
    }
  }

  // -------------------------------------------------------------
  // STL Upload & Management
  // -------------------------------------------------------------
  bindSTLUpload() {
    const input = document.getElementById('stl-file-input');
    const placeholder = document.getElementById('viewer-empty-msg');
    const container = document.getElementById('stl-viewer-container');

    input?.addEventListener('change', (e) => {
      const files = e.target.files;
      if (files && files.length > 0) {
        this.handleSTLFiles(Array.from(files));
      }
    });

    // Drag and drop into 3D viewer
    ['dragenter', 'dragover'].forEach((eventName) => {
      container?.addEventListener(eventName, (e) => {
        e.preventDefault();
        placeholder?.classList.add('dragover');
      });
    });

    ['dragleave', 'drop'].forEach((eventName) => {
      container?.addEventListener(eventName, (e) => {
        e.preventDefault();
        placeholder?.classList.remove('dragover');
      });
    });

    container?.addEventListener('drop', (e) => {
      const files = e.dataTransfer.files;
      if (files && files.length > 0) {
        this.handleSTLFiles(Array.from(files));
      }
    });

    // 3D Viewer overlay tool checkboxes
    document.getElementById('chk-show-axes')?.addEventListener('change', (e) => {
      this.viewer?.toggleAxes(e.target.checked);
    });
    document.getElementById('chk-show-domain')?.addEventListener('change', (e) => {
      this.viewer?.toggleDomain(e.target.checked);
    });
    document.getElementById('chk-show-regions')?.addEventListener('change', (e) => {
      this.viewer?.toggleRegions?.(e.target.checked);
    });
    document.getElementById('chk-show-bounds')?.addEventListener('change', (e) => {
      this.viewer?.toggleBounds(e.target.checked);
    });
    document.getElementById('chk-show-ground')?.addEventListener('change', (e) => {
      this.viewer?.toggleGround(e.target.checked);
    });
    document.getElementById('chk-show-flow')?.addEventListener('change', (e) => {
      this.viewer?.toggleFlow(e.target.checked);
    });

    // Framing buttons: Fit Domain vs Fit Model
    const btnFitDomain = document.getElementById('btn-fit-domain');
    const btnFitModel = document.getElementById('btn-fit-model');

    btnFitDomain?.addEventListener('click', () => {
      this.viewer?.fitView('domain');
      btnFitDomain.classList.add('active');
      btnFitModel?.classList.remove('active');
    });

    btnFitModel?.addEventListener('click', () => {
      this.viewer?.fitView('model');
      btnFitModel.classList.add('active');
      btnFitDomain?.classList.remove('active');
    });

    // Camera Reset / Recenter
    document.getElementById('btn-reset-camera')?.addEventListener('click', () => {
      this.viewer?.resetCamera();
    });

    // Camera angle presets (Iso, Top, Side, Front)
    document.querySelectorAll('.btn-view-angle').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        const angle = e.target.dataset.angle;
        this.viewer?.setViewAngle(angle);
      });
    });

    // Maximize / Expand 3D Viewer Area
    const expandBtn = document.getElementById('btn-toggle-expand-viewer');
    const viewerPanel = document.getElementById('viewer-panel');
    if (expandBtn && viewerPanel) {
      expandBtn.addEventListener('click', () => {
        const isMaximized = viewerPanel.classList.toggle('maximized');
        expandBtn.textContent = isMaximized ? 'Collapse' : 'Expand';
        expandBtn.className = isMaximized ? 'btn btn-primary btn-xs' : 'btn btn-secondary btn-xs';
        setTimeout(() => this.viewer?.onResize(), 150);
      });
    }

    // Draggable viewport / inspector splitter
    const splitter = document.getElementById('workspace-splitter');
    const layout = splitter?.closest('.two-column-layout');
    if (splitter && layout) {
      const applySplit = (pct) => {
        const clamped = Math.min(78, Math.max(35, Math.round(pct * 10) / 10));
        layout.style.setProperty('--viewer-split', `${clamped}%`);
        return clamped;
      };
      try {
        const saved = parseFloat(window.localStorage?.getItem('rapidfoam_viewer_split') || '');
        if (Number.isFinite(saved) && saved >= 35 && saved <= 78) applySplit(saved);
      } catch { /* storage unavailable */ }

      splitter.addEventListener('dblclick', () => {
        applySplit(60);
        try { window.localStorage?.removeItem('rapidfoam_viewer_split'); } catch {}
        this.viewer?.onResize();
      });

      splitter.addEventListener('mousedown', (e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        splitter.classList.add('is-dragging');
        document.body.classList.add('is-resizing-split');
        let lastPct = 60;
        const onMove = (ev) => {
          const rect = layout.getBoundingClientRect();
          if (rect.width <= 0) return;
          lastPct = applySplit(((ev.clientX - rect.left) / rect.width) * 100);
          this.viewer?.onResize();
        };
        const onUp = () => {
          splitter.classList.remove('is-dragging');
          document.body.classList.remove('is-resizing-split');
          window.removeEventListener('mousemove', onMove);
          window.removeEventListener('mouseup', onUp);
          try { window.localStorage?.setItem('rapidfoam_viewer_split', String(lastPct)); } catch {}
          this.viewer?.onResize();
        };
        window.addEventListener('mousemove', onMove);
        window.addEventListener('mouseup', onUp);
      });
    }
  }

  updateOverridePlaceholders(fidelity = 'standard') {
    // In grid-study mode the study's Base Preset governs the pinned preset
    // values, so the override placeholders must follow it rather than the
    // fidelity card last chosen in Normal mode.
    if (this.runMode === 'grid') {
      const base = this.getVal('cfg-study-base-preset');
      if (base) fidelity = base;
    }
    const fallback = {
      fast: { base_cell: 'L/28', surf_min: '3', surf_max: '4', edge: '4', nearwake: '2', farwake: '1', featurecells: '3', maxsurflevel: '6', endtime: '1600', writeint: '400', n_layers: '8', expansion: '1.15', yplus: '30', dom_up: 4, dom_down: 8, dom_lat: 4, dom_top: 4, slurm_time: '04:00:00', slurm_mem: '2G' },
      standard: { base_cell: 'L/30', surf_min: '4', surf_max: '5', edge: '6', nearwake: '3', farwake: '1', featurecells: '4', maxsurflevel: '7', endtime: '2500', writeint: '500', n_layers: '8', expansion: '1.10', yplus: '30', dom_up: 4, dom_down: 8, dom_lat: 4, dom_top: 4, slurm_time: '08:00:00', slurm_mem: '2G' },
      fine: { base_cell: 'L/37.5', surf_min: '4', surf_max: '5', edge: '7', nearwake: '4', farwake: '2', featurecells: '5', maxsurflevel: '8', endtime: '2500', writeint: '500', n_layers: '20', expansion: '1.10', yplus: '1', dom_up: 4, dom_down: 8, dom_lat: 4, dom_top: 4, slurm_time: '14:00:00', slurm_mem: '4G' },
    };
    const p = { ...(fallback[fidelity] || fallback.standard) };
    const server = this.fidelityPresets?.[fidelity];
    if (server) {
      const mesh = server.mesh || {};
      const layers = server.layers || {};
      const solver = server.solver || {};
      const domain = server.domain || {};
      const slurm = server.slurm || {};
      if (mesh.cells_per_length != null) p.base_cell = `L/${mesh.cells_per_length}`;
      else if (mesh.base_cell_size != null) p.base_cell = String(mesh.base_cell_size);
      if (Array.isArray(mesh.surface_level)) {
        p.surf_min = String(mesh.surface_level[0]);
        p.surf_max = String(mesh.surface_level[1]);
      }
      if (mesh.edge_level != null) p.edge = String(mesh.edge_level);
      if (mesh.near_wake_level != null) p.nearwake = String(mesh.near_wake_level);
      if (mesh.far_wake_level != null) p.farwake = String(mesh.far_wake_level);
      if (mesh.feature_cells != null) p.featurecells = String(mesh.feature_cells);
      if (mesh.max_surface_level != null) p.maxsurflevel = String(mesh.max_surface_level);
      if (solver.end_time != null) p.endtime = String(solver.end_time);
      if (solver.write_interval != null) p.writeint = String(solver.write_interval);
      if (layers.n_layers != null) p.n_layers = String(layers.n_layers);
      if (layers.expansion_ratio != null) p.expansion = String(layers.expansion_ratio);
      if (layers.y_plus_target != null) p.yplus = String(layers.y_plus_target);
      if (domain.upstream_factor != null) p.dom_up = domain.upstream_factor;
      if (domain.downstream_factor != null) p.dom_down = domain.downstream_factor;
      if (domain.lateral_factor != null) p.dom_lat = domain.lateral_factor;
      if (domain.top_factor != null) p.dom_top = domain.top_factor;
      if (slurm.time != null) p.slurm_time = String(slurm.time);
      if (slurm.mem_per_cpu != null) p.slurm_mem = String(slurm.mem_per_cpu);
    }

    const setPlaceholder = (id, text) => {
      const el = document.getElementById(id);
      if (el) el.placeholder = text;
    };

    this._presetDomainFactors = { up: p.dom_up, down: p.dom_down, lat: p.dom_lat, top: p.dom_top };
    this.updateAutoDomainLabel();

    setPlaceholder('cfg-slurm-time', `Auto / preset (${p.slurm_time})`);
    setPlaceholder('cfg-slurm-mem', `Auto / preset (${p.slurm_mem})`);

    setPlaceholder('cfg-override-basecell', `Auto / preset (${p.base_cell})`);
    setPlaceholder('cfg-override-surf-min', `Min (${p.surf_min})`);
    setPlaceholder('cfg-override-surf-max', `Max (${p.surf_max})`);
    setPlaceholder('cfg-override-edge', `Auto / preset (${p.edge})`);
    setPlaceholder('cfg-override-nearwake', `Auto / preset (${p.nearwake})`);
    setPlaceholder('cfg-override-farwake', `Auto / preset (${p.farwake})`);
    setPlaceholder('cfg-override-featurecells', `Auto / preset (${p.featurecells})`);
    setPlaceholder('cfg-override-maxsurflevel', `Auto / preset (${p.maxsurflevel})`);
    setPlaceholder('cfg-override-solver-endtime', `Auto / preset (${p.endtime})`);
    setPlaceholder('cfg-override-solver-writeinterval', `Auto / preset (${p.writeint})`);
    setPlaceholder('cfg-override-layer-nlayers', `Auto / preset (${p.n_layers})`);
    setPlaceholder('cfg-override-layer-expansion', `Auto / preset (${p.expansion})`);
    setPlaceholder('cfg-override-layer-yplus', `Auto / preset (y+ ${p.yplus})`);
    setPlaceholder('cfg-override-layer-firstlayer', 'Auto / preset');
  }

  async loadFidelityPresets() {
    try {
      const res = await fetch('/api/config/schema-defaults');
      if (res.ok) {
        const data = await res.json();
        if (data.version) {
          const verEl = document.getElementById('about-app-version');
          if (verEl) verEl.textContent = `v${data.version}`;
        }
        this.fidelityPresets = data.fidelity_presets || null;
        const gs = (data.default_config || {}).grid_study || null;
        if (gs) {
          this.gridStudyDefaults = gs;
          if (Array.isArray(gs.levels) && gs.levels.length) {
            this.setVal('cfg-study-levels', gs.levels.join(', '));
          }
          this.setSelectValue('cfg-study-corefine', gs.co_refine_surface ? 'on' : 'off');
        }
        this.updateFidelityCards();
        this.updateOverridePlaceholders(this.activeConfig?.fidelity || 'standard');
        this.renderStudyPreview();
      }
    } catch (err) {
      console.warn('Could not load fidelity presets:', err);
    }
  }

  // Preset card lines, built from the settings the generator applies (server presets), so
  // the UI cannot drift from FIDELITY_PRESETS. Cell counts and run times are not shown: they
  // depend on the geometry, and the old estimates disagreed with measured runs.
  fidelityCardLines(preset) {
    const mesh = preset.mesh || {};
    const layers = preset.layers || {};
    const solver = preset.solver || {};
    const first = [];
    if (mesh.cells_per_length) first.push(`Base cell L/${mesh.cells_per_length}`);
    if (layers.n_layers) first.push(`${layers.n_layers} layers`);
    const second = [];
    if (layers.y_plus_target !== null && layers.y_plus_target !== undefined) second.push(`y+ ≈ ${layers.y_plus_target}`);
    if (solver.end_time) second.push(`${solver.end_time} iterations`);
    return [first.join(' · '), second.join(' · ')];
  }

  updateFidelityCards() {
    if (!this.fidelityPresets) return;
    document.querySelectorAll('.fidelity-card').forEach((card) => {
      const preset = this.fidelityPresets[card.dataset.fidelity];
      if (!preset) return;
      const [settings, solve] = this.fidelityCardLines(preset);
      const cellsEl = card.querySelector('.card-cells');
      const timeEl = card.querySelector('.card-time');
      if (cellsEl && settings) cellsEl.textContent = settings;
      if (timeEl && solve) timeEl.textContent = solve;
    });
    const labels = { fast: 'Fast', standard: 'Standard', fine: 'Fine' };
    Object.entries(labels).forEach(([key, title]) => {
      const opt = document.querySelector(`#cfg-study-base-preset option[value="${key}"]`);
      const preset = this.fidelityPresets[key];
      if (!opt || !preset) return;
      const layers = preset.layers || {};
      const solver = preset.solver || {};
      const parts = [];
      if (layers.y_plus_target != null) parts.push(`y+ ~${layers.y_plus_target}`);
      if (layers.n_layers != null) parts.push(`${layers.n_layers} layers`);
      if (solver.end_time != null) parts.push(`${solver.end_time} iters`);
      if (parts.length) opt.textContent = `${title} (${parts.join(', ')})`;
    });
    const fY = this.fidelityPresets.fast?.layers?.y_plus_target;
    const sY = this.fidelityPresets.standard?.layers?.y_plus_target;
    const xY = this.fidelityPresets.fine?.layers?.y_plus_target;
    const yplusHint = document.getElementById('cfg-yplus-preset-hint');
    if (yplusHint && fY != null && sY != null && xY != null) {
      yplusHint.textContent = `Preset: fast ${fY}, standard ${sY} (wall-function-bridged), fine ${xY} (low-y+, wall-function-bridged).`;
    }
    const fE = this.fidelityPresets.fast?.layers?.expansion_ratio;
    const sE = this.fidelityPresets.standard?.layers?.expansion_ratio;
    const xE = this.fidelityPresets.fine?.layers?.expansion_ratio;
    const expHint = document.getElementById('cfg-expansion-preset-hint');
    if (expHint && fE != null && sE != null && xE != null) {
      expHint.textContent = sE === xE
        ? `fast ${Number(fE).toFixed(2)}, standard/fine ${Number(sE).toFixed(2)}`
        : `fast ${Number(fE).toFixed(2)}, standard ${Number(sE).toFixed(2)}, fine ${Number(xE).toFixed(2)}`;
    }
  }

  updateLayerModeUI() {
    const mode = this.getVal('cfg-override-layer-mode') || 'auto';
    const yplus = document.getElementById('cfg-override-layer-yplus');
    const first = document.getElementById('cfg-override-layer-firstlayer');
    if (yplus) yplus.disabled = mode !== 'yplus';
    if (first) first.disabled = (mode === 'auto' || mode === 'yplus');
  }

  // The layer preview comes from the same /api/geometry/domain-box payload as the
  // domain box, so both share one debounced refresh.
  scheduleLayerPreview() {
    this.scheduleDomainBoxRefresh();
  }

  // Coalesce bursts (slider drags, typing) into one domain-box request.
  scheduleDomainBoxRefresh(autoFit = false) {
    if (autoFit) this._domainBoxFitPending = true;
    if (this.layerPreviewTimer) clearTimeout(this.layerPreviewTimer);
    this.layerPreviewTimer = setTimeout(() => {
      this.layerPreviewTimer = null;
      this.updateDomainBoxVisualization();
    }, CFDApp.DOMAIN_BOX_DEBOUNCE_MS);
  }

  renderLayerPreview(p) {
    const el = document.getElementById('cfg-layer-preview');
    const effEl = document.getElementById('cfg-effective-layers');
    if (!el) return;
    // Effective layer controls (what the generator will actually use).
    if (effEl && p) {
      const bits = [];
      if (p.n_layers != null) bits.push(`n_layers ${p.n_layers}`);
      if (p.expansion_ratio != null) bits.push(`expansion ${p.expansion_ratio}`);
      if (p.maxFaceThicknessRatio != null) bits.push(`maxFaceThicknessRatio ${p.maxFaceThicknessRatio}`);
      if (p.min_thickness_ratio != null) bits.push(`min_thickness_ratio ${p.min_thickness_ratio}`);
      bits.push(`two_pass ${p.two_pass ? 'on' : 'off'}`);
      bits.push(`y+ fit ${p.y_plus_fit ? p.y_plus_fit : 'off'}`);
      effEl.textContent = bits.length ? `Effective layers: ${bits.join(' · ')}` : '';
    } else if (effEl) {
      effEl.textContent = '';
    }
    const auto = p && p.auto_size;
    const fangle = p && p.feature_angle;
    if (!p || p.first_layer_thickness == null) {
      el.textContent = p && p.mode === 'relative'
        ? 'Relative layer sizing (fraction of local cell size)'
        : '';
      this.renderAutoSizePreview(auto, fangle);
      return;
    }
    const uTau = p.u_tau != null ? p.u_tau.toFixed(2) : '—';
    const first = (p.first_layer_thickness * 1e6).toFixed(1);
    const yPlus = p.y_plus_effective != null ? p.y_plus_effective.toFixed(1) : '—';
    const stack = p.stack != null ? (p.stack * 1000).toFixed(3) : '—';
    // Show the requested target when clamping moved the realised y+ down.
    const yDisplay = (p.clamped && p.y_plus_target != null)
      ? `y+ target ${p.y_plus_target} → realised ${yPlus} (capped by the finest cell)`
      : `y+ ${yPlus}`;
    let text = `u_tau ≈ ${uTau} m/s | first layer ${first} µm (${yDisplay}) | stack ${stack} mm`;
    if (p.ground_layers_note) text += ` | ground layers ${p.ground_layers_note}`;
    if (p.fit_applied) {
      const ratio = p.fit_ratio != null ? p.fit_ratio : '—';
      text += ` | y+ fit: maxFaceThicknessRatio ${ratio}`;
    }
    el.textContent = text;
    this.renderAutoSizePreview(auto, fangle);
  }

  renderAutoSizePreview(auto, fangle) {
    const el = document.getElementById('cfg-auto-size-preview');
    if (!el) return;
    const parts = [];
    if (auto && auto.small_feature_m != null) {
      const small = (auto.small_feature_m * 1000).toFixed(2);
      const finest = (auto.finest_surface_cell_m * 1000).toFixed(2);
      const level = Array.isArray(auto.surface_level) ? auto.surface_level[1] : '—';
      const pct = auto.feature_percentile != null ? auto.feature_percentile : 10;
      let t = `Auto-sizing: smallest feature ${small} mm (${pct}th pct edge) → ` +
        `finest surface cell ${finest} mm (level ${level})`;
      if (auto.capped) t += ` — capped at level ${auto.max_surface_level}`;
      parts.push(t);
    }
    if (fangle && fangle.resolveFeatureAngle != null) {
      const crease = fangle.sharpest_crease_normal_deg != null
        ? `${fangle.sharpest_crease_normal_deg}°` : '—';
      let t = `Feature angle: resolveFeatureAngle ${fangle.resolveFeatureAngle}° ` +
        `(sharpest crease ${crease} normal)`;
      if (fangle.changed) t += ` — preset ${fangle.preset_resolveFeatureAngle}°`;
      parts.push(t);
    }
    el.textContent = parts.join('  |  ');
  }

  renderPerSurface(perSurface) {
    const tbody = document.getElementById('cfg-per-surface-tbody');
    const stemSelect = document.getElementById('cfg-region-stem');
    if (!tbody) return;
    const stems = Object.keys(perSurface || {}).sort();
    if (!stems.length) {
      tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">No geometry</td></tr>';
    } else {
      tbody.innerHTML = stems.map((stem) => {
        const info = perSurface[stem] || {};
        const sl = Array.isArray(info.surface_level) ? `${info.surface_level[0]}–${info.surface_level[1]}` : '—';
        const srcCls = info.source === 'manual' ? 'mesh-metric-usable'
          : (info.source === 'auto' ? 'mesh-metric-pass' : 'text-muted');
        const overridden = info.source === 'manual';
        return `<tr><td>${this.escapeHtml(stem)}</td>`
          + `<td class="monospace">${sl}</td>`
          + `<td class="monospace">${info.edge_level ?? '—'}</td>`
          + `<td class="monospace">${info.n_layers ?? '—'}</td>`
          + `<td class="${srcCls}">${this.escapeHtml(info.source || 'preset')}</td>`
          + `<td>${overridden ? `<button type="button" class="btn btn-ghost btn-xs" data-clear-region="${this.escapeHtml(stem)}">clear</button>` : ''}</td></tr>`;
      }).join('');
    }
    const partsHint = document.getElementById('cfg-groundgap-parts-hint');
    if (partsHint) {
      partsHint.textContent = 'STL names the box is built from, comma-separated. List the body only: leave out '
        + 'stilts, pins, plinths and wheels, or the box sits too low.'
        + (stems.length ? ` Loaded: ${stems.join(', ')}.` : '');
    }
    if (stemSelect) {
      const current = stemSelect.value;
      stemSelect.innerHTML = stems.map((s) => `<option value="${this.escapeHtml(s)}">${this.escapeHtml(s)}</option>`).join('');
      if (stems.includes(current)) stemSelect.value = current;
    }
  }

  // ------------------------------------------------------------ Refinement boxes

  /** The user's own boxes (mesh_params.extra_refinement_regions), from overrides first. */
  userRefinementRegions() {
    const cfg = this.activeConfig || {};
    const fromOverrides = cfg.overrides?.mesh_params?.extra_refinement_regions;
    const list = Array.isArray(fromOverrides) ? fromOverrides : cfg.mesh_params?.extra_refinement_regions;
    return Array.isArray(list) ? this.cloneConfig(list) : [];
  }

  /** Store the user's boxes where the config keeps them (top-level mesh_params if it already does). */
  setUserRefinementRegions(list) {
    const cfg = this.activeConfig || (this.activeConfig = {});
    const overrides = cfg.overrides || {};
    const inOverrides = Array.isArray(overrides.mesh_params?.extra_refinement_regions);
    const topLevel = !inOverrides && Array.isArray(cfg.mesh_params?.extra_refinement_regions);
    if (topLevel) {
      if (list.length) cfg.mesh_params.extra_refinement_regions = list;
      else {
        delete cfg.mesh_params.extra_refinement_regions;
        if (!Object.keys(cfg.mesh_params).length) delete cfg.mesh_params;
      }
    } else {
      const mesh = overrides.mesh_params || {};
      if (list.length) mesh.extra_refinement_regions = list;
      else delete mesh.extra_refinement_regions;
      if (Object.keys(mesh).length) overrides.mesh_params = mesh;
      else delete overrides.mesh_params;
      if (Object.keys(overrides).length) cfg.overrides = overrides;
      else delete cfg.overrides;
    }
    this.syncConfigToJsonDrawer();
    this.updateDomainBoxVisualization();
  }

  static formatCellSize(cell) {
    const c = Number(cell);
    if (!Number.isFinite(c) || c <= 0) return '—';
    return c >= 0.1 ? `${c.toFixed(2)} m` : `${(c * 1000).toFixed(c >= 0.01 ? 0 : 1)} mm`;
  }

  renderRefinementRegions(refinement) {
    this._lastRefinement = refinement;
    const regions = Array.isArray(refinement?.regions) ? refinement.regions : [];
    const tbody = document.getElementById('cfg-refbox-tbody');
    if (tbody) {
      if (!regions.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">No refinement boxes</td></tr>';
      } else {
        tbody.innerHTML = regions.map((r) => {
          const name = this.escapeHtml(r.name || '');
          const dims = [0, 1, 2].map((i) => (Number(r.max[i]) - Number(r.min[i])).toFixed(2)).join(' × ');
          const user = r.source === 'user';
          const actions = user
            ? `<button type="button" class="btn btn-ghost btn-xs" data-refbox-edit="${name}">edit</button>`
              + `<button type="button" class="btn btn-ghost btn-xs" data-refbox-remove="${name}">remove</button>`
            : '';
          return `<tr data-refbox="${name}"><td>${name}</td>`
            + `<td class="monospace">${this.escapeHtml(String(r.level))}</td>`
            + `<td class="monospace">${CFDApp.formatCellSize(r.cell_size)}</td>`
            + `<td class="monospace">${dims}</td>`
            + `<td class="${user ? 'mesh-metric-usable' : 'text-muted'}">${user ? 'yours' : 'auto'}</td>`
            + `<td>${actions}</td></tr>`;
        }).join('');
      }
    }
    const shells = document.getElementById('cfg-refbox-shells');
    if (shells) {
      const list = Array.isArray(refinement?.distance_shells) ? refinement.distance_shells : [];
      const missing = Array.isArray(refinement?.ground_gap_missing_parts) ? refinement.ground_gap_missing_parts : [];
      shells.textContent = [
        list.length
          ? `Also refined around the surface (not drawn): ${list.map((d) => `L${d.level} within ${Number(d.distance).toFixed(3)} m`).join(', ')}.`
          : '',
        missing.length
          ? `Ground-gap parts not among the loaded STLs: ${missing.join(', ')} (generation will refuse them).`
          : '',
      ].filter(Boolean).join(' ');
      shells.classList.toggle('text-danger', missing.length > 0);
    }
    this.viewer?.updateRefinementRegions?.(regions);
    if (this._editingRefBox !== undefined) this.previewDraftRefBox();
  }

  /** Show the fields of the chosen domain option: the target for blockage, min/max for custom. */
  updateDomainModeUI() {
    const mode = this.getVal('cfg-domain-box') || 'auto';
    const group = document.getElementById('group-domain-blockage');
    if (group) group.style.display = mode === 'blockage' ? '' : 'none';
    const custom = document.getElementById('custom-domain-container');
    if (custom) custom.style.display = mode === 'custom' ? 'block' : 'none';
  }

  /**
   * The server measures a frontal area it has not seen in the background and replies "pending": ask again
   * until the number is in. A newer request (the settings changed) takes over from this one.
   */
  _scheduleBlockageRecheck(seq, info) {
    clearTimeout(this._blockageRecheck);
    if (!info || !info.pending) {
      this._blockageRechecks = 0;
      return;
    }
    this._blockageRechecks = (this._blockageRechecks || 0) + 1;
    if (this._blockageRechecks > CFDApp.BLOCKAGE_RECHECK_MAX) return;
    this._blockageRecheck = setTimeout(() => {
      if (seq === this._domainBoxSeq) this.updateDomainBoxVisualization(false);
    }, CFDApp.BLOCKAGE_RECHECK_MS);
  }

  renderBlockage(info) {
    const el = document.getElementById('cfg-domain-blockage-preview');
    let text = '';
    if (info && info.pending) {
      text = 'Measuring the frontal area for the blockage readout (once per STL version)…';
    } else if (info && info.blockage && info.target) {
      text = `Blockage ${(100 * info.blockage).toFixed(2)} % (target ${(100 * info.target).toFixed(2)} %), `
        + `frontal area ≈ ${Number(info.frontal_area).toFixed(4)} m², measured as case generation does.`;
    } else if (info && info.blockage) {
      text = `Blockage of this domain ≈ ${(100 * info.blockage).toFixed(2)} % `
        + `(frontal area ≈ ${Number(info.frontal_area).toFixed(4)} m²). No target set: the walls follow the factors.`;
    } else if (info && info.note) {
      text = `Blockage target ${(100 * info.target).toFixed(2)} %: ${info.note}.`;
    }
    if (el) el.textContent = text;
    const badge = document.getElementById('viewer-domain-badge');
    if (badge) badge.title = text;
  }

  /** Read the editor fields: { region } when valid, else { error }. */
  readRefBoxForm() {
    const name = (this.getVal('cfg-refbox-name') || '').trim();
    if (!/^[A-Za-z][A-Za-z0-9_]*$/.test(name)) {
      return { error: 'Name: start with a letter; letters, digits and _ only.' };
    }
    const levelRaw = this.getVal('cfg-refbox-level');
    const level = Number(levelRaw);
    if (levelRaw === '' || !Number.isInteger(level) || level < 0 || level > 10) {
      return { error: 'Level: a whole number from 0 to 10.' };
    }
    const num = (id) => {
      const v = this.getVal(id);
      return v === '' || v === null || v === undefined ? NaN : Number(v);
    };
    const min = ['x', 'y', 'z'].map((a) => num(`cfg-refbox-min-${a}`));
    const max = ['x', 'y', 'z'].map((a) => num(`cfg-refbox-max-${a}`));
    if (![...min, ...max].every(Number.isFinite)) return { error: 'Corners: fill in all six numbers.' };
    const bad = [0, 1, 2].filter((i) => min[i] >= max[i]).map((i) => 'xyz'[i]);
    if (bad.length) return { error: `Corners: min must be below max on ${bad.join(', ')}.` };
    return { region: { name, min, max, level } };
  }

  setRefBoxStatus(text, isError = false) {
    const el = document.getElementById('cfg-refbox-status');
    if (!el) return;
    el.textContent = text || '';
    el.classList.toggle('text-danger', Boolean(isError && text));
  }

  fillRefBoxForm(region) {
    this.setVal('cfg-refbox-name', region?.name ?? '');
    this.setVal('cfg-refbox-level', region?.level ?? '');
    ['x', 'y', 'z'].forEach((a, i) => {
      this.setVal(`cfg-refbox-min-${a}`, region?.min?.[i] ?? '');
      this.setVal(`cfg-refbox-max-${a}`, region?.max?.[i] ?? '');
    });
  }

  /** Draw the box being edited on top of the last preview, before it is saved. */
  previewDraftRefBox() {
    if (!this.viewer) return;
    const regions = (this._lastRefinement?.regions || []).filter((r) => r.name !== this._editingRefBox);
    const { region, error } = this.readRefBoxForm();
    const anyField = CFDApp.REFBOX_FIELDS.some((id) => (this.getVal(id) ?? '') !== '');
    this.setRefBoxStatus(anyField ? (error || 'Preview only: press "Add / update box" to keep it.') : '', Boolean(error));
    if (!region) {
      this.viewer?.updateRefinementRegions?.(this._lastRefinement?.regions || []);
      return;
    }
    const base = Number(this._lastRefinement?.base_cell_size);
    const draft = { ...region, source: 'user', cell_size: base > 0 ? base / 2 ** region.level : null };
    this.viewer?.updateRefinementRegions?.([...regions.filter((r) => r.name !== region.name), draft]);
    this.viewer?.highlightRegion?.(region.name);
  }

  saveRefBox() {
    const { region, error } = this.readRefBoxForm();
    if (!region) {
      this.setRefBoxStatus(error, true);
      return;
    }
    const list = this.userRefinementRegions();
    const auto = (this._lastRefinement?.regions || []).filter((r) => r.source !== 'user').map((r) => r.name);
    if (auto.includes(region.name)) {
      this.setRefBoxStatus(`"${region.name}" is one of RapidFOAM's own boxes: pick another name.`, true);
      return;
    }
    const editing = this._editingRefBox;
    const clash = list.findIndex((r) => r?.name === region.name);
    if (clash >= 0 && region.name !== editing) {
      this.setRefBoxStatus(`A box named "${region.name}" already exists: edit it or pick another name.`, true);
      return;
    }
    const at = editing !== undefined ? list.findIndex((r) => r?.name === editing) : -1;
    if (at >= 0) list[at] = { ...list[at], ...region }; // keeps gap_level / gap_mode set in JSON
    else list.push(region);
    this._editingRefBox = undefined;
    this.fillRefBoxForm(null);
    this.setRefBoxStatus(`Saved "${region.name}".`);
    this.setUserRefinementRegions(list);
    this.viewer?.highlightRegion?.(region.name);
  }

  editRefBox(name) {
    const region = this.userRefinementRegions().find((r) => r?.name === name);
    if (!region) return;
    this._editingRefBox = name;
    this.fillRefBoxForm(region);
    this.previewDraftRefBox();
  }

  removeRefBox(name) {
    const list = this.userRefinementRegions();
    const kept = list.filter((r) => r?.name !== name);
    if (kept.length === list.length) return;
    if (this._editingRefBox === name) {
      this._editingRefBox = undefined;
      this.fillRefBoxForm(null);
    }
    this.setRefBoxStatus(`Removed "${name}".`);
    this.viewer?.highlightRegion?.(null);
    this.setUserRefinementRegions(kept);
  }

  clearRefBoxForm() {
    this._editingRefBox = undefined;
    this.fillRefBoxForm(null);
    this.setRefBoxStatus('');
    this.viewer?.highlightRegion?.(null);
    this.viewer?.updateRefinementRegions?.(this._lastRefinement?.regions || []);
  }

  /** Start a new box: the geometry's bounds grown by 10 % of its size each way, at level 3. */
  newRefBoxAroundGeometry() {
    const b = this.currentSTLBounds;
    if (!b || !Array.isArray(b.min) || !Array.isArray(b.max)) {
      this.setRefBoxStatus('Load geometry first, or type the corners.', true);
      return;
    }
    const taken = new Set([
      ...this.userRefinementRegions().map((r) => r?.name),
      ...(this._lastRefinement?.regions || []).map((r) => r.name),
    ]);
    let n = 1;
    while (taken.has(`userBox${n}`)) n += 1;
    const round = (v) => Math.round(v * 1000) / 1000;
    const pad = [0, 1, 2].map((i) => 0.1 * (b.max[i] - b.min[i]));
    this._editingRefBox = undefined;
    this.fillRefBoxForm({
      name: `userBox${n}`,
      level: 3,
      min: [0, 1, 2].map((i) => round(b.min[i] - pad[i])),
      max: [0, 1, 2].map((i) => round(b.max[i] + pad[i])),
    });
    this.previewDraftRefBox();
  }

  applyMeshRegionOverride() {
    const stem = this.getVal('cfg-region-stem');
    if (!stem) return;
    const nLayers = this.getVal('cfg-region-layers');
    const surfMin = this.getVal('cfg-region-surfmin');
    const surfMax = this.getVal('cfg-region-surfmax');
    const edge = this.getVal('cfg-region-edge');
    const spec = {};
    if (nLayers !== '') spec.n_layers = parseInt(nLayers, 10);
    if (edge !== '') spec.edge_level = parseInt(edge, 10);
    if (surfMin !== '' && surfMax !== '') spec.surface_level = [parseInt(surfMin, 10), parseInt(surfMax, 10)];
    if (!Object.keys(spec).length) {
      this.showToast('Enter at least one override value.', 'warning');
      return;
    }
    const overrides = this.activeConfig.overrides || {};
    overrides.mesh_regions = { ...(overrides.mesh_regions || {}), [stem]: spec };
    this.activeConfig.overrides = overrides;
    this.setVal('cfg-region-layers', '');
    this.setVal('cfg-region-surfmin', '');
    this.setVal('cfg-region-surfmax', '');
    this.setVal('cfg-region-edge', '');
    this.syncConfigToJsonDrawer();
    this.updateDomainBoxVisualization();
    this.showToast(`Override applied to ${stem}.`, 'success');
  }

  clearMeshRegionOverride(stem) {
    const overrides = this.activeConfig.overrides || {};
    if (overrides.mesh_regions && overrides.mesh_regions[stem] !== undefined) {
      delete overrides.mesh_regions[stem];
      if (!Object.keys(overrides.mesh_regions).length) delete overrides.mesh_regions;
      if (!Object.keys(overrides).length) delete this.activeConfig.overrides;
    }
    this.syncConfigToJsonDrawer();
    this.updateDomainBoxVisualization();
  }

  clearAllOverrides() {
    const overrideIds = [
      'cfg-override-solver-endtime',
      'cfg-override-solver-writeinterval',
      'cfg-override-solver-purgewrite',
      'cfg-override-monitor-threshold',
      'cfg-override-monitor-window',
      'cfg-override-monitor-miniters',
      'cfg-override-ref-aref',
      'cfg-override-ref-lref',
      'cfg-override-ref-cofr-x',
      'cfg-override-ref-cofr-y',
      'cfg-override-ref-cofr-z',
      'cfg-override-basecell',
      'cfg-override-surf-min',
      'cfg-override-surf-max',
      'cfg-override-edge',
      'cfg-override-nearwake',
      'cfg-override-farwake',
      'cfg-override-featurecells',
      'cfg-override-maxsurflevel',
      'cfg-override-grading-ratio',
      'cfg-override-groundgap-level',
      'cfg-override-groundgap-parts',
      'cfg-override-feature-angle',
      'cfg-override-layer-nlayers',
      'cfg-override-layer-expansion',
      'cfg-override-layer-yplus',
      'cfg-override-layer-firstlayer',
      'cfg-override-layer-minthickness',
      'cfg-override-layer-minratio',
      'cfg-override-fluid-rho',
      'cfg-override-fluid-nu',
      'cfg-override-turb-model',
      'cfg-override-turb-intensity',
      'cfg-override-turb-nut-ratio',
    ];
    overrideIds.forEach((id) => this.setVal(id, ''));
    this._preservedGrading = null;
    this.setSelectValue('cfg-override-grading', 'uniform');
    this.setSelectValue('cfg-override-groundgap', 'auto');
    this.setSelectValue('cfg-override-layer-mode', 'auto');
    this.setSelectValue('cfg-override-layer-ground', 'auto');
    this.setSelectValue('cfg-override-layer-twopass', 'auto');
    this.setSelectValue('cfg-override-layer-yplusfit', 'auto');
    this.setSelectValue('cfg-override-autosize', 'auto');
    this.setSelectValue('cfg-override-autogap', 'auto');
    this.setSelectValue('cfg-override-solver-reconstruct', 'auto');
    this.setSelectValue('cfg-override-monitor-faildiv', 'auto');
    ['cfg-field-wall-shear', 'cfg-field-yplus', 'cfg-field-minmax'].forEach(
      (id) => this.setCheck(id, true),
    );
    this.setCheck('cfg-field-vorticity', false);
    this.updateLayerModeUI();
    const preview = document.getElementById('cfg-layer-preview');
    if (preview) preview.textContent = '';
    const effPreview = document.getElementById('cfg-effective-layers');
    if (effPreview) effPreview.textContent = '';
    const autoPreview = document.getElementById('cfg-auto-size-preview');
    if (autoPreview) autoPreview.textContent = '';
    this.buildConfigFromVisualForm();
    this.showToast('All overrides cleared. Falling back to fidelity presets & defaults.', 'info');
  }

  async autoSymmetryPlaneCenter() {
    let center = null;
    let axisName = 'X';

    // 1. Try local Three.js or cached bounds
    let bounds = this.currentSTLBounds;
    if (!bounds && this.viewer && this.viewer.currentMesh) {
      const geo = this.viewer.currentMesh.geometry;
      if (geo && geo.boundingBox) {
        bounds = {
          min: [geo.boundingBox.min.x, geo.boundingBox.min.y, geo.boundingBox.min.z],
          max: [geo.boundingBox.max.x, geo.boundingBox.max.y, geo.boundingBox.max.z],
        };
      }
    }

    if (bounds && bounds.min && bounds.max) {
      const flowDir = this.activeConfig.flow?.direction || '-z';
      const dfAxis = this.activeConfig.outputs?.downforce_axis || '-y';
      const axisToIdx = { 'x': 0, 'y': 1, 'z': 2 };
      const flowIdx = axisToIdx[flowDir.replace(/^[+-]/, '').toLowerCase()] ?? 2;
      const upIdx = axisToIdx[dfAxis.replace(/^[+-]/, '').toLowerCase()] ?? 1;
      const lateralIdx = [0, 1, 2].find((i) => i !== flowIdx && i !== upIdx) ?? 0;
      axisName = ['X', 'Y', 'Z'][lateralIdx];

      const minVal = bounds.min[lateralIdx];
      const maxVal = bounds.max[lateralIdx];
      center = (minVal + maxVal) / 2.0;
      center = Math.round(center * 10000) / 10000;
      if (Math.abs(center) < 0.0001) center = 0.0;
    } else {
      // 2. Fetch from backend domain-box endpoint
      try {
        const res = await fetch('/api/geometry/domain-box', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ config: this.activeConfig }),
        });
        if (res.ok) {
          const data = await res.json();
          if (data.auto_symmetry_plane !== undefined) {
            center = data.auto_symmetry_plane;
            axisName = (data.lateral_axis || 'x').toUpperCase();
          }
        }
      } catch (err) {
        console.warn('Could not derive symmetry plane center:', err);
      }
    }

    if (center === null || isNaN(center)) {
      this.showToast('Could not calculate symmetry center (no geometry loaded)', 'warning');
      return;
    }

    // Apply to input and active config
    this.setVal('cfg-symmetry-plane', center);
    this.activeConfig.symmetry_plane = center;
    this.buildConfigFromVisualForm();

    this.showToast(`Auto Symmetry Plane set to center (${axisName} = ${center} m)`, 'success');
  }

  async updateDomainBoxVisualization(autoFit = false) {
    // Only the newest request may draw: an older reply arriving late would
    // otherwise overwrite the preview of the current settings. A fit asked for by
    // a superseded request is carried over to the one that replaces it.
    this._domainBoxSeq = (this._domainBoxSeq || 0) + 1;
    const seq = this._domainBoxSeq;
    if (autoFit) this._domainBoxFitPending = true;
    if (this._domainBoxAbort) this._domainBoxAbort.abort();
    const controller = typeof AbortController === 'function' ? new AbortController() : null;
    this._domainBoxAbort = controller;
    try {
      const res = await fetch('/api/geometry/domain-box', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          config: this.activeConfig,
          bounds: this.currentSTLBounds || null,
        }),
        signal: controller ? controller.signal : undefined,
      });
      if (seq !== this._domainBoxSeq || !res.ok) return;
      const data = await res.json();
      if (seq !== this._domainBoxSeq) return;
      if (this._domainBoxAbort === controller) this._domainBoxAbort = null;
      autoFit = Boolean(this._domainBoxFitPending);
      this._domainBoxFitPending = false;
      // A domain-box refresh happens whenever the geometry/config changes, so
      // refresh the layer + feature auto-sizing preview from the same payload.
      // This runs even when the 3D viewer is unavailable, so the per-surface and
      // layer readouts still update.
      if (data.layer_preview) this.renderLayerPreview(data.layer_preview);
      if (data.per_surface) this.renderPerSurface(data.per_surface);
      this.renderRefinementRegions(data.refinement || null);
      this.renderBlockage(data.domain_blockage || null);
      this._scheduleBlockageRecheck(seq, data.domain_blockage || null);
      if (!this.viewer) return;
      // No geometry selected and no explicit coordinates: the server sizes the domain around a stand-in
      // reference car, which would be misleading to draw, so clear the box instead.
      const noGeometry = !(this.activeConfig.stl_files || []).length;
      const explicitBox = typeof this.activeConfig.domain_box === 'object' && this.activeConfig.domain_box !== null;
      if (noGeometry && !explicitBox) {
        this.viewer.updateDomainBox?.(null, null);
        this.viewer.updateRefinementRegions?.([]);
        return;
      }
      if (data.domain_box && data.domain_box.min && data.domain_box.max) {
        const faces = this.activeConfig.domain_faces || {};
        const hasSymmetry = Object.values(faces).some((f) => String(f).toLowerCase().includes('symmetry'));
        const sym = (hasSymmetry && this.activeConfig.symmetry_plane !== undefined && this.activeConfig.symmetry_plane !== null)
          ? Number(this.activeConfig.symmetry_plane)
          : null;
        const flowDir = this.activeConfig.flow?.direction || '-z';
        const upSigned = CFDApp.upFromDownforce(this.activeConfig.outputs?.downforce_axis);
        const upAxis = upSigned.slice(1);
        const flowAxisName = flowDir.replace(/^[+-]/, '').toLowerCase();
        const latAxis = ['x', 'y', 'z'].find((a) => a !== flowAxisName && a !== upAxis) || 'x';
        this.viewer.updateDomainBox(data.domain_box.min, data.domain_box.max, sym, flowDir, upSigned, latAxis);
        if (autoFit) {
          this.viewer.fitView('domain');
          const btnFitDomain = document.getElementById('btn-fit-domain');
          const btnFitModel = document.getElementById('btn-fit-model');
          btnFitDomain?.classList.add('active');
          btnFitModel?.classList.remove('active');
        }
      }
    } catch (err) {
      if (err && err.name === 'AbortError') return; // superseded by a newer request
      console.warn('Error updating domain box visualization:', err);
    }
  }

  isGenericPlaceholder(filename) {
    // 'geometry.stl' only acts as a placeholder when no such file actually
    // exists on the server. If it is a real uploaded/example geometry it must
    // be rendered like any other STL.
    if (filename !== 'geometry.stl') return false;
    const list = Array.isArray(this.availableSTLs) ? this.availableSTLs : null;
    if (list === null) return false; // availability unknown -> never hide
    return !list.some((s) => s.filename === filename);
  }

  async loadAllActiveSTLsFromServer(autoFit = true) {
    if (!this.viewer) return;

    const stlsToLoad = (this.activeConfig.stl_files || []).filter(
      (f) => f && !this.isGenericPlaceholder(f)
    );

    // Loading a config asks for the same set twice (the form sync and the
    // loader itself): share the load that is already running for it.
    const key = JSON.stringify(stlsToLoad);
    const running = this._stlLoad;
    if (running && running.key === key) {
      if (autoFit) running.autoFit = true;
      return running.promise;
    }
    this._stlLoadGen = (this._stlLoadGen || 0) + 1;
    const load = { key, autoFit, gen: this._stlLoadGen };
    load.promise = this._loadSTLsIntoViewer(stlsToLoad, load).finally(() => {
      if (this._stlLoad === load) this._stlLoad = null;
    });
    this._stlLoad = load;
    return load.promise;
  }

  /**
   * Empty the 3D viewer. When a model was shown, also put the view back as it was on page load: the camera,
   * zoom limit and flow arrow were aimed and sized for it. This runs when the geometry goes, not when its
   * domain reply arrives, so removing an STL before its domain is drawn still resets the view.
   */
  _emptyViewer(alwaysReset = false) {
    if (!this.viewer) return;
    const hadModel = (this.viewer.stlMeshes?.size || 0) > 0;
    this.viewer.clearSTLs();
    if (hadModel || alwaysReset) this.viewer.resetToEmpty?.();
  }

  async _loadSTLsIntoViewer(stlsToLoad, load) {
    if (stlsToLoad.length === 0) {
      this._emptyViewer();
      this.currentSTLBounds = null;
      await this.updateDomainBoxVisualization(true);
      return;
    }

    const fetched = await Promise.all(stlsToLoad.map(async (filename) => {
      try {
        return [filename, await this.fetchStlForViewer(`/api/stl/file/${encodeURIComponent(filename)}`)];
      } catch (err) {
        console.warn(`Could not load STL '${filename}' from server:`, err);
        return [filename, null];
      }
    }));
    // A newer selection started while these downloaded: it owns the viewer now.
    // (Two loads that both cleared and then both added left every body twice.)
    if (load.gen !== this._stlLoadGen || !this.viewer) return;

    this.viewer.clearSTLs();
    for (const [filename, stl] of fetched) {
      if (stl) this.viewer.addSTLFromArrayBuffer(stl.buffer, filename, { bounds: stl.bounds });
    }

    this.currentSTLBounds = this.viewer.getCombinedBoundingBox();
    await this.updateDomainBoxVisualization(load.autoFit);
  }

  async handleSTLFiles(files) {
    const stlFiles = Array.from(files).filter((f) => f.name.toLowerCase().endsWith('.stl'));
    if (stlFiles.length === 0) {
      this.showToast('Please select valid .stl files', 'warning');
      return;
    }

    let loadedCount = 0;
    for (const file of stlFiles) {
      try {
        let targetFilename = file.name;

        // Check if file already exists locally or on cluster
        let checkRes = null;
        try {
          const cRes = await fetch(`/api/stl/check-exists?filename=${encodeURIComponent(file.name)}`);
          if (cRes.ok) checkRes = await cRes.json();
        } catch (e) {
          console.warn('Could not check STL existence:', e);
        }

        if (checkRes && checkRes.exists) {
          const loc = checkRes.local_exists && checkRes.cluster_exists
            ? 'locally and on cluster'
            : checkRes.cluster_exists ? 'on the remote cluster' : 'in the local library';

          const dotIdx = file.name.lastIndexOf('.');
          const stem = dotIdx > 0 ? file.name.slice(0, dotIdx) : file.name;
          const ext = dotIdx > 0 ? file.name.slice(dotIdx) : '.stl';
          const suggestedName = `${stem}_v2${ext}`;

          const decision = await this.showConfirmDialog({
            title: `${file.name} already exists`,
            message: `A geometry file named "${file.name}" already exists ${loc}.`,
            warning: `Overwriting will replace the surface geometry for all future simulation cases referencing this filename.`,
            severity: 'warning',
            allowRename: true,
            suggestedName: suggestedName,
            confirmText: 'Overwrite file',
            confirmClass: 'btn-warning',
            cancelText: 'Skip / Cancel',
          });

          if (decision.action === 'cancel') {
            this.showToast(`Upload skipped for ${file.name}`, 'info');
            continue;
          }

          if (decision.action === 'rename' && decision.newName) {
            targetFilename = decision.newName;
            if (!targetFilename.toLowerCase().endsWith('.stl')) {
              targetFilename += '.stl';
            }
          }
        }

        // 1. Preview in Three.js locally without overwriting other parts. A large file (the DrivAer body
        //    is 650 MB of ASCII) would freeze the page if parsed here: it is uploaded first and shown
        //    from the server's display copy instead (step 3).
        const large = file.size > LARGE_STL_BYTES;
        if (!large) {
          const buffer = await file.arrayBuffer();
          if (this.viewer) this.viewer.addSTLFromArrayBuffer(buffer, targetFilename);
          loadedCount++;
        } else {
          this.showToast(`Uploading ${file.name} (${(file.size / 1048576).toFixed(0)} MB)…`, 'info');
        }

        // 2. Upload to server stl/ directory
        const formData = new FormData();
        formData.append('file', file);
        if (targetFilename !== file.name) {
          formData.append('override_name', targetFilename);
        }
        const res = await fetch('/api/stl/upload', {
          method: 'POST',
          body: formData,
        });
        const data = await res.json();
        if (data.success) {
          if (!this.activeConfig.stl_files) this.activeConfig.stl_files = [];
          // Drop the generic placeholder only when it is not a real file
          this.activeConfig.stl_files = this.activeConfig.stl_files.filter(
            (f) => !this.isGenericPlaceholder(f)
          );
          if (!this.activeConfig.stl_files.includes(targetFilename)) {
            this.activeConfig.stl_files.push(targetFilename);
          }
          // 3. Large file: show the server's display copy (built once; about 20 s for the DrivAer body).
          if (large && this.viewer) {
            // The domain needs only the exact bounds, which the server read during the upload: ask for it
            // now, so it is drawn while the display copy is still being built. Without viewer bounds the
            // server takes every active STL's bounds from its cache. Not awaited; the refresh below, once
            // the model is drawn, supersedes it.
            this.currentSTLBounds = null;
            this.renderActiveSTLChips(this.activeConfig.stl_files);
            this.updateDomainBoxVisualization(true);
            this.showToast(`Preparing a display copy of ${targetFilename}…`, 'info');
            const stl = await this.fetchStlForViewer(`/api/stl/file/${encodeURIComponent(targetFilename)}`);
            if (stl) {
              this.viewer.addSTLFromArrayBuffer(stl.buffer, targetFilename, { bounds: stl.bounds });
              loadedCount++;
            }
          }
        }
      } catch (err) {
        console.error(`Error processing STL file ${file.name}:`, err);
        this.showToast(`Error processing ${file.name}: ${err.message}`, 'error');
      }
    }

    // 3. Recompute domain and update UI once all STLs are loaded
    if (this.viewer) {
      this.currentSTLBounds = this.viewer.getCombinedBoundingBox();
    }
    this.renderActiveSTLChips(this.activeConfig.stl_files);
    this.syncConfigToJsonDrawer();
    await this.updateDomainBoxVisualization(true);
    if (loadedCount > 0) {
      this.showToast(`Loaded ${loadedCount} STL ${loadedCount === 1 ? 'geometry' : 'geometries'} into 3D viewer`, 'success');
    }
  }

  renderActiveSTLChips(stlList) {
    const container = document.getElementById('stl-chip-list');
    const countBadge = document.getElementById('active-stl-count');
    if (!container) return;

    container.innerHTML = '';
    if (countBadge) countBadge.textContent = `${stlList.length} files`;

    const STL_CHIP_COLORS = [
      '#338ced', '#e76624', '#00a888', '#d28e05',
      '#e24d8b', '#0aac23', '#9887ef', '#eb6263'
    ];

    const EYE_OPEN_SVG = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>';
    const EYE_OFF_SVG = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/></svg>';

    stlList.forEach((filename, idx) => {
      const color = STL_CHIP_COLORS[idx % STL_CHIP_COLORS.length];
      const isVisible = this.viewer && typeof this.viewer.isSTLVisible === 'function'
        ? this.viewer.isSTLVisible(filename)
        : true;
      const chip = document.createElement('div');
      chip.className = isVisible ? 'stl-chip active' : 'stl-chip active is-hidden';
      chip.style.borderColor = `${color}55`;
      chip.innerHTML = `
        <span class="stl-chip-dot" style="background: ${color}; width: 8px; height: 8px; border-radius: 50%; display: inline-block; margin-right: 4px;"></span>
        <span class="stl-chip-name">${this.escapeHtml(filename)}</span>
        <button type="button" class="btn-toggle-vis" title="${isVisible ? 'Hide in 3D view' : 'Show in 3D view'}" aria-label="Toggle visibility">${isVisible ? EYE_OPEN_SVG : EYE_OFF_SVG}</button>
        <span class="stl-chip-remove btn-remove" title="Remove">&times;</span>
      `;

      // Clicking chip highlights part in 3D viewer
      chip.addEventListener('click', (e) => {
        if (!e.target.closest('.btn-remove') && !e.target.closest('.btn-toggle-vis')) {
          if (this.viewer) {
            this.viewer.highlightSTL(filename);
          }
        }
      });

      // Eye button toggles part visibility in 3D scene without removing from config
      chip.querySelector('.btn-toggle-vis').addEventListener('click', (e) => {
        e.stopPropagation();
        if (!this.viewer || typeof this.viewer.setSTLVisibility !== 'function') return;
        const nextVisible = !this.viewer.isSTLVisible(filename);
        this.viewer.setSTLVisibility(filename, nextVisible);
        chip.classList.toggle('is-hidden', !nextVisible);
        const btn = e.currentTarget;
        btn.innerHTML = nextVisible ? EYE_OPEN_SVG : EYE_OFF_SVG;
        btn.title = nextVisible ? 'Hide in 3D view' : 'Show in 3D view';
      });

      // Removing chip deletes from 3D scene and config
      chip.querySelector('.btn-remove').addEventListener('click', (e) => {
        e.stopPropagation();
        this.activeConfig.stl_files = this.activeConfig.stl_files.filter((f) => f !== filename);
        if (this.viewer) {
          // The last one: always reset, even if its model is still loading (the camera may already be
          // fitted to a domain drawn first).
          if (this.activeConfig.stl_files.length === 0) this._emptyViewer(true);
          else this.viewer.removeSTL(filename);
          this.currentSTLBounds = this.viewer.getCombinedBoundingBox();
        }
        this.renderActiveSTLChips(this.activeConfig.stl_files);
        this.syncConfigToJsonDrawer();
        this.updateDomainBoxVisualization(false);
        this.showToast(`Removed ${filename}`, 'info');
      });

      container.appendChild(chip);
    });
  }

  async loadExistingSTLs(loadViewer = true) {
    try {
      const res = await fetch('/api/stl/list');
      const stls = await res.json();
      this.availableSTLs = stls || [];
      if (stls && stls.length > 0) {
        const availableNames = new Set(stls.map((s) => s.filename));
        const validActive = (this.activeConfig?.stl_files || []).filter((f) => availableNames.has(f));
        if (validActive.length > 0) {
          this.activeConfig.stl_files = validActive;
        } else {
          this.activeConfig.stl_files = [stls[0].filename];
        }
        this.renderActiveSTLChips(this.activeConfig.stl_files);
        if (loadViewer) await this.loadAllActiveSTLsFromServer(true);
      } else {
        // No STLs available in stl/ directory
        this.activeConfig.stl_files = [];
        this.renderActiveSTLChips([]);
        if (loadViewer) await this.updateDomainBoxVisualization(true);
      }
    } catch {}
  }

  // -------------------------------------------------------------
  // Template & Config Loading
  // -------------------------------------------------------------
  async loadTemplatesList() {
    try {
      const res = await fetch('/api/config/templates');
      const templates = await res.json();
      const select = document.getElementById('select-template');
      if (select && templates.length > 0) {
        select.innerHTML = '';
        templates.forEach((t) => {
          const opt = document.createElement('option');
          opt.value = t.filename;
          opt.textContent = `configs/${t.filename}`;
          select.appendChild(opt);
        });
      }
    } catch {}
  }

  async loadConfigFile(filename, quiet = false) {
    try {
      const res = await fetch(`/api/config/load-file?filename=${encodeURIComponent(filename)}`);
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      this.activeConfig = data.raw_config;
      if (filename === 'config.json' && this._clusterSlurmDefaults && Object.keys(this._clusterSlurmDefaults).length) {
        this.activeConfig.slurm = { ...(this.activeConfig.slurm || {}), ...this._clusterSlurmDefaults };
      }
      this.updateVisualFormFromConfig(this.activeConfig);
      this.syncConfigToJsonDrawer();
      const select = document.getElementById('select-template');
      if (select) select.value = filename;

      if (this.activeConfig.stl_files && this.activeConfig.stl_files.length > 0) {
        this.renderActiveSTLChips(this.activeConfig.stl_files);
        await this.loadAllActiveSTLsFromServer(true);
      } else {
        this._emptyViewer();
        this.currentSTLBounds = null;
        await this.updateDomainBoxVisualization(true);
      }

      if (!quiet) this.showToast(`Loaded template ${filename}`, 'success');
      return true;
    } catch (err) {
      if (!quiet) this.showToast(`Failed to load config: ${err.message}`, 'error');
      return false;
    }
  }

  // -------------------------------------------------------------
  // Validation & Case Submission
  // -------------------------------------------------------------
  async validateCurrentConfig() {
    this.buildConfigFromVisualForm();
    try {
      const res = await fetch('/api/case/generate-and-submit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          config: this.activeConfig,
          upload_to_cluster: false,
          generate_remotely: false,
          submit_slurm: false,
          generate_locally: false,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Validation failed');
      this.showToast('Configuration valid. Ready to generate.', 'success');
      if (data.warnings && data.warnings.length > 0) {
        data.warnings.forEach((w) => this.showToast(w, 'info'));
      }
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  async generateCaseLocally() {
    this.buildConfigFromVisualForm();
    // In grid-study mode generate all three variants locally.
    if (this.runMode === 'grid') {
      return this.generateRefinementStudy(false);
    }
    const caseName = this.activeConfig.case_name || 'my_case';

    // Check if case already exists locally or on cluster
    const check = await this.checkCaseNameExists(caseName);
    if (check && check.exists) {
      const decision = await this.showConfirmDialog({
        title: `Case "${caseName}" already exists`,
        message: `A case named "${caseName}" was found in your local cases/ directory or configs.`,
        warning: `Generating locally will overwrite the existing case directory and system dictionaries in cases/${caseName}/.`,
        severity: 'warning',
        allowRename: false,
        confirmText: 'Overwrite case',
        confirmClass: 'btn-warning',
        cancelText: 'Cancel & Change Name',
      });

      if (decision.action === 'cancel') {
        this.showToast('Generation cancelled. Please update Case Name.', 'info');
        const caseInput = document.getElementById('cfg-case-name');
        if (caseInput) {
          caseInput.focus();
          caseInput.select();
        }
        return;
      }
    }

    const btnGenLocal = document.getElementById('btn-generate-local');
    if (btnGenLocal) {
      btnGenLocal.disabled = true;
      btnGenLocal.textContent = 'Generating...';
    }
    try {
      const res = await fetch('/api/case/generate-and-submit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          config: this.activeConfig,
          upload_to_cluster: false,
          generate_remotely: false,
          submit_slurm: false,
          generate_locally: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Generation failed');
      this.showToast(`Case '${data.case_name}' generated locally in cases/`, 'success');
      await this.loadCasesArchive();
    } catch (err) {
      this.showToast(`Generation error: ${err.message}`, 'error');
    } finally {
      if (btnGenLocal) btnGenLocal.disabled = false;
      this.updateActionButtons();
    }
  }

  setRunMode(mode) {
    this.runMode = mode === 'grid' ? 'grid' : 'normal';
    // The run configuration is a single card row: three fidelity cards plus a
    // grid-study card. Remember the last chosen fidelity so switching back from
    // grid mode restores it.
    const group = document.querySelector('#fidelity-cards-group');
    if (group) {
      const cards = Array.from(group.querySelectorAll('.fidelity-card'));
      const prev = cards.find((c) => !c.dataset.mode && c.classList.contains('selected'));
      if (prev) this._lastFidelityCard = prev;
      const keep = this._lastFidelityCard || cards.find((c) => c.dataset.fidelity === 'standard');
      cards.forEach((card) => {
        const isGrid = card.dataset.mode === 'grid';
        const on = (this.runMode === 'grid') ? isGrid : (card === keep);
        card.classList.toggle('selected', on);
        const radio = card.querySelector('input[type="radio"]');
        if (radio) radio.checked = on;
      });
    }
    const settings = document.getElementById('grid-study-settings');
    if (settings) settings.style.display = this.runMode === 'grid' ? 'block' : 'none';
    if (this.runMode === 'grid') {
      const base = this.getVal('cfg-study-base-preset');
      if (base) this.activeConfig.fidelity = base;
      this.renderStudyPreview();
    }
    const hint = document.getElementById('cfg-run-mode-hint');
    if (hint) {
      hint.textContent = this.runMode === 'grid'
        ? 'Grid study: three mesh-density variants from this config; all other fields are shared and pinned.'
        : 'Generate a single case at the chosen fidelity.';
    }
    this.updateActionButtons();
    this.updateOverridePlaceholders(this.activeConfig?.fidelity || 'standard');
  }

  updateActionButtons() {
    // The footer buttons carry the run: in grid mode they generate/launch the
    // three study cases; in normal mode they act on a single case.
    const genLocal = document.getElementById('btn-generate-local');
    const submit = document.getElementById('btn-submit-case');
    const grid = this.runMode === 'grid';
    if (genLocal) genLocal.textContent = grid ? 'Generate grid study (3 cases)' : 'Generate locally';
    if (submit) submit.textContent = grid ? 'Launch grid study (3 jobs)' : 'Launch simulation on cluster';
  }

  renderStudyPreview() {
    const el = document.getElementById('cfg-study-preview');
    if (!el) return;
    // Read the live case-name field so the preview follows what the user is
    // typing, not the last config that was built from the form.
    const base = this.getVal('cfg-case-name') || (this.activeConfig && this.activeConfig.case_name) || 'my_case';
    const raw = this.getVal('cfg-study-levels') || '20, 30, 45';
    const levels = raw.split(',').map((s) => parseInt(s.trim(), 10)).filter((n) => Number.isInteger(n) && n > 0);
    el.textContent = levels.length
      ? `Will create: ${levels.map((c) => `${base}_cpl${c}`).join(', ')}`
      : 'Enter at least three ascending levels.';
  }

  async generateRefinementStudy(submit = false) {
    this.buildConfigFromVisualForm();
    const base = this.activeConfig.case_name || 'my_case';
    const basePreset = this.getVal('cfg-study-base-preset');
    if (basePreset) this.activeConfig.fidelity = basePreset;
    const levelsRaw = this.getVal('cfg-study-levels') || '20, 30, 45';
    const levels = levelsRaw.split(',').map((s) => parseInt(s.trim(), 10)).filter((n) => Number.isInteger(n) && n > 0);
    if (levels.length < 3) {
      this.showToast('Enter at least three positive refinement levels.', 'warning');
      return;
    }
    const coRefine = this.getVal('cfg-study-corefine') === 'on';
    const willSubmit = submit;
    if (willSubmit && !this.clusterConnected) {
      this.showToast('Connect to the cluster to submit the study jobs.', 'error');
      this.openSSHModal();
      return;
    }

    // Check the base name and each variant name against existing cases, so the
    // user is warned before the study overwrites anything (mirrors the
    // single-case flow).
    const variantNames = levels.map((c) => `${base}_cpl${c}`);
    const existing = [];
    let anyRunning = false;
    for (const name of variantNames) {
      const chk = await this.checkCaseNameExists(name);
      if (chk && chk.exists) {
        existing.push(name);
        if (chk.is_running) anyRunning = true;
      }
    }
    if (existing.length > 0) {
      let warningMsg = `These study cases already exist and will be overwritten: ${existing.join(', ')}. Overwriting replaces their dictionaries, mesh setup, and simulation logs.`;
      let severity = 'warning';
      let confirmBtnText = willSubmit ? 'Overwrite and submit all' : 'Overwrite 3 cases';
      let confirmBtnClass = 'btn-warning';
      let confirmAction = 'confirm';

      if (anyRunning) {
        warningMsg = `Some of these cases are running or queued on the cluster (${existing.join(', ')}). Overwriting them now can break those runs.`;
        severity = 'danger';
        confirmBtnText = 'Overwrite anyway';
        confirmBtnClass = 'btn-danger-solid';
      }

      const decision0 = await this.showConfirmDialog({
        title: 'Study cases already exist',
        message: `The grid study "${base}" would reuse ${existing.length} existing case name${existing.length > 1 ? 's' : ''}.`,
        warning: warningMsg,
        severity: severity,
        allowRename: false,
        confirmText: confirmBtnText,
        confirmClass: confirmBtnClass,
        cancelText: 'Cancel & Change Name',
      });
      if (decision0.action !== confirmAction) {
        this.showToast('Grid study cancelled. Please change the base case name.', 'info');
        const caseInput = document.getElementById('cfg-case-name');
        if (caseInput) { caseInput.focus(); caseInput.select(); }
        return;
      }
    }

    const decision = await this.showConfirmDialog({
      title: `Grid study: ${base}`,
      message: `Generate ${levels.length} cases (${levels.join(', ')} cells/length) that differ only in mesh density.`,
      warning: willSubmit
        ? 'This will upload and submit all three SLURM jobs — expensive. Confirm to proceed.'
        : 'Cases are generated locally. Run them, then compare in the Telemetry tab grid panel.',
      severity: 'warning',
      allowRename: false,
      confirmText: willSubmit ? 'Generate + Submit All' : 'Generate 3 Cases',
      confirmClass: willSubmit ? 'btn-warning' : 'btn-primary',
      cancelText: 'Cancel',
    });
    if (decision.action === 'cancel') return;

    const btn = document.getElementById(willSubmit ? 'btn-submit-case' : 'btn-generate-local');
    const label = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = 'Working…'; }
    const resultEl = document.getElementById('grid-study-result');
    try {
      const res = await this.fetchWithTimeout('/api/case/refinement-study', 180000, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          config: this.activeConfig,
          levels,
          co_refine_surface: coRefine,
          generate_locally: !willSubmit,
          upload_to_cluster: willSubmit,
          submit_slurm: willSubmit,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Study failed');
      const variants = data.variants || [];
      const ok = variants.filter((v) => v.ok).length;
      const jobIds = [];
      if (willSubmit) {
        variants.forEach((v) => {
          const job = v.result?.cluster_actions?.slurm_submit;
          if (job && job.job_id) jobIds.push(`${v.case_name} (${job.job_id})`);
        });
      }
      const submitted = jobIds.length > 0;
      this.showToast(
        submitted
          ? `Grid study submitted: ${jobIds.length}/${levels.length} SLURM jobs.`
          : `Grid study: ${ok}/${levels.length} cases ready.`,
        ok === levels.length ? 'success' : 'warning',
      );
      if (resultEl) {
        const names = variants.map((v) => (v.ok ? v.case_name : `${v.case_name} (failed)`)).join(', ');
        resultEl.textContent = `Grid study "${data.base}": ${names}. View results in Telemetry → Grid Independence.`;
      }
      await this.loadCasesArchive();
      if (submitted) {
        // Mirror the single-case flow: register each study case and refresh the
        // SLURM queue so the three jobs appear immediately.
        variants.forEach((v) => { if (v.ok) this.addTelemetryCase(v.case_name); });
        document.getElementById('tab-btn-telemetry')?.click();
        this.refreshQueue();
      }
    } catch (err) {
      this.showToast(`Grid study failed: ${err.message}`, 'error');
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = label; }
    }
  }

  async saveCurrentConfig(submitToCluster = false) {
    this.buildConfigFromVisualForm();
    // In grid-study mode this button runs the study (3 cases) instead of a
    // single case, so the mode is never silently ignored.
    if (this.runMode === 'grid') {
      return this.generateRefinementStudy(submitToCluster);
    }
    if (submitToCluster && !this.clusterConnected) {
      this.showToast('Connect to the cluster first.', 'error');
      this.openSSHModal();
      return;
    }

    const caseName = this.activeConfig.case_name || 'my_case';

    // Check if case already exists locally or on cluster
    const check = await this.checkCaseNameExists(caseName);
    if (check && check.exists) {
      let warningMsg = `A case named "${caseName}" already exists. Overwriting will replace existing case dictionaries, mesh setup, and simulation logs.`;
      let severity = 'warning';
      let confirmBtnText = 'Overwrite and submit';
      let confirmBtnClass = 'btn-warning';

      if (check.is_running) {
        warningMsg = `Case "${caseName}" is running or queued on the cluster. Overwriting it now can break that run.`;
        severity = 'danger';
        confirmBtnText = 'Overwrite anyway';
        confirmBtnClass = 'btn-danger-solid';
      }

      const decision = await this.showConfirmDialog({
        title: `Case "${caseName}" already exists`,
        message: `Case "${caseName}" was found ${check.cluster_exists && check.local_exists ? 'both locally and on the cluster' : check.cluster_exists ? 'on the remote cluster' : 'in local storage'}.`,
        warning: warningMsg,
        severity: severity,
        allowRename: false,
        confirmText: confirmBtnText,
        confirmClass: confirmBtnClass,
        cancelText: 'Cancel & Change Name',
      });

      if (decision.action === 'cancel') {
        this.showToast('Submission cancelled. Please update Case Name.', 'info');
        const caseInput = document.getElementById('cfg-case-name');
        if (caseInput) {
          caseInput.focus();
          caseInput.select();
        }
        return;
      }
    }

    const btnSubmit = document.getElementById('btn-submit-case');
    if (btnSubmit) {
      btnSubmit.disabled = true;
      btnSubmit.textContent = submitToCluster ? 'Submitting to Cluster...' : 'Saving...';
    }

    try {
      const res = await fetch('/api/case/generate-and-submit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          config: this.activeConfig,
          upload_to_cluster: submitToCluster,
          generate_remotely: submitToCluster,
          submit_slurm: submitToCluster,
          generate_locally: !submitToCluster,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Request failed');

      if (submitToCluster) {
        const slurmRes = data.cluster_actions?.slurm_submit;
        if (slurmRes && slurmRes.job_id) {
          this.showToast(`Simulation submitted. SLURM Job ID: ${slurmRes.job_id}`, 'success');
        } else {
          this.showToast(`Generated case ${data.case_name} on the cluster.`, 'success');
        }
        // Switch to Telemetry tab to monitor (set the case first so the tab
        // activation fetches the newly generated case).
        this.addTelemetryCase(data.case_name);
        document.getElementById('tab-btn-telemetry')?.click();
        this.refreshQueue();
      } else {
        this.showToast(`Config saved locally for ${data.case_name}`, 'success');
      }
    } catch (err) {
      this.showToast(`Error: ${err.message}`, 'error');
    } finally {
      if (btnSubmit) btnSubmit.disabled = false;
      this.updateActionButtons();
    }
  }

  // -------------------------------------------------------------
  // Reusable Confirmation Modal
  // -------------------------------------------------------------
  showConfirmDialog({
    title = 'Confirm',
    message = '',
    warning = '',
    severity = 'warning',
    allowRename = false,
    suggestedName = '',
    confirmText = 'Overwrite',
    confirmClass = 'btn-warning',
    cancelText = 'Cancel',
  } = {}) {
    return new Promise((resolve) => {
      const modal = document.getElementById('confirm-modal');
      const titleEl = document.getElementById('confirm-modal-title');
      const msgEl = document.getElementById('confirm-modal-message');
      const alertEl = document.getElementById('confirm-modal-alert');
      const renameBox = document.getElementById('confirm-modal-rename-container');
      const renameInput = document.getElementById('confirm-modal-new-name');
      const renameBtn = document.getElementById('btn-confirm-rename');
      const proceedBtn = document.getElementById('btn-confirm-proceed');
      const cancelBtn = document.getElementById('btn-confirm-cancel');
      const closeBtn = document.getElementById('btn-close-confirm-modal');
      const backdrop = document.getElementById('confirm-modal-backdrop');

      if (!modal) {
        const res = window.confirm(`${title}\n\n${warning ? warning + '\n\n' : ''}${message}`);
        resolve({ action: res ? 'overwrite' : 'cancel' });
        return;
      }

      if (titleEl) titleEl.textContent = title;
      if (msgEl) msgEl.textContent = message;

      if (alertEl) {
        if (warning) {
          alertEl.textContent = warning;
          alertEl.className = `alert alert-${severity}`;
          alertEl.style.display = 'block';
        } else {
          alertEl.style.display = 'none';
        }
      }

      if (renameBox) {
        if (allowRename) {
          renameBox.style.display = 'block';
          if (renameInput) renameInput.value = suggestedName || '';
        } else {
          renameBox.style.display = 'none';
        }
      }

      if (proceedBtn) {
        proceedBtn.textContent = confirmText;
        proceedBtn.className = `btn ${confirmClass}`;
      }
      if (cancelBtn) {
        cancelBtn.textContent = cancelText;
      }

      const onKeyDown = (e) => {
        if (e.key === 'Escape') {
          e.preventDefault();
          cleanup();
          resolve({ action: 'cancel' });
        }
      };

      const cleanup = () => {
        modal.style.display = 'none';
        document.removeEventListener('keydown', onKeyDown);
        if (proceedBtn) proceedBtn.onclick = null;
        if (cancelBtn) cancelBtn.onclick = null;
        if (closeBtn) closeBtn.onclick = null;
        if (backdrop) backdrop.onclick = null;
        if (renameBtn) renameBtn.onclick = null;
      };

      document.addEventListener('keydown', onKeyDown);

      if (proceedBtn) {
        proceedBtn.onclick = () => {
          cleanup();
          resolve({ action: 'overwrite' });
        };
      }

      if (allowRename && renameBtn) {
        renameBtn.onclick = () => {
          const val = renameInput ? renameInput.value.trim() : '';
          if (!val) {
            this.showToast('Please enter a valid new name', 'warning');
            return;
          }
          cleanup();
          resolve({ action: 'rename', newName: val });
        };
      }

      if (cancelBtn) {
        cancelBtn.onclick = () => {
          cleanup();
          resolve({ action: 'cancel' });
        };
      }

      if (closeBtn) {
        closeBtn.onclick = () => {
          cleanup();
          resolve({ action: 'cancel' });
        };
      }

      if (backdrop) {
        backdrop.onclick = () => {
          cleanup();
          resolve({ action: 'cancel' });
        };
      }

      modal.style.display = 'flex';
      if (allowRename && renameInput) {
        setTimeout(() => {
          renameInput.focus();
          renameInput.select();
        }, 80);
      }
    });
  }

  async checkCaseNameExists(caseName) {
    if (!caseName) return null;
    try {
      const res = await fetch(`/api/case/check-exists?case_name=${encodeURIComponent(caseName)}`);
      if (res.ok) return await res.json();
    } catch (err) {
      console.warn('Could not check case existence:', err);
    }
    return null;
  }

  // -------------------------------------------------------------
  // SSH Cluster Connection Modal
  // -------------------------------------------------------------
  bindSSHModal() {
    const openBtn = document.getElementById('btn-open-ssh-modal');
    const closeBtn = document.getElementById('btn-close-ssh-modal');
    const cancelBtn = document.getElementById('btn-cancel-ssh');
    const backdrop = document.getElementById('modal-backdrop');
    const connectSubmitBtn = document.getElementById('btn-connect-ssh-submit');

    openBtn?.addEventListener('click', () => this.openSSHModal());
    closeBtn?.addEventListener('click', () => this.closeSSHModal());
    cancelBtn?.addEventListener('click', () => this.closeSSHModal());
    backdrop?.addEventListener('click', () => this.closeSSHModal());

    connectSubmitBtn?.addEventListener('click', () => this.submitSSHConnect());

    // Auth method tabs (Password | Private Key)
    document.querySelectorAll('.ssh-auth-tab').forEach((tab) => {
      tab.addEventListener('click', () => {
        this.setSSHAuthTab(tab.dataset.authTab || 'password');
      });
    });

    // Smart paste of `ssh user@host -p 2222` into Cluster address
    const hostInput = document.getElementById('ssh-host');
    hostInput?.addEventListener('change', () => this.applySmartHostParse());
    hostInput?.addEventListener('blur', () => this.applySmartHostParse());

    // Live workspace preview updates
    ['ssh-username', 'ssh-basepath', 'ssh-remotepath'].forEach((id) => {
      document.getElementById(id)?.addEventListener('input', () => this.updateWorkspacePreview());
    });

    // Detected ~/.ssh/ key picker
    document.getElementById('ssh-key-select')?.addEventListener('change', (e) => {
      const chosen = e.target.value;
      if (!chosen) return;
      this._uploadedKeyData = null;
      this.setVal('ssh-keypath', chosen);
      const badge = document.getElementById('ssh-key-file-badge');
      if (badge) badge.style.display = 'none';
    });

    // Browse local key file via browser FileReader
    const keyFileInput = document.getElementById('ssh-key-file');
    document.getElementById('btn-browse-ssh-key')?.addEventListener('click', () => keyFileInput?.click());
    keyFileInput?.addEventListener('change', async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const errAlert = document.getElementById('ssh-error-alert');
      const badge = document.getElementById('ssh-key-file-badge');
      if (file.name.toLowerCase().endsWith('.pub')) {
        if (errAlert) {
          errAlert.textContent = `'${file.name}' is a public key (.pub). Pick the matching private key file without .pub.`;
          errAlert.style.display = 'block';
        }
        keyFileInput.value = '';
        return;
      }
      if (file.name.toLowerCase().endsWith('.ppk')) {
        if (errAlert) {
          errAlert.textContent = `'${file.name}' is a PuTTY (.ppk) key. Export as OpenSSH format in PuTTYgen, or use Password login.`;
          errAlert.style.display = 'block';
        }
        keyFileInput.value = '';
        return;
      }
      try {
        const text = await file.text();
        if (errAlert) errAlert.style.display = 'none';
        this._uploadedKeyData = text;
        this.setVal('ssh-keypath', '');
        if (badge) {
          badge.textContent = `Loaded key file: ${file.name} (used in memory for this login)`;
          badge.style.display = 'block';
        }
      } catch (_err) {
        if (errAlert) {
          errAlert.textContent = `Could not read key file '${file.name}'.`;
          errAlert.style.display = 'block';
        }
      }
      keyFileInput.value = '';
    });

    // Import / Export credential-free Cluster Profile (.json)
    const profileFileInput = document.getElementById('ssh-profile-file');
    document.getElementById('btn-import-cluster-profile')?.addEventListener('click', () => profileFileInput?.click());
    profileFileInput?.addEventListener('change', async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      try {
        const parsed = JSON.parse(await file.text());
        this.importClusterProfile(parsed);
      } catch (_err) {
        const errAlert = document.getElementById('ssh-error-alert');
        if (errAlert) {
          errAlert.textContent = `Could not parse cluster profile '${file.name}' (expected JSON).`;
          errAlert.style.display = 'block';
        }
      }
      profileFileInput.value = '';
    });
    document.getElementById('btn-export-cluster-profile')?.addEventListener('click', () => this.exportClusterProfile());

    // Post-connect quick actions
    document.getElementById('btn-setup-ssh-key')?.addEventListener('click', () => this.setupPasswordlessKey());
    document.getElementById('btn-switch-member')?.addEventListener('click', () => this.switchMemberWorkspace());
    document.getElementById('ssh-existing-member-select')?.addEventListener('change', () => this.syncMemberSwitcherMode());
    document.getElementById('ssh-new-member-input')?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        this.switchMemberWorkspace();
      }
    });

    document.getElementById('btn-refresh-queue')?.addEventListener('click', () => {
      if (!this.clusterConnected) {
        this.showToast('Not connected to a cluster', 'warning');
        return;
      }
      this.refreshQueue();
      this.refreshResources(true);
    });
  }

  static normalizeMemberName(raw) {
    return String(raw || '').trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '_').replace(/^[_-]+|[_-]+$/g, '').slice(0, 32);
  }

  static parseSSHCommandInput(raw) {
    const text = String(raw || '').trim();
    if (!text) return null;
    // Match `ssh [-p 2222] user@host [-p 2222]` or `user@host[:port]`
    const cleaned = text.replace(/^ssh\s+/i, '').trim();
    const portMatch = cleaned.match(/(?:^|\s)-p\s*(\d{1,5})(?:\s|$)/);
    let port = portMatch ? Number(portMatch[1]) : null;
    const withoutFlags = cleaned
      .replace(/(?:^|\s)-[A-Za-z]\s+\S+/g, ' ')
      .replace(/(?:^|\s)-[A-Za-z]+/g, ' ')
      .trim();
    const token = withoutFlags.split(/\s+/)[0] || '';
    if (!token) return null;
    let username = '';
    let host = token;
    if (token.includes('@')) {
      const idx = token.lastIndexOf('@');
      username = token.slice(0, idx).trim();
      host = token.slice(idx + 1).trim();
    }
    if (host.includes(':') && !host.startsWith('[')) {
      const [h, p] = host.split(':', 2);
      if (/^\d{1,5}$/.test(p)) {
        host = h;
        port = Number(p);
      }
    }
    if (!username && !portMatch && host === text) return null;
    return { host, username, port };
  }

  applySmartHostParse() {
    const raw = this.getVal('ssh-host');
    const parsed = CFDApp.parseSSHCommandInput(raw);
    if (!parsed) return;
    if (parsed.host) this.setVal('ssh-host', parsed.host);
    if (parsed.username && !this.getVal('ssh-username')) {
      this.setVal('ssh-username', parsed.username);
    }
    if (parsed.port) {
      this.setVal('ssh-port', String(parsed.port));
    }
    this.updateWorkspacePreview();
  }

  setSSHAuthTab(mode) {
    const next = mode === 'key' ? 'key' : 'password';
    this._sshAuthTab = next;
    const pwPanel = document.getElementById('ssh-auth-password-panel');
    const keyPanel = document.getElementById('ssh-auth-key-panel');
    if (pwPanel) pwPanel.style.display = next === 'password' ? '' : 'none';
    if (keyPanel) keyPanel.style.display = next === 'key' ? '' : 'none';
    document.querySelectorAll('.ssh-auth-tab').forEach((tab) => {
      const active = tab.dataset.authTab === next;
      tab.classList.toggle('active', active);
      tab.setAttribute('aria-selected', active ? 'true' : 'false');
    });
  }

  updateWorkspacePreview() {
    const preview = document.getElementById('ssh-workspace-preview');
    if (!preview) return;
    const user = (this.getVal('ssh-username') || '').trim();
    const member = CFDApp.normalizeMemberName(this.clusterMemberName || '');
    const baseRaw = (this.getVal('ssh-basepath') || '').trim().replace(/\/+$/, '');
    const explicitRaw = (this.getVal('ssh-remotepath') || '').trim().replace(/\/+$/, '');
    const expand = (s) => {
      let out = s;
      if (user) out = out.replace(/\{username\}|\{user\}/g, user);
      if (member) out = out.replace(/\{member\}/g, member);
      return out;
    };
    let resolved = '~/RapidFOAM';
    if (baseRaw) {
      const base = expand(baseRaw);
      resolved = (member && !baseRaw.includes('{member}') && !base.endsWith(`/${member}`))
        ? `${base}/${member}`
        : base;
    } else if (explicitRaw) {
      resolved = expand(explicitRaw);
    }
    preview.textContent = `Workspace: ${resolved}`;
  }

  buildClusterProfileObject() {
    const host = (this.getVal('ssh-host') || '').trim();
    const username = (this.getVal('ssh-username') || '').trim();
    const port = Number(this.getVal('ssh-port') || 22) || 22;
    const basePath = (this.getVal('ssh-basepath') || '').trim();
    const remotePath = (this.getVal('ssh-remotepath') || '').trim();
    const slurmCfg = (this.activeConfig && this.activeConfig.slurm) || {};
    const slurmExport = {};
    ['qos', 'partition', 'openfoam_module', 'openfoam_source', 'mem_per_cpu', 'exclude'].forEach((k) => {
      if (slurmCfg[k] != null && slurmCfg[k] !== '') slurmExport[k] = slurmCfg[k];
    });
    const profile = {
      schema: 'rapidfoam-cluster-profile/v1',
      name: this._clusterProfileName || (host ? `${host} cluster` : 'RapidFOAM Cluster'),
      host,
      port,
      username,
      remote_base_path: basePath || remotePath,
      shared_account: Boolean(basePath),
    };
    if (Object.keys(slurmExport).length) profile.slurm = slurmExport;
    return profile;
  }

  exportClusterProfile() {
    const profile = this.buildClusterProfileObject();
    if (!profile.host) {
      this.showToast('Enter a cluster address before exporting a profile', 'warning');
      return;
    }
    const slug = (profile.name || profile.host).toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-|-$/g, '') || 'cluster';
    const blob = new Blob([JSON.stringify(profile, null, 2) + '\n'], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${slug}.rapidfoam-cluster.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    this.showToast(`Exported ${slug}.rapidfoam-cluster.json (no passwords included)`, 'success');
  }

  applyClusterSlurmDefaults() {
    const defaults = this._clusterSlurmDefaults;
    if (!defaults || typeof defaults !== 'object' || !Object.keys(defaults).length) return false;
    if (!this.activeConfig || typeof this.activeConfig !== 'object') return false;
    this.activeConfig.slurm = { ...(this.activeConfig.slurm || {}), ...defaults };
    this.updateVisualFormFromConfig(this.activeConfig);
    this.syncConfigToJsonDrawer();
    return true;
  }

  importClusterProfile(profile) {
    if (!profile || typeof profile !== 'object') return false;
    this._clusterProfileName = String(profile.name || '').trim();
    if (profile.host) this.setVal('ssh-host', String(profile.host));
    if (profile.port) this.setVal('ssh-port', String(profile.port));
    if (profile.username) this.setVal('ssh-username', String(profile.username));
    if (profile.remote_base_path) {
      this.setVal('ssh-basepath', String(profile.remote_base_path));
      this.setVal('ssh-remotepath', '');
    } else if (profile.remote_repo_path) {
      this.setVal('ssh-remotepath', String(profile.remote_repo_path));
    }
    if (profile.slurm && typeof profile.slurm === 'object') {
      this._clusterSlurmDefaults = { ...profile.slurm };
      this.applyClusterSlurmDefaults();
    }
    // Persist imported profile defaults immediately so they survive reload even before clicking Connect.
    if (typeof fetch === 'function') {
      fetch('/api/cluster/save-profile-defaults', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: this._clusterProfileName,
          profile_name: this._clusterProfileName,
          host: profile.host || '',
          port: profile.port || 22,
          username: profile.username || '',
          remote_base_path: profile.remote_base_path || '',
          slurm: profile.slurm && typeof profile.slurm === 'object' ? profile.slurm : null,
        }),
      }).catch(() => {});
    }
    const hint = document.getElementById('ssh-profile-hint');
    if (hint && this._clusterProfileName) {
      hint.textContent = `Loaded profile "${this._clusterProfileName}" — log in below, then choose your nickname.`;
    }
    this.updateWorkspacePreview();
    this.showToast(`Loaded cluster profile${this._clusterProfileName ? `: ${this._clusterProfileName}` : ''}`, 'success');
    return true;
  }

  async loadLocalSSHOptions() {
    try {
      const res = await fetch('/api/cluster/local-keys');
      if (!res.ok) return;
      const data = await res.json();
      const keys = Array.isArray(data.keys) ? data.keys : [];

      const keyGroup = document.getElementById('ssh-key-select-group');
      const keySelect = document.getElementById('ssh-key-select');
      if (keyGroup && keySelect) {
        keySelect.innerHTML = '<option value="">Choose a detected key…</option>' + keys.map((k) => (
          `<option value="${this.escapeHtml(k.path)}">${this.escapeHtml(k.display_path || k.name)}</option>`
        )).join('');
        keyGroup.style.display = keys.length ? '' : 'none';
      }
    } catch {
      // Optional discovery; ignore quietly.
    }
  }

  async loadLocalClusterConfig() {
    let cfg = null;
    try {
      const res = await fetch('/api/cluster/saved-config');
      if (res.ok) {
        cfg = await res.json();
      }
    } catch {}

    if (cfg) {
      if (cfg.host) this.setValText('disp-cluster-host', cfg.host);
      if (cfg.username) this.setValText('disp-cluster-user', cfg.username);
      if (cfg.remote_repo_path) this.setValText('disp-remote-repo', cfg.remote_repo_path);

      this.clusterMemberName = CFDApp.normalizeMemberName(cfg.member_name || '');
      this._clusterProfileName = cfg.profile_name || '';
      if (cfg.slurm_defaults && typeof cfg.slurm_defaults === 'object') {
        this._clusterSlurmDefaults = { ...cfg.slurm_defaults };
      }

      this.setVal('ssh-host', cfg.host || '');
      this.setVal('ssh-port', String(cfg.port || 22));
      this.setVal('ssh-username', cfg.username || '');
      this.setVal('ssh-basepath', cfg.remote_base_path || '');
      this.setVal('ssh-remotepath', cfg.remote_base_path ? '' : (cfg.remote_repo_path || ''));
      this.setVal('ssh-keypath', cfg.key_path || '');
      const autoConnEl = document.getElementById('ssh-auto-connect');
      if (autoConnEl) autoConnEl.checked = cfg.auto_connect !== false;
      this.setSSHAuthTab(cfg.key_path ? 'key' : 'password');

      const pwHint = document.getElementById('ssh-saved-pw-hint');
      if (pwHint) {
        pwHint.style.display = cfg.has_saved_password ? 'block' : 'none';
      }
    } else {
      this.setValText('disp-cluster-host', 'Not configured');
      this.setValText('disp-cluster-user', '--');
      this.setValText('disp-remote-repo', '--');
    }
    this.updateWorkspacePreview();
    return cfg;
  }

  async openSSHModal() {
    const modal = document.getElementById('ssh-modal');
    if (!modal) return;

    await this.loadLocalClusterConfig();
    this.loadLocalSSHOptions();

    const err = document.getElementById('ssh-error-alert');
    const succ = document.getElementById('ssh-success-alert');
    const cancelBtn = document.getElementById('btn-cancel-ssh');
    const postConnect = document.getElementById('ssh-post-connect');
    if (err) err.style.display = 'none';
    if (succ) succ.style.display = 'none';
    if (this.clusterConnected && this._lastClusterConnectData) {
      this.renderSSHPostConnect(this._lastClusterConnectData);
      if (cancelBtn) cancelBtn.textContent = 'Done';
    } else {
      if (postConnect) postConnect.style.display = 'none';
      if (cancelBtn) cancelBtn.textContent = 'Cancel';
    }
    modal.style.display = 'flex';
  }

  closeSSHModal() {
    const modal = document.getElementById('ssh-modal');
    if (modal) modal.style.display = 'none';
  }

  bindPresetInfoModal() {
    const openBtn = document.getElementById('btn-open-preset-info');
    const closeBtn = document.getElementById('btn-close-preset-info');
    const doneBtn = document.getElementById('btn-done-preset-info');
    const backdrop = document.getElementById('preset-info-backdrop');
    openBtn?.addEventListener('click', () => this.openPresetInfoModal());
    closeBtn?.addEventListener('click', () => this.closePresetInfoModal());
    doneBtn?.addEventListener('click', () => this.closePresetInfoModal());
    backdrop?.addEventListener('click', () => this.closePresetInfoModal());
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') this.closePresetInfoModal();
    });
  }

  openPresetInfoModal() {
    const modal = document.getElementById('preset-info-modal');
    if (!modal) return;
    this.renderPresetCalibrationModal();
    modal.style.display = 'flex';
  }

  closePresetInfoModal() {
    const modal = document.getElementById('preset-info-modal');
    if (modal && modal.style.display !== 'none') modal.style.display = 'none';
  }

  bindAboutModal() {
    const openBtn = document.getElementById('btn-open-about');
    const updatePill = document.getElementById('btn-update-pill');
    const closeBtn = document.getElementById('btn-close-about');
    const doneBtn = document.getElementById('btn-done-about');
    const backdrop = document.getElementById('about-modal-backdrop');
    const checkBtn = document.getElementById('btn-check-updates');
    const installBtn = document.getElementById('btn-install-update');
    openBtn?.addEventListener('click', () => this.openAboutModal());
    updatePill?.addEventListener('click', () => {
      if (this._updateState?.ready_to_restart && this._updateState?.can_auto_install) {
        this.installAppUpdate();
      } else {
        this.openAboutModal();
      }
    });
    closeBtn?.addEventListener('click', () => this.closeAboutModal());
    doneBtn?.addEventListener('click', () => this.closeAboutModal());
    backdrop?.addEventListener('click', () => this.closeAboutModal());
    checkBtn?.addEventListener('click', () => this.checkForUpdates(true));
    installBtn?.addEventListener('click', () => this.installAppUpdate());
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') this.closeAboutModal();
    });
  }

  openAboutModal() {
    const modal = document.getElementById('about-modal');
    if (modal) modal.style.display = 'flex';
  }

  closeAboutModal() {
    const modal = document.getElementById('about-modal');
    if (modal && modal.style.display !== 'none') modal.style.display = 'none';
  }

  async loadAppInfo() {
    try {
      const res = await fetch('/api/app/info');
      if (!res.ok) return;
      const info = await res.json();
      if (info && info.version) {
        const verEl = document.getElementById('about-app-version');
        if (verEl) verEl.textContent = `v${info.version}`;
      }
      const wsRow = document.getElementById('about-workspace-row');
      const wsEl = document.getElementById('about-data-dir');
      if (wsRow && wsEl && info && info.data_dir) {
        wsEl.textContent = info.data_dir;
        wsRow.style.display = '';
      }
    } catch (_err) {
      // Optional metadata; ignore quietly if unavailable.
    }
  }

  _stopUpdatePoll() {
    if (this._updatePollTimer) {
      clearInterval(this._updatePollTimer);
      this._updatePollTimer = null;
    }
  }

  _ensureUpdatePoll() {
    if (this._updatePollTimer) return;
    this._updatePollTimer = setInterval(async () => {
      try {
        const res = await fetch('/api/app/update-status');
        if (!res.ok) return;
        const data = await res.json();
        this.renderUpdateState(data);
        if (data.state !== 'downloading') {
          this._stopUpdatePoll();
        }
      } catch (_err) {
        this._stopUpdatePoll();
      }
    }, 800);
  }

  renderUpdateState(data) {
    const pill = document.getElementById('btn-update-pill');
    const statusEl = document.getElementById('about-update-status');
    const installBtn = document.getElementById('btn-install-update');
    const dlLink = document.getElementById('link-download-update');
    if (!data) return;
    this._updateState = data;

    if (data.available && data.latest_version) {
      const ver = data.latest_version;
      const pct = Number.isFinite(Number(data.progress)) ? Math.max(0, Math.min(100, Math.round(Number(data.progress)))) : 0;
      const state = data.state || (data.ready_to_restart ? 'ready' : 'available');

      if (data.can_auto_install && state === 'downloading') {
        if (pill) {
          pill.textContent = pct > 0 ? `Updating v${ver} · ${pct}%` : `Updating v${ver}…`;
          pill.title = 'Downloading update in the background';
          pill.style.display = '';
        }
        if (statusEl) {
          statusEl.textContent = pct > 0
            ? `Downloading v${ver} in the background (${pct}%)...`
            : `Downloading v${ver} in the background...`;
        }
        if (installBtn) {
          installBtn.textContent = pct > 0 ? `Downloading (${pct}%)` : 'Downloading…';
          installBtn.disabled = true;
          installBtn.style.display = '';
        }
        if (dlLink) dlLink.style.display = 'none';
        this._ensureUpdatePoll();
        return;
      }

      if (data.can_auto_install && (state === 'ready' || data.ready_to_restart)) {
        this._stopUpdatePoll();
        if (pill) {
          pill.textContent = `Restart to update (v${ver})`;
          pill.title = `v${ver} is downloaded — click to restart and apply`;
          pill.style.display = '';
        }
        if (statusEl) {
          statusEl.textContent = `v${ver} ready — restart to apply (or installs automatically on exit)`;
        }
        if (installBtn) {
          installBtn.textContent = 'Restart to update';
          installBtn.disabled = false;
          installBtn.style.display = '';
        }
        if (dlLink) dlLink.style.display = 'none';
        return;
      }

      this._stopUpdatePoll();
      if (pill) {
        pill.textContent = `Update v${ver}`;
        pill.title = `A newer version (v${ver}) of RapidFOAM Studio is available`;
        pill.style.display = '';
      }
      if (statusEl) {
        statusEl.textContent = `Update available: v${ver} (current v${data.current_version || ''})`;
      }
      if (data.can_auto_install) {
        if (installBtn) {
          installBtn.textContent = 'Install & restart';
          installBtn.disabled = false;
          installBtn.style.display = '';
        }
        if (dlLink) dlLink.style.display = 'none';
      } else {
        if (installBtn) installBtn.style.display = 'none';
        if (dlLink) {
          dlLink.href = data.release_url || 'https://github.com/tadtapongc/RapidFOAM/releases/latest';
          dlLink.style.display = '';
        }
      }
      return;
    }

    this._stopUpdatePoll();
    if (pill) pill.style.display = 'none';
    if (installBtn) installBtn.style.display = 'none';
    if (dlLink) dlLink.style.display = 'none';
    if (statusEl) {
      if (data.checked) {
        statusEl.textContent = `Up to date (v${data.current_version || ''})`;
      } else if (data.error) {
        statusEl.textContent = 'Offline — could not check for updates';
      }
    }
  }

  async checkForUpdates(force = false) {
    const checkBtn = document.getElementById('btn-check-updates');
    const statusEl = document.getElementById('about-update-status');
    if (force && checkBtn) checkBtn.disabled = true;
    if (force && statusEl) statusEl.textContent = 'Checking for updates...';
    try {
      const res = await fetch(`/api/app/update-check${force ? '?force=true' : ''}`);
      if (!res.ok) return;
      const data = await res.json();
      this.renderUpdateState(data);
    } catch (_err) {
      if (force && statusEl) statusEl.textContent = 'Offline — could not check for updates';
    } finally {
      if (force && checkBtn) checkBtn.disabled = false;
    }
  }

  async installAppUpdate() {
    const pill = document.getElementById('btn-update-pill');
    const installBtn = document.getElementById('btn-install-update');
    const statusEl = document.getElementById('about-update-status');
    const isStaged = Boolean(this._updateState?.ready_to_restart);
    if (installBtn) installBtn.disabled = true;
    if (pill) {
      pill.disabled = true;
      pill.textContent = isStaged ? 'Restarting…' : 'Updating…';
    }
    if (statusEl) {
      statusEl.textContent = isStaged ? 'Applying update and restarting...' : 'Downloading update...';
    }
    try {
      const res = await fetch('/api/app/update-install', { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.started) {
        if (statusEl) statusEl.textContent = data.detail || 'Could not install update automatically.';
        if (installBtn) installBtn.disabled = false;
        if (pill) pill.disabled = false;
        return;
      }
      this._stopUpdatePoll();
      if (statusEl) statusEl.textContent = 'Installing update and restarting...';
      this.showToast('Applying update — restarting RapidFOAM Studio', 'success');
    } catch (_err) {
      if (statusEl) statusEl.textContent = 'Update download failed.';
      if (installBtn) installBtn.disabled = false;
      if (pill) pill.disabled = false;
    }
  }

  renderPresetCalibrationModal() {
    const container = document.getElementById('preset-calibration-list');
    if (!container) return;
    const selected = this.runMode === 'grid'
      ? (this.getVal('cfg-study-base-preset') || 'standard')
      : (this.activeConfig?.fidelity || 'standard');
    const presets = this.fidelityPresets || {};
    const titles = { fast: 'Fast', standard: 'Standard', fine: 'Fine' };
    const cards = Object.entries(titles).map(([key, title]) => {
      const p = presets[key] || {};
      const cal = p.calibration || {};
      const mesh = p.mesh || {};
      const layers = p.layers || {};
      const solver = p.solver || {};
      const domain = p.domain || {};
      const specParts = [];
      if (mesh.cells_per_length != null) specParts.push(`L/${mesh.cells_per_length}`);
      if (Array.isArray(mesh.surface_level)) specParts.push(`surf [${mesh.surface_level.join(', ')}]`);
      if (mesh.edge_level != null) specParts.push(`edge ${mesh.edge_level}`);
      if (layers.n_layers != null) specParts.push(`${layers.n_layers}L`);
      if (layers.y_plus_target != null) specParts.push(`y+ ${layers.y_plus_target}`);
      if (layers.expansion_ratio != null) specParts.push(`er ${layers.expansion_ratio}`);
      if (solver.end_time != null) specParts.push(`${solver.end_time} iters`);
      if (domain.upstream_factor != null && domain.downstream_factor != null) {
        specParts.push(`domain ${domain.upstream_factor}L/${domain.downstream_factor}L/${domain.top_factor ?? domain.upstream_factor}H/${domain.lateral_factor ?? domain.upstream_factor}W`);
      }
      const statusCls = cal.status === 'validated' ? 'is-validated' : 'is-legacy';
      const statusLabel = cal.status_label || (cal.status === 'validated' ? 'Validated' : 'Pending rebuild');
      const activeCls = key === selected ? ' is-active' : '';
      const activeTag = key === selected ? '<span class="card-tag">selected</span>' : '';
      return `
        <div class="preset-cal-card${activeCls}" data-cal-fidelity="${key}">
          <div class="preset-cal-head">
            <div class="preset-cal-name">${this.escapeHtml(title)} ${activeTag}</div>
            <span class="preset-cal-badge ${statusCls}">${this.escapeHtml(statusLabel)}</span>
          </div>
          ${specParts.length ? `<div class="preset-cal-spec">${this.escapeHtml(specParts.join(' · '))}</div>` : ''}
          ${cal.budget ? `<div class="preset-cal-row"><strong>Budget:</strong> ${this.escapeHtml(cal.budget)}</div>` : ''}
          ${cal.method ? `<div class="preset-cal-row"><strong>How derived:</strong> ${this.escapeHtml(cal.method)}</div>` : ''}
          ${cal.evidence ? `<div class="preset-cal-row"><strong>Measured:</strong> ${this.escapeHtml(cal.evidence)}</div>` : ''}
          ${cal.source ? `<div class="preset-cal-source">Source: ${this.escapeHtml(cal.source)}</div>` : ''}
        </div>
      `;
    });
    container.innerHTML = cards.join('');
  }

  syncMemberSwitcherMode() {
    const select = document.getElementById('ssh-existing-member-select');
    const newInput = document.getElementById('ssh-new-member-input');
    const btn = document.getElementById('btn-switch-member');
    if (!select) return;
    const creating = select.value === '__new__';
    if (newInput) {
      newInput.style.display = creating ? '' : 'none';
      if (creating) newInput.focus();
    }
    if (btn) btn.textContent = creating ? 'Create & switch' : 'Switch';
  }

  renderSSHPostConnect(data) {
    const box = document.getElementById('ssh-post-connect');
    const badgesEl = document.getElementById('ssh-health-badges');
    const switcherRow = document.getElementById('ssh-member-switcher-row');
    const memberSelect = document.getElementById('ssh-existing-member-select');
    const keyUpgradeRow = document.getElementById('ssh-key-upgrade-row');
    if (!box || !data) return;

    const badge = (ok, label) => (
      `<span class="ssh-health-badge ${ok ? 'is-ok' : 'is-warn'}">${ok ? '✓' : '!'} ${this.escapeHtml(label)}</span>`
    );
    if (badgesEl) {
      badgesEl.innerHTML = [
        badge(true, `Connected (${data.remote_host || data.host})`),
        badge(Boolean(data.workspace_ready), data.workspace_ready ? 'Workspace ready' : 'Workspace missing'),
        badge(Boolean(data.slurm_available), data.slurm_available ? 'Slurm ready' : 'Slurm not found'),
        badge(Boolean(data.openfoam_found), data.openfoam_found ? 'OpenFOAM found' : 'OpenFOAM path not auto-detected'),
      ].join('');
    }

    const members = Array.isArray(data.existing_members) ? data.existing_members : [];
    const showSwitcher = Boolean(data.remote_base_path);
    if (switcherRow && memberSelect) {
      if (showSwitcher) {
        const opts = members.map((m) => (
          `<option value="${this.escapeHtml(m)}"${m === data.member_name ? ' selected' : ''}>${this.escapeHtml(m)}</option>`
        ));
        const selectNewByDefault = !members.length || (data.member_name && !members.includes(data.member_name));
        opts.push(`<option value="__new__"${selectNewByDefault ? ' selected' : ''}>+ Create new member…</option>`);
        memberSelect.innerHTML = opts.join('');
        switcherRow.style.display = '';
        this.syncMemberSwitcherMode();
      } else {
        switcherRow.style.display = 'none';
      }
    }

    if (keyUpgradeRow) {
      keyUpgradeRow.style.display = data.auth_mode === 'password' ? 'flex' : 'none';
    }
    box.style.display = 'flex';
  }

  async setupPasswordlessKey() {
    const btn = document.getElementById('btn-setup-ssh-key');
    const errAlert = document.getElementById('ssh-error-alert');
    const succAlert = document.getElementById('ssh-success-alert');
    if (btn) {
      btn.disabled = true;
      btn.textContent = 'Setting up key…';
    }
    try {
      const res = await fetch('/api/cluster/setup-key', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ member_name: this.clusterMemberName || '' }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Could not configure SSH key');

      this._uploadedKeyData = null;
      this.setVal('ssh-keypath', data.key_path || '');
      this.setSSHAuthTab('key');
      const keyUpgradeRow = document.getElementById('ssh-key-upgrade-row');
      if (keyUpgradeRow) keyUpgradeRow.style.display = 'none';
      if (succAlert) {
        succAlert.textContent = `Passwordless login enabled (${data.display_path || data.key_path}).`;
        succAlert.style.display = 'block';
      }
      this.showToast('Passwordless SSH key configured for this laptop', 'success');
    } catch (err) {
      if (errAlert) {
        errAlert.textContent = err.message;
        errAlert.style.display = 'block';
      }
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = 'Enable passwordless login';
      }
    }
  }

  maybePrefixCaseName() {
    const member = this.clusterMemberName || '';
    if (!member) return;
    const current = (this.getVal('cfg-case-name') || '').trim();
    const starters = new Set(['', 'my_case', 'fsae_car', 'new_case']);
    if (starters.has(current.toLowerCase())) {
      const next = `${member}_${current || 'case'}`;
      this.setVal('cfg-case-name', next);
      if (this.activeConfig) this.activeConfig.case_name = next;
    }
  }

  async switchMemberWorkspace() {
    const select = document.getElementById('ssh-existing-member-select');
    const newInput = document.getElementById('ssh-new-member-input');
    const creating = select?.value === '__new__';
    const rawMember = creating ? (newInput?.value || '') : (select?.value || '');
    const member = CFDApp.normalizeMemberName(rawMember);
    if (!member) {
      this.showToast('Enter a valid member name (letters, digits, _ or -)', 'warning');
      if (creating && newInput) newInput.focus();
      return;
    }
    const btn = document.getElementById('btn-switch-member');
    if (btn) btn.disabled = true;
    try {
      const res = await fetch('/api/cluster/switch-workspace', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ member_name: member, auto_create: true }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Could not switch workspace');

      if (newInput) newInput.value = '';
      this._lastClusterConnectData = data;
      this.clusterMemberName = CFDApp.normalizeMemberName(data.member_name || member);
      this.maybePrefixCaseName();
      if (data.remote_repo_path) this.setValText('disp-remote-repo', data.remote_repo_path);
      this.updateWorkspacePreview();
      this.renderSSHPostConnect(data);
      this.showToast(
        creating ? `Created & switched to workspace ${this.clusterMemberName}` : `Switched workspace to ${this.clusterMemberName}`,
        'success',
      );
      this.refreshQueue();
      this.loadCasesArchive?.();
    } catch (err) {
      this.showToast(err.message, 'error');
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async submitSSHConnect() {
    this.applySmartHostParse();
    const host = this.getVal('ssh-host');
    const port = Number(this.getVal('ssh-port') || 22) || 22;
    const username = this.getVal('ssh-username');
    const memberName = CFDApp.normalizeMemberName(this.clusterMemberName || '');
    const authTab = this._sshAuthTab || (this.getVal('ssh-keypath') || this._uploadedKeyData ? 'key' : 'password');
    const password = authTab === 'password' ? this.getVal('ssh-password') : '';
    const passphrase = authTab === 'key' ? this.getVal('ssh-passphrase') : '';
    const keyPath = authTab === 'key' ? this.getVal('ssh-keypath') : '';
    const keyData = authTab === 'key' ? (this._uploadedKeyData || null) : null;
    const remoteBase = this.getVal('ssh-basepath');
    const remoteRepo = this.getVal('ssh-remotepath');
    const autoCreateEl = document.getElementById('ssh-auto-create');
    const autoCreate = autoCreateEl ? Boolean(autoCreateEl.checked) : true;
    const autoConnectEl = document.getElementById('ssh-auto-connect');
    const autoConnect = autoConnectEl ? Boolean(autoConnectEl.checked) : true;
    const savePw = authTab === 'password' ? this.getCheck('ssh-save-pw') : false;

    const errAlert = document.getElementById('ssh-error-alert');
    const succAlert = document.getElementById('ssh-success-alert');
    const submitBtn = document.getElementById('btn-connect-ssh-submit');

    errAlert.style.display = 'none';
    succAlert.style.display = 'none';
    submitBtn.disabled = true;
    submitBtn.textContent = 'Connecting...';

    // Update display metrics immediately
    if (host) this.setValText('disp-cluster-host', host);
    if (username) this.setValText('disp-cluster-user', username);
    if (remoteRepo) this.setValText('disp-remote-repo', remoteRepo);

    try {
      const res = await fetch('/api/cluster/connect', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          host,
          port,
          username,
          password: password || null,
          passphrase: passphrase || null,
          key_path: keyPath || null,
          key_data: keyData,
          remote_repo_path: remoteRepo,
          remote_base_path: remoteBase,
          member_name: memberName,
          profile_name: this._clusterProfileName || '',
          auto_create_workspace: autoCreate,
          auto_connect: autoConnect,
          slurm_defaults: this._clusterSlurmDefaults || null,
          save_password: savePw,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Connection failed');

      this._lastClusterConnectData = data;
      this.clusterMemberName = CFDApp.normalizeMemberName(data.member_name || memberName);
      this.maybePrefixCaseName();
      if (data.remote_repo_path) this.setValText('disp-remote-repo', data.remote_repo_path);
      this.updateWorkspacePreview();
      this.renderSSHPostConnect(data);

      succAlert.textContent = `Connected to ${data.remote_host || host} · workspace ${data.remote_repo_path || remoteRepo}`;
      succAlert.style.display = 'block';
      this.updateClusterStatusBadge(true, username, host);
      this.showToast(`Connected to ${host}`, 'success');
      this.refreshQueue();
      this.loadCasesArchive?.();

      // Keep the modal open whenever post-connect actions are shown (member workspace switcher or
      // one-click passwordless key setup) so the user can pick/create a member before closing.
      const hasFollowUpActions = data.auth_mode === 'password'
        || Boolean(data.remote_base_path);
      const cancelBtn = document.getElementById('btn-cancel-ssh');
      if (hasFollowUpActions) {
        if (cancelBtn) cancelBtn.textContent = 'Done';
        document.getElementById('ssh-post-connect')?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' });
      } else {
        setTimeout(() => {
          this.closeSSHModal();
        }, 900);
      }
    } catch (err) {
      errAlert.textContent = err.message;
      errAlert.style.display = 'block';
      this.updateClusterStatusBadge(false);
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = 'Connect';
    }
  }

  async tryAutoConnectCluster() {
    if (this.clusterConnected || this._autoConnectInFlight) return;
    this._autoConnectInFlight = true;
    try {
      const res = await fetch('/api/cluster/auto-connect', { method: 'POST' });
      if (!res.ok) return;
      const data = await res.json();
      if (data && data.connected) {
        this._lastClusterConnectData = data;
        if (data.member_name) {
          this.clusterMemberName = CFDApp.normalizeMemberName(data.member_name);
          this.maybePrefixCaseName();
        }
        if (data.remote_repo_path) this.setValText('disp-remote-repo', data.remote_repo_path);
        this.renderSSHPostConnect(data);
        this.updateClusterStatusBadge(true, data.username, data.host);
        this.showToast(`Auto-connected to ${data.host}`, 'success');
        this.refreshQueue();
        this.loadCasesArchive?.();
      }
    } catch {
      // Quietly stay disconnected when offline or off-VPN.
    } finally {
      this._autoConnectInFlight = false;
    }
  }

  async checkClusterStatus() {
    try {
      const res = await fetch('/api/cluster/status');
      const data = await res.json();
      this.applyClusterStatus(data);
    } catch {
      // The Studio server itself is unreachable: the cluster state is unknown, not lost.
      if (!this.clusterLost) this.updateClusterStatusBadge(false);
    }
  }

  // One /api/cluster/status answer. A session that was up and is now reported down is "lost" (the
  // server reconnects a key-based login by itself), not silently dropped: polling continues.
  applyClusterStatus(data) {
    if (data && data.connected) {
      const wasLost = this.clusterLost;
      if (data.member_name) this.clusterMemberName = CFDApp.normalizeMemberName(data.member_name);
      if (data.remote_repo_path) this.setValText('disp-remote-repo', data.remote_repo_path);
      this.updateClusterStatusBadge(true, data.username, data.host);
      this.renderQueueTable(data.active_jobs || []);
      if (wasLost) this.showToast('Reconnected to the cluster', 'success');
      return;
    }
    if (this.clusterConnected || this.clusterLost) {
      this.setClusterLost(!!(data && data.auto_reconnect));
    } else {
      this.updateClusterStatusBadge(false);
    }
  }

  setClusterLost(autoReconnect) {
    const firstTime = !this.clusterLost;
    this.clusterConnected = false;
    this.clusterLost = true;
    const badge = document.getElementById('btn-open-ssh-modal');
    if (badge) {
      badge.classList.remove('is-connected');
      badge.classList.add('is-lost');
      const dot = badge.querySelector('.status-dot');
      const text = badge.querySelector('.status-text');
      const action = badge.querySelector('.conn-action');
      if (dot) dot.className = 'status-dot lost';
      if (text) text.textContent = autoReconnect ? 'Connection lost — reconnecting' : 'Connection lost';
      if (action) action.textContent = 'Reconnect';
      badge.title = autoReconnect
        ? 'The cluster session dropped; retrying with your SSH key. Click to reconnect now.'
        : 'The cluster session dropped. Click to reconnect.';
    }
    this.setValText('disp-slurm-status', 'Connection lost');
    if (firstTime) {
      this.showToast(
        autoReconnect ? 'Cluster connection lost — reconnecting' : 'Cluster connection lost — reconnect to continue',
        'warning',
      );
    }
  }

  updateClusterStatusBadge(connected, user = '', host = '') {
    this.clusterConnected = connected;
    this.clusterLost = false;
    // The header's cluster control: state in words plus a dot, and it opens the SSH dialog.
    const badge = document.getElementById('btn-open-ssh-modal');
    if (!badge) return;

    const dot = badge.querySelector('.status-dot');
    const text = badge.querySelector('.status-text');
    const action = badge.querySelector('.conn-action');
    badge.classList.toggle('is-connected', !!connected);
    badge.classList.remove('is-lost');
    if (action) action.textContent = 'Connect';

    if (connected) {
      dot.className = 'status-dot connected';
      const hostShort = host ? host.split('.')[0] : '';
      text.textContent = hostShort ? `Connected to ${hostShort}` : 'Connected';
      badge.title = user && host ? `${user}@${host}: open the cluster connection` : 'Open the cluster connection';
      if (host) this.setValText('disp-cluster-host', host);
      if (user) this.setValText('disp-cluster-user', user);
      this.setValText('disp-slurm-status', 'Active & Ready');
    } else {
      dot.className = 'status-dot disconnected';
      text.textContent = 'Disconnected';
      badge.title = 'Connect to the HPC cluster';
      this.setValText('disp-slurm-status', 'Disconnected');
    }
  }

  // -------------------------------------------------------------
  // SLURM Queue Monitoring
  // -------------------------------------------------------------
  async refreshQueue() {
    if (!this.clusterConnected && !this.clusterLost) return;
    // Guard against overlapping polls piling up on the (serialised) SSH session.
    if (this._queueRefreshInFlight) return;
    this._queueRefreshInFlight = true;
    try {
      const res = await this.fetchWithTimeout('/api/cluster/status', 12000);
      const data = await res.json();
      this.applyClusterStatus(data);
    } catch {
      // transient failure: keep the last table, retry next tick
    } finally {
      this._queueRefreshInFlight = false;
    }
  }

  renderQueueTable(jobs) {
    const tbody = document.getElementById('slurm-queue-tbody');
    if (!tbody) return;
    this._lastQueueJobs = jobs || [];

    if (!jobs || jobs.length === 0) {
      tbody.innerHTML = '<tr><td colspan="9" class="text-center text-muted">No active cluster jobs found.</td></tr>';
      return;
    }

    const extra = (this._resources && this._resources.jobs) || {};
    tbody.innerHTML = '';
    jobs.forEach((job) => {
      const tr = document.createElement('tr');
      const isRunning = job.state === 'RUNNING' || job.state === 'R';
      const stateBadge = isRunning
        ? '<span class="tag-running">RUNNING</span>'
        : `<span class="tag-pending">${this.escapeHtml(job.state)}</span>`;
      const res = extra[job.job_id] || {};
      const size = res.cpus ? `${res.cpus} cores · ${CFDApp.formatGB(res.mem_mb)}` : '—';
      // squeue's %R: the node a job runs on, or "(Reason)" while it waits.
      const where = isRunning
        ? this.escapeHtml(job.reason || '')
        : `<span class="queue-reason">${this.escapeHtml(res.reason || CFDApp.pendingReasonText(job.reason))}</span>`;

      const member = this.clusterMemberName || '';
      const jobNameStr = String(job.name || '');
      const isMine = member ? jobNameStr.toLowerCase().startsWith(`${member}_`) : false;
      const ownerTag = member
        ? `<span class="job-owner-tag${isMine ? ' is-mine' : ''}">${isMine ? 'Yours' : 'Teammate'}</span>`
        : '';

      tr.innerHTML = `
        <td><strong>${this.escapeHtml(job.job_id)}</strong></td>
        <td>${this.escapeHtml(job.name)}${ownerTag}</td>
        <td>${this.escapeHtml(job.partition)}</td>
        <td>${stateBadge}</td>
        <td class="nowrap">${this.escapeHtml(size)}</td>
        <td class="nowrap">${this.escapeHtml(job.time_used)}</td>
        <td class="nowrap">${this.escapeHtml(job.time_limit)}</td>
        <td>${where}</td>
        <td><button class="btn btn-outline btn-xs btn-cancel-job" data-id="${this.escapeHtml(job.job_id)}">Cancel</button></td>
      `;

      tr.querySelector('.btn-cancel-job').addEventListener('click', () => {
        this.cancelJob(job.job_id, job.name);
      });

      tbody.appendChild(tr);
    });
  }

  // Cores and memory per job, the QoS share and free capacity per node. One SSH round trip, so it is
  // refreshed at most every RESOURCES_REFRESH_MS while the tab is open (force: tab opened or Refresh clicked).
  async refreshResources(force = false) {
    if (!this.clusterConnected || this._resourcesInFlight) return;
    if (!force && Date.now() - this._resourcesAt < CFDApp.RESOURCES_REFRESH_MS) return;
    this._resourcesInFlight = true;
    try {
      const res = await this.fetchWithTimeout('/api/cluster/resources', 25000, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ config: this.activeConfig || {} }),
      });
      if (!res.ok) return;
      const data = await res.json();
      if (!data.connected) return;
      this._resources = data;
      this._resourcesAt = Date.now();
      this.renderResources();
      this.renderQueueTable(this._lastQueueJobs);
    } catch {
      // transient failure: keep the last picture, retry on the next tick
    } finally {
      this._resourcesInFlight = false;
    }
  }

  renderResources() {
    const data = this._resources;
    if (!data) return;
    const gb = CFDApp.formatGB;
    const esc = (v) => this.escapeHtml(String(v ?? ''));

    const u = data.usage || {};
    const usageEl = document.getElementById('qos-usage');
    if (usageEl) {
      const bar = (used, max) => {
        const pct = max ? Math.min(100, (100 * used) / max) : 0;
        const level = pct >= 90 ? 'high' : pct >= 70 ? 'mid' : 'low';
        return `<span class="usage-bar ${level}"><span style="width:${pct.toFixed(0)}%"></span></span>`;
      };
      const parts = [];
      if (u.max_cpus) parts.push(`${bar(u.cpus, u.max_cpus)} ${esc(u.cpus)} / ${esc(u.max_cpus)} cores`);
      if (u.max_mem_mb) parts.push(`${bar(u.mem_mb, u.max_mem_mb)} ${gb(u.mem_mb)} / ${gb(u.max_mem_mb)}`);
      usageEl.innerHTML = parts.length
        ? `<span class="qos-label">Your running jobs in QoS ${esc(u.qos)}:</span> ${parts.join('<span class="sep">·</span>')}`
        : '';
      usageEl.hidden = !parts.length;
    }

    const req = data.request || {};
    const pinned = req.nodelist || [];
    const pinText = pinned.map(esc).join(', ');
    const fitEl = document.getElementById('node-fit');
    if (fitEl) {
      const multi = req.nodes > 1;
      const ask = `${esc(req.cores)} cores · ${gb(req.mem_mb)} (${esc(req.mem_per_cpu)} per core)`
        + (multi ? ` over ${esc(req.nodes)} nodes` : '')
        + (req.exclusive ? ', no other jobs on the node' : '')
        + (pinned.length ? `, pinned to ${pinText}` : '');
      const share = `${esc(req.cores_per_node ?? req.cores)} cores and ${gb(req.mem_mb_per_node ?? req.mem_mb)} free`
        + (req.exclusive ? ' with no other jobs on it' : '');
      let verdict;
      let level;
      if (req.within_qos === false) {
        verdict = `would wait: it would take you over the QoS limit (${esc(u.cpus)} + ${esc(req.cores_charged ?? req.cores)} of `
          + `${esc(u.max_cpus)} cores, ${gb(u.mem_mb)} + ${gb(req.mem_mb)} of ${gb(u.max_mem_mb)})`;
        level = 'warn';
      } else if ((req.fits_on || []).length) {
        verdict = `fits now on ${multi ? `${esc(req.nodes)} of ` : ''}${req.fits_on.map(esc).join(', ')}`;
        level = 'ok';
      } else if (multi) {
        verdict = `would wait: fewer than ${esc(req.nodes)} allowed nodes have ${share} right now`;
        level = 'warn';
      } else if (pinned.length) {
        verdict = `would wait: ${pinText} does not have ${share} right now`;
        level = 'warn';
      } else {
        verdict = `would wait: no allowed node has ${share} right now`;
        level = 'warn';
      }
      fitEl.className = `node-fit ${level}`;
      fitEl.innerHTML = `<strong>This case</strong> asks for ${ask}: ${verdict}. `
        + '<span class="text-muted">Queue priority also decides when it starts.</span>';
      fitEl.hidden = false;
    }

    const tbody = document.getElementById('node-capacity-tbody');
    if (!tbody) return;
    const nodes = data.nodes || [];
    if (!nodes.length) {
      tbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted">No usable nodes in this partition.</td></tr>';
      return;
    }
    tbody.innerHTML = nodes.map((n) => {
      const sp = n.speed;
      let speed = '<span class="text-muted">—</span>';
      if (sp) {
        speed = sp.relative <= 1.05
          ? `fastest <span class="text-muted">(${esc(sp.runs)} runs)</span>`
          : `${Number(sp.relative).toFixed(1)}× slower per iteration <span class="text-muted">(${esc(sp.runs)} runs)</span>`;
      }
      const needMem = req.mem_mb_per_node ?? req.mem_mb;
      const memShort = needMem != null && (n.mem_free_mb ?? 0) < needMem;
      const coresShort = n.cpus_free < (req.cores_per_node ?? req.cores);
      const short = [coresShort && 'cores', memShort && 'memory'].filter(Boolean).join(' and ');
      let fit;
      if (n.fits) fit = '<span class="tag-running">fits</span>';
      else if (pinned.length && !n.pinned) fit = '<span class="text-muted">not pinned</span>';
      else fit = `<span class="tag-pending">${short ? `not enough ${short}` : 'not free'}</span>`;
      const cell = (free, total, isShort) => `<span class="${isShort ? 'cap-short' : ''}">${free}</span>`
        + ` <span class="text-muted">/ ${total}</span>`;
      const speedTitle = sp ? `median ${sp.core_us} core-µs per cell per iteration` : 'fewer than 3 local runs on this node';
      return `<tr>
        <td class="monospace">${esc(n.name)}</td>
        <td>${cell(esc(n.cpus_free), esc(n.cpus_total), coresShort)}</td>
        <td>${cell(gb(n.mem_free_mb), gb(n.mem_total_mb), memShort)}</td>
        <td title="${esc(speedTitle)}">${speed}</td>
        <td>${fit}</td>
      </tr>`;
    }).join('');
  }

  async cancelJob(jobId, jobName = '') {
    const member = this.clusterMemberName || '';
    const isOtherMember = Boolean(member && jobName && !String(jobName).toLowerCase().startsWith(`${member}_`));
    const res = await this.showConfirmDialog({
      title: `Stop SLURM job ${jobId}`,
      warning: isOtherMember
        ? `"${jobName}" does not start with your prefix (${member}_) — it may belong to a teammate.`
        : '',
      severity: 'danger',
      message:
        `Stop SLURM job ${jobId}${jobName ? ` (${jobName})` : ''}? ` +
        `If it is solving, RapidFOAM asks simpleFoam to write the current iteration ` +
        `and reconstruct the results, then force-cancels if it does not stop within 60s.`,
      confirmText: 'Stop job',
      confirmClass: 'btn-danger-solid',
    });
    if (res.action === 'cancel') return;
    this.showToast(`Stopping job ${jobId}...`, 'info');
    try {
      const res = await fetch('/api/case/cancel', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ job_id: jobId }),
      });
      const data = await res.json();
      if (data.success) {
        const msg = data.mode === 'graceful'
          ? `Job ${jobId} stopped gracefully; results written and reconstructed`
          : `Cancelled job ${jobId}`;
        this.showToast(msg, 'info');
        this.refreshQueue();
      } else {
        this.showToast(`Could not cancel: ${data.error || 'unknown error'}`, 'error');
      }
    } catch (err) {
      this.showToast(`Cancel error: ${err.message}`, 'error');
    }
  }

  trackDownload(caseName, seed = null) {
    // Register (or refresh) one concurrent download and make sure the shared
    // poller is running. Multiple downloads are shown as separate rows.
    const existing = this.downloadStates.get(caseName) || {};
    this.downloadStates.set(caseName, {
      case_name: caseName,
      active: true,
      done: false,
      error: null,
      files: 0,
      dirs: 0,
      bytes: 0,
      total_bytes: 0,
      ...existing,
      ...(seed || {}),
    });
    this.renderDownloads();
    this.ensureDownloadPoll();
    this.pollDownloads();
  }

  ensureDownloadPoll() {
    if (this.downloadPollTimer) return;
    this.downloadPollTimer = setInterval(() => this.pollDownloads(), 500);
  }

  stopDownloadPoll() {
    if (this.downloadPollTimer) {
      clearInterval(this.downloadPollTimer);
      this.downloadPollTimer = null;
    }
    this._stopUpdatePoll();
  }

  async pollDownloads() {
    if (this.downloadStates.size === 0) {
      this.stopDownloadPoll();
      this.renderDownloads();
      return;
    }
    for (const caseName of Array.from(this.downloadStates.keys())) {
      const state = this.downloadStates.get(caseName);
      if (state && state.done) continue;
      try {
        const r = await fetch(`/api/case/download/progress?case_name=${encodeURIComponent(caseName)}`);
        if (!r.ok) continue;
        const p = await r.json();
        const merged = { ...(state || {}), ...p, case_name: caseName };
        if (p && !p.active) {
          merged.done = true;
          this.downloadStates.set(caseName, merged);
          if (p.error) {
            this.showToast(`Download failed (${caseName}): ${p.error}`, 'error');
          } else {
            const mb = ((p.bytes || 0) / 1e6).toFixed(1);
            this.showToast(`Downloaded ${caseName}: ${p.files || 0} files (${mb} MB)`, 'success');
            this.loadCasesArchive();
          }
          setTimeout(() => {
            this.downloadStates.delete(caseName);
            this.renderDownloads();
            if (this.downloadStates.size === 0) this.stopDownloadPoll();
          }, 1500);
        } else {
          this.downloadStates.set(caseName, merged);
        }
      } catch (e) {
        /* transient polling error; keep going */
      }
    }
    this.renderDownloads();
  }

  renderDownloads() {
    const overlay = document.getElementById('download-progress-overlay');
    const list = document.getElementById('download-progress-list');
    if (!overlay || !list) return;

    const states = Array.from(this.downloadStates.values());
    if (states.length === 0) {
      overlay.style.display = 'none';
      return;
    }

    overlay.style.display = 'flex';
    list.innerHTML = '';

    states.forEach((p) => {
      const bytes = p.bytes || 0;
      const total = p.total_bytes || 0;
      let pct = null;
      let statsText;
      if (p.error) {
        statsText = 'failed';
      } else if (total > 0) {
        pct = Math.min(100, (bytes / total) * 100);
        statsText = `${pct.toFixed(1)}% · ${(bytes / 1e6).toFixed(1)}/${(total / 1e6).toFixed(1)} MB`;
      } else {
        statsText = `${(bytes / 1e6).toFixed(1)} MB`;
      }

      const row = document.createElement('div');
      row.className = 'download-row';
      const safeName = this.escapeHtml(p.case_name);
      row.innerHTML = `
        <span class="download-row-name" title="${safeName}">${safeName}</span>
        <span class="download-row-track"><span class="download-row-fill${pct === null ? ' indeterminate' : ''}" style="width:${pct === null ? 100 : pct}%"></span></span>
        <span class="download-row-stats">${this.escapeHtml(statsText)}</span>
      `;
      list.appendChild(row);
    });
  }

  async resumeActiveDownloads() {
    try {
      const res = await fetch('/api/case/download/active');
      if (!res.ok) return;
      const data = await res.json();
      (data.downloads || []).forEach((d) => this.trackDownload(d.case_name, d));
    } catch (e) {
      /* ignore */
    }
  }

  async downloadCase(caseName) {
    const res = await this.showConfirmDialog({
      title: 'Download case from cluster',
      message:
        `Download "${caseName}" to local cases/${caseName}/? ` +
        `The transfer runs in the background so you can keep working, mirroring the ` +
        `full case directory (including all solution time directories).`,
      confirmText: 'Download',
      confirmClass: 'btn-primary',
    });
    if (res.action === 'cancel') return;
    try {
      const res = await fetch('/api/case/download', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ case_name: caseName }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Download failed');
      this.trackDownload(caseName);
    } catch (err) {
      this.showToast(`Download error: ${err.message}`, 'error');
    }
  }

  // -------------------------------------------------------------
  // Live Telemetry & Console Tail
  // -------------------------------------------------------------
  bindTelemetryEvents() {
    document.getElementById('btn-refresh-telemetry')?.addEventListener('click', () => this.pollTelemetry());
    document.getElementById('btn-run-grid')?.addEventListener('click', () => this.runGridStudy());
    document.getElementById('grid-base-input')?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') this.runGridStudy();
    });
    document.getElementById('telemetry-case-select')?.addEventListener('change', () => this.onTelemetryCaseChange());
    document.getElementById('btn-tail-log')?.addEventListener('click', () => this.fetchLogTail());
    document.getElementById('select-log-type')?.addEventListener('change', () => this.fetchLogTail());
    document.getElementById('btn-export-telemetry')?.addEventListener('click', () => this.exportTelemetry());

    // 2D aero load controls
    document.getElementById('td2-toggle')?.addEventListener('click', () => {
      this.telemetry2dExpanded = !this.telemetry2dExpanded;
      try {
        window.localStorage.setItem('rapidfoam.telemetry2d', this.telemetry2dExpanded ? '1' : '0');
      } catch (err) { /* storage unavailable */ }
      this.applyTelemetry2DPanelState();
    });

    // 3D aero load controls
    document.getElementById('td-toggle')?.addEventListener('click', () => {
      this.telemetry3dExpanded = !this.telemetry3dExpanded;
      try {
        window.localStorage.setItem('rapidfoam.telemetry3d', this.telemetry3dExpanded ? '1' : '0');
      } catch (err) { /* storage unavailable */ }
      this.applyTelemetry3DPanelState();
    });
    ['td-force', 'td-moment', 'td-components'].forEach((id) => {
      document.getElementById(id)?.addEventListener('change', () => this.refreshTelemetry3D());
    });
    document.getElementById('td-scale')?.addEventListener('input', () => this.refreshTelemetry3D());
    document.getElementById('td-fit')?.addEventListener('click', () => this.telemetryViewer?.setViewAngle('iso', 'model'));
    document.getElementById('td-reset')?.addEventListener('click', () => this.telemetryViewer?.resetCamera('model'));

    // 2D aero load controls
    document.getElementById('td2-scale')?.addEventListener('input', () => {
      this.telemetry2dView?.setScale(parseFloat(this.getVal('td2-scale')) || 1);
    });
    // Debounced: every resize step rebuilds the 2D silhouette at the new size.
    // Kept on the instance so destroy() can remove it.
    this._onTelemetry2DResize = () => {
      clearTimeout(this._telemetry2dResizeTimer);
      this._telemetry2dResizeTimer = setTimeout(() => {
        this._telemetry2dResizeTimer = null;
        this.telemetry2dView?.resize();
      }, CFDApp.RESIZE_DEBOUNCE_MS);
    };
    window.addEventListener('resize', this._onTelemetry2DResize);
    document.getElementById('ab-wheelbase')?.addEventListener('change', () => {
      this.balanceOverrides.wheelbase = this.getVal('ab-wheelbase');
      this.pollTelemetry();
    });
    document.getElementById('ab-front-pct')?.addEventListener('change', () => {
      this.balanceOverrides.front_pct = this.getVal('ab-front-pct');
      this.pollTelemetry();
    });
    ['td2-model', 'td2-flow', 'td2-drag', 'td2-downforce', 'td2-pitch', 'td2-cop'].forEach((id) => {
      document.getElementById(id)?.addEventListener('change', () => this.updateTelemetry2DShow());
    });

    // Post-run reference editor
    document.getElementById('btn-toggle-ref-editor')?.addEventListener('click', () => {
      const body = document.getElementById('ref-editor-body');
      const btn = document.getElementById('btn-toggle-ref-editor');
      if (!body) return;
      const showing = body.style.display !== 'none';
      body.style.display = showing ? 'none' : 'block';
      if (btn) btn.textContent = showing ? 'Edit' : 'Hide';
    });
    document.getElementById('btn-apply-refs')?.addEventListener('click', () => this.applyTelemetryRefs());
    document.getElementById('btn-reset-refs')?.addEventListener('click', () => this.resetTelemetryRefs());

    // Live Sync (5s) Toggle button
    const togglePollBtn = document.getElementById('btn-toggle-telemetry-polling');
    const liveDot = document.getElementById('telemetry-live-dot');
    const liveText = document.getElementById('telemetry-live-text');
    togglePollBtn?.addEventListener('click', () => {
      this.telemetryPollingActive = !this.telemetryPollingActive;
      if (this.telemetryPollingActive) {
        if (liveDot) liveDot.className = 'live-dot active';
        if (liveText) liveText.textContent = 'Live sync (5s)';
        this.showToast('Telemetry live polling resumed', 'info');
        this.pollTelemetry();
      } else {
        if (liveDot) liveDot.className = 'live-dot paused';
        if (liveText) liveText.textContent = 'Paused';
        this.showToast('Telemetry live polling paused', 'info');
      }
    });

    // Copy Log text to clipboard
    document.getElementById('btn-copy-log')?.addEventListener('click', () => {
      const consoleBox = document.getElementById('console-output');
      const text = consoleBox ? consoleBox.textContent : '';
      if (!text || text.trim() === '') {
        this.showToast('No log content to copy', 'info');
        return;
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(() => {
          this.showToast('Console log copied to clipboard', 'success');
        }).catch(() => {
          this.showToast('Failed to copy to clipboard', 'error');
        });
      } else {
        this.showToast('Clipboard API unavailable in this browser', 'error');
      }
    });
  }

  initTelemetryHelp() {
    // One reusable popover for all "info" buttons (hover preview + click-to-pin).
    let popover = document.getElementById('telemetry-help-popover');
    if (!popover) {
      popover = document.createElement('div');
      popover.id = 'telemetry-help-popover';
      popover.className = 'help-popover';
      popover.style.display = 'none';
      document.body.appendChild(popover);
    }
    this._helpPopover = popover;
    this._helpAnchor = null;
    this._helpPinnedAnchor = null;
    this._helpOpenTimer = null;
    this._helpCloseTimer = null;

    const clearTimers = () => {
      if (this._helpOpenTimer) {
        clearTimeout(this._helpOpenTimer);
        this._helpOpenTimer = null;
      }
      if (this._helpCloseTimer) {
        clearTimeout(this._helpCloseTimer);
        this._helpCloseTimer = null;
      }
    };

    const hide = (force = false) => {
      clearTimers();
      if (!force && this._helpPinnedAnchor) return;
      if (this._helpPinnedAnchor) {
        this._helpPinnedAnchor.classList.remove('is-pinned');
        this._helpPinnedAnchor.setAttribute('aria-expanded', 'false');
        this._helpPinnedAnchor = null;
      }
      if (popover) popover.style.display = 'none';
      this._helpAnchor = null;
    };

    const scheduleHide = () => {
      if (this._helpPinnedAnchor) return;
      if (this._helpOpenTimer) {
        clearTimeout(this._helpOpenTimer);
        this._helpOpenTimer = null;
      }
      if (this._helpCloseTimer) clearTimeout(this._helpCloseTimer);
      this._helpCloseTimer = setTimeout(() => hide(false), 160);
    };

    this._hideHelpPopover = hide;

    popover.addEventListener('mouseenter', () => {
      if (this._helpCloseTimer) {
        clearTimeout(this._helpCloseTimer);
        this._helpCloseTimer = null;
      }
    });
    popover.addEventListener('mouseleave', () => scheduleHide());

    document.addEventListener('click', (event) => {
      if (popover.style.display !== 'block') return;
      if (!popover.contains(event.target) && !event.target.classList.contains('info-btn')) {
        hide(true);
      }
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') hide(true);
    });
    window.addEventListener('resize', () => hide(true));

    document.querySelectorAll('#telemetry-tab [data-help]').forEach((el) => {
      const key = el.dataset.help;
      const content = TELEMETRY_HELP[key];
      if (!content) return;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'info-btn';
      btn.textContent = 'i';
      btn.setAttribute('aria-label', `About: ${content.title}`);
      btn.setAttribute('aria-expanded', 'false');

      const header = el.classList.contains('panel-header') ? el : el.querySelector('.panel-header');
      if (header) {
        const actions = header.querySelector('.panel-header-actions');
        (actions || header).appendChild(btn);
      } else {
        el.classList.add('has-info-float');
        btn.classList.add('info-btn-float');
        el.appendChild(btn);
      }

      btn.addEventListener('click', (event) => {
        event.stopPropagation();
        clearTimers();
        if (this._helpPinnedAnchor === btn) {
          hide(true);
          return;
        }
        if (this._helpPinnedAnchor) {
          this._helpPinnedAnchor.classList.remove('is-pinned');
          this._helpPinnedAnchor.setAttribute('aria-expanded', 'false');
        }
        this._helpPinnedAnchor = btn;
        btn.classList.add('is-pinned');
        btn.setAttribute('aria-expanded', 'true');
        this.showHelpPopover(btn, content);
      });
      btn.addEventListener('mouseenter', () => {
        if (this._helpPinnedAnchor) return;
        if (this._helpCloseTimer) {
          clearTimeout(this._helpCloseTimer);
          this._helpCloseTimer = null;
        }
        if (popover.style.display === 'block' && this._helpAnchor === btn) return;
        if (this._helpOpenTimer) clearTimeout(this._helpOpenTimer);
        this._helpOpenTimer = setTimeout(() => {
          if (!this._helpPinnedAnchor) this.showHelpPopover(btn, content);
        }, 120);
      });
      btn.addEventListener('mouseleave', () => scheduleHide());
      btn.addEventListener('focus', () => {
        if (!this._helpPinnedAnchor) this.showHelpPopover(btn, content);
      });
      btn.addEventListener('blur', () => scheduleHide());
    });
  }

  showHelpPopover(anchor, content) {
    const popover = this._helpPopover;
    if (!popover) return;
    popover.innerHTML = `<div class="help-popover-title">${content.title}</div>` +
      `<div class="help-popover-body">${content.html}</div>`;
    popover.style.display = 'block';
    this._helpAnchor = anchor;
    this.positionHelpPopover(anchor);
  }

  toggleHelpPopover(anchor, content) {
    const popover = this._helpPopover;
    if (!popover) return;
    if (popover.style.display === 'block' && this._helpAnchor === anchor) {
      if (this._hideHelpPopover) this._hideHelpPopover(true);
      else popover.style.display = 'none';
      return;
    }
    this.showHelpPopover(anchor, content);
  }

  positionHelpPopover(anchor) {
    const popover = this._helpPopover;
    if (!popover) return;
    const width = Math.min(380, window.innerWidth - 24);
    popover.style.width = `${width}px`;
    const rect = anchor.getBoundingClientRect();
    const height = popover.offsetHeight;
    let top = rect.bottom + 8;
    if (top + height > window.innerHeight - 8) {
      top = Math.max(8, rect.top - height - 8);
    }
    let left = rect.right - width;
    left = Math.max(8, Math.min(left, window.innerWidth - width - 8));
    popover.style.top = `${top}px`;
    popover.style.left = `${left}px`;
  }

  addTelemetryCase(caseName) {
    const select = document.getElementById('telemetry-case-select');
    if (!select) return;

    let exists = false;
    for (const opt of select.options) {
      if (opt.value === caseName) {
        exists = true;
        break;
      }
    }
    if (!exists) {
      const opt = document.createElement('option');
      opt.value = caseName;
      opt.textContent = caseName;
      select.appendChild(opt);
    }
    select.value = caseName;
    // The select's change event does not fire for programmatic changes, so
    // prepare the switch here; the caller triggers the fetch.
    this.beginTelemetryCaseSwitch(caseName);
  }

  onTelemetryCaseChange() {
    const select = document.getElementById('telemetry-case-select');
    const caseName = select ? select.value : '';
    this.beginTelemetryCaseSwitch(caseName);
    if (caseName) this.pollTelemetry();
    else this.clearTelemetryView('');
  }

  beginTelemetryCaseSwitch(caseName) {
    // Invalidate any in-flight poll so the previous case's response is dropped.
    // Clearing the flag here is essential: the stale poll's `finally` only
    // clears it when its id still matches, so without this the interval guard
    // could suppress every future poll.
    this.telemetryRequestId += 1;
    this.telemetryInFlight = false;
    this.clearTelemetryRefOverrides();
    this.clearBalanceOverrides();
    this.clearTelemetryView(caseName);

    // Reset the 3D aero-load layer; geometry reloads with the next poll.
    this.telemetry3dCase = null;
    this._telemetry3dPayload = null;
    if (this.telemetryLayer) this.telemetryLayer.clear();
    if (this.telemetryViewer) this.telemetryViewer.clearSTLs();
    this.setValText('telemetry-3d-status', 'Force & moment vectors at CofR');
    const empty3d = document.getElementById('telemetry-3d-empty');
    if (empty3d) empty3d.style.display = 'none';

    // Reset the 2D side view; geometry reloads with the next poll.
    this.telemetry2dCase = null;
    this._telemetry2dStlFiles = [];
    if (this.telemetry2dView) this.telemetry2dView.setGeometry(null);
    this.setValText('telemetry-2d-status', 'Drag · Downforce · Pitch moment at CofR');
    const empty2d = document.getElementById('telemetry-2d-empty');
    if (empty2d) empty2d.style.display = 'none';
  }

  clearTelemetryRefOverrides() {
    this.telemetryRefOverrides = {};
    ['ref-aref', 'ref-lref', 'ref-rho', 'ref-velocity', 'ref-cofr-x', 'ref-cofr-y', 'ref-cofr-z']
      .forEach((id) => this.setVal(id, ''));
  }

  clearTelemetryView(caseName) {
    if (this.charts) this.charts.clear();

    this.setValText('kpi-downforce-title', 'Downforce');
    this.setValText('kpi-drag-title', 'Drag');
    this.setValText('kpi-ld-title', 'Aero efficiency');
    this.setKpiVal('kpi-downforce', '--', 'N');
    this.setValText('kpi-downforce-variation', '±--% variation');
    this.setKpiVal('kpi-drag', '--', 'N');
    this.setValText('kpi-drag-variation', '±--% variation');
    this.setValText('kpi-ld', '--');
    this.setValText('kpi-cd', '--');
    this.setValText('kpi-cd-sub', 'Cd window avg --');
    this.setValText('kpi-cl', '--');
    this.setValText('kpi-cl-sub', 'Cl window avg --');
    this.setValText('kpi-iter', '0');
    this.setValText('kpi-status-sub', caseName ? `Status: Loading ${caseName}…` : 'Status: Standby');
    this.setValText('chart-force-axes', 'Downforce: -- | Drag: --');
    this.setValText('coeff-source-badge', 'Source: --');
    this.setValText('ref-source-badge', 'Normalization: --');
    this.setValText('reference-conditions', 'ρ -- · U -- · Aref --');
    this.setValText('ref-effective-summary', 'Effective: ρ -- · V -- · Aref -- · lRef --');
    this.setValText('td-vector-force', 'F = -- i -- j -- k  N');
    this.setValText('td-vector-moment', 'M = -- i -- j -- k  N·m');

    const coeffTbody = document.getElementById('coeff-summary-tbody');
    if (coeffTbody) {
      coeffTbody.innerHTML = `<tr><td colspan="4" class="text-center text-muted">${caseName ? 'Loading…' : 'No coefficient data'}</td></tr>`;
    }
    const compTbody = document.getElementById('component-breakdown-tbody');
    if (compTbody) {
      compTbody.innerHTML = `<tr><td colspan="4" class="text-center text-muted">${caseName ? 'Loading…' : 'No component data'}</td></tr>`;
    }

    const perPartTbody = document.getElementById('per-part-tbody');
    if (perPartTbody) {
      perPartTbody.innerHTML = `<tr><td colspan="7" class="text-center text-muted">${caseName ? 'Loading…' : 'No per-part data'}</td></tr>`;
    }
    this.renderRunSummary(null);

    this.setValText('kpi-drag-trend', '');
    this.setValText('kpi-downforce-trend', '');
    this._trustPollCount = 0;
    this._telemetryShownFor = null;
    this._trustShownFor = null;
    this.resetTrust(caseName ? 'Loading…' : 'No run selected');
    this.resetSolverHealth();
    this.resetMeshQuality();
    this.resetSurfaceQuality();
    this.resetGridStudy();

    // Hide overlays while loading so a stale "no data" state is not shown.
    ['forces-empty-overlay', 'residuals-empty-overlay', 'coeff-empty-overlay',
      'components-empty-overlay', 'solver-health-empty-overlay'].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.style.display = 'none';
    });
    this.clearTelemetryError();

    const consoleBox = document.getElementById('console-output');
    if (consoleBox) consoleBox.textContent = caseName ? `Loading ${caseName}…` : 'Waiting for solver output...';
    this.setValText('console-log-status', caseName ? `Loading ${caseName}…` : 'Showing latest lines');

    const pill = document.getElementById('telemetry-convergence-pill');
    if (pill) {
      pill.className = 'convergence-status-pill standby';
      const text = pill.querySelector('.pill-text');
      if (text) text.textContent = caseName ? `Loading ${caseName}` : 'Awaiting data';
    }
  }

  showTelemetryError(message) {
    const banner = document.getElementById('telemetry-error-banner');
    if (banner) {
      banner.className = 'alert alert-danger';
      banner.textContent = `Telemetry unavailable: ${message}`;
      banner.style.display = 'block';
    }
    const pill = document.getElementById('telemetry-convergence-pill');
    if (pill) {
      pill.className = 'convergence-status-pill error';
      const text = pill.querySelector('.pill-text');
      if (text) text.textContent = 'Telemetry error';
    }
  }

  // The cluster could not be read (slow or lost connection), which says nothing about the case:
  // whatever is on screen stays, and the next poll tries again.
  showClusterNotice(remote, caseName) {
    const shown = remote.held || this._telemetryShownFor === caseName;
    const banner = document.getElementById('telemetry-error-banner');
    if (banner) {
      banner.className = 'alert alert-warning';
      banner.textContent = `${remote.message}${shown ? ' Showing the last data received.' : ''}`;
      banner.style.display = 'block';
    }
    if (shown) return;
    this.setValText('kpi-status-sub', 'Status: Waiting for the cluster');
    const text = document.querySelector('#telemetry-convergence-pill .pill-text');
    if (text) text.textContent = 'Waiting for the cluster';
  }

  clearTelemetryError() {
    const banner = document.getElementById('telemetry-error-banner');
    if (banner) {
      banner.style.display = 'none';
      banner.textContent = '';
    }
  }

  initTelemetry2D() {
    if (this.telemetry2dView || typeof Aero2DView === 'undefined') return;
    this.telemetry2dView = new Aero2DView('telemetry-2d-canvas');
    this.telemetry2dView.setScale(parseFloat(this.getVal('td2-scale')) || 1);
    this.updateTelemetry2DShow();
    this.telemetry2dView.resize();
  }

  updateTelemetry2DShow() {
    if (!this.telemetry2dView) return;
    this.telemetry2dView.setShow({
      model: this.getCheck('td2-model'),
      flow: this.getCheck('td2-flow'),
      drag: this.getCheck('td2-drag'),
      downforce: this.getCheck('td2-downforce'),
      pitch: this.getCheck('td2-pitch'),
      cop: this.getCheck('td2-cop'),
    });
  }

  // A case's STL: its own copy in cases/<case>/constant/triSurface/ first, then stl/ (server side).
  /** Exact bounds from a display-copy response header ("xmin,ymin,zmin,xmax,ymax,zmax"), or null. */
  static parseBoundsHeader(value) {
    const v = String(value || '').split(',').map(Number);
    if (v.length !== 6 || !v.every(Number.isFinite)) return null;
    return { min: v.slice(0, 3), max: v.slice(3) };
  }

  /** Fetch an STL for a viewer: the buffer, plus the original's exact bounds when it is a display copy. */
  async fetchStlForViewer(url) {
    const res = await fetch(url);
    if (!res.ok) return null;
    const bounds = CFDApp.parseBoundsHeader(res.headers && res.headers.get('X-RapidFOAM-Bounds'));
    return { buffer: await res.arrayBuffer(), bounds };
  }

  caseStlUrl(caseName, name) {
    return `/api/stl/case/${encodeURIComponent(caseName)}/${encodeURIComponent(name)}`;
  }

  // Overlay over the 2D/3D view: a loading note while STLs download (large ones are simplified on the
  // server the first time, which takes up to a minute), or why there is no geometry.
  setGeometryOverlay(which, state, text) {
    const empty = document.getElementById(`telemetry-${which}-empty`);
    const desc = document.getElementById(`telemetry-${which}-empty-desc`);
    if (!empty) return;
    const title = empty.querySelector('.empty-title');
    if (state === 'hidden') {
      empty.style.display = 'none';
      return;
    }
    if (title) title.textContent = state === 'loading' ? 'Loading geometry' : `${which.toUpperCase()} geometry unavailable`;
    if (desc) desc.textContent = text || '';
    empty.style.display = 'flex';
  }

  geometryLoadingNote(which, requestedCase, isCurrent) {
    return setTimeout(() => {
      if (isCurrent()) {
        this.setGeometryOverlay(which, 'loading',
          'Large STL files are simplified for display the first time they are opened, which can take up to a minute.');
      }
    }, 1000);
  }

  missingGeometryText(caseName) {
    return `The STL files for this case are not on this computer (looked in cases/${caseName}/constant/triSurface/ and stl/).`;
  }

  applyTelemetry2DPanelState() {
    const panel = document.getElementById('telemetry-2d-panel');
    const btn = document.getElementById('td2-toggle');
    if (panel) panel.classList.toggle('collapsed', !this.telemetry2dExpanded);
    if (btn) btn.textContent = this.telemetry2dExpanded ? 'Hide 2D' : 'Show 2D';
    if (!this.telemetry2dExpanded) return;
    // Shown: load the geometry it skipped while hidden, then draw the latest data.
    const select = document.getElementById('telemetry-case-select');
    const caseName = this._telemetry2dPendingCase || (select ? select.value : '');
    this.ensureTelemetry2D(caseName, this._telemetry2dStlFiles);
    this.telemetry2dView?.resize();
    if (this._telemetry2dData) this.updateTelemetry2D(this._telemetry2dData);
  }

  ensureTelemetry2D(caseName, stlFiles) {
    if (stlFiles) this._telemetry2dStlFiles = stlFiles;
    if (!caseName) return;
    if (!this.telemetry2dExpanded) { // hidden: fetch nothing until it is shown
      this._telemetry2dPendingCase = caseName;
      return;
    }
    this._telemetry2dPendingCase = null;
    if (this.telemetry2dCase === caseName) return;
    this.telemetry2dCase = caseName;
    if (!this.telemetry2dView) this.initTelemetry2D();

    const cached = this._telemetry2dGeomCache.get(caseName);
    if (cached) {
      const empty = document.getElementById('telemetry-2d-empty');
      if (empty) empty.style.display = 'none';
      this.telemetry2dView?.setGeometry(cached);
      return;
    }
    this.loadTelemetry2DGeometry(this._telemetry2dStlFiles || []);
  }

  async loadTelemetry2DGeometry(stlFiles) {
    const requestedCase = this.telemetry2dCase;
    const empty = document.getElementById('telemetry-2d-empty');
    const desc = document.getElementById('telemetry-2d-empty-desc');
    if (!stlFiles || stlFiles.length === 0 || typeof THREE === 'undefined') {
      if (desc) desc.textContent = 'No STL files are recorded for this case.';
      if (empty) empty.style.display = 'flex';
      this.telemetry2dView?.setGeometry(null);
      return;
    }

    const chunks = [];
    let total = 0;
    const slowNote = this.geometryLoadingNote('2d', requestedCase, () => this.telemetry2dCase === requestedCase);
    for (const name of stlFiles) {
      if (this.telemetry2dCase !== requestedCase) { clearTimeout(slowNote); return; } // switched away mid-load
      try {
        const res = await fetch(this.caseStlUrl(requestedCase, name));
        if (!res.ok) continue;
        const buffer = await res.arrayBuffer();
        const geometry = new THREE.STLLoader().parse(buffer);
        const arr = geometry.attributes && geometry.attributes.position
          ? geometry.attributes.position.array : null;
        if (arr && arr.length) {
          chunks.push(arr);
          total += arr.length;
        }
      } catch (err) { /* skip unreadable STL */ }
    }
    clearTimeout(slowNote);
    if (this.telemetry2dCase !== requestedCase) return;
    if (total === 0) {
      this.setGeometryOverlay('2d', 'unavailable', this.missingGeometryText(requestedCase));
      this.telemetry2dView?.setGeometry(null);
      return;
    }

    const positions = new Float32Array(total);
    let offset = 0;
    for (const chunk of chunks) {
      positions.set(chunk, offset);
      offset += chunk.length;
    }
    // Cache parsed geometry per case (bounded) so revisiting is instant.
    this._telemetry2dGeomCache.set(requestedCase, positions);
    while (this._telemetry2dGeomCache.size > 4) {
      const oldest = this._telemetry2dGeomCache.keys().next().value;
      this._telemetry2dGeomCache.delete(oldest);
    }
    this.setGeometryOverlay('2d', 'hidden');
    this.telemetry2dView?.setGeometry(positions);
  }

  updateTelemetry2D(data) {
    this._telemetry2dData = data || null; // replayed when the hidden view is shown
    if (!this.telemetry2dView) return;
    const comps = (data && data.components) || {};
    const forceVec = (comps.force && (comps.force.average || comps.force.latest)) || null;
    const momentVec = (comps.moment && (comps.moment.average || comps.moment.latest)) || null;
    const ref = (data && data.reference) || {};

    if (!comps.available || !forceVec || !forceVec.total) {
      this.telemetry2dView.clear();
      this.setValText('telemetry-2d-status', 'Drag · Downforce · Pitch moment at CofR');
      this.renderAeroBalance(data);
      return;
    }

    const dragVec = AeroVectorLayer.axisVector(data.drag_axis);
    const dfVec = AeroVectorLayer.axisVector(data.downforce_axis);
    this.telemetry2dView.setData({
      force: forceVec.total,
      moment: momentVec && momentVec.total ? momentVec.total : null,
      cofr: ref.CofR || [0, 0, 0],
      dragVec,
      dfVec,
      groundPlane: ref.ground_plane,
      groundClearance: ref.ground_clearance,
      balance: (data && data.balance) || null,
    });
    this.renderAeroBalance(data);

    const force = forceVec.total;
    const along = (v) => force[0] * v[0] + force[1] * v[1] + force[2] * v[2];
    this.setValText('telemetry-2d-status', `Drag ${along(dragVec).toFixed(0)} N · ${CFDApp.liftWord(along(dfVec))} · avg`);
  }

  disposeTelemetryViewer() {
    if (this.telemetryLayer) {
      this.telemetryLayer.clear();
      this.telemetryLayer = null;
    }
    if (this.telemetryViewer) {
      this.telemetryViewer.dispose();
      this.telemetryViewer = null;
    }
    this.telemetry3dCase = null;
    this._telemetry3dPayload = null;
  }

  initTelemetryViewer() {
    if (this.telemetryViewer || typeof STLViewer === 'undefined') return;
    const container = document.getElementById('telemetry-viewer-container');
    if (!container) return;
    this.telemetryViewer = this.createSTLViewer('telemetry-viewer-container');
    if (!this.telemetryViewer) return;
    // Clean scene: model + vectors only. Set flags directly to avoid touching
    // the shared setup-tab badges/legend DOM ids.
    this.telemetryViewer.showDomain = false;
    if (this.telemetryViewer.domainBoxGroup) this.telemetryViewer.domainBoxGroup.visible = false;
    this.telemetryViewer.showBounds = false;
    if (this.telemetryViewer.bboxHelper) this.telemetryViewer.bboxHelper.visible = false;
    this.telemetryViewer.showFlow = false;
    if (this.telemetryViewer.flowArrow) this.telemetryViewer.flowArrow.visible = false;
    this.telemetryViewer.showGround = false;
    if (this.telemetryViewer.groundGrid) this.telemetryViewer.groundGrid.visible = false;
    this.telemetryLayer = (typeof AeroVectorLayer !== 'undefined')
      ? new AeroVectorLayer(this.telemetryViewer) : null;
    this.telemetryViewer.onResize();
  }

  applyTelemetry3DPanelState() {
    const panel = document.getElementById('telemetry-3d-panel');
    const btn = document.getElementById('td-toggle');
    if (panel) panel.classList.toggle('collapsed', !this.telemetry3dExpanded);
    if (btn) btn.textContent = this.telemetry3dExpanded ? 'Hide 3D' : 'Show 3D';

    if (!this.telemetry3dExpanded) {
      // Release the WebGL context when the panel is hidden; it is rebuilt lazily
      // by initTelemetryViewer() on the next expand.
      this.disposeTelemetryViewer();
      return;
    }

    if (this.telemetry3dExpanded) {
      this.initTelemetryViewer();
      const select = document.getElementById('telemetry-case-select');
      const caseName = select ? select.value : '';
      this.ensureTelemetry3D(caseName, this._telemetry3dStlFiles);
      this.telemetryViewer?.onResize();
      this.refreshTelemetry3D();
    }
  }

  ensureTelemetry3D(caseName, stlFiles) {
    if (stlFiles) this._telemetry3dStlFiles = stlFiles;
    if (!caseName || typeof STLViewer === 'undefined') return;
    if (!this.telemetry3dExpanded) return; // only build the viewer when shown
    this.initTelemetryViewer();
    if (!this.telemetryViewer) return;
    if (this.telemetry3dCase === caseName) return;
    this.telemetry3dCase = caseName;
    this.loadTelemetryGeometry(this._telemetry3dStlFiles || []);
  }

  async loadTelemetryGeometry(stlFiles) {
    if (!this.telemetryViewer) return;
    const requestedCase = this.telemetry3dCase;
    this.telemetryViewer.clearSTLs();
    // Only this case's symmetry (from its telemetry) may mirror its parts; never the previous case's.
    const mirror = this._telemetryMirror && this._telemetryMirror.case === requestedCase
      ? this._telemetryMirror.spec : null;
    this.telemetryViewer.setMirror(mirror);
    if (this.telemetryLayer) this.telemetryLayer.clear();
    this._telemetry3dPayload = null;

    const empty = document.getElementById('telemetry-3d-empty');
    const desc = document.getElementById('telemetry-3d-empty-desc');

    if (!stlFiles || stlFiles.length === 0) {
      if (desc) desc.textContent = 'No STL files are recorded for this case.';
      if (empty) empty.style.display = 'flex';
      return;
    }

    let loaded = 0;
    const slowNote = this.geometryLoadingNote('3d', requestedCase, () => this.telemetry3dCase === requestedCase);
    for (const name of stlFiles) {
      if (this.telemetry3dCase !== requestedCase) { clearTimeout(slowNote); return; } // switched away mid-load
      try {
        const stl = await this.fetchStlForViewer(this.caseStlUrl(requestedCase, name));
        if (!stl) continue;
        if (this.telemetryViewer.addSTLFromArrayBuffer(stl.buffer, name, { bounds: stl.bounds })) loaded += 1;
      } catch (err) { /* skip unreadable STL */ }
    }
    clearTimeout(slowNote);
    if (this.telemetry3dCase !== requestedCase) return;

    if (loaded === 0) {
      this.setGeometryOverlay('3d', 'unavailable', this.missingGeometryText(requestedCase));
      return;
    }
    this.setGeometryOverlay('3d', 'hidden');
    this.updateMirrorNote();
    if (this._telemetryFrame) this.telemetryViewer.setFrame(...this._telemetryFrame);
    this.telemetryViewer.setViewAngle('iso', 'model');

    const box = this.telemetryViewer.getCombinedBoundingBox();
    if (box) {
      this.telemetry3dModelSize = Math.max(
        box.max[0] - box.min[0], box.max[1] - box.min[1], box.max[2] - box.min[2],
      ) || 1;
    }
    if (this._telemetry3dPayload) {
      this._telemetry3dPayload.modelSize = this.telemetry3dModelSize;
      this.refreshTelemetry3D();
    }
  }

  /** Symmetry cut to mirror for a half-model case, or null for a full model. */
  static mirrorSpec(data) {
    if (!data || !data.is_symmetry) return null;
    const s = data.symmetry;
    if (s && /^[xyz]$/.test(String(s.axis))) return { axis: s.axis, coord: s.coord ?? null, keep: s.keep };
    // Older server: no cut given. The lateral axis is the one that is neither flow nor up.
    const used = [data.drag_axis, data.downforce_axis].map((a) => String(a || '').replace(/[^xyz]/gi, '').toLowerCase());
    const axis = ['x', 'y', 'z'].find((a) => !used.includes(a)) || 'x';
    return { axis, coord: null, keep: 1 };
  }

  updateMirrorNote() {
    const note = document.getElementById('telemetry-3d-mirror-note');
    if (!note) return;
    const v = this.telemetryViewer;
    const on = !!(v && v.mirrorSpec && v.mirrorMeshes && v.mirrorMeshes.length);
    note.hidden = !on;
    note.textContent = on
      ? `Half model: mirrored at ${v.mirrorSpec.axis} = ${Number(v.mirrorCoord).toFixed(3)} m for display`
      : '';
  }

  updateTelemetry3D(data) {
    if (data && data.case_name) {
      const spec = CFDApp.mirrorSpec(data);
      this._telemetryMirror = { case: data.case_name, spec };
      if (this.telemetryViewer && data.case_name === this.telemetry3dCase) {
        this.telemetryViewer.setMirror(spec);
        this.updateMirrorNote();
      }
    }
    const comps = (data && data.components) || {};
    const forceVec = (comps.force && (comps.force.average || comps.force.latest)) || null;
    const momentVec = (comps.moment && (comps.moment.average || comps.moment.latest)) || null;
    const ref = (data && data.reference) || {};

    if (!comps.available || !forceVec || !forceVec.total) {
      if (this.telemetryLayer) this.telemetryLayer.clear();
      this._telemetry3dPayload = null;
      this.setValText('telemetry-3d-status', 'Force & moment vectors at CofR');
      this.setValText('td-vector-force', 'F = -- i -- j -- k  N');
      this.setValText('td-vector-moment', 'M = -- i -- j -- k  N·m');
      return;
    }

    const box = this.telemetryViewer ? this.telemetryViewer.getCombinedBoundingBox() : null;
    if (box) {
      this.telemetry3dModelSize = Math.max(
        box.max[0] - box.min[0], box.max[1] - box.min[1], box.max[2] - box.min[2],
      ) || 1;
    }

    const frame = [data.drag_axis || '-z', CFDApp.upFromDownforce(data.downforce_axis)];
    this._telemetryFrame = frame;
    if (this.telemetryViewer && this.telemetryViewer.setFrame(...frame) && this.telemetryViewer.stlMeshes?.size) {
      this.telemetryViewer.setViewAngle('iso', 'model'); // frame changed after the geometry loaded
    }

    this._telemetry3dPayload = {
      force: forceVec.total,
      moment: momentVec && momentVec.total ? momentVec.total : null,
      cofr: ref.CofR || [0, 0, 0],
      dragVec: AeroVectorLayer.axisVector(data.drag_axis),
      dfVec: AeroVectorLayer.axisVector(data.downforce_axis),
      modelSize: this.telemetry3dModelSize,
    };
    this.refreshTelemetry3D();
  }

  refreshTelemetry3D() {
    if (!this._telemetry3dPayload) return;
    if (this.telemetryLayer) {
      const show = {
        force: this.getCheck('td-force'),
        moment: this.getCheck('td-moment'),
        components: this.getCheck('td-components'),
      };
      const scale = parseFloat(this.getVal('td-scale')) || 1;
      this.telemetryLayer.update({ ...this._telemetry3dPayload, show, scale });
    }

    const f = this._telemetry3dPayload.force;
    const m = this._telemetry3dPayload.moment;
    const fMag = Math.hypot(f[0], f[1], f[2]);
    const mMag = m ? Math.hypot(m[0], m[1], m[2]) : null;
    this.setValText('telemetry-3d-status',
      `avg · |F| ${fMag.toFixed(0)} N` + (mMag !== null ? ` · |M| ${mMag.toFixed(0)} N·m` : ''));
    this.setValText('td-vector-force', `F = ${this.formatVector(f)}  N`);
    this.setValText('td-vector-moment', `M = ${m ? this.formatVector(m) : '--'}  N·m`);
  }

  formatVector(vector) {
    if (!Array.isArray(vector) || vector.length < 3) return '-- i -- j -- k';
    const comp = (value) => {
      const abs = Math.abs(value).toFixed(1);
      return `${value < 0 ? '-' : '+'}${abs}`;
    };
    return `${comp(vector[0])} i ${comp(vector[1])} j ${comp(vector[2])} k`;
  }

  async pollTelemetry() {
    const select = document.getElementById('telemetry-case-select');
    const caseName = select ? select.value : '';
    if (!caseName) {
      this.clearTelemetryView('');
      return;
    }

    // Correlate every response with the currently selected case so a slow
    // response from a previous case can never render.
    const reqId = ++this.telemetryRequestId;
    const isStale = () => reqId !== this.telemetryRequestId || (select && select.value !== caseName);
    this.telemetryInFlight = true;
    // Safety net: if any awaited fetch never settles, clear the in-flight latch
    // after this timeout so the 5s interval is not blocked forever.
    clearTimeout(this._telemetryInFlightTimer);
    this._telemetryInFlightTimer = setTimeout(() => {
      if (reqId === this.telemetryRequestId) this.telemetryInFlight = false;
    }, 25000);

    const pill = document.getElementById('telemetry-convergence-pill');
    const forcesOverlay = document.getElementById('forces-empty-overlay');
    const residualsOverlay = document.getElementById('residuals-empty-overlay');
    const coeffOverlay = document.getElementById('coeff-empty-overlay');
    const componentsOverlay = document.getElementById('components-empty-overlay');
    const solverOverlay = document.getElementById('solver-health-empty-overlay');
    const emptyDesc = document.getElementById('forces-empty-desc');
    const emptyAction = document.getElementById('forces-empty-action');
    const statusSub = document.getElementById('kpi-status-sub');

    try {
      // 0. Trust verdict, started first: its panel is at the top of the page and the server builds it
      // from its own reads (forces, solver log, mesh, surface), so it needs nothing from the requests
      // below. It is heavy, so it is refreshed every third poll (and on the first).
      if (!this._trustPollCount) this._trustPollCount = 0;
      const trustRequest = this._trustPollCount % 3 === 0 ? (async () => {
        try {
          const res = await this.fetchWithTimeout(`/api/telemetry/trust?case_name=${encodeURIComponent(caseName)}`);
          if (!res.ok) throw new Error(`Trust check request failed (HTTP ${res.status})`);
          const trustData = await res.json();
          if (isStale()) return;
          if (trustData.verdict === 'unavailable') { // nothing was read: no verdict, ask again next poll
            this._trustPollCount = 0;
            if (this._trustShownFor !== caseName) this.resetTrust(trustData.message);
            return;
          }
          this._trustShownFor = caseName;
          this.renderTrust(trustData);
        } catch (err) {
          console.error('Trust telemetry poll failed:', err);
          if (!isStale()) this.resetTrust('Trust check unavailable');
        }
      })() : null;
      this._trustPollCount += 1;

      // 1. Fetch Forces / Coefficients / Components
      try {
        const refQuery = this.telemetryRefQuery();
        const balQuery = this.telemetryBalanceQuery();
        const res = await this.fetchWithTimeout(`/api/telemetry/forces?case_name=${encodeURIComponent(caseName)}${refQuery}${balQuery}`);
        if (!res.ok) throw new Error(`Forces request failed (HTTP ${res.status})`);
        const data = await res.json();
        if (isStale()) return;
        const remote = data.remote_status || {};
        if (remote.transient && !remote.held && !data.has_data) {
          this.showClusterNotice(remote, caseName);
          if (trustRequest) await trustRequest;
          return; // the other panels need the same read
        }
        this._telemetryShownFor = caseName;
        this.clearTelemetryError();
        this.renderRunSummary(data.run_summary);

        this.ensureTelemetry3D(caseName, data.stl_files);
        this.ensureTelemetry2D(caseName, data.stl_files);

        if (data.has_data) {
          if (forcesOverlay) forcesOverlay.style.display = 'none';

          const dragAxisLabel = data.drag_axis || '-z';
          const dfAxisLabel = data.downforce_axis || '-y';
          this.setValText('kpi-downforce-title', `Downforce (${dfAxisLabel})`);
          this.setValText('kpi-drag-title', `Drag (${dragAxisLabel})`);
          this.setValText('kpi-ld-title', `Aero efficiency (${dfAxisLabel} / ${dragAxisLabel})`);
          this.setValText('chart-force-axes', `Downforce: ${dfAxisLabel} | Drag: ${dragAxisLabel}`);

          this.setKpiVal('kpi-downforce', data.downforce_avg, 'N');
          this.setValText('kpi-downforce-variation', `±${data.downforce_pct}% variation`);
          this.setKpiVal('kpi-drag', data.drag_avg, 'N');
          this.setValText('kpi-drag-variation', `±${data.drag_pct}% variation`);
          const trend = data.trend || {};
          this.setValText('kpi-drag-trend', this.formatTrend(trend.drag));
          this.setValText('kpi-downforce-trend', this.formatTrend(trend.downforce));
          this.setValText('kpi-ld', data.ld_ratio);
          this.setValText('kpi-iter', data.latest_iteration);
          const runState = this.runStatusDisplay(data);
          if (statusSub) statusSub.textContent = `Status: ${runState.status}`;
          if (pill) {
            pill.className = `convergence-status-pill ${runState.pillClass}`;
            pill.querySelector('.pill-text').textContent = runState.pill;
          }

          this.renderCoefficientKpis(data);
          this.renderTelemetryAnalysis(data);

          if (this.charts) {
            if (data.series) {
              this.charts.updateForces(data.series, data.drag_axis, data.downforce_axis, {
                downforceAvg: data.downforce_avg,
                dragAvg: data.drag_avg,
                threshold: data.monitor_threshold || 0.5,
              });
            }
            const coeffAvailable = !!(data.coefficients && data.coefficients.available);
            if (coeffOverlay) coeffOverlay.style.display = coeffAvailable ? 'none' : 'flex';
            if (coeffAvailable && data.coefficients.series) {
              this.charts.updateCoefficients(data.coefficients.series);
            } else {
              this.charts.updateCoefficients({ iterations: [] });
            }
            const compAvailable = !!(data.components && data.components.available);
            if (componentsOverlay) componentsOverlay.style.display = compAvailable ? 'none' : 'flex';
            if (compAvailable) {
              this.charts.updateComponents(
                data.components.force ? (data.components.force.average || data.components.force.latest) : null,
                data.components.moment ? (data.components.moment.average || data.components.moment.latest) : null,
              );
            } else {
              this.charts.updateComponents(null, null);
            }
            // Per-iteration pressure/viscous histories (force and moment).
            const historyOverlay = document.getElementById('component-history-empty-overlay');
            const historyAvailable = !!(
              (data.components && data.components.force && data.components.force.series)
              || (data.components && data.components.moment && data.components.moment.series)
            );
            if (historyOverlay) historyOverlay.style.display = historyAvailable ? 'none' : 'flex';
            this.charts.updateComponentHistory(
              data.components ? data.components.force : null,
              data.components ? data.components.moment : null,
            );
          }
        } else {
          // No forces data yet (case generated or meshed but simpleFoam not executed)
          if (this.charts) {
            this.charts.clear();
          }

          this.setValText('kpi-downforce-title', 'Downforce (-Fy)');
          this.setValText('kpi-drag-title', 'Drag (-Fz)');
          this.setValText('kpi-ld-title', 'Aero efficiency (-Fy / -Fz)');
          this.setValText('chart-force-axes', 'Downforce: -y | Drag: -z');

          this.setKpiVal('kpi-downforce', '--', 'N');
          this.setValText('kpi-downforce-variation', '±--% variation');
          this.setKpiVal('kpi-drag', '--', 'N');
          this.setValText('kpi-drag-variation', '±--% variation');
          this.setValText('kpi-drag-trend', '');
          this.setValText('kpi-downforce-trend', '');
          this.setValText('kpi-ld', '--');
          this.setValText('kpi-iter', '0');
          this.resetTelemetryKpis(data);
          if (statusSub) statusSub.textContent = `Status: ${data.stage || 'Ready'}`;

          const stage = data.stage || 'Generated';
          if (pill) {
            pill.className = 'convergence-status-pill standby';
            pill.querySelector('.pill-text').textContent = stage.toUpperCase();
          }

          // A remote read that matched nothing is not a normal empty run: show why.
          if (remote.ok === false && remote.reason && !remote.transient) {
            this.showTelemetryError(`Cluster fetch failed: ${remote.reason}`);
          } else {
            this.clearTelemetryError();
          }

          if (forcesOverlay) forcesOverlay.style.display = 'flex';
          if (residualsOverlay) residualsOverlay.style.display = 'flex';
          if (coeffOverlay) coeffOverlay.style.display = 'flex';
          if (componentsOverlay) componentsOverlay.style.display = 'flex';
          if (emptyDesc) {
            emptyDesc.textContent = `Case is in '${stage}' state. Run the OpenFOAM solver to stream live forces and residuals.`;
          }
          if (emptyAction) {
            emptyAction.innerHTML = `<code>${this.escapeHtml(data.run_command || `./Allrun.parallel  # In cases/${caseName}`)}</code>`;
          }
        }

        this.updateTelemetry3D(data);
        this.updateTelemetry2D(data);
        if (remote.transient) this.showClusterNotice(remote, caseName);
      } catch (err) {
        console.error('Forces telemetry poll failed:', err);
        if (!isStale()) this.showTelemetryError(err.message);
      }

      // 2. Fetch Residuals
      try {
        const res = await this.fetchWithTimeout(`/api/telemetry/residuals?case_name=${encodeURIComponent(caseName)}`);
        if (!res.ok) throw new Error(`Residuals request failed (HTTP ${res.status})`);
        const resData = await res.json();
        if (isStale()) return;
        if (resData.has_data && this.charts) {
          if (residualsOverlay) residualsOverlay.style.display = 'none';
          this.charts.updateResiduals(resData.iterations, resData.residuals);
        } else {
          if (residualsOverlay) residualsOverlay.style.display = 'flex';
          if (this.charts && this.charts.residualsChart) {
            this.charts.residualsChart.data.labels = [];
            this.charts.residualsChart.data.datasets.forEach(ds => { ds.data = []; });
            this.charts.residualsChart.update('none');
          }
        }
      } catch (err) {
        console.error('Residuals telemetry poll failed:', err);
        if (!isStale()) this.showTelemetryError(err.message);
      }

      // 3. Fetch Solver Health
      try {
        const res = await this.fetchWithTimeout(`/api/telemetry/solver?case_name=${encodeURIComponent(caseName)}`);
        if (!res.ok) throw new Error(`Solver health request failed (HTTP ${res.status})`);
        const solverData = await res.json();
        if (isStale()) return;
        if (solverData.has_data) {
          if (solverOverlay) solverOverlay.style.display = 'none';
          this.renderSolverHealth(solverData);
          if (this.charts) {
            this.charts.updateSolverHealth(solverData.series);
          }
        } else {
          if (solverOverlay) solverOverlay.style.display = 'flex';
          this.resetSolverHealth();
        }
      } catch (err) {
        console.error('Solver health telemetry poll failed:', err);
        if (!isStale()) this.showTelemetryError(err.message);
      }

      // 4. Fetch Mesh Quality (checkMesh + boundary-layer coverage)
      try {
        const res = await this.fetchWithTimeout(`/api/telemetry/mesh?case_name=${encodeURIComponent(caseName)}`);
        if (!res.ok) throw new Error(`Mesh quality request failed (HTTP ${res.status})`);
        const meshData = await res.json();
        if (isStale()) return;
        if (meshData.has_data) {
          this.renderMeshQuality(meshData);
        } else {
          this.resetMeshQuality(meshData && meshData.message);
        }
      } catch (err) {
        console.error('Mesh quality telemetry poll failed:', err);
        if (!isStale()) this.showTelemetryError(err.message);
      }

      // 5. Fetch Surface Integrity (surfaceCheck)
      try {
        const res = await this.fetchWithTimeout(`/api/telemetry/surface?case_name=${encodeURIComponent(caseName)}`);
        if (!res.ok) throw new Error(`Surface integrity request failed (HTTP ${res.status})`);
        const surfaceData = await res.json();
        if (isStale()) return;
        if (surfaceData.has_data) {
          this.renderSurfaceQuality(surfaceData);
        } else {
          this.resetSurfaceQuality(surfaceData && surfaceData.message);
        }
      } catch (err) {
        console.error('Surface integrity telemetry poll failed:', err);
        if (!isStale()) this.showTelemetryError(err.message);
      }

      // 6. The trust verdict started in step 0; the poll is not done until it has landed.
      if (trustRequest) await trustRequest;

      // 7. Tail log (guarded against case switches)
      await this.fetchLogTail(caseName, reqId);
    } finally {
      clearTimeout(this._telemetryInFlightTimer);
      if (reqId === this.telemetryRequestId) this.telemetryInFlight = false;
    }
  }

  // Fetch with an AbortController timeout, so a hung request cannot block the
  // telemetry poll forever.
  async fetchWithTimeout(url, timeoutMs = 15000, options = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      return await fetch(url, { ...options, signal: controller.signal });
    } finally {
      clearTimeout(timer);
    }
  }

  formatDuration(seconds) {
    if (seconds === null || seconds === undefined || !isFinite(seconds)) return '--';
    const total = Math.max(0, Math.round(seconds));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    if (hours > 0) return `${hours}h ${minutes}m`;
    if (minutes > 0) return `${minutes}m ${secs}s`;
    return `${secs}s`;
  }

  // Status line and header pill from the server's run_status (the rule of
  // evaluate_case): converged / diverged / completed (endTime reached without
  // converging) / incomplete (still running). Falls back to the converged flag.
  runStatusDisplay(data) {
    const iter = data.latest_iteration;
    const threshold = data.monitor_threshold || 0.5;
    const status = data.run_status || (data.converged ? 'converged' : 'incomplete');
    switch (status) {
      case 'converged':
        return { status: 'Converged', pill: `Converged (±${threshold}%)`, pillClass: 'converged' };
      case 'diverged':
        return { status: 'Diverged', pill: `Diverged (iteration ${iter})`, pillClass: 'error' };
      case 'completed':
        return {
          status: 'Finished — not converged',
          pill: `Finished, not converged (iteration ${iter})`,
          pillClass: 'stopped',
        };
      default:
        return { status: 'Solving', pill: `Solving (iteration ${iter})`, pillClass: 'running' };
    }
  }

  // "trend −1.19 %/1000 it · spread ±0.03 %" under a force KPI, from force_trend().
  formatTrend(info) {
    if (!info) return '';
    if (!info.available) return info.note ? `Trend: ${info.note}` : '';
    const drift = Number(info.drift_pct);
    const sign = drift > 0 ? '+' : (drift < 0 ? '−' : '');
    const word = info.level === 'warn' ? 'drifting ' : (info.direction === 'steady' ? 'steady ' : '');
    return `${word}${sign}${Math.abs(drift).toFixed(2)}%/${info.span} it · spread ±${Number(info.spread_pct).toFixed(2)}%`;
  }

  // Turbulence clipping ("bounding k/omega") summary from parse_bounding().
  formatBounding(info) {
    if (!info || !info.available) return '--';
    if (info.persistent) {
      return `${info.recent_iterations_with_bounding}/${info.recent_window} recent it`;
    }
    if (info.last_iteration !== null && info.last_iteration !== undefined) {
      return `start-up only (≤ ${info.last_iteration})`;
    }
    return info.partial ? `none since ${info.log_first_iteration}` : 'none';
  }

  resetTrust(message) {
    const badge = document.getElementById('trust-verdict');
    if (badge) {
      badge.className = 'badge badge-subtle';
      badge.textContent = '--';
    }
    const list = document.getElementById('trust-checks');
    if (list) {
      list.innerHTML = `<li class="trust-check text-muted">${this.escapeHtml(message || 'No run selected')}</li>`;
    }
  }

  renderRunSummary(summary) {
    const strip = document.getElementById('telemetry-run-strip');
    const recipeEl = document.getElementById('run-summary-recipe');
    const timingEl = document.getElementById('run-summary-timing');
    if (!strip || !recipeEl || !timingEl) return;

    if (!summary || !summary.available) {
      strip.style.display = 'none';
      recipeEl.innerHTML = '';
      timingEl.innerHTML = '';
      return;
    }

    const chip = (label, value) => (
      `<span class="run-summary-item"><span class="run-summary-key">${this.escapeHtml(label)}</span>`
      + `<span class="run-summary-val">${this.escapeHtml(String(value))}</span></span>`
    );

    const recipeItems = [];
    if (summary.fidelity) recipeItems.push(chip('Preset', summary.fidelity));
    if (summary.n_procs) recipeItems.push(chip('Cores', summary.n_procs));
    if (summary.turbulence_model) recipeItems.push(chip('Model', summary.turbulence_model));
    const domainBits = [];
    if (summary.blockage_pct !== null && summary.blockage_pct !== undefined) {
      domainBits.push(`${Number(summary.blockage_pct).toFixed(2).replace(/\.?0+$/, '')}%`);
    }
    if (summary.grading) domainBits.push(summary.grading);
    if (domainBits.length) recipeItems.push(chip('Domain', domainBits.join(' · ')));
    if (summary.base_cell_m !== null && summary.base_cell_m !== undefined) {
      const mm = Number(summary.base_cell_m) * 1000;
      recipeItems.push(chip('Base cell', mm >= 10 ? `${mm.toFixed(0)} mm` : `${mm.toFixed(1)} mm`));
    }
    if (summary.y_plus_target !== null && summary.y_plus_target !== undefined) {
      recipeItems.push(chip('Target y+', summary.y_plus_target));
    }
    if (summary.ground_mode) recipeItems.push(chip('Ground', summary.ground_mode));
    if (summary.div_u) recipeItems.push(chip('div(U)', summary.div_u));

    const timing = summary.timing || {};
    const timingItems = [];
    if (timing.mesh_seconds !== null && timing.mesh_seconds !== undefined) {
      timingItems.push(chip('Mesh', this.formatDuration(timing.mesh_seconds)));
    }
    if (timing.solver_seconds !== null && timing.solver_seconds !== undefined) {
      timingItems.push(chip('Solve', this.formatDuration(timing.solver_seconds)));
    }
    if (timing.core_hours !== null && timing.core_hours !== undefined) {
      timingItems.push(chip('Cost', `${Number(timing.core_hours).toFixed(2)} core-h`));
    }

    if (!recipeItems.length && !timingItems.length) {
      strip.style.display = 'none';
      return;
    }
    recipeEl.innerHTML = recipeItems.join('');
    timingEl.innerHTML = timingItems.join('');
    strip.style.display = 'flex';
  }

  buildLayerHistogramBar(histogram, targetLayers) {
    if (!histogram || typeof histogram !== 'object') return '';
    let total = 0;
    let zero = 0;
    let full = 0;
    const keys = Object.keys(histogram).map((k) => Number(k)).filter((k) => isFinite(k));
    if (!keys.length) return '';
    const fullThreshold = (targetLayers !== null && targetLayers !== undefined && isFinite(Number(targetLayers)) && Number(targetLayers) > 0)
      ? Number(targetLayers)
      : Math.max(...keys);
    keys.forEach((layers) => {
      const count = Number(histogram[String(layers)] ?? histogram[layers] ?? 0);
      if (!isFinite(count) || count <= 0) return;
      total += count;
      if (layers <= 0) zero += count;
      else if (layers >= fullThreshold) full += count;
    });
    if (total <= 0) return '';
    const partial = Math.max(0, total - zero - full);
    const fullPct = Math.round((full / total) * 100);
    const partialPct = Math.round((partial / total) * 100);
    const zeroPct = Math.max(0, 100 - fullPct - partialPct);
    const title = `Full (≥${fullThreshold}): ${fullPct}% · Partial: ${partialPct}% · None (0): ${zeroPct}%`;
    return `<span class="layer-hist-bar" title="${this.escapeHtml(title)}">`
      + `<span class="layer-hist-full" style="width:${fullPct}%"></span>`
      + `<span class="layer-hist-partial" style="width:${partialPct}%"></span>`
      + '</span>';
  }

  renderTrust(data) {
    const verdicts = {
      usable: ['Usable', 'mesh-quality-badge-ok'],
      usable_with_warnings: ['Usable, with warnings', 'mesh-quality-badge-warn'],
      running: ['Running, no blocker yet', ''],
      not_usable: ['Not usable', 'mesh-quality-badge-bad'],
    };
    const [label, cls] = verdicts[data && data.verdict] || ['--', ''];
    const badge = document.getElementById('trust-verdict');
    if (badge) {
      badge.className = `badge badge-subtle ${cls}`.trim();
      badge.textContent = label;
    }
    const list = document.getElementById('trust-checks');
    if (!list) return;
    const checks = (data && Array.isArray(data.checks)) ? data.checks : [];
    if (!checks.length) {
      list.innerHTML = '<li class="trust-check text-muted">No checks available</li>';
      return;
    }
    const stateLabel = { ok: 'OK', info: 'INFO', warn: 'WARN', fail: 'FAIL', na: 'N/A' };
    list.innerHTML = checks.map((check) => {
      const state = Object.prototype.hasOwnProperty.call(stateLabel, check.state) ? check.state : 'na';
      return `<li class="trust-check"><span class="trust-check-state trust-state-${state}">${stateLabel[state]}</span>`
        + `<span class="trust-check-name">${this.escapeHtml(check.name || '')}</span>`
        + `<span class="trust-check-detail">${this.escapeHtml(check.detail || '')}</span></li>`;
    }).join('');
  }

  renderSolverHealth(data) {
    this.setValText(
      'solver-iter-rate',
      (data.iterations_per_second !== null && data.iterations_per_second !== undefined && isFinite(data.iterations_per_second))
        ? `${data.iterations_per_second.toFixed(3)} it/s`
        : '--',
    );
    this.setValText('solver-elapsed', this.formatDuration(data.elapsed_seconds));
    this.setValText('solver-eta', data.eta_seconds === null ? '--' : this.formatDuration(data.eta_seconds));
    const continuity = data.latest_continuity_global;
    this.setValText(
      'solver-continuity',
      continuity === null || continuity === undefined ? '--' : Number(continuity).toExponential(2),
    );
    this.setValText('solver-clipping', this.formatBounding(data.bounding));
    const hasContinuity = continuity !== null && continuity !== undefined && isFinite(Number(continuity));
    const badge = document.getElementById('solver-health-badge');
    if (badge) {
      let health = 'No continuity data';
      if (hasContinuity) {
        const globalContinuity = Math.abs(Number(continuity));
        if (globalContinuity < 1e-4) health = 'Healthy';
        else if (globalContinuity < 1e-2) health = 'Fair';
        else health = 'High continuity error';
      }
      const linear = data.latest_linear_iters;
      badge.textContent = linear !== undefined && linear !== null ? `${health} · ${linear} lin iters` : health;
    }

    // Per-equation diagnostics from solverInfo.dat: final residual, linear
    // iterations, solver name and convergence flag for each equation.
    const tbody = document.getElementById('solver-equations-tbody');
    if (tbody) {
      const equations = data.equations || {};
      const names = Object.keys(equations);
      if (!names.length) {
        tbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted">No per-equation data</td></tr>';
      } else {
        const num = (value) => (
          value === null || value === undefined || !isFinite(Number(value)) ? null : Number(value)
        );
        tbody.innerHTML = names.map((name) => {
          const info = equations[name] || {};
          const final = num(info.final);
          const iters = num(info.iters);
          const converged = info.converged === true;
          const status = converged ? 'OK' : 'CAUTION';
          const cls = converged ? 'mesh-metric-pass' : 'mesh-metric-usable';
          return `<tr><td>${this.escapeHtml(name)}</td>`
            + `<td class="monospace">${final === null ? '--' : final.toExponential(2)}</td>`
            + `<td class="monospace">${iters === null ? '--' : iters}</td>`
            + `<td class="monospace text-muted">${this.escapeHtml(info.solver || '--')}</td>`
            + `<td class="${cls}">${status}</td></tr>`;
        }).join('');
      }
    }
  }

  resetSolverHealth() {
    ['solver-iter-rate', 'solver-elapsed', 'solver-eta', 'solver-continuity', 'solver-clipping'].forEach((id) => {
      this.setValText(id, '--');
    });
    this.setValText('solver-health-badge', '--');
    const tbody = document.getElementById('solver-equations-tbody');
    if (tbody) {
      tbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted">No per-equation data</td></tr>';
    }
    if (this.charts && this.charts.solverHealthChart) {
      this.charts.solverHealthChart.data.labels = [];
      this.charts.solverHealthChart.data.datasets.forEach((ds) => { ds.data = []; });
      this.charts.solverHealthChart.update('none');
    }
  }

  renderSurfaceQuality(data) {
    const stats = data.stats || {};
    const num = (value) => (
      value === null || value === undefined || !isFinite(Number(value)) ? null : Number(value)
    );

    const triangles = num(stats.triangles);
    this.setValText('surface-triangles', triangles === null ? '--' : triangles.toLocaleString());

    const closed = data.closed;
    let surfaceState = '--';
    if (closed === true) surfaceState = 'closed';
    else if (closed === false) surfaceState = data.has_symmetry ? 'open (symmetry)' : 'open';
    this.setValText('surface-closed', surfaceState);

    const illegal = num(stats.illegal_triangles);
    this.setValText('surface-illegal', illegal === null ? '--' : illegal.toLocaleString());
    this.setValText(
      'surface-self',
      stats.self_intersection_checked ? (stats.self_intersecting ? 'yes' : 'no') : '--',
    );

    const parts = num(stats.unconnected_parts);
    this.setValText('surface-parts', parts === null ? '--' : parts.toLocaleString());

    const issues = Array.isArray(data.issues) ? data.issues : [];
    const warnings = Array.isArray(data.warnings) ? data.warnings : [];
    const verdict = data.verdict || (data.ok ? 'good' : 'bad');
    const verdictLabel = data.verdict_label || '--';
    const badge = document.getElementById('surface-quality-badge');
    if (badge) {
      const badgeClass = {
        good: 'mesh-quality-badge-ok',
        concern: 'mesh-quality-badge-warn',
        bad: 'mesh-quality-badge-bad',
        unknown: '',
      }[verdict] || '';
      badge.className = `badge badge-subtle ${badgeClass}`.trim();
      const count = issues.length + warnings.length;
      const suffix = count ? ` · ${count} concern${count === 1 ? '' : 's'}` : '';
      badge.textContent = verdictLabel === '--' ? '--' : `${verdictLabel}${suffix}`;
    }

    const regionTbody = document.getElementById('surface-region-tbody');
    if (regionTbody) {
      const regions = stats.regions || {};
      const names = Object.keys(regions).sort();
      if (!names.length) {
        regionTbody.innerHTML = '<tr><td colspan="2" class="text-center text-muted">No region data</td></tr>';
      } else {
        regionTbody.innerHTML = names.map((name) => (
          `<tr><td>${this.escapeHtml(name)}</td>`
          + `<td class="monospace">${Number(regions[name]).toLocaleString()}</td></tr>`
        )).join('');
      }
    }

    this.setValText('surface-quality-note', data.note || '');

    // Quantitative stats the verdict does not quote: mesh size, triangle
    // quality and the edge-length range (all from the surfaceCheck log).
    const statBits = [];
    const vertices = num(stats.vertices);
    if (vertices !== null) statBits.push(`vertices ${vertices.toLocaleString()}`);
    const qMin = num(stats.min_quality);
    const qMax = num(stats.max_quality);
    if (qMin !== null && qMax !== null) {
      statBits.push(`triangle quality ${qMin.toFixed(3)}–${qMax.toFixed(3)}`);
    }
    const eMin = num(stats.min_edge);
    const eMax = num(stats.max_edge);
    if (eMin !== null && eMax !== null) {
      statBits.push(`edges ${(eMin * 1000).toFixed(2)}–${(eMax * 1000).toFixed(1)} mm`);
    }
    this.setValText('surface-stats-note', statBits.join('  ·  '));
  }

  resetSurfaceQuality(message) {
    ['surface-triangles', 'surface-closed', 'surface-illegal', 'surface-self', 'surface-parts']
      .forEach((id) => { this.setValText(id, '--'); });
    this.setValText('surface-stats-note', '');
    const badge = document.getElementById('surface-quality-badge');
    if (badge) {
      badge.className = 'badge badge-subtle';
      badge.textContent = '--';
    }
    const regionTbody = document.getElementById('surface-region-tbody');
    if (regionTbody) {
      regionTbody.innerHTML = '<tr><td colspan="2" class="text-center text-muted">No region data</td></tr>';
    }
    this.setValText('surface-quality-note', message || 'No surface report yet.');
  }

  renderMeshQuality(data) {
    const stats = data.stats || {};
    const num = (value) => (
      value === null || value === undefined || !isFinite(Number(value)) ? null : Number(value)
    );
    const fmt = (value, digits = 4, fallback = '--') => {
      const v = num(value);
      return v === null ? fallback : v.toFixed(digits);
    };
    const cellCount = num(stats.cells);

    this.setValText('mesh-cells', cellCount === null ? '--' : cellCount.toLocaleString());
    const nonOrthoMax = fmt(stats.max_non_ortho, 2);
    const nonOrthoAvg = num(stats.avg_non_ortho);
    this.setValText(
      'mesh-nonortho',
      nonOrthoMax === '--' ? '--'
        : (nonOrthoAvg === null ? nonOrthoMax : `${nonOrthoMax} / ${nonOrthoAvg.toFixed(2)}`),
    );
    this.setValText('mesh-skewness', fmt(stats.max_skewness, 3));
    this.setValText('mesh-aspect', fmt(stats.max_aspect_ratio, 2));

    const issues = Array.isArray(data.issues) ? data.issues : [];
    const yPlusMissed = Array.isArray((data.y_plus || {}).missed) ? data.y_plus.missed : [];
    const concernCount = issues.length + yPlusMissed.length;
    const verdict = data.verdict || (data.ok ? 'good' : 'bad');
    const verdictLabel = data.verdict_label || '--';
    const badge = document.getElementById('mesh-quality-badge');
    if (badge) {
      const badgeClass = {
        good: 'mesh-quality-badge-ok',
        usable: 'mesh-quality-badge-warn',
        marginal: 'mesh-quality-badge-warn',
        bad: 'mesh-quality-badge-bad',
        unknown: '',
      }[verdict] || '';
      badge.className = `badge badge-subtle ${badgeClass}`.trim();
      const count = concernCount ? ` · ${concernCount} concern${concernCount === 1 ? '' : 's'}` : '';
      badge.textContent = verdictLabel === '--' ? '--' : `${verdictLabel}${count}`;
    }

    // checkMesh metrics: value / limit / pass-fail.
    const metricsTbody = document.getElementById('mesh-metrics-tbody');
    if (metricsTbody) {
      const metrics = Array.isArray(data.metrics) ? data.metrics : [];
      if (!metrics.length) {
        metricsTbody.innerHTML = '<tr><td colspan="4" class="text-center text-muted">No metrics</td></tr>';
      } else {
        metricsTbody.innerHTML = metrics.map((m) => {
          const value = num(m.value);
          const digits = m.integer ? 0 : 4;
          const shown = value === null ? '--' : value.toLocaleString(undefined, {
            minimumFractionDigits: digits,
            maximumFractionDigits: digits,
          });
          const level = m.level || (m.pass ? 'good' : 'marginal');
          const cls = {
            good: 'mesh-metric-pass',
            usable: 'mesh-metric-usable',
            marginal: 'mesh-metric-fail',
          }[level] || 'mesh-metric-pass';
          const status = { good: 'OK', usable: 'CAUTION', marginal: 'FAIL' }[level] || 'OK';
          return `<tr><td>${this.escapeHtml(m.label || m.key || '')}</td>`
            + `<td class="monospace">${shown}</td>`
            + `<td class="monospace text-muted">${this.escapeHtml(m.limit_text || '')}</td>`
            + `<td class="${cls}">${status}</td></tr>`;
        }).join('');
      }
    }

    // Boundary layers: achieved / target + coverage + realised y+.
    const yPlus = data.y_plus || {};
    const yPlusPatches = yPlus.patches || {};
    const firstLayerPatches = (data.first_layer && data.first_layer.patches) || {};
    const layerTbody = document.getElementById('mesh-layer-tbody');
    if (layerTbody) {
      const layers = data.layers || {};
      const patches = Object.keys(layers).sort();
      if (!patches.length) {
        layerTbody.innerHTML = '<tr><td colspan="7" class="text-center text-muted">No layer data</td></tr>';
      } else {
        const target = (data.target_layers !== null && data.target_layers !== undefined)
          ? `/${data.target_layers}` : '';
        layerTbody.innerHTML = patches.map((patch) => {
          const info = layers[patch] || {};
          const achieved = num(info.layers);
          const coverage = num(info.coverage);
          const thickness = num(info.thickness_fraction);
          const thicknessM = num(info.overall_thickness);
          const yp = yPlusPatches[patch] || {};
          const ypAvg = num(yp.average);
          let ypText = '--';
          let ypCls = 'monospace';
          if (ypAvg !== null) {
            const tgt = num(yPlus.target);
            ypText = tgt === null ? ypAvg.toFixed(1) : `${ypAvg.toFixed(1)} / ${tgt}`;
            if (yp.ok === false) ypCls += ' mesh-metric-fail';
          }
          let thCls = 'monospace';
          if (thickness !== null && thickness < 0.7) thCls += ' mesh-metric-usable';
          const thText = thickness === null
            ? '--'
            : `${Math.round(thickness * 100)}%${thicknessM === null ? '' : ` (${(thicknessM * 1000).toFixed(1)}mm)`}`;
          // First-layer coverage: faces with >= 1 prism layer (nSurfaceLayers), plus
          // an inline monochrome distribution bar (full target / partial / zero layers).
          const firstInfo = firstLayerPatches[patch] || {};
          const firstCov = num(firstInfo.coverage);
          let firstCellHtml = '--';
          let firstCls = 'monospace';
          if (firstCov !== null) {
            const pctText = `${Math.round(firstCov * 100)}%`;
            if (firstCov < 0.5) firstCls += ' mesh-metric-fail';
            else if (firstCov < 0.9) firstCls += ' mesh-metric-usable';
            const barHtml = this.buildLayerHistogramBar(firstInfo.histogram, data.target_layers);
            firstCellHtml = barHtml
              ? `<span class="layer-cov-cell"><span>${pctText}</span>${barHtml}</span>`
              : pctText;
          }
          const ypMin = num(yp.min);
          const ypMax = num(yp.max);
          const ypRange = (ypMin !== null && ypMax !== null)
            ? `${ypMin.toFixed(1)} – ${ypMax.toFixed(1)}` : '--';
          return `<tr><td>${this.escapeHtml(patch)}</td>`
            + `<td class="monospace">${achieved === null ? '--' : achieved}${target}</td>`
            + `<td class="monospace">${coverage === null ? '--' : `${Math.round(coverage * 100)}%`}</td>`
            + `<td class="${firstCls}">${firstCellHtml}</td>`
            + `<td class="${thCls}">${thText}</td>`
            + `<td class="${ypCls}">${ypText}</td>`
            + `<td class="monospace">${ypRange}</td></tr>`;
        }).join('');
      }
    }
    // Spatial field diagnostics: location of the max y+.
    const fieldParts = [];
    const fmm = data.field_min_max || {};
    const yPlusFmm = fmm.yPlus || fmm.yplus || fmm.YPlus;
    if (yPlusFmm && num(yPlusFmm.max) !== null) {
      const loc = Array.isArray(yPlusFmm.location)
        ? ` at (${yPlusFmm.location.map((v) => Number(v).toFixed(2)).join(', ')})`
        : '';
      fieldParts.push(`max y+ ${num(yPlusFmm.max).toFixed(1)}${loc}`);
    }
    const yPlusNote = yPlus.available && yPlus.note ? `Near-wall y+: ${yPlus.note}` : '';
    // First-layer coverage from snappy's nSurfaceLayers field: how many wetted
    // faces carry a prism layer at all (the y+ tail driver).
    const firstLayer = data.first_layer || {};
    const firstBody = firstLayer.body || {};
    const firstCoverage = num(firstBody.coverage);
    let firstNote = '';
    if (firstLayer.available && firstCoverage !== null) {
      const histogram = firstBody.histogram || {};
      const faces = Number(firstBody.faces || 0) || 1;
      const hist = Object.keys(histogram)
        .map((key) => [Number(key), histogram[key]])
        .filter(([, count]) => count > 0)
        .sort((a, b) => a[0] - b[0])
        .map(([layers, count]) => `${layers}:${Math.round((count / faces) * 100)}%`)
        .join(' ');
      firstNote = `First layer: ${Math.round(firstCoverage * 100)}% of `
        + `${Number(firstBody.faces || 0).toLocaleString()} wetted faces carry a prism layer`
        + (hist ? ` (hist ${hist})` : '');
    } else if (firstLayer.remote_bytes && firstLayer.note) {
      // Cluster case whose layer fields were too large to fetch live: say why.
      firstNote = `First layer: ${firstLayer.note}`;
    }
    const layeringInfo = data.layering || {};
    let layeringNote = '';
    if (layeringInfo.available && layeringInfo.illegal_faces !== null && layeringInfo.illegal_faces !== undefined) {
      const ill = Number(layeringInfo.illegal_faces);
      layeringNote = ill > 0
        ? `Layering pass: ${ill} illegal face${ill === 1 ? '' : 's'} remaining`
        : 'Layering pass: 0 illegal faces';
    }
    const fieldNote = fieldParts.length ? `Field diagnostics: ${fieldParts.join(' | ')}` : '';
    this.setValText(
      'mesh-quality-note-yplus',
      [yPlusNote, firstNote, layeringNote, fieldNote].filter(Boolean).join('  |  '),
    );

    // Boundary patches: closure status.
    const patchTbody = document.getElementById('mesh-patch-tbody');
    if (patchTbody) {
      const patches = data.patches || {};
      const names = Object.keys(patches).sort();
      if (!names.length) {
        patchTbody.innerHTML = '<tr><td colspan="3" class="text-center text-muted">No patch data</td></tr>';
      } else {
        patchTbody.innerHTML = names.map((name) => {
          const info = patches[name] || {};
          const faces = num(info.faces);
          const closure = info.closure || (info.closed ? 'closed' : 'non-closed');
          const cls = info.closed ? 'mesh-metric-pass' : 'text-muted';
          return `<tr><td>${this.escapeHtml(name)}</td>`
            + `<td class="monospace">${faces === null ? '--' : faces.toLocaleString()}</td>`
            + `<td class="${cls}">${this.escapeHtml(closure)}</td></tr>`;
        }).join('');
      }
    }

    // Cell types: count + share.
    const cellTypeTbody = document.getElementById('mesh-celltype-tbody');
    if (cellTypeTbody) {
      const types = data.cell_types || {};
      const names = Object.keys(types).filter((n) => num(types[n]?.count) > 0).sort(
        (a, b) => num(types[b].count) - num(types[a].count),
      );
      if (!names.length) {
        cellTypeTbody.innerHTML = '<tr><td colspan="3" class="text-center text-muted">No cell-type data</td></tr>';
      } else {
        cellTypeTbody.innerHTML = names.map((name) => {
          const info = types[name] || {};
          const count = num(info.count);
          const fraction = num(info.fraction);
          return `<tr><td>${this.escapeHtml(name)}</td>`
            + `<td class="monospace">${count === null ? '--' : count.toLocaleString()}</td>`
            + `<td class="monospace">${fraction === null ? '--' : `${(fraction * 100).toFixed(1)}%`}</td></tr>`;
        }).join('');
      }
    }

    // Failed-check detail (the *** reasons behind a Bad verdict).
    const failures = Array.isArray(data.failures) ? data.failures : [];
    let noteText = data.note || '';
    if (failures.length) noteText += ` — failed checks: ${failures.join('; ')}`;
    this.setValText('mesh-quality-note', noteText);
  }

  resetMeshQuality(message) {
    ['mesh-cells', 'mesh-nonortho', 'mesh-skewness', 'mesh-aspect'].forEach((id) => {
      this.setValText(id, '--');
    });
    const badge = document.getElementById('mesh-quality-badge');
    if (badge) {
      badge.className = 'badge badge-subtle';
      badge.textContent = '--';
    }
    const empties = {
      'mesh-metrics-tbody': [4, 'No metrics'],
      'mesh-layer-tbody': [7, 'No layer data'],
      'mesh-patch-tbody': [3, 'No patch data'],
      'mesh-celltype-tbody': [3, 'No cell-type data'],
    };
    Object.entries(empties).forEach(([id, [cols, text]]) => {
      const el = document.getElementById(id);
      if (el) el.innerHTML = `<tr><td colspan="${cols}" class="text-center text-muted">${text}</td></tr>`;
    });
    this.setValText('mesh-quality-note-yplus', '');
    this.setValText('mesh-quality-note', message || 'No mesh report yet.');
  }

  resetGridStudy(message) {
    // Clear the Grid Independence panel so a previously studied base's verdict
    // does not linger after the monitored case changes.
    const tbody = document.getElementById('grid-tbody');
    if (tbody) {
      tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted">Run a study to compare mesh levels.</td></tr>';
    }
    const verdictEl = document.getElementById('grid-verdict');
    if (verdictEl) {
      verdictEl.textContent = message || '';
      verdictEl.className = 'field-hint';
    }
    const richEl = document.getElementById('grid-richardson');
    if (richEl) {
      richEl.textContent = '';
      richEl.className = 'field-hint';
    }
    const pinnedEl = document.getElementById('grid-pinned-note');
    if (pinnedEl) {
      pinnedEl.textContent = '';
      pinnedEl.className = 'field-hint';
    }
    const badge = document.getElementById('grid-mode-badge');
    if (badge) {
      badge.textContent = '--';
      badge.style.display = 'none';
    }
    const metricEl = document.getElementById('grid-metric-badges');
    if (metricEl) metricEl.innerHTML = '';
    const head = document.getElementById('grid-level-head');
    if (head) head.textContent = 'Cells / length';
  }

  renderCoefficientKpis(data) {
    const summary = (data.coefficients && data.coefficients.summary) || {};
    const fmt = (value, digits = 4) => (value === null || value === undefined) ? '--' : Number(value).toFixed(digits);
    const describe = (stats, fallback) => {
      if (!stats || stats.avg === null || stats.avg === undefined) return fallback;
      return `avg ${fmt(stats.avg)} · ±${stats.pct}%`;
    };
    const cd = summary.Cd;
    const cl = summary.Cl;
    this.setValText('kpi-cd', cd ? fmt(cd.current) : '--');
    this.setValText('kpi-cd-sub', describe(cd, 'Cd window avg --'));
    this.setValText('kpi-cl', cl ? fmt(cl.current) : '--');
    this.setValText('kpi-cl-sub', describe(cl, 'Cl window avg --'));
  }

  resetTelemetryKpis(data) {
    this.setValText('kpi-cd', '--');
    this.setValText('kpi-cd-sub', 'Cd window avg --');
    this.setValText('kpi-cl', '--');
    this.setValText('kpi-cl-sub', 'Cl window avg --');

    const coeffTbody = document.getElementById('coeff-summary-tbody');
    if (coeffTbody) {
      coeffTbody.innerHTML = '<tr><td colspan="4" class="text-center text-muted">No coefficient data</td></tr>';
    }
    const compTbody = document.getElementById('component-breakdown-tbody');
    if (compTbody) {
      compTbody.innerHTML = '<tr><td colspan="4" class="text-center text-muted">No component data</td></tr>';
    }
    const perPartReset = document.getElementById('per-part-tbody');
    if (perPartReset) {
      perPartReset.innerHTML = '<tr><td colspan="7" class="text-center text-muted">No per-part data</td></tr>';
    }
    this.renderRunSummary(data && data.run_summary ? data.run_summary : null);
    this.setValText('coeff-source-badge', 'Source: --');
    this.setValText('ref-source-badge', 'Normalization: --');
    this.renderReferencePlaceholders((data && data.reference) || {});

    const refEl = document.getElementById('reference-conditions');
    const ref = (data && data.reference) || {};
    if (refEl) {
      refEl.textContent = `ρ ${ref.rho ?? '--'} kg/m³ · U ${ref.velocity ?? '--'} m/s · Aref ${ref.Aref ?? '--'} m²`;
    }
  }

  renderTelemetryAnalysis(data) {
    const summary = (data.coefficients && data.coefficients.summary) || {};
    const coeffRows = [
      ['Cd', 'Drag'],
      ['Cl', 'Lift'],
      ['Cs', 'Side force'],
      ['CmPitch', 'Pitch moment'],
      ['CmRoll', 'Roll moment'],
      ['CmYaw', 'Yaw moment'],
    ];
    const coeffTbody = document.getElementById('coeff-summary-tbody');
    if (coeffTbody) {
      const rows = coeffRows.filter(([key]) => summary[key]).map(([key, label]) => {
        const stats = summary[key];
        const fmt = (value) => (value === null || value === undefined) ? '--' : Number(value).toFixed(4);
        return `<tr><td>${label} <span class="text-muted small">(${key})</span></td>` +
          `<td class="monospace">${fmt(stats.current)}</td>` +
          `<td class="monospace">${fmt(stats.avg)}</td>` +
          `<td class="monospace">${stats.pct === null || stats.pct === undefined ? '--' : '±' + stats.pct + '%'}</td></tr>`;
      });
      coeffTbody.innerHTML = rows.length
        ? rows.join('')
        : '<tr><td colspan="4" class="text-center text-muted">No coefficient data</td></tr>';
    }

    const sourceBadge = document.getElementById('coeff-source-badge');
    const source = data.coefficients && data.coefficients.source;
    const sourceText = source === 'forceCoeffs'
      ? 'Source: solver forceCoeffs'
      : (source === 'recomputed'
        ? 'Source: recomputed from reference values'
        : (source === 'computed' ? 'Source: computed from reference refs' : 'Source: --'));
    if (sourceBadge) sourceBadge.textContent = sourceText;
    this.setValText('ref-source-badge', source === 'recomputed'
      ? 'Normalization: post-run overrides'
      : 'Normalization: solver forceCoeffs');

    const force = (data.components && data.components.force) || {};
    const moment = (data.components && data.components.moment) || {};
    const compTbody = document.getElementById('component-breakdown-tbody');
    if (compTbody) {
      const buildRows = (latest, labels, unit) => {
        if (!latest || !Array.isArray(latest.total)) return '';
        return ['x', 'y', 'z'].map((axis, index) => {
          const cell = (arr) => (Array.isArray(arr) && arr[index] !== undefined && arr[index] !== null)
            ? Number(arr[index]).toFixed(3)
            : '--';
          return `<tr><td>${labels[axis]} <span class="text-muted small">[${unit}]</span></td>` +
            `<td class="monospace">${cell(latest.total)}</td>` +
            `<td class="monospace">${cell(latest.pressure)}</td>` +
            `<td class="monospace">${cell(latest.viscous)}</td></tr>`;
        }).join('');
      };
      const html = buildRows(force.average || force.latest, { x: 'Fx', y: 'Fy', z: 'Fz' }, 'N') +
        buildRows(moment.average || moment.latest, { x: 'Mx', y: 'My', z: 'Mz' }, 'N·m');
      compTbody.innerHTML = html || '<tr><td colspan="4" class="text-center text-muted">No component data</td></tr>';
    }

    // Drag/downforce build-up per component (forces_<part> objects).
    const perPartTbody = document.getElementById('per-part-tbody');
    if (perPartTbody) {
      const perPart = data.per_part || {};
      const parts = Object.keys(perPart).sort();
      if (!parts.length) {
        perPartTbody.innerHTML = '<tr><td colspan="7" class="text-center text-muted">No per-part data</td></tr>';
      } else {
        const fmt = (value, digits = 2) => (value === null || value === undefined || !isFinite(Number(value)))
          ? '--' : Number(value).toFixed(digits);
        const fmtPct = (value) => (value === null || value === undefined || !isFinite(Number(value)))
          ? '--' : `${Number(value).toFixed(1)}%`;
        perPartTbody.innerHTML = parts.map((name) => {
          const p = perPart[name] || {};
          const pvDrag = (p.drag_pressure !== null && p.drag_pressure !== undefined
            && p.drag_viscous !== null && p.drag_viscous !== undefined)
            ? `${fmt(p.drag_pressure, 2)} / ${fmt(p.drag_viscous, 2)}`
            : '--';
          return `<tr><td>${this.escapeHtml(name)}</td>`
            + `<td class="monospace">${fmt(p.drag)}</td>`
            + `<td class="monospace text-muted">${fmtPct(p.drag_share_pct)}</td>`
            + `<td class="monospace text-muted">${pvDrag}</td>`
            + `<td class="monospace">${fmt(p.downforce)}</td>`
            + `<td class="monospace text-muted">${fmtPct(p.downforce_share_pct)}</td>`
            + `<td class="monospace">${fmt(p.ld)}</td></tr>`;
        }).join('');
      }
    }

    const refEl = document.getElementById('reference-conditions');
    const ref = data.reference || {};
    if (refEl) {
      refEl.textContent = `ρ ${ref.rho ?? '--'} kg/m³ · U ${ref.velocity ?? '--'} m/s · Aref ${ref.Aref ?? '--'} m² · q ${ref.dynamic_pressure ?? '--'} Pa`;
    }
    this.renderReferencePlaceholders(ref);
  }

  async runGridStudy() {
    const tbody = document.getElementById('grid-tbody');
    const verdictEl = document.getElementById('grid-verdict');
    const pinnedEl = document.getElementById('grid-pinned-note');
    const modeBadge = document.getElementById('grid-mode-badge');
    const levelHead = document.getElementById('grid-level-head');
    const input = document.getElementById('grid-base-input');
    if (!tbody) return;

    const setMode = (label) => {
      if (!modeBadge) return;
      modeBadge.textContent = label || '--';
      modeBadge.style.display = label ? '' : 'none';
    };
    const setPinned = (text, ok = true) => {
      if (!pinnedEl) return;
      pinnedEl.textContent = text || '';
      pinnedEl.className = `field-hint ${ok ? '' : 'mesh-metric-fail'}`.trim();
    };

    // Default the base name to the selected case, stripped of a fidelity or
    // refinement-study suffix (the ladder is named <base>_cpl<N>).
    let base = (input && input.value.trim()) || (document.getElementById('telemetry-case-select') || {}).value || '';
    base = base.replace(/_(fast|standard|fine)$/i, '').replace(/_cpl\d+$/i, '');
    if (!base) {
      if (verdictEl) verdictEl.textContent = 'Enter a case base name (e.g. wing).';
      return;
    }
    if (input && !input.value.trim()) input.value = base;
    tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted">Running…</td></tr>';
    setMode('');
    setPinned('');

    let data;
    try {
      const res = await this.fetchWithTimeout(`/api/telemetry/grid?base=${encodeURIComponent(base)}`, 20000);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      data = await res.json();
    } catch (err) {
      tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted">Study failed.</td></tr>';
      if (verdictEl) verdictEl.textContent = `Grid study failed: ${err.message}`;
      if (levelHead) levelHead.textContent = 'Cells / length';
      return;
    }

    // A refinement study finds <base>_cpl<N> cases; otherwise it is a fidelity
    // comparison over <base>_fast/_standard/_fine.
    const refinement = data.mode === 'refinement';
    setMode(refinement ? 'Refinement ladder' : 'Fidelity presets');

    // The mesh-resolution axis is cells per length. A refinement level encodes
    // it in its name (cpl20 -> 20); a fidelity preset carries it in the
    // schema-defaults table (e.g. fast 28, standard 30, fine 37.5). The level name is
    // kept as a muted suffix so each row stays identifiable.
    const cellsPerLength = (level) => {
      const match = /^cpl(\d+(?:\.\d+)?)$/i.exec(level);
      if (match) return Number(match[1]);
      const preset = this.fidelityPresets && this.fidelityPresets[level];
      const cpl = preset && preset.mesh ? preset.mesh.cells_per_length : null;
      return typeof cpl === 'number' ? cpl : null;
    };
    const levelCell = (level) => {
      const name = this.escapeHtml(level);
      const cpl = cellsPerLength(level);
      return cpl === null
        ? name
        : `<span class="monospace">${cpl}</span> <span class="text-muted small">${name}</span>`;
    };
    if (levelHead) levelHead.textContent = 'Cells / length';

    const fmt = (v, d = 5) => (v === null || v === undefined) ? '--' : Number(v).toFixed(d);
    // Per-level trailing-window variation shown as a muted suffix on Cd/Cl.
    const windowPct = (v) => (v === null || v === undefined) ? '' : ` <span class="text-muted small">±${v}%</span>`;
    const stepDeltas = data.step_deltas || {};
    const entries = Object.entries(data.per_fidelity || {});
    const availableCount = entries.filter(([, info]) => info && info.available).length;
    const rows = entries.map(([level, info]) => {
      if (!info || !info.available) {
        return `<tr><td>${levelCell(level)}</td>`
          + `<td colspan="7" class="text-muted">${this.escapeHtml((info && info.note) || 'awaiting solver output')}</td></tr>`;
      }
      const delta = stepDeltas[level] || {};
      const blockCells = info.cells ? Number(info.cells).toLocaleString() : '--';
      const meshCells = info.mesh_cells ? Number(info.mesh_cells).toLocaleString() : '--';
      return `<tr><td>${levelCell(level)}</td>`
        + `<td class="monospace">${fmt(info.cd)}${windowPct(info.cd_pct)}</td>`
        + `<td class="monospace">${fmt(delta.cd_pct, 2)}</td>`
        + `<td class="monospace">${fmt(info.cl)}${windowPct(info.cl_pct)}</td>`
        + `<td class="monospace">${fmt(delta.cl_pct, 2)}</td>`
        + `<td class="monospace">${fmt(info.ld, 3)}</td>`
        + `<td class="monospace">${blockCells}</td>`
        + `<td class="monospace">${meshCells}</td></tr>`;
    });
    tbody.innerHTML = rows.length
      ? rows.join('')
      : '<tr><td colspan="8" class="text-center text-muted">No levels found for this base.</td></tr>';

    if (verdictEl) {
      let text = `Verdict: ${data.verdict || '--'}`;
      if (data.deltas) {
        // The delta is always between the two finest levels (previous -> fine),
        // i.e. std->fine for a fidelity trio or the last two rungs of a ladder.
        text += ` — fine vs previous Cd ${data.deltas.cd_std_fine_pct}%, Cl ${data.deltas.cl_std_fine_pct}%`;
        if (data.deltas.ld_std_fine_pct !== undefined) text += `, L/D ${data.deltas.ld_std_fine_pct}%`;
      }
      // With per-metric detail the explanation is shown as badges below; the note
      // is only needed for the early-exit messages (insufficient data, etc.).
      if (data.note && !data.per_metric) text += ` — ${data.note}`;
      // Partial study: make it explicit that the answer is waiting on the rest.
      if (data.verdict === 'insufficient-data' && availableCount > 0 && availableCount < 3) {
        text += ` — ${availableCount}/3 levels have solver output; re-run once the rest finish.`;
      }
      verdictEl.textContent = text;
      const verdictClass = data.converged ? 'mesh-metric-pass'
        : (data.verdict === 'not-converged' ? 'mesh-metric-fail' : 'mesh-metric-usable');
      verdictEl.className = `field-hint ${verdictClass}`;
    }

    // Per-metric verdict badges so a passing Cd cannot hide a failing Cl.
    const metricEl = document.getElementById('grid-metric-badges');
    if (metricEl) {
      const perMetric = data.per_metric || {};
      const badgeCls = {
        independent: 'mesh-quality-badge-ok',
        marginal: 'mesh-quality-badge-warn',
        'not-converged': 'mesh-quality-badge-bad',
      };
      metricEl.innerHTML = [['cd', 'Cd'], ['cl', 'Cl']]
        .filter(([key]) => perMetric[key])
        .map(([key, label]) => {
          const m = perMetric[key];
          const detail = (m.gci_pct !== null && m.gci_pct !== undefined)
            ? `GCI ±${m.gci_pct}%` : `step ${m.step_pct}%`;
          const warn = m.monotonic === false ? ' · non-monotone' : '';
          return `<span class="badge badge-subtle ${badgeCls[m.verdict] || ''}">`
            + `${this.escapeHtml(label)}: ${this.escapeHtml(m.verdict)} · ${this.escapeHtml(detail)}${warn}</span>`;
        }).join('');
    }

    // Richardson extrapolation + Roache GCI: the converged value and its band.
    const richEl = document.getElementById('grid-richardson');
    if (richEl) {
      const parts = [];
      const rich = data.richardson;
      if (rich) {
        if (rich.cd_extrapolated !== null && rich.cd_extrapolated !== undefined) parts.push(`CD∞ ${rich.cd_extrapolated}`);
        if (rich.cl_extrapolated !== null && rich.cl_extrapolated !== undefined) parts.push(`CL∞ ${rich.cl_extrapolated}`);
        parts.push(`p ${rich.p}`);
        if (data.refinement_ratio !== undefined) parts.push(`r ${data.refinement_ratio}`);
        const gci = data.gci;
        if (gci && gci.cd_pct !== null && gci.cd_pct !== undefined) parts.push(`GCI(Cd) ±${gci.cd_pct}%`);
        if (gci && gci.cl_pct !== null && gci.cl_pct !== undefined) parts.push(`GCI(Cl) ±${gci.cl_pct}%`);
      }
      let hasWarning = false;
      if (data.monotonic && data.monotonic.cd === false) { parts.push('Cd not monotone'); hasWarning = true; }
      if (data.monotonic && data.monotonic.cl === false) { parts.push('Cl not monotone'); hasWarning = true; }
      if (data.refinement_uniform === false) { parts.push('non-uniform ladder (r approximate)'); hasWarning = true; }
      richEl.textContent = parts.length ? `Richardson: ${parts.join(' · ')}` : '';
      richEl.className = `field-hint ${hasWarning ? 'mesh-metric-usable' : ''}`.trim();
    }

    // Refinement studies pin the near-wall/solver settings; if they differ the
    // Richardson estimate is not strictly valid, so say so.
    if (refinement && data.pinned_consistent === false) {
      setPinned('Near-wall/solver settings differ between levels — Richardson p is not strictly valid.', false);
    } else if (refinement) {
      setPinned('Near-wall/solver settings are pinned and consistent across the ladder.', true);
    }
  }

  renderReferencePlaceholders(ref) {
    const cofr = Array.isArray(ref.CofR) ? ref.CofR : [0, 0, 0];
    const fields = {
      'ref-aref': ref.Aref,
      'ref-lref': ref.lRef,
      'ref-rho': ref.rho,
      'ref-velocity': ref.velocity,
      'ref-cofr-x': cofr[0],
      'ref-cofr-y': cofr[1],
      'ref-cofr-z': cofr[2],
    };
    Object.entries(fields).forEach(([id, value]) => {
      const el = document.getElementById(id);
      if (el && value !== undefined && value !== null) {
        el.placeholder = String(value);
      }
    });
    const summary = document.getElementById('ref-effective-summary');
    if (summary) {
      summary.textContent = `Effective: ρ ${ref.rho ?? '--'} · V ${ref.velocity ?? '--'} · Aref ${ref.Aref ?? '--'} · lRef ${ref.lRef ?? '--'}`;
    }
  }

  telemetryRefQuery() {
    const overrides = this.telemetryRefOverrides || {};
    const params = new URLSearchParams(overrides);
    const query = params.toString();
    return query ? `&${query}` : '';
  }

  telemetryBalanceQuery() {
    const overrides = this.balanceOverrides || {};
    const params = new URLSearchParams();
    if (overrides.wheelbase !== undefined && String(overrides.wheelbase).trim() !== '') {
      params.set('wheelbase', String(overrides.wheelbase).trim());
    }
    if (overrides.front_pct !== undefined && String(overrides.front_pct).trim() !== '') {
      params.set('front_pct', String(overrides.front_pct).trim());
    }
    const query = params.toString();
    return query ? `&${query}` : '';
  }

  clearBalanceOverrides() {
    this.balanceOverrides = {};
    this.setVal('ab-wheelbase', '');
    this.setVal('ab-front-pct', '');
    this.setValText('ab-result', 'Set wheelbase and front weight % to compute aero balance');
  }

  renderAeroBalance(data) {
    const balance = (data && data.balance) || {};
    const vehicle = (data && data.vehicle) || {};
    const wbEl = document.getElementById('ab-wheelbase');
    const fpEl = document.getElementById('ab-front-pct');
    if (wbEl && !wbEl.value && vehicle.wheelbase !== null && vehicle.wheelbase !== undefined) {
      wbEl.placeholder = String(vehicle.wheelbase);
    }
    if (fpEl && !fpEl.value && vehicle.front_weight_pct !== null && vehicle.front_weight_pct !== undefined) {
      fpEl.placeholder = String(vehicle.front_weight_pct);
    }
    const result = document.getElementById('ab-result');
    if (!result) return;
    if (balance.available) {
      let text =
        `CoP ${balance.cop_pct_wheelbase}% WB (${balance.cop_behind_front_axle} m behind front axle) · `
        + `Front ${balance.front_pct}% (static ${balance.static_front_pct}%) · `
        + `F_front ${balance.front_load} N / F_rear ${balance.rear_load} N`;
      if (balance.inside_wheelbase === false) {
        text += '  — Warning: CoP outside wheelbase; set CofR to the CoG';
      }
      result.textContent = text;
    } else {
      result.textContent = 'Set wheelbase and front weight % to compute aero balance';
    }
  }

  applyTelemetryRefs() {
    const read = (id) => (this.getVal(id) || '').trim();
    const overrides = {};
    const aref = read('ref-aref');
    const lref = read('ref-lref');
    const rho = read('ref-rho');
    const velocity = read('ref-velocity');
    if (aref !== '') overrides.aref = aref;
    if (lref !== '') overrides.lref = lref;
    if (rho !== '') overrides.rho = rho;
    if (velocity !== '') overrides.velocity = velocity;
    const cx = read('ref-cofr-x');
    const cy = read('ref-cofr-y');
    const cz = read('ref-cofr-z');
    if (cx !== '' || cy !== '' || cz !== '') {
      overrides.cofr = [cx || '0', cy || '0', cz || '0'].join(',');
    }
    this.telemetryRefOverrides = overrides;
    this.pollTelemetry();
    const count = Object.keys(overrides).length;
    this.showToast(count ? 'Reference values applied — recomputing coefficients' : 'No overrides entered; using case config', count ? 'success' : 'info');
  }

  resetTelemetryRefs() {
    ['ref-aref', 'ref-lref', 'ref-rho', 'ref-velocity', 'ref-cofr-x', 'ref-cofr-y', 'ref-cofr-z'].forEach((id) => {
      this.setVal(id, '');
    });
    this.telemetryRefOverrides = {};
    this.pollTelemetry();
    this.showToast('Reference overrides cleared', 'info');
  }

  exportTelemetry() {
    const select = document.getElementById('telemetry-case-select');
    const caseName = select ? select.value : '';
    if (!caseName) {
      this.showToast('Select a case to export telemetry', 'info');
      return;
    }
    window.location.href = `/api/telemetry/export?format=csv&case_name=${encodeURIComponent(caseName)}`;
    this.showToast('Exporting telemetry CSV...', 'success');
  }

  async fetchLogTail(expectedCase = null, reqId = null) {
    const select = document.getElementById('telemetry-case-select');
    const logType = document.getElementById('select-log-type')?.value || 'simpleFoam';
    const caseName = select ? select.value : '';
    if (!caseName) return;
    if (expectedCase && caseName !== expectedCase) return;

    try {
      const res = await this.fetchWithTimeout(`/api/telemetry/logs?case_name=${encodeURIComponent(caseName)}&log_type=${logType}&lines=60`);
      const data = await res.json();
      // Drop responses that belong to a case the user has already left.
      if (reqId !== null && reqId !== this.telemetryRequestId) return;
      if (select && select.value !== caseName) return;

      const consoleBox = document.getElementById('console-output');
      const autoscroll = document.getElementById('chk-console-autoscroll')?.checked;

      if (consoleBox) {
        consoleBox.textContent = data.content || `Log file (${logType}) is currently empty.`;
        if (autoscroll) {
          consoleBox.scrollTop = consoleBox.scrollHeight;
        }
      }

      const logStatus = document.getElementById('console-log-status');
      if (logStatus) {
        logStatus.textContent = `File: ${data.log_file} • Size: ${data.size_bytes} bytes`;
      }
    } catch {}
  }

  // -------------------------------------------------------------
  // Cases Archive
  // -------------------------------------------------------------
  bindCasesArchiveEvents() {
    document.getElementById('btn-refresh-cases')?.addEventListener('click', () => this.loadCasesArchive());

    const searchInput = document.getElementById('archive-search-input');
    searchInput?.addEventListener('input', (e) => {
      this.archiveSearchTerm = (e.target.value || '').toLowerCase().trim();
      this.renderCasesArchiveTable();
    });

    const filterPills = document.querySelectorAll('.archive-filter-group .filter-pill');
    filterPills.forEach((pill) => {
      pill.addEventListener('click', () => {
        filterPills.forEach((p) => p.classList.remove('active'));
        pill.classList.add('active');
        this.currentArchiveFilter = pill.dataset.filter || 'all';
        this.renderCasesArchiveTable();
      });
    });
  }

  async loadCasesArchive() {
    const tbody = document.getElementById('archive-tbody');
    const select = document.getElementById('telemetry-case-select');
    if (!tbody) return;

    try {
      const res = await fetch('/api/cases');
      const cases = await res.json();
      this.archiveCases = Array.isArray(cases) ? cases : [];

      // Update Summary Stat Cards
      const total = this.archiveCases.length;
      const converged = this.archiveCases.filter(c => {
        const s = (c.status || '').toLowerCase();
        return c.converged || s === 'converged' || s === 'completed';
      }).length;
      const solving = this.archiveCases.filter(c => {
        const s = (c.status || '').toLowerCase();
        return ['solving', 'meshing', 'queued', 'completing'].includes(s);
      }).length;
      const ready = this.archiveCases.filter(c => {
        const s = (c.status || '').toLowerCase();
        return ['generated', 'meshed', 'ready'].includes(s);
      }).length;

      this.setValText('stat-total-cases', total);
      this.setValText('stat-converged-cases', converged);
      this.setValText('stat-solving-cases', solving);
      this.setValText('stat-ready-cases', ready);

      // Populate Telemetry Case dropdown if cases exist
      if (select) {
        const currentVal = select.value;
        const newSig = this.archiveCases.map(c => `${c.name}:${c.location}:${c.status}:${c.converged}`).join('|');
        if (select.dataset.caseSig !== newSig) {
          select.dataset.caseSig = newSig;
          select.innerHTML = '';
          if (this.archiveCases.length === 0) {
            const opt = document.createElement('option');
            opt.value = '';
            opt.textContent = '-- No cases generated yet --';
            select.appendChild(opt);
          } else {
            this.archiveCases.forEach((c) => {
              const opt = document.createElement('option');
              opt.value = c.name;
              const state = c.converged ? ', converged' : (c.status && c.status.toLowerCase() === 'solving') ? ', solving' : '';
              opt.textContent = `${c.name} (${c.location}${state})`;
              select.appendChild(opt);
            });
            if (currentVal && this.archiveCases.some(c => c.name === currentVal)) {
              select.value = currentVal;
            } else {
              select.value = this.archiveCases[0].name;
            }
          }
          // If the selection changed implicitly (e.g. the old case disappeared),
          // drop any displayed telemetry so it cannot be mistaken for the new case.
          if (select.value !== currentVal) {
            this.beginTelemetryCaseSwitch(select.value);
          }
        }
      }

      this.renderCasesArchiveTable();
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="7" class="text-center text-muted">Failed to load cases: ${this.escapeHtml(err.message)}</td></tr>`;
    }
  }

  renderCasesArchiveTable() {
    const tbody = document.getElementById('archive-tbody');
    const countBadge = document.getElementById('archive-count-badge');
    if (!tbody) return;

    let filtered = this.archiveCases;

    // 1. Status Filter
    if (this.currentArchiveFilter && this.currentArchiveFilter !== 'all') {
      const f = this.currentArchiveFilter.toLowerCase();
      filtered = filtered.filter(c => {
        const s = (c.status || '').toLowerCase();
        if (f === 'converged') return c.converged || s === 'converged';
        if (f === 'completed') return s === 'completed';
        if (f === 'solving') return ['solving', 'meshing', 'queued', 'completing'].includes(s);
        if (f === 'failed') return s === 'failed' || s === 'diverged';
        if (f === 'generated') return ['generated', 'meshed', 'ready'].includes(s);
        return s === f;
      });
    }

    // 2. Search Filter
    if (this.archiveSearchTerm) {
      const term = this.archiveSearchTerm;
      filtered = filtered.filter(c => {
        return (c.name && c.name.toLowerCase().includes(term)) ||
               (c.location && c.location.toLowerCase().includes(term)) ||
               (c.fidelity && c.fidelity.toLowerCase().includes(term)) ||
               (c.stl_name && c.stl_name.toLowerCase().includes(term)) ||
               (c.status && c.status.toLowerCase().includes(term));
      });
    }

    if (countBadge) {
      countBadge.textContent = `${filtered.length} of ${this.archiveCases.length} cases`;
    }

    if (filtered.length === 0) {
      const hasAny = this.archiveCases.length > 0;
      const title = hasAny ? 'No matching simulation cases' : 'No simulation cases yet';
      const hint = hasAny
        ? 'Try clearing your search or switching the status filter.'
        : 'Generate a case or submit a job from Case setup to see it archived here.';
      tbody.innerHTML =
        `<tr class="archive-empty-row"><td colspan="7" class="archive-empty-cell">` +
        `<div class="archive-empty-title">${title}</div>` +
        `<div class="archive-empty-hint">${hint}</div>` +
        `</td></tr>`;
      return;
    }

    tbody.innerHTML = '';
    filtered.forEach((c) => {
      const tr = document.createElement('tr');

      // Status Badge
      const statusLower = (c.status || '').toLowerCase();
      let badgeClass = 'status-ready';
      if (c.converged || statusLower === 'converged') {
        badgeClass = 'status-converged';
      } else if (statusLower === 'solving') {
        badgeClass = 'status-solving';
      } else if (statusLower === 'completed') {
        badgeClass = 'status-completed';
      } else if (statusLower === 'meshing' || statusLower === 'meshed') {
        badgeClass = 'status-meshed';
      } else if (statusLower === 'queued') {
        badgeClass = 'status-queued';
      } else if (statusLower === 'completing') {
        badgeClass = 'status-completing';
      } else if (statusLower === 'failed' || statusLower === 'diverged') {
        badgeClass = 'status-failed';
      }
      const statusBadge = `<span class="status-badge ${badgeClass}">${this.escapeHtml(c.status || 'Ready')}</span>`;

      // Flow conditions
      let velDisplay = '--';
      const velNum = typeof c.velocity === 'number' ? c.velocity : parseFloat(c.velocity);
      if (!isNaN(velNum)) {
        velDisplay = `${(velNum * 3.6).toFixed(1)} km/h (${velNum.toFixed(1)} m/s)`;
      } else if (c.velocity) {
        velDisplay = c.velocity;
      }
      const flowHtml = `
        <div class="flow-cell">
          <span class="flow-vel">${this.escapeHtml(velDisplay)}</span>
          <span class="flow-dir text-muted small">Dir: ${this.escapeHtml(c.direction || '-z')}</span>
        </div>
      `;

      // Aero Results (Fy, Fz, L/D)
      let aeroHtml = '<span class="text-muted small">--</span>';
      if (c.downforce !== null && c.downforce !== undefined && c.drag !== null && c.drag !== undefined) {
        aeroHtml = `
          <div class="aero-results-pills">
            <span class="aero-pill downforce" title="Force along the case's downforce axis; negative is lift">Downforce: <strong>${c.downforce} N</strong></span>
            <span class="aero-pill drag" title="Force along the case's drag axis">Drag: <strong>${c.drag} N</strong></span>
            <span class="aero-pill ld" title="Downforce / drag">L/D: <strong>${c.ld_ratio !== null ? c.ld_ratio : '--'}</strong></span>
          </div>
        `;
      }

      // Progress
      const progressHtml = c.latest_iter > 0
        ? `<span class="iter-count monospace"><strong>${Number(c.latest_iter)}</strong> iter</span>`
        : `<span class="text-muted small">0 iter</span>`;

      // Location & Date
      const hasLocal = (c.location || '').includes('Local');
      const hasCluster = (c.location || '').includes('Cluster');
      const isClusterOnly = c.location === 'Cluster';
      let locBadge;
      if (hasLocal && hasCluster) {
        locBadge = '<span class="badge badge-local">Local</span> <span class="badge badge-hpc">Cluster</span>';
      } else if (hasCluster) {
        locBadge = '<span class="badge badge-hpc">Cluster</span>';
      } else {
        locBadge = '<span class="badge badge-local">Local</span>';
      }
      const locDateHtml = `
        <div class="loc-date-cell">
          <div>${locBadge}</div>
          <div class="date-cell text-muted small">${this.escapeHtml(c.modified)}</div>
        </div>
      `;

      // Case name & setup chips
      const fidelityClass = String(c.fidelity || 'standard').toLowerCase().replace(/[^a-z0-9_-]/g, '');
      const setupChips = `
        <div class="case-spec-chips">
          <span class="spec-chip fidelity-${fidelityClass}">${this.escapeHtml(c.fidelity || 'standard')}</span>
          ${c.n_procs ? `<span class="spec-chip">${Number(c.n_procs)}p</span>` : ''}
          ${c.stl_name ? `<span class="spec-chip stl-chip-tag">${this.escapeHtml(c.stl_name)}</span>` : ''}
        </div>
      `;

      const isBusy = ['solving', 'meshing', 'queued', 'completing'].includes(statusLower);
      const deleteTitle = isBusy
        ? 'Stop the running SLURM job before deleting this case'
        : `Delete '${c.name}' from ${hasCluster && hasLocal ? 'your cluster workspace and local cases/' : hasCluster ? 'your cluster workspace' : 'local cases/'}`;

      tr.innerHTML = `
        <td>
          <div class="case-name-cell">
            <strong class="case-title">${this.escapeHtml(c.name)}</strong>
            ${setupChips}
          </div>
        </td>
        <td>${statusBadge}</td>
        <td>${flowHtml}</td>
        <td>${aeroHtml}</td>
        <td>${progressHtml}</td>
        <td>${locDateHtml}</td>
        <td>
          <div class="action-btn-group">
            <button class="btn btn-outline btn-xs btn-inspect-case" title="Open this case in Telemetry">Open in Telemetry</button>
            ${isClusterOnly ? `<button class="btn btn-outline btn-xs btn-download-case" title="Download case from cluster to local cases/">Download</button>` : ''}
            <button class="btn btn-ghost btn-xs btn-delete-case" title="${this.escapeHtml(deleteTitle)}"${isBusy ? ' disabled' : ''}>Delete</button>
          </div>
        </td>
      `;

      // Bind actions
      const inspectBtn = tr.querySelector('.btn-inspect-case');
      if (inspectBtn) {
        inspectBtn.dataset.name = c.name;
        inspectBtn.addEventListener('click', () => {
          this.addTelemetryCase(c.name);
          document.querySelector('.nav-tab[data-tab="telemetry-tab"]')?.click();
        });
      }
      const downloadBtn = tr.querySelector('.btn-download-case');
      if (downloadBtn) {
        downloadBtn.dataset.name = c.name;
        downloadBtn.addEventListener('click', () => this.downloadCase(c.name));
      }
      const deleteBtn = tr.querySelector('.btn-delete-case');
      if (deleteBtn && !isBusy) {
        deleteBtn.dataset.name = c.name;
        deleteBtn.addEventListener('click', () => this.deleteCase(c));
      }

      tbody.appendChild(tr);
    });
  }

  async deleteCase(caseEntry) {
    const caseName = typeof caseEntry === 'string' ? caseEntry : caseEntry?.name;
    if (!caseName) return;
    const loc = typeof caseEntry === 'object' ? (caseEntry.location || '') : '';
    const hasLocal = loc.includes('Local');
    const hasCluster = loc.includes('Cluster');
    const member = this.clusterMemberName ? ` (${this.clusterMemberName})` : '';
    const where = hasLocal && hasCluster
      ? `both your cluster workspace${member} and local cases/`
      : hasCluster
        ? `your cluster workspace${member}`
        : 'local cases/';

    const res = await this.showConfirmDialog({
      title: 'Delete case',
      warning: 'This permanently removes the case folder and cannot be undone.',
      severity: 'danger',
      message: `Delete "${caseName}" from ${where}?`,
      confirmText: 'Delete permanently',
      confirmClass: 'btn-danger-solid',
    });
    if (res.action === 'cancel') return;

    try {
      const res = await fetch(`/api/cases/${encodeURIComponent(caseName)}`, { method: 'DELETE' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `Could not delete '${caseName}'`);
      this.archiveCases = (this.archiveCases || []).filter((c) => c.name !== caseName);
      this.renderCasesArchiveTable();
      this.showToast(`Deleted case '${caseName}'`, 'info');
      this.loadCasesArchive();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  // -------------------------------------------------------------
  // Helpers
  // -------------------------------------------------------------
  escapeHtml(value) {
    // Escape untrusted values (filenames, case names, cluster job fields)
    // before interpolating them into innerHTML.
    if (value === null || value === undefined) return '';
    return String(value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  getVal(id) {
    const el = document.getElementById(id);
    return el ? el.value : '';
  }

  setVal(id, val) {
    const el = document.getElementById(id);
    if (el) el.value = val;
  }

  setSelectValue(id, value) {
    // Populate a <select> without silently dropping values that are not among
    // its predefined options (e.g. a custom n_procs or decomposition method).
    const el = document.getElementById(id);
    if (!el) return;
    const strVal = value === null || value === undefined ? '' : String(value);
    if (el.tagName === 'SELECT') {
      el.querySelectorAll('option[data-config-custom="1"]').forEach((o) => {
        if (o.value !== strVal) o.remove();
      });
      if (strVal !== '' && !Array.from(el.options).some((o) => o.value === strVal)) {
        const opt = document.createElement('option');
        opt.value = strVal;
        opt.textContent = `${strVal} (from config)`;
        opt.dataset.configCustom = '1';
        el.appendChild(opt);
      }
    }
    el.value = strVal;
  }

  setValText(id, text) {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
  }

  setKpiVal(id, val, unit = 'N') {
    const el = document.getElementById(id);
    if (!el) return;
    const displayVal = (val !== null && val !== undefined) ? val : '--';
    el.innerHTML = `${displayVal} <span class="kpi-unit">${unit}</span>`;
  }

  getCheck(id) {
    const el = document.getElementById(id);
    return el ? el.checked : false;
  }

  setCheck(id, checked) {
    const el = document.getElementById(id);
    if (el) el.checked = checked;
  }

  showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    const icon = type === 'success' ? '✓' : type === 'error' ? '✗' : 'ℹ';
    toast.innerHTML = `<span>${icon}</span> <span>${this.escapeHtml(message)}</span>`;

    container.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = '0';
      setTimeout(() => toast.remove(), 300);
    }, 4000);
  }

  /** Tear down polling, timers and both WebGL viewers. */
  destroy() {
    if (this._onVisibilityChange) {
      document.removeEventListener('visibilitychange', this._onVisibilityChange);
      this._onVisibilityChange = null;
    }
    if (this.pollInterval) {
      clearInterval(this.pollInterval);
      this.pollInterval = null;
    }
    if (this.downloadPollTimer) {
      clearInterval(this.downloadPollTimer);
      this.downloadPollTimer = null;
    }
    this._stopUpdatePoll();
    if (this.layerPreviewTimer) {
      clearTimeout(this.layerPreviewTimer);
      this.layerPreviewTimer = null;
    }
    if (this._onTelemetry2DResize) {
      window.removeEventListener('resize', this._onTelemetry2DResize);
      this._onTelemetry2DResize = null;
    }
    if (this._telemetry2dResizeTimer) {
      clearTimeout(this._telemetry2dResizeTimer);
      this._telemetry2dResizeTimer = null;
    }
    this.disposeTelemetryViewer();
    if (this._fieldTooltipTimer) {
      clearTimeout(this._fieldTooltipTimer);
      this._fieldTooltipTimer = null;
    }
    if (this._updateCheckTimer) {
      clearTimeout(this._updateCheckTimer);
      this._updateCheckTimer = null;
    }
    if (this._onFieldTooltipHide) {
      window.removeEventListener('scroll', this._onFieldTooltipHide, true);
      window.removeEventListener('keydown', this._onFieldTooltipKey);
      if (this._onFieldTooltipDocClick) {
        document.removeEventListener('click', this._onFieldTooltipDocClick);
      }
      this._onFieldTooltipHide = null;
      this._onFieldTooltipKey = null;
      this._onFieldTooltipDocClick = null;
      this._pinnedFieldHelpBtn = null;
    }
    if (this._fieldTooltipEl) {
      this._fieldTooltipEl.remove();
      this._fieldTooltipEl = null;
    }
    if (this.viewer) {
      this.viewer.dispose();
      this.viewer = null;
    }
  }

  /**
   * Tuck static `.field-hint` paragraphs inside `#case-config-form` into compact `?`
   * buttons next to their `<label>` and show them in a single fixed-position graphite
   * tooltip. Dynamic readouts (hints with an `id`, such as previews/warnings) stay
   * visible inline.
   */
  initFieldTooltips() {
    const form = document.getElementById('case-config-form');
    if (!form) return;

    let tip = document.getElementById('studio-tooltip');
    if (!tip) {
      tip = document.createElement('div');
      tip.id = 'studio-tooltip';
      tip.className = 'studio-tooltip';
      tip.setAttribute('role', 'tooltip');
      document.body.appendChild(tip);
    }
    this._fieldTooltipEl = tip;
    this._fieldTooltipTimer = null;

    const hideTip = (force = false) => {
      if (this._fieldTooltipTimer) {
        clearTimeout(this._fieldTooltipTimer);
        this._fieldTooltipTimer = null;
      }
      if (!force && this._pinnedFieldHelpBtn) return;
      if (this._pinnedFieldHelpBtn) {
        this._pinnedFieldHelpBtn.classList.remove('is-pinned');
        this._pinnedFieldHelpBtn.setAttribute('aria-expanded', 'false');
        this._pinnedFieldHelpBtn = null;
      }
      tip.classList.remove('is-visible', 'is-pinned');
    };

    const showTip = (btn, hintEl, immediate = false) => {
      const text = (hintEl.textContent || '').replace(/\s+/g, ' ').trim();
      if (!text) return;
      const render = () => {
        tip.textContent = text;
        tip.classList.add('is-visible');
        tip.classList.toggle('is-pinned', this._pinnedFieldHelpBtn === btn);
        const btnRect = btn.getBoundingClientRect();
        const tipRect = tip.getBoundingClientRect();
        const margin = 8;
        const gap = 7;
        let top = btnRect.top - tipRect.height - gap;
        if (top < margin) top = btnRect.bottom + gap;
        let left = btnRect.left + (btnRect.width / 2) - (tipRect.width / 2);
        const maxLeft = Math.max(margin, (window.innerWidth || 1200) - tipRect.width - margin);
        left = Math.min(maxLeft, Math.max(margin, left));
        tip.style.top = `${Math.round(top)}px`;
        tip.style.left = `${Math.round(left)}px`;
      };
      if (this._fieldTooltipTimer) {
        clearTimeout(this._fieldTooltipTimer);
        this._fieldTooltipTimer = null;
      }
      if (immediate) render();
      else this._fieldTooltipTimer = setTimeout(render, 120);
    };

    if (!this._onFieldTooltipHide) {
      this._onFieldTooltipHide = () => hideTip(true);
      this._onFieldTooltipKey = (e) => { if (e.key === 'Escape') hideTip(true); };
      this._onFieldTooltipDocClick = (e) => {
        if (!this._pinnedFieldHelpBtn) return;
        if (tip.contains(e.target) || this._pinnedFieldHelpBtn.contains(e.target)) return;
        hideTip(true);
      };
      window.addEventListener('scroll', this._onFieldTooltipHide, true);
      window.addEventListener('keydown', this._onFieldTooltipKey);
      document.addEventListener('click', this._onFieldTooltipDocClick);
    }

    form.querySelectorAll('.form-group').forEach((group) => {
      if (group.querySelector('.field-help-btn')) return;
      // Only convert direct-child static hints (no `id` = not a live readout/warning).
      const hint = Array.from(group.children).find(
        (el) => el.classList && el.classList.contains('field-hint') && !el.id,
      );
      if (!hint) return;
      const text = (hint.textContent || '').replace(/\s+/g, ' ').trim();
      if (!text) return;

      // Target the field's label (direct child or inside .field-label-row), skipping checkbox wrappers.
      let label = Array.from(group.children).find(
        (el) => el.tagName === 'LABEL' && !el.classList.contains('fidelity-card') && !el.querySelector('input'),
      );
      if (!label) {
        const row = Array.from(group.children).find((el) => el.classList && el.classList.contains('field-label-row'));
        if (row) label = row.querySelector('label');
      }
      if (!label) return;

      hint.classList.add('is-tooltip-source');
      label.classList.add('has-field-help');

      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'field-help-btn';
      btn.textContent = 'i';
      btn.setAttribute('aria-label', 'Field info');
      btn.setAttribute('aria-expanded', 'false');
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        if (this._pinnedFieldHelpBtn === btn) {
          hideTip(true);
        } else {
          if (this._pinnedFieldHelpBtn) {
            this._pinnedFieldHelpBtn.classList.remove('is-pinned');
            this._pinnedFieldHelpBtn.setAttribute('aria-expanded', 'false');
          }
          this._pinnedFieldHelpBtn = btn;
          btn.classList.add('is-pinned');
          btn.setAttribute('aria-expanded', 'true');
          showTip(btn, hint, true);
        }
      });
      btn.addEventListener('mouseenter', () => {
        if (!this._pinnedFieldHelpBtn) showTip(btn, hint, false);
      });
      btn.addEventListener('mouseleave', () => hideTip(false));
      btn.addEventListener('focus', () => {
        if (!this._pinnedFieldHelpBtn) showTip(btn, hint, true);
      });
      btn.addEventListener('blur', () => hideTip(false));
      label.appendChild(btn);
    });
  }
}

// Quiet period before a form edit refreshes the domain box / layer preview.
CFDApp.DOMAIN_BOX_DEBOUNCE_MS = 250;
// Blockage target (%) filled in when the "Auto + blockage target" domain option is picked.
CFDApp.DEFAULT_BLOCKAGE_PCT = '0.5';
// While a frontal area is measured in the background, ask for it again this often, up to this many times.
CFDApp.BLOCKAGE_RECHECK_MS = 1500;
CFDApp.BLOCKAGE_RECHECK_MAX = 120;
// Inputs of the refinement-box editor (Mesh overrides → Refinement boxes).
CFDApp.REFBOX_FIELDS = [
  'cfg-refbox-name', 'cfg-refbox-level',
  'cfg-refbox-min-x', 'cfg-refbox-min-y', 'cfg-refbox-min-z',
  'cfg-refbox-max-x', 'cfg-refbox-max-y', 'cfg-refbox-max-z',
];
// Quiet period before a window resize redraws the Telemetry 2D view.
CFDApp.RESIZE_DEBOUNCE_MS = 150;
// The Cluster & jobs resource picture (one SSH round trip) refreshes at most this often while the tab is open.
CFDApp.RESOURCES_REFRESH_MS = 30000;
CFDApp.formatGB = (mb) => (mb == null || !Number.isFinite(mb) ? '? GB' : `${Math.round(mb / 1024)} GB`);
// squeue's "(Reason)" in words, used until the resource picture brings the detailed one.
CFDApp.PENDING_REASONS = {
  Resources: 'Waiting for free cores or memory on an allowed node',
  Priority: 'Other jobs are ahead of it in the queue',
  QOSMaxCpuPerUserLimit: 'Your running jobs already use the QoS core limit',
  QOSMaxMemoryPerUser: 'Your running jobs already use the QoS memory limit',
  ReqNodeNotAvail: 'A node it needs is down, drained or reserved',
  Dependency: 'Waiting for another job to finish',
  JobHeldUser: 'Held by you',
  JobHeldAdmin: 'Held by an administrator',
};
CFDApp.pendingReasonText = (raw) => {
  const code = String(raw || '').replace(/^\(|\)$/g, '').trim();
  return CFDApp.PENDING_REASONS[code.split(',')[0]] || code;
};

// Instantiate on load
window.addEventListener('DOMContentLoaded', () => {
  window.app = new CFDApp();
});
