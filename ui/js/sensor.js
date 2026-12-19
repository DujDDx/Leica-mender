// The whole sensor (5268 x 3516) on a canvas: factory records blue, new ones red, defects found in the frames orange.
// Wheel: zoom around the pointer.  Drag: move.  Click: select the nearest record.
export const SENSOR_W = 5268, SENSOR_H = 3516, DNG = { x: 26, y: 22, w: 5216, h: 3472 };

const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export class SensorMap {
  constructor(holder, { records, overlay = [], layers, onHover, onSelect }) {
    this.holder = holder;
    this.canvas = document.createElement('canvas');
    holder.append(this.canvas);
    this.records = records;
    this.overlay = overlay;
    this.layers = layers || { factory: true, new: true, overlay: true };
    this.onHover = onHover;
    this.onSelect = onSelect;
    this.selected = null;
    this.colors = { factory: css('--factory'), new: css('--new'), overlay: css('--overlay') };
    this.fit();
    new ResizeObserver(() => { this.fit(); }).observe(holder);
    this.bind();
  }

  fit() {
    const r = this.holder.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    this.w = Math.max(r.width, 50); this.h = Math.max(r.height, 50);
    this.canvas.width = this.w * dpr; this.canvas.height = this.h * dpr;
    this.dpr = dpr;
    if (!this.scale) this.home();
    this.draw();
  }

  home() {
    this.scale = Math.min(this.w / SENSOR_W, this.h / SENSOR_H) * 0.96;
    this.ox = (this.w - SENSOR_W * this.scale) / 2;
    this.oy = (this.h - SENSOR_H * this.scale) / 2;
  }

  toScreen(x, y) { return [this.ox + x * this.scale, this.oy + y * this.scale]; }
  toSensor(px, py) { return [Math.floor((px - this.ox) / this.scale), Math.floor((py - this.oy) / this.scale)]; }

  update(records, overlay) { this.records = records; if (overlay) this.overlay = overlay; this.draw(); }
  setLayers(l) { this.layers = l; this.draw(); }
  select(sel) { this.selected = sel; this.draw(); }

  focus(x, y, scale = 2) {
    this.scale = scale;
    this.ox = this.w / 2 - x * scale; this.oy = this.h / 2 - y * scale;
    this.draw();
  }

  draw() {
    const g = this.canvas.getContext('2d');
    g.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    g.fillStyle = '#111'; g.fillRect(0, 0, this.w, this.h);
    const [x0, y0] = this.toScreen(0, 0);
    g.fillStyle = '#1d1d1b'; g.fillRect(x0, y0, SENSOR_W * this.scale, SENSOR_H * this.scale);
    g.setLineDash([4, 4]); g.strokeStyle = '#555';
    const [dx, dy] = this.toScreen(DNG.x, DNG.y);
    g.strokeRect(dx, dy, DNG.w * this.scale, DNG.h * this.scale);
    g.setLineDash([]);
    const s = this.scale, lw = Math.max(1, s);
    const dot = Math.max(3, s);
    if (this.layers.overlay) {
      g.fillStyle = this.colors.overlay;
      for (const [x, y] of this.overlay) { const [px, py] = this.toScreen(x, y); g.fillRect(px - 1, py - 1, Math.max(2, s), Math.max(2, s)); }
    }
    for (const kind of Object.keys(this.records || {})) {
      for (const item of this.records[kind]) {
        if (!this.layers[item.source]) continue;
        const r = item.record;
        const sel = this.selected && this.selected.record === r;
        g.fillStyle = g.strokeStyle = sel ? '#fff' : this.colors[item.source];
        if (kind === 'pixels') { const [px, py] = this.toScreen(r.x, r.y); g.fillRect(px - dot / 2 + s / 2, py - dot / 2 + s / 2, dot, dot); }
        else if (kind === 'columns' || kind === 'double_columns') {
          const n = kind === 'columns' ? 1 : 2;
          const [px, py] = this.toScreen(r.x, r.y0);
          g.fillRect(px, py, Math.max(lw * n, sel ? 3 : 1), (r.y1 - r.y0 + 1) * s);
        } else if (kind === 'rows') {
          const [px, py] = this.toScreen(r.x0, r.y);
          g.fillRect(px, py, (r.x1 - r.x0 + 1) * s, Math.max(lw, sel ? 3 : 1));
        } else if (kind === 'clusters') {
          const [px, py] = this.toScreen(r.x, r.y);
          g.lineWidth = sel ? 2 : 1;
          g.strokeRect(px - 1, py - 1, Math.max(r.w * s, 3) + 2, Math.max(r.h * s, 3) + 2);
        }
      }
    }
  }

  nearest(x, y) {
    const limit = 8 / this.scale;
    let best = null, bestD = limit;
    for (const kind of Object.keys(this.records || {})) {
      for (const item of this.records[kind]) {
        if (!this.layers[item.source]) continue;
        const r = item.record;
        let d;
        if (kind === 'pixels') d = Math.hypot(r.x - x, r.y - y);
        else if (kind === 'columns' || kind === 'double_columns') d = y >= r.y0 && y <= r.y1 ? Math.abs(x - r.x) : Infinity;
        else if (kind === 'rows') d = x >= r.x0 && x <= r.x1 ? Math.abs(y - r.y) : Infinity;
        else d = x >= r.x - 1 && x <= r.x + r.w && y >= r.y - 1 && y <= r.y + r.h ? 0 : Math.hypot(x - r.x, y - r.y);
        if (d < bestD) { bestD = d; best = { kind, ...item }; }
      }
    }
    return best;
  }

  bind() {
    const c = this.canvas;
    let drag = null, moved = false;
    c.addEventListener('wheel', (e) => {
      e.preventDefault();
      const r = c.getBoundingClientRect();
      const px = e.clientX - r.left, py = e.clientY - r.top;
      const f = Math.exp(-e.deltaY * 0.0015);
      const ns = Math.min(Math.max(this.scale * f, 0.02), 40);
      this.ox = px - (px - this.ox) * ns / this.scale; this.oy = py - (py - this.oy) * ns / this.scale;
      this.scale = ns;
      this.draw();
    }, { passive: false });
    c.addEventListener('mousedown', (e) => { drag = [e.clientX, e.clientY, this.ox, this.oy]; moved = false; });
    window.addEventListener('mouseup', () => { drag = null; });
    c.addEventListener('mousemove', (e) => {
      const r = c.getBoundingClientRect();
      if (drag) {
        const dx = e.clientX - drag[0], dy = e.clientY - drag[1];
        if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
        this.ox = drag[2] + dx; this.oy = drag[3] + dy; this.draw();
      }
      if (this.onHover) this.onHover(...this.toSensor(e.clientX - r.left, e.clientY - r.top), this.scale);
    });
    c.addEventListener('click', (e) => {
      if (moved) return;
      const r = c.getBoundingClientRect();
      const [x, y] = this.toSensor(e.clientX - r.left, e.clientY - r.top);
      const hit = this.nearest(x, y);
      this.select(hit);
      if (this.onSelect) this.onSelect(hit, x, y);
    });
    c.addEventListener('dblclick', () => { this.home(); this.draw(); });
  }
}

// Draw a grey picture (rows of 0..255) scaled up, with defect pixels outlined.
export function drawPatch(canvas, rows, defects) {
  const n = rows.length, z = Math.floor(128 / n) || 1;
  canvas.width = n * z; canvas.height = n * z;
  const g = canvas.getContext('2d');
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const v = rows[y][x];
    g.fillStyle = `rgb(${v},${v},${v})`;
    g.fillRect(x * z, y * z, z, z);
  }
  if (defects) {
    g.strokeStyle = css('--new');
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (defects[y][x]) g.strokeRect(x * z + .5, y * z + .5, z - 1, z - 1);
  }
}
