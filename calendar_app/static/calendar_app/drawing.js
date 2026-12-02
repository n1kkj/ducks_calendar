"use strict";

const drawingTools = document.getElementById("drawing-tools");
const drawingToggle = document.getElementById("draw-toggle");
const drawingStatus = document.getElementById("drawing-status");
const drawingWidth = document.getElementById("drawing-width");
const drawingColor = document.getElementById("drawing-color");
const drawingBrushes = [...drawingTools.querySelectorAll("[data-brush]")];
const drawingSwatches = [...drawingTools.querySelectorAll("[data-color]")];
let drawingBrush = "pen";

for (const button of drawingBrushes) {
  button.addEventListener("click", () => {
    drawingBrush = button.dataset.brush;
    for (const brush of drawingBrushes) {
      brush.setAttribute("aria-pressed", String(brush === button));
    }
  });
}

function updateDrawingPalette() {
  const color = drawingColor.value;
  for (const button of drawingSwatches) {
    button.setAttribute("aria-pressed", String(button.dataset.color === color));
  }
  drawingColor.parentElement.classList.toggle(
    "is-selected", !drawingSwatches.some(button => button.dataset.color === color),
  );
}

for (const button of drawingSwatches) {
  button.addEventListener("click", () => {
    drawingColor.value = button.dataset.color;
    updateDrawingPalette();
  });
}
drawingColor.addEventListener("input", updateDrawingPalette);
drawingColor.addEventListener("change", updateDrawingPalette);
drawingWidth.addEventListener("input", () => {
  document.getElementById("drawing-width-value").value = drawingWidth.value;
});

const drawingLayers = new Map();
const drawingHistory = new Map();
let drawingEnabled = false;
let drawingPeriod;
let drawingBusy = false;
let activeStroke = null;

function drawStrokes(layer) {
  const {canvas, strokes} = layer;
  const {clientWidth: width, clientHeight: height} = canvas;
  if (!width || !height) return;
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const context = canvas.getContext("2d");
  if (!context) return;
  context.scale(ratio, ratio);
  for (const stroke of activeStroke?.layer === layer ? [...strokes, activeStroke.stroke] : strokes) {
    context.globalCompositeOperation = stroke.tool === "eraser" ? "destination-out" : "source-over";
    context.globalAlpha = stroke.tool === "marker" ? .38 : 1;
    context.strokeStyle = context.fillStyle = stroke.color;
    context.lineWidth = Math.max(1, stroke.width * width / 400);
    context.lineCap = context.lineJoin = "round";
    context.beginPath();
    const [x, y] = stroke.points[0];
    context.moveTo(x * width / 10000, y * height / 10000);
    if (stroke.points.length === 1) {
      context.arc(x * width / 10000, y * height / 10000, context.lineWidth / 2, 0, Math.PI * 2);
      context.fill();
    } else {
      for (const [px, py] of stroke.points.slice(1)) {
        context.lineTo(px * width / 10000, py * height / 10000);
      }
      context.stroke();
    }
  }
}

function updateDrawingTools() {
  const history = drawingHistory.get(drawingPeriod);
  document.getElementById("drawing-undo").disabled = drawingBusy || !history?.undo.length;
  document.getElementById("drawing-redo").disabled = drawingBusy || !history?.redo.length;
}

async function refreshDrawing(layer) {
  try {
    const data = await request(`/api/drawings/${layer.period}/`);
    if (data.revision < layer.revision) return;
    layer.revision = data.revision;
    layer.strokes = data.strokes;
    drawStrokes(layer);
  } catch (error) {
    if (drawingEnabled) drawingStatus.textContent = error.message;
  }
}

function setDrawingPeriod(period) {
  drawingPeriod = period;
  updateDrawingTools();
}

async function changeDrawing(period, action, stroke) {
  if (drawingBusy) return false;
  drawingBusy = true;
  drawingStatus.textContent = "";
  updateDrawingTools();
  try {
    const data = await request(`/api/drawings/${period}/`, {
      method: "POST",
      body: JSON.stringify({action, id: stroke.id, stroke}),
    });
    const layer = drawingLayers.get(period);
    if (layer && data.revision >= layer.revision) {
      layer.revision = data.revision;
      layer.strokes = data.strokes;
      drawStrokes(layer);
    }
    return true;
  } catch (error) {
    drawingStatus.textContent = error.message;
    return false;
  } finally {
    drawingBusy = false;
    updateDrawingTools();
  }
}

