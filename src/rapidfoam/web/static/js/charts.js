/**
 * High-Precision Telemetry & Convergence Charts using Chart.js
 */

const CONVERGENCE_THRESHOLD_PCT = 0.5;
// Gridlines sit one step above the chart panel (--bg-surface #111214); the panel's own raised colour
// (#191a1d) left them almost invisible.
const GRID_COLOR = '#202226';

const convergenceBandPlugin = {
  id: 'convergenceBand',
  beforeDatasetsDraw(chart) {
    const opts = chart.options && chart.options.plugins && chart.options.plugins.convergenceBand;
    if (!opts || !opts.enabled || !Array.isArray(opts.bands)) return;
    const { ctx, chartArea } = chart;
    opts.bands.forEach((band) => {
      const scale = chart.scales[band.axisId];
      if (!scale || band.value === null || band.value === undefined) return;
      const half = Math.abs(band.value) * ((band.pct || CONVERGENCE_THRESHOLD_PCT) / 100);
      const yTop = scale.getPixelForValue(band.value + half);
      const yBottom = scale.getPixelForValue(band.value - half);
      const top = Math.max(chartArea.top, Math.min(yTop, yBottom));
      const bottom = Math.min(chartArea.bottom, Math.max(yTop, yBottom));
      if (bottom <= top) return;
      ctx.save();
      ctx.fillStyle = band.color || 'rgba(150, 153, 160, 0.08)';
      ctx.fillRect(chartArea.left, top, chartArea.right - chartArea.left, bottom - top);
      ctx.restore();
    });
  },
};

if (typeof Chart !== 'undefined') {
  Chart.register(convergenceBandPlugin);
  // Text that names no font (axis titles) would otherwise fall back to Helvetica/Arial.
  Chart.defaults.font.family = "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif";
}

class TelemetryCharts {
  constructor() {
    this.forcesChart = null;
    this.residualsChart = null;
    this.coefficientsChart = null;
    this.componentsChart = null;
    this.componentHistoryChart = null;
    this._componentHistorySpecs = [];
    this.solverHealthChart = null;
    this.initForcesChart();
    this.initResidualsChart();
    this.initCoefficientsChart();
    this.initComponentsChart();
    this.initComponentHistoryChart();
    this.initSolverHealthChart();
  }

  computeRollingAverage(values, windowSize = 35) {
    if (!values || values.length === 0) return [];
    const result = [];
    let sum = 0;
    for (let i = 0; i < values.length; i++) {
      sum += values[i];
      if (i >= windowSize) {
        sum -= values[i - windowSize];
        result.push(Number((sum / windowSize).toFixed(3)));
      } else {
        result.push(Number((sum / (i + 1)).toFixed(3)));
      }
    }
    return result;
  }

