// Small, dependency-free SVG charts. Every chart is built from stored values only: it never draws a
// value for a year that has none. Callers pair each chart with a data table (the text alternative).
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';

  function svg(tag, attrs, text) {
    var node = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (name) { node.setAttribute(name, String(attrs[name])); });
    if (text != null) node.textContent = text;
    return node;
  }

  // A "nice" axis step (1, 2, 2.5, 5 or 10 times a power of ten) so that about four steps cover the data.
  function niceStep(rawStep) {
    if (!(rawStep > 0)) return 1;
    var power = Math.pow(10, Math.floor(Math.log10(rawStep)));
    var scaled = rawStep / power;
    var step = scaled <= 1 ? 1 : scaled <= 2 ? 2 : scaled <= 2.5 ? 2.5 : scaled <= 5 ? 5 : 10;
    return Number((step * power).toPrecision(12));
  }

  function decimalsOf(step) {
    var text = String(Number(step.toFixed(8)));
    return text.indexOf('.') < 0 ? 0 : text.length - text.indexOf('.') - 1;
  }

  function niceYearStep(span) {
    var steps = [1, 2, 5, 10, 20, 25, 50];
    for (var i = 0; i < steps.length; i++) if (span / steps[i] <= 6) return steps[i];
    return 100;
  }

  // points: [{year, value, projected}] with real numbers only. Returns an <svg>.
  // opts: {id, title, unit, decimals, format(value, decimals), yearLabel, description}
  function line(points, opts) {
    var W = 360, H = 250;
    var m = { left: 50, right: 24, top: 28, bottom: 40 };
    var pts = points.slice().sort(function (a, b) { return a.year - b.year; });
    var fmt = opts.format || function (v) { return String(v); };
    var values = pts.map(function (p) { return p.value; });
    var maxV = Math.max.apply(null, values), minV = Math.min.apply(null, values);
    var hasNegative = minV < 0;
    var step = niceStep((Math.max(maxV, 0) - Math.min(minV, 0)) / 4 || 1);
    var top = Math.max(1, Math.ceil(Math.max(maxV, 0) / step)) * step;
    var bottom = hasNegative ? Math.floor(minV / step) * step : 0;
    var tickFormat = opts.tickFormat || fmt;
    var first = pts[0].year, last = pts[pts.length - 1].year;
    var innerW = W - m.left - m.right, innerH = H - m.top - m.bottom;

    function x(year) { return m.left + (last === first ? innerW / 2 : (year - first) / (last - first) * innerW); }
    function y(v) { return m.top + (top - v) / (top - bottom) * innerH; }

    var root = svg('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'class': 'chart', 'aria-labelledby': opts.id + '-t ' + opts.id + '-d', focusable: 'false' });
    root.appendChild(svg('title', { id: opts.id + '-t' }, opts.title));
    root.appendChild(svg('desc', { id: opts.id + '-d' }, opts.description));

    var i;
    var stepDecimals = decimalsOf(step);
    for (var tick = bottom; tick <= top + step / 1000; tick += step) {
      var at = y(tick);
      root.appendChild(svg('line', { 'class': 'chart-grid', x1: m.left, x2: W - m.right, y1: at, y2: at }));
      root.appendChild(svg('text', { 'class': 'chart-tick', x: m.left - 6, y: at + 4, 'text-anchor': 'end' },
        tickFormat(Number(tick.toFixed(8)), stepDecimals)));
    }
    root.appendChild(svg('text', { 'class': 'chart-axis', x: 4, y: 14 }, opts.unit || ''));

    var yearStep = niceYearStep(last - first || 1);
    var years = [first];
    for (var yr = Math.ceil(first / yearStep) * yearStep; yr < last; yr += yearStep) {
      if (yr - first >= yearStep / 2 && last - yr >= yearStep / 2) years.push(yr);
    }
    if (last !== first) years.push(last);
    years.forEach(function (year) {
      root.appendChild(svg('line', { 'class': 'chart-tickmark', x1: x(year), x2: x(year), y1: H - m.bottom, y2: H - m.bottom + 5 }));
      root.appendChild(svg('text', { 'class': 'chart-tick', x: x(year), y: H - m.bottom + 20, 'text-anchor': 'middle' }, year));
    });
    root.appendChild(svg('line', { 'class': 'chart-baseline', x1: m.left, x2: W - m.right, y1: y(Math.max(bottom, Math.min(0, top))), y2: y(Math.max(bottom, Math.min(0, top))) }));
    root.appendChild(svg('text', { 'class': 'chart-axis', x: W - m.right, y: H - 4, 'text-anchor': 'end' }, opts.yearLabel || ''));

    // A solid segment joins two consecutive years; a dashed one crosses years with no reported value.
    for (i = 1; i < pts.length; i++) {
      var gap = pts[i].year - pts[i - 1].year > 1;
      root.appendChild(svg('line', {
        'class': 'chart-seg' + (gap ? ' chart-seg-gap' : ''),
        x1: x(pts[i - 1].year), y1: y(pts[i - 1].value), x2: x(pts[i].year), y2: y(pts[i].value)
      }));
    }
    pts.forEach(function (p, index) {
      var dot = svg('circle', { 'class': 'chart-dot' + (p.projected ? ' chart-dot-projection' : ''), cx: x(p.year), cy: y(p.value), r: 4 });
      dot.appendChild(svg('title', {}, p.year + ': ' + fmt(p.value, opts.decimals)));
      root.appendChild(dot);
      if (index === pts.length - 1) {
        var atEnd = x(p.year) > W - m.right - 50;
        root.appendChild(svg('text', {
          'class': 'chart-label', x: x(p.year) + (atEnd ? -8 : 8), y: y(p.value) - 10,
          'text-anchor': atEnd ? 'end' : 'start'
        }, fmt(p.value, opts.decimals)));
      }
    });
    return root;
  }

  window.GAChart = { line: line, niceStep: niceStep, niceYearStep: niceYearStep, decimalsOf: decimalsOf };
})();