function mountDrawing(panel, period) {
  const canvas = document.createElement("canvas");
  canvas.className = "drawing-layer";
  canvas.tabIndex = -1;
  canvas.setAttribute("aria-label", `Общий рисунок · ${period}`);
  panel.append(canvas);
  const layer = {canvas, period, revision: -1, strokes: []};
  drawingLayers.set(period, layer);
  if (typeof ResizeObserver === "function") {
    const observer = new ResizeObserver(() => drawStrokes(layer));
    observer.observe(canvas);
    layer.disconnect = () => observer.disconnect();
  } else {
    const resize = () => drawStrokes(layer);
    window.addEventListener("resize", resize);
    layer.disconnect = () => window.removeEventListener("resize", resize);
  }
  refreshDrawing(layer);
  function point(event) {
    const bounds = canvas.getBoundingClientRect();
    const normalize = value => Math.round(Math.max(0, Math.min(1, value)) * 10000);
    return [
      normalize((event.clientX - bounds.left) / bounds.width),
      normalize((event.clientY - bounds.top) / bounds.height),
    ];
  }
  canvas.addEventListener("pointerdown", event => {
    if (!drawingEnabled || drawingBusy || activeStroke || event.button !== 0 || layer.revision < 0) return;
    canvas.focus({preventScroll: true});
    canvas.setPointerCapture(event.pointerId);
    setDrawingPeriod(period);
    activeStroke = {layer, pointer: event.pointerId, stroke: {
      id: crypto.randomUUID(),
      tool: drawingBrush,
      color: drawingColor.value,
      width: Number(drawingWidth.value),
      points: [point(event)],
    }};
    drawStrokes(layer);
  });
  canvas.addEventListener("pointermove", event => {
    if (activeStroke?.layer !== layer || activeStroke.pointer !== event.pointerId) return;
    const points = activeStroke.stroke.points;
    if (points.length >= 400) {
      const reduced = points.filter((_, index) => index % 2 === 0);
      points.splice(0, points.length, ...reduced);
    }
    points.push(point(event));
    if (!layer.frame) {
      layer.frame = requestAnimationFrame(() => {
        layer.frame = null;
        drawStrokes(layer);
      });
    }
  });
  canvas.addEventListener("pointerup", async event => {
    if (activeStroke?.layer !== layer || activeStroke.pointer !== event.pointerId) return;
    const {stroke} = activeStroke;
    activeStroke = null;
    if (await changeDrawing(period, "add", stroke)) {
      if (!drawingHistory.has(period)) drawingHistory.set(period, {undo: [], redo: []});
      const history = drawingHistory.get(period);
      history.undo.push(stroke);
      history.redo.length = 0;
      updateDrawingTools();
    } else {
      drawStrokes(layer);
    }
  });
  canvas.addEventListener("pointercancel", () => {
    if (activeStroke?.layer !== layer) return;
    activeStroke = null;
    drawStrokes(layer);
  });
}

function clearDrawingLayers(stream) {
  for (const [period, layer] of drawingLayers) {
    if (stream.contains(layer.canvas)) {
      layer.disconnect();
      drawingLayers.delete(period);
    }
  }
}

async function undoDrawing(redo) {
  const period = drawingPeriod;
  const history = drawingHistory.get(period);
  const source = redo ? history?.redo : history?.undo;
  const stroke = source?.at(-1);
  if (!stroke || drawingBusy) return;
  if (await changeDrawing(period, redo ? "add" : "remove", stroke)) {
    source.pop();
    (redo ? history.undo : history.redo).push(stroke);
    updateDrawingTools();
  }
}

drawingToggle.addEventListener("click", () => {
  drawingEnabled = !drawingEnabled;
  drawingTools.hidden = !drawingEnabled;
  drawingToggle.setAttribute("aria-expanded", String(drawingEnabled));
  document.getElementById("app").classList.toggle("drawing-enabled", drawingEnabled);
  drawingStatus.textContent = "";
  updateDrawingTools();
});
document.getElementById("drawing-undo").addEventListener("click", () => undoDrawing(false));
document.getElementById("drawing-redo").addEventListener("click", () => undoDrawing(true));
document.addEventListener("keydown", event => {
  if (!drawingEnabled || (!event.ctrlKey && !event.metaKey) || event.target.closest?.("input, textarea, select")) return;
  const key = {KeyZ: "z", KeyY: "y", KeyV: "v"}[event.code] ?? event.key.toLowerCase();
  if (!["z", "y", "v"].includes(key)) return;
  event.preventDefault();
  undoDrawing(key !== "z" || event.shiftKey);
});
setInterval(() => {
  if (document.hidden || drawingBusy || activeStroke) return;
  for (const layer of drawingLayers.values()) {
    const stream = layer.canvas.closest(".calendar-stream, .overview");
    if (!stream || stream.hidden) continue;
    const bounds = layer.canvas.getBoundingClientRect();
    const viewport = stream.getBoundingClientRect();
    if (bounds.bottom > viewport.top && bounds.top < viewport.bottom) refreshDrawing(layer);
  }
}, 8000);