  initForcesChart() {
    const ctx = document.getElementById('chart-forces');
    if (!ctx || typeof Chart === 'undefined') return;

    this.forcesChart = new Chart(ctx, {
      type: 'line',
      data: {
        labels: [],
        datasets: [
          {
            label: 'Downforce (-Fy)',
            data: [],
            borderColor: 'rgba(51, 140, 237, 0.35)',
            backgroundColor: 'transparent',
            borderWidth: 1.2,
            pointRadius: 0,
            pointHoverRadius: 4,
            tension: 0.1,
            yAxisID: 'y',
          },
          {
            label: 'Downforce (Smoothed)',
            data: [],
            borderColor: '#338ced',
            backgroundColor: 'rgba(51, 140, 237, 0.08)',
            borderWidth: 2.2,
            pointRadius: 0,
            pointHoverRadius: 5,
            tension: 0.2,
            yAxisID: 'y',
          },
          {
            label: 'Drag (-Fz)',
            data: [],
            borderColor: 'rgba(231, 102, 36, 0.35)',
            backgroundColor: 'transparent',
            borderWidth: 1.2,
            pointRadius: 0,
            pointHoverRadius: 4,
            tension: 0.1,
            yAxisID: 'y1',
          },
          {
            label: 'Drag (Smoothed)',
            data: [],
            borderColor: '#e76624',
            backgroundColor: 'rgba(231, 102, 36, 0.08)',
            borderWidth: 2.2,
            pointRadius: 0,
            pointHoverRadius: 5,
            tension: 0.2,
            yAxisID: 'y1',
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: {
          mode: 'index',
          intersect: false,
        },
        plugins: {
          convergenceBand: { enabled: false, bands: [] },
          legend: {
            position: 'top',
            labels: {
              color: '#9699a0',
              font: { family: "'Inter', sans-serif", size: 11, weight: '500' },
              boxWidth: 12,
              padding: 10,
              usePointStyle: true,
              pointStyle: 'circle',
            },
          },
          tooltip: {
            backgroundColor: '#0c0d0f',
            titleColor: '#f2f3f5',
            bodyColor: '#f2f3f5',
            borderColor: '#272a2e',
            borderWidth: 1,
            padding: 10,
            cornerRadius: 6,
            callbacks: {
              label: (context) => {
                const label = context.dataset.label || '';
                const val = context.parsed.y;
                return `${label}: ${val !== null ? val.toFixed(2) + ' N' : '--'}`;
              },
            },
          },
        },
        scales: {
          x: {
            title: { display: true, text: 'Iteration', color: '#868990', font: { size: 11 } },
            ticks: { color: '#868990', maxTicksLimit: 10, font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { color: GRID_COLOR },
          },
          y: {
            type: 'linear',
            display: true,
            position: 'left',
            title: { display: true, text: 'Downforce (N)', color: '#338ced', font: { size: 11, weight: '500' } },
            ticks: { color: '#338ced', font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { color: GRID_COLOR },
          },
          y1: {
            type: 'linear',
            display: true,
            position: 'right',
            title: { display: true, text: 'Drag (N)', color: '#e76624', font: { size: 11, weight: '500' } },
            ticks: { color: '#e76624', font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { drawOnChartArea: false },
          },
        },
      },
    });
  }

  initResidualsChart() {
    const ctx = document.getElementById('chart-residuals');
    if (!ctx || typeof Chart === 'undefined') return;

    this.residualsChart = new Chart(ctx, {
      type: 'line',
      data: {
        labels: [],
        datasets: [
          { label: 'p', data: [], borderColor: '#338ced', borderWidth: 1.8, pointRadius: 0, spanGaps: true },
          { label: 'Ux', data: [], borderColor: '#e76624', borderWidth: 1.8, pointRadius: 0, spanGaps: true },
          { label: 'Uy', data: [], borderColor: '#00a888', borderWidth: 1.8, pointRadius: 0, spanGaps: true },
          { label: 'Uz', data: [], borderColor: '#d28e05', borderWidth: 1.8, pointRadius: 0, spanGaps: true },
          { label: 'k', data: [], borderColor: '#e24d8b', borderWidth: 1.8, pointRadius: 0, spanGaps: true },
          { label: 'omega', data: [], borderColor: '#9887ef', borderWidth: 1.8, pointRadius: 0, spanGaps: true },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        plugins: {
          legend: {
            position: 'top',
            labels: {
              color: '#9699a0',
              font: { family: "'Inter', sans-serif", size: 11, weight: '500' },
              boxWidth: 10,
              padding: 8,
              usePointStyle: true,
              pointStyle: 'circle',
            },
          },
          tooltip: {
            backgroundColor: '#0c0d0f',
            titleColor: '#f2f3f5',
            bodyColor: '#f2f3f5',
            borderColor: '#272a2e',
            borderWidth: 1,
            padding: 10,
            cornerRadius: 6,
            callbacks: {
              label: (context) => {
                const label = context.dataset.label || '';
                const val = context.parsed.y;
                return `${label}: ${val !== null && val !== undefined ? val.toExponential(3) : '--'}`;
              },
            },
          },
        },
        scales: {
          x: {
            title: { display: true, text: 'Iteration', color: '#868990', font: { size: 11 } },
            ticks: { color: '#868990', maxTicksLimit: 10, font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { color: GRID_COLOR },
          },
          y: {
            type: 'logarithmic',
            suggestedMin: 1e-6,
            suggestedMax: 1.0,
            title: { display: true, text: 'Initial residual', color: '#9699a0', font: { size: 11 } },
            ticks: {
              color: '#868990',
              font: { family: "'JetBrains Mono', monospace", size: 11 },
              callback: function (val) {
                const num = Number(val);
                if (num > 0) {
                  const log10 = Math.log10(num);
                  if (Math.abs(log10 - Math.round(log10)) < 1e-4) {
                    return `1e${Math.round(log10)}`;
                  }
                }
                return '';
              },
            },
            grid: { color: GRID_COLOR },
          },
        },
      },
    });
  }

  initCoefficientsChart() {
    const ctx = document.getElementById('chart-coefficients');
    if (!ctx || typeof Chart === 'undefined') return;

    this.coefficientsChart = new Chart(ctx, {
      type: 'line',
      data: {
        labels: [],
        datasets: [
          { label: 'Cd', data: [], borderColor: '#e76624', borderWidth: 2, pointRadius: 0, tension: 0.2 },
          { label: 'Cl', data: [], borderColor: '#338ced', borderWidth: 2, pointRadius: 0, tension: 0.2 },
          { label: 'Cs', data: [], borderColor: '#00a888', borderWidth: 1.8, pointRadius: 0, tension: 0.2 },
          { label: 'CmPitch', data: [], borderColor: '#d28e05', borderWidth: 1.8, pointRadius: 0, tension: 0.2 },
          { label: 'CmRoll', data: [], borderColor: '#e24d8b', borderWidth: 1.4, pointRadius: 0, tension: 0.2, hidden: true },
          { label: 'CmYaw', data: [], borderColor: '#9887ef', borderWidth: 1.4, pointRadius: 0, tension: 0.2, hidden: true },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: {
            position: 'top',
            labels: {
              color: '#9699a0',
              font: { family: "'Inter', sans-serif", size: 11, weight: '500' },
              boxWidth: 10,
              padding: 8,
              usePointStyle: true,
              pointStyle: 'circle',
            },
          },
          tooltip: {
            backgroundColor: '#0c0d0f',
            titleColor: '#f2f3f5',
            bodyColor: '#f2f3f5',
            borderColor: '#272a2e',
            borderWidth: 1,
            padding: 10,
            cornerRadius: 6,
            callbacks: {
              label: (context) => {
                const label = context.dataset.label || '';
                const val = context.parsed.y;
                return `${label}: ${val !== null && val !== undefined ? val.toFixed(4) : '--'}`;
              },
            },
          },
        },
        scales: {
          x: {
            title: { display: true, text: 'Iteration', color: '#868990', font: { size: 11 } },
            ticks: { color: '#868990', maxTicksLimit: 10, font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { color: GRID_COLOR },
          },
          y: {
            type: 'linear',
            title: { display: true, text: 'Coefficient (-)', color: '#9699a0', font: { size: 11 } },
            ticks: { color: '#868990', font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { color: GRID_COLOR },
          },
        },
      },
    });
  }

  initComponentsChart() {
    const ctx = document.getElementById('chart-components');
    if (!ctx || typeof Chart === 'undefined') return;

    this.componentsChart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels: ['Fx', 'Fy', 'Fz', 'Mx', 'My', 'Mz'],
        datasets: [
          {
            label: 'Viscous',
            data: [],
            backgroundColor: 'rgba(231, 102, 36, 0.75)',
            borderColor: '#e76624',
            borderWidth: 1,
            stack: 'components',
          },
          {
            label: 'Pressure',
            data: [],
            backgroundColor: 'rgba(51, 140, 237, 0.75)',
            borderColor: '#338ced',
            borderWidth: 1,
            stack: 'components',
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        plugins: {
          legend: {
            position: 'top',
            labels: {
              color: '#9699a0',
              font: { family: "'Inter', sans-serif", size: 11, weight: '500' },
              boxWidth: 10,
              padding: 8,
              usePointStyle: true,
              pointStyle: 'circle',
            },
          },
          tooltip: {
            backgroundColor: '#0c0d0f',
            titleColor: '#f2f3f5',
            bodyColor: '#f2f3f5',
            borderColor: '#272a2e',
            borderWidth: 1,
            padding: 10,
            cornerRadius: 6,
            callbacks: {
              label: (context) => {
                const label = context.dataset.label || '';
                const val = context.parsed.y;
                return `${label}: ${val !== null && val !== undefined ? val.toFixed(2) : '--'}`;
              },
            },
          },
        },
        scales: {
          x: {
            ticks: { color: '#868990', font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { display: false },
          },
          y: {
            title: { display: true, text: 'Latest contribution [N] / [N·m]', color: '#9699a0', font: { size: 11 } },
            ticks: { color: '#868990', font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { color: GRID_COLOR },
          },
        },
      },
    });
  }

  initComponentHistoryChart() {
    const ctx = document.getElementById('chart-component-history');
    if (!ctx || typeof Chart === 'undefined') return;

    // force.dat and moment.dat share the same column names (pressure_x ...), so
    // each dataset carries its source explicitly. Force pressure per axis shows
    // by default; the rest are one legend click away.
    const specs = [
      ['force', 'pressure_x', 'F pressure x', '#1f6fc4', false],
      ['force', 'pressure_y', 'F pressure y', '#338ced', false],
      ['force', 'pressure_z', 'F pressure z', '#7ab4f2', false],
      ['force', 'viscous_x', 'F viscous x', '#b84d17', true],
      ['force', 'viscous_y', 'F viscous y', '#e76624', true],
      ['force', 'viscous_z', 'F viscous z', '#f0955f', true],
      ['moment', 'pressure_x', 'M pressure x', '#007a63', true],
      ['moment', 'pressure_y', 'M pressure y', '#00a888', true],
      ['moment', 'pressure_z', 'M pressure z', '#45c9ab', true],
      ['moment', 'viscous_x', 'M viscous x', '#a06b00', true],
      ['moment', 'viscous_y', 'M viscous y', '#d28e05', true],
      ['moment', 'viscous_z', 'M viscous z', '#e8b445', true],
    ];
    this._componentHistorySpecs = specs;

    this.componentHistoryChart = new Chart(ctx, {
      type: 'line',
      data: {
        labels: [],
        datasets: specs.map(([, , label, color, hidden]) => ({
          label,
          data: [],
          borderColor: color,
          borderWidth: 1.6,
          pointRadius: 0,
          tension: 0.2,
          hidden,
        })),
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        plugins: {
          legend: {
            position: 'top',
            labels: {
              color: '#9699a0',
              font: { family: "'Inter', sans-serif", size: 11, weight: '500' },
              boxWidth: 10,
              padding: 8,
              usePointStyle: true,
              pointStyle: 'circle',
            },
          },
          tooltip: {
            backgroundColor: '#0c0d0f',
            titleColor: '#f2f3f5',
            bodyColor: '#f2f3f5',
            borderColor: '#272a2e',
            borderWidth: 1,
            padding: 10,
            cornerRadius: 6,
            callbacks: {
              label: (context) => {
                const label = context.dataset.label || '';
                const val = context.parsed.y;
                return `${label}: ${val !== null && val !== undefined ? val.toFixed(2) : '--'}`;
              },
            },
          },
        },
        scales: {
          x: {
            title: { display: true, text: 'Iteration', color: '#868990', font: { size: 11 } },
            ticks: { color: '#868990', maxTicksLimit: 10, font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { color: GRID_COLOR },
          },
          y: {
            title: { display: true, text: 'Contribution [N] / [N·m]', color: '#9699a0', font: { size: 11 } },
            ticks: { color: '#868990', font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { color: GRID_COLOR },
          },
        },
      },
    });
  }

  initSolverHealthChart() {
    const ctx = document.getElementById('chart-solver-health');
    if (!ctx || typeof Chart === 'undefined') return;

    this.solverHealthChart = new Chart(ctx, {
      type: 'line',
      data: {
        labels: [],
        datasets: [
          {
            label: 'Continuity (global)',
            data: [],
            borderColor: '#338ced',
            backgroundColor: 'transparent',
            borderWidth: 1.8,
            pointRadius: 0,
            tension: 0.1,
            yAxisID: 'y',
            spanGaps: true,
          },
          {
            label: 'Linear iterations / step',
            data: [],
            borderColor: '#e76624',
            backgroundColor: 'transparent',
            borderWidth: 1.6,
            pointRadius: 0,
            tension: 0.1,
            yAxisID: 'y1',
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: {
            position: 'top',
            labels: {
              color: '#9699a0',
              font: { family: "'Inter', sans-serif", size: 11, weight: '500' },
              boxWidth: 10,
              padding: 8,
              usePointStyle: true,
              pointStyle: 'circle',
            },
          },
          tooltip: {
            backgroundColor: '#0c0d0f',
            titleColor: '#f2f3f5',
            bodyColor: '#f2f3f5',
            borderColor: '#272a2e',
            borderWidth: 1,
            padding: 10,
            cornerRadius: 6,
            callbacks: {
              label: (context) => {
                const label = context.dataset.label || '';
                const val = context.parsed.y;
                if (val === null || val === undefined) return `${label}: --`;
                if (context.dataset.yAxisID === 'y') return `${label}: ${val.toExponential(3)}`;
                return `${label}: ${val}`;
              },
            },
          },
        },
        scales: {
          x: {
            title: { display: true, text: 'Iteration', color: '#868990', font: { size: 11 } },
            ticks: { color: '#868990', maxTicksLimit: 10, font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { color: GRID_COLOR },
          },
          y: {
            type: 'logarithmic',
            position: 'left',
            suggestedMin: 1e-8,
            suggestedMax: 1.0,
            title: { display: true, text: 'Continuity (global)', color: '#338ced', font: { size: 11, weight: '500' } },
            ticks: { color: '#338ced', font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { color: GRID_COLOR },
          },
          y1: {
            type: 'linear',
            position: 'right',
            beginAtZero: true,
            title: { display: true, text: 'Linear iterations', color: '#e76624', font: { size: 11, weight: '500' } },
            ticks: { color: '#e76624', font: { family: "'JetBrains Mono', monospace", size: 11 } },
            grid: { drawOnChartArea: false },
          },
        },
      },
    });
  }

  updateForces(series, dragAxis = null, downforceAxis = null, convergence = null) {
    if (!this.forcesChart || !series) return;
    const iters = series.iterations || [];
    const downforces = series.downforce || [];
    const drags = series.drag || [];

    if (dragAxis || downforceAxis) {
      const dfLabel = downforceAxis || '-y';
      const dragLabel = dragAxis || '-z';
      this.forcesChart.data.datasets[0].label = `Downforce (${dfLabel})`;
      this.forcesChart.data.datasets[1].label = `Downforce (${dfLabel}) (Smoothed)`;
      this.forcesChart.data.datasets[2].label = `Drag (${dragLabel})`;
      this.forcesChart.data.datasets[3].label = `Drag (${dragLabel}) (Smoothed)`;
      if (this.forcesChart.options.scales.y.title) {
        this.forcesChart.options.scales.y.title.text = `Downforce (${dfLabel}) [N]`;
      }
      if (this.forcesChart.options.scales.y1.title) {
        this.forcesChart.options.scales.y1.title.text = `Drag (${dragLabel}) [N]`;
      }
    }

    const smoothedDf = this.computeRollingAverage(downforces);
    const smoothedDrag = this.computeRollingAverage(drags);

    this.forcesChart.data.labels = iters;
    this.forcesChart.data.datasets[0].data = downforces;
    this.forcesChart.data.datasets[1].data = smoothedDf;
    this.forcesChart.data.datasets[2].data = drags;
    this.forcesChart.data.datasets[3].data = smoothedDrag;

    // Show the ±threshold convergence band around each window average.
    const threshold = (convergence && convergence.threshold) || CONVERGENCE_THRESHOLD_PCT;
    const hasBands = !!(convergence && (convergence.downforceAvg !== undefined || convergence.dragAvg !== undefined));
    if (this.forcesChart.options.plugins) {
      this.forcesChart.options.plugins.convergenceBand = {
        enabled: hasBands,
        bands: [
          { axisId: 'y', value: convergence ? convergence.downforceAvg : null, pct: threshold, color: 'rgba(51, 140, 237, 0.10)' },
          { axisId: 'y1', value: convergence ? convergence.dragAvg : null, pct: threshold, color: 'rgba(231, 102, 36, 0.10)' },
        ],
      };
    }

    this.forcesChart.update('none');
  }

  updateSolverHealth(series) {
    if (!this.solverHealthChart || !series) return;
    this.solverHealthChart.data.labels = series.iterations || [];
    this.solverHealthChart.data.datasets[0].data = series.continuity_global || [];
    this.solverHealthChart.data.datasets[1].data = series.linear_iters || [];
    this.solverHealthChart.update('none');
  }

  updateResiduals(iterations, residualsMap) {
    if (!this.residualsChart || !residualsMap) return;
    this.residualsChart.data.labels = iterations || [];

    // The last line is the turbulence model's own variable; name it after what the run solved.
    const scale = ['omega', 'epsilon', 'nuTilda'];
    const solved = scale.find((name) => residualsMap[name]) || 'omega';
    this.residualsChart.data.datasets.forEach((ds) => {
      if (scale.includes(ds.label)) ds.label = solved;
      if (residualsMap[ds.label]) {
        ds.data = residualsMap[ds.label];
      } else {
        ds.data = [];
      }
    });
    this.residualsChart.update('none');
  }

  updateCoefficients(series) {
    if (!this.coefficientsChart || !series) return;
    this.coefficientsChart.data.labels = series.iterations || [];

    this.coefficientsChart.data.datasets.forEach((ds) => {
      const values = series[ds.label];
      ds.data = Array.isArray(values) ? values : [];
    });
    this.coefficientsChart.update('none');
  }

  updateComponents(forceLatest, momentLatest) {
    if (!this.componentsChart) return;
    const force = forceLatest || {};
    const moment = momentLatest || {};
    const pick = (obj) => (Array.isArray(obj) ? obj : [null, null, null]);

    const pressure = [...pick(force.pressure), ...pick(moment.pressure)];
    const viscous = [...pick(force.viscous), ...pick(moment.viscous)];

    this.componentsChart.data.datasets[0].data = viscous;
    this.componentsChart.data.datasets[1].data = pressure;
    this.componentsChart.update('none');
  }

  updateComponentHistory(force, moment) {
    if (!this.componentHistoryChart) return;
    const forceSeries = (force && force.series) || {};
    const momentSeries = (moment && moment.series) || {};
    const iterations = (force && force.iterations) || (moment && moment.iterations) || [];
    this.componentHistoryChart.data.labels = iterations;

    const specs = this._componentHistorySpecs || [];
    this.componentHistoryChart.data.datasets.forEach((ds, index) => {
      const spec = specs[index];
      if (!spec) {
        ds.data = [];
        return;
      }
      const [source, key] = spec;
      const values = source === 'moment' ? momentSeries[key] : forceSeries[key];
      // Moment series ride their own iteration axis; only align them when the
      // length matches the shared labels, else leave the dataset empty.
      ds.data = Array.isArray(values) && (source === 'force' || values.length === iterations.length)
        ? values
        : [];
    });
    this.componentHistoryChart.update('none');
  }

  clear() {
    if (this.forcesChart) {
      this.forcesChart.data.labels = [];
      this.forcesChart.data.datasets.forEach((ds) => {
        ds.data = [];
      });
      this.forcesChart.update('none');
    }
    if (this.residualsChart) {
      this.residualsChart.data.labels = [];
      this.residualsChart.data.datasets.forEach((ds) => {
        ds.data = [];
      });
      this.residualsChart.update('none');
    }
    if (this.coefficientsChart) {
      this.coefficientsChart.data.labels = [];
      this.coefficientsChart.data.datasets.forEach((ds) => {
        ds.data = [];
      });
      this.coefficientsChart.update('none');
    }
    if (this.componentsChart) {
      this.componentsChart.data.datasets.forEach((ds) => {
        ds.data = [];
      });
      this.componentsChart.update('none');
    }
    if (this.componentHistoryChart) {
      this.componentHistoryChart.data.labels = [];
      this.componentHistoryChart.data.datasets.forEach((ds) => {
        ds.data = [];
      });
      this.componentHistoryChart.update('none');
    }
    if (this.solverHealthChart) {
      this.solverHealthChart.data.labels = [];
      this.solverHealthChart.data.datasets.forEach((ds) => {
        ds.data = [];
      });
      this.solverHealthChart.update('none');
    }
  }
}

window.TelemetryCharts = TelemetryCharts;
