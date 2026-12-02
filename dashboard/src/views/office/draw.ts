import type { Envelope } from "./envelopes";
import type { Walker } from "./walk";
import { drawDoor, drawExecutiveRoom, drawGlassWall, drawLobby } from "./floorplan";
import { drawWalking } from "./sprites";
import {
  BUILDING,
  CTO_TEAM,
  finished,
  plateColours,
  SESSIONS_HALL,
  stuckOf,
  type OfficeLayout,
  type PlacedBuilding,
  type PlacedDesk,
  type PlacedRoom,
} from "./model";

const SHIRTS = ["#4f8ff7", "#4ade80", "#f2b24c", "#f472b6", "#a78bfa", "#22d3ee", "#fb7185", "#e5e7eb"];
const HAIR = ["#231b16", "#5b3825", "#d6a85f", "#8a5b3d", "#202938", "#6b4631", "#d7d2c8", "#b86b42"];
const BOOKS = ["#c0392b", "#2e86c1", "#27ae60", "#f1c40f", "#8e44ad", "#e67e22"];
const C = {
  outside: "#0b0f17",
  wall: "#151b27",
  wallTrim: "#0c1018",
  backWall: "#2a3650",
  backWallLow: "#222c42",
  floor: "#8a5634",
  floorAlt: "#82502f",
  plank: "#6e4227",
  desk: "#c8955a",
  deskFront: "#9a6b3c",
  deskLeg: "#5d4026",
  pc: "#e7e2d4",
  pcShade: "#b9b3a2",
  screenOn: "#3fae6a",
  screenOff: "#27352d",
  chair: "#6bb36b",
  chairDark: "#4b8a4f",
  skin: "#e0a77f",
  pot: "#8a5a3a",
  leaf: "#2f7d4a",
  leafLight: "#46a364",
  gold: "#f2b24c",
  label: "#0b0f17",
  text: "#e5e9f0",
};

export function rect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, colour: string): void {
  ctx.fillStyle = colour;
  ctx.fillRect(x, y, w, h);
}

export function text(
  ctx: CanvasRenderingContext2D,
  value: string,
  x: number,
  y: number,
  size: number,
  max: number,
): void {
  ctx.font = `bold ${size}px monospace`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(value, x, y, max);
  ctx.textAlign = "start";
  ctx.textBaseline = "alphabetic";
}

/** Around the building: the colour of the panel the canvas sits in, so the office and the bar above it match. */
function drawOutside(ctx: CanvasRenderingContext2D): void {
  const ratio = ctx.getTransform().a || 1;
  const host = ctx.canvas.parentElement;
  const panel = host ? getComputedStyle(host).backgroundColor : "";
  const colour = panel && panel !== "rgba(0, 0, 0, 0)" && panel !== "transparent" ? panel : C.outside;
  rect(ctx, 0, 0, ctx.canvas.width / ratio, ctx.canvas.height / ratio, colour);
}

function drawBuilding(ctx: CanvasRenderingContext2D, building: PlacedBuilding): void {
  const { x, y, width, height, scale: s } = building;
  const sign = BUILDING.sign * s;
  // A dark frame keeps the building's walls apart from the panel around it, which is nearly the wall's colour.
  rect(ctx, x - 2 * s, y - 2 * s, width + 4 * s, height + 4 * s, C.wallTrim);
  rect(ctx, x, y, width, height, C.wall);
  rect(ctx, x, y, width, sign, C.wallTrim);
  const plate = Math.min(width - 16 * s, Math.max(80 * s, building.label.length * 4.5 * s + 24 * s));
  rect(ctx, x + (width - plate) / 2, y + 3 * s, plate, sign - 6 * s, "#1d2433");
  ctx.fillStyle = C.gold;
  text(ctx, building.label.toUpperCase(), x + width / 2, y + sign / 2, 7 * s, plate - 8 * s);
}

export function drawFloor(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, s: number): void {
  rect(ctx, x, y, w, h, C.floor);
  const plank = 6 * s;
  for (let row = 0; row * plank < h; row += 1) {
    const py = y + row * plank;
    if (row % 2) rect(ctx, x, py, w, Math.min(plank, y + h - py), C.floorAlt);
    rect(ctx, x, py, w, Math.max(1, s / 2), C.plank);
    for (let seam = (row % 3) * 9 * s; seam < w; seam += 28 * s)
      rect(ctx, x + seam, py, Math.max(1, s / 2), plank, C.plank);
  }
}

export function drawPlant(ctx: CanvasRenderingContext2D, x: number, y: number, s: number): void {
  rect(ctx, x + 2 * s, y + 9 * s, 6 * s, 5 * s, C.pot);
  rect(ctx, x + 3 * s, y + 13 * s, 4 * s, s, "#6b4430");
  rect(ctx, x + 4 * s, y, 2 * s, 9 * s, C.leaf);
  rect(ctx, x, y + 3 * s, 4 * s, 2 * s, C.leafLight);
  rect(ctx, x + 6 * s, y + 2 * s, 4 * s, 2 * s, C.leafLight);
  rect(ctx, x + s, y + 6 * s, 3 * s, 2 * s, C.leaf);
  rect(ctx, x + 6 * s, y + 6 * s, 3 * s, 2 * s, C.leaf);
}

function drawShelf(ctx: CanvasRenderingContext2D, x: number, y: number, s: number): void {
  rect(ctx, x, y, 26 * s, 12 * s, "#8b5a32");
  rect(ctx, x + s, y + s, 24 * s, 4 * s, "#3b2617");
  rect(ctx, x + s, y + 7 * s, 24 * s, 4 * s, "#3b2617");
  for (let book = 0; book < 11; book += 1) {
    const colour = BOOKS[(book * 7 + Math.floor(x)) % BOOKS.length];
    rect(ctx, x + (2 + book * 2) * s, y + (book % 3 === 0 ? 2 : 1.5) * s, 1.5 * s, 3.5 * s, colour);
    if (book % 2) rect(ctx, x + (2 + book * 2) * s, y + 7.5 * s, 1.5 * s, 3.5 * s, BOOKS[(book + 2) % BOOKS.length]);
  }
}

function drawClock(ctx: CanvasRenderingContext2D, x: number, y: number, s: number): void {
  ctx.fillStyle = "#d94a3a";
  ctx.beginPath();
  ctx.arc(x, y, 4.5 * s, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = "#f4f1ea";
  ctx.beginPath();
  ctx.arc(x, y, 3.5 * s, 0, Math.PI * 2);
  ctx.fill();
  rect(ctx, x - 0.5 * s, y - 2.5 * s, s, 2.5 * s, "#222");
  rect(ctx, x, y - 0.5 * s, 2 * s, s, "#222");
}

export function drawBackWall(ctx: CanvasRenderingContext2D, room: PlacedRoom): void {
  const { x, y, width, scale: s } = room;
  const band = BUILDING.header * s;
  rect(ctx, x, y, width, band, C.backWall);
  rect(ctx, x, y + band - 3 * s, width, 3 * s, C.backWallLow);
  // No name plate: the room's name stays off the wall (the user asked for a clean top); the clock takes the centre.
  if (width > 84 * s) {
    drawShelf(ctx, x + 14 * s, y + 6 * s, s);
    drawShelf(ctx, x + width - 40 * s, y + 6 * s, s);
  }
  if (width > 120 * s) drawClock(ctx, x + width / 2, y + 12 * s, s);
  drawPlant(ctx, x + 2 * s, y + band - 12 * s, s);
  drawPlant(ctx, x + width - 12 * s, y + band - 12 * s, s);
}

/** A sessions office: a wooden floor under a back wall. A host's office (with linked hosts) carries the host's name
 * on a plate over the clock, so the two offices beside the CTO's can be told apart. */
function drawHall(ctx: CanvasRenderingContext2D, hall: PlacedRoom): void {
  const { x, y, width, height, band, scale: s } = hall;
  drawFloor(ctx, x, y + band, width, height - band, hall.scale);
  drawBackWall(ctx, hall);
  if (!hall.key.startsWith(`${SESSIONS_HALL}:`)) return;
  const plate = Math.min(width - 60 * s, Math.max(70 * s, hall.label.length * 4.5 * s + 20 * s));
  rect(ctx, x + (width - plate) / 2, y + 4 * s, plate, 16 * s, "#1d2433");
  ctx.fillStyle = "#f2b24c";
  text(ctx, hall.label.toUpperCase(), x + width / 2, y + 12 * s, 7 * s, plate - 8 * s);
}

function screenColour(desk: PlacedDesk, frame: number): string {
  if (finished(desk.employee)) return C.screenOff;
  return desk.employee.pose === "typing" && frame ? "#6fe39a" : C.screenOn;
}

function drawDesk(ctx: CanvasRenderingContext2D, desk: PlacedDesk, frame: number): void {
  const { x, y, scale: s } = desk;
  rect(ctx, x + 6 * s, y + 14 * s, 44 * s, 12 * s, C.desk);
  rect(ctx, x + 6 * s, y + 26 * s, 44 * s, 4 * s, C.deskFront);
  rect(ctx, x + 8 * s, y + 30 * s, 3 * s, 6 * s, C.deskLeg);
  rect(ctx, x + 45 * s, y + 30 * s, 3 * s, 6 * s, C.deskLeg);
  rect(ctx, x + 18 * s, y + 2 * s, 20 * s, 13 * s, C.pc);
  rect(ctx, x + 18 * s, y + 13 * s, 20 * s, 2 * s, C.pcShade);
  rect(ctx, x + 20 * s, y + 4 * s, 16 * s, 8 * s, screenColour(desk, frame));
  if (!finished(desk.employee)) {
    const line = (frame + Math.floor(x)) % 3;
    rect(ctx, x + 22 * s, y + (5 + line * 2) * s, 9 * s, s, "#d9ffe6");
    rect(ctx, x + 22 * s, y + (6 + ((line + 1) % 3) * 2) * s, 6 * s, s, "#a7f3c0");
    rect(ctx, x + 30 * s, y + 5 * s, 6 * s, 6 * s, "#0f3d24");
    ctx.fillStyle = "#d9ffe6";
    text(ctx, String(desk.employee.sessions), x + 33 * s, y + 8.2 * s, 5 * s, 6 * s);
  }
  rect(ctx, x + 25 * s, y + 15 * s, 6 * s, 2 * s, C.pcShade);
  rect(ctx, x + 20 * s, y + 18 * s, 16 * s, 3 * s, "#d8d3c4");
  rect(ctx, x + 39 * s, y + 18 * s, 3 * s, 3 * s, "#d8d3c4");
}

function drawChair(ctx: CanvasRenderingContext2D, desk: PlacedDesk): void {
  const { x, y, scale: s } = desk;
  rect(ctx, x + 19 * s, y + 40 * s, 18 * s, 4 * s, C.chair);
  rect(ctx, x + 19 * s, y + 43 * s, 18 * s, s, C.chairDark);
  rect(ctx, x + 21 * s, y + 44 * s, 2 * s, 3 * s, "#555");
  rect(ctx, x + 33 * s, y + 44 * s, 2 * s, 3 * s, "#555");
}

const RING: Record<string, string> = {
  typing: "#4ade80",
  reading: "#60a5fa",
  waiting: "#f87171",
  done: "#f2b24c",
  idle: "#94a3b8",
  asleep: "#475569",
};

/** A status ring on the floor under the agent: green working, blue reading, pulsing red waiting on you. */
function drawRing(ctx: CanvasRenderingContext2D, desk: PlacedDesk, tMs: number): void {
  const { x, y, scale: s, employee } = desk;
  const pulse = employee.pose === "waiting" ? 0.5 + 0.5 * Math.abs(Math.sin(tMs / 400)) : 1;
  ctx.save();
  ctx.globalAlpha = 0.85 * pulse;
  ctx.strokeStyle = RING[employee.pose] || RING.idle;
  ctx.lineWidth = Math.max(1, s);
  ctx.beginPath();
  ctx.ellipse(x + 28 * s, y + 41 * s, 12 * s, 4 * s, 0, 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();
}

/** A red flag on a pole at the desk's right corner: this agent is stuck (stuckOf) and needs a look. */
function drawFlag(ctx: CanvasRenderingContext2D, desk: PlacedDesk, tMs: number): void {
  const { x, y, scale: s } = desk;
  const wave = Math.round(Math.sin(tMs / 300)) * 0.5 * s;
  rect(ctx, x + 50 * s, y - 4 * s, Math.max(1, s), 20 * s, "#3b3f47");
  rect(ctx, x + 51 * s, y - 4 * s + wave, 9 * s, 6 * s, "#dc2626");
  rect(ctx, x + 51 * s, y + 2 * s + wave, 6 * s, s, "#991b1b");
}

/** A session leader's desk lamp: lit while the session works, switched off when it has finished. */
function drawLamp(ctx: CanvasRenderingContext2D, desk: PlacedDesk): void {
  const { x, y, scale: s, employee } = desk;
  const on = !finished(employee);
  if (on) {
    ctx.save();
    ctx.globalAlpha = 0.22;
    ctx.fillStyle = "#ffe08a";
    ctx.beginPath();
    ctx.arc(x + 12 * s, y + 18 * s, 11 * s, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }
  rect(ctx, x + 9 * s, y + 22 * s, 7 * s, 2 * s, "#3b3f47");
  rect(ctx, x + 12 * s, y + 12 * s, s, 10 * s, "#3b3f47");
  rect(ctx, x + 8 * s, y + 9 * s, 9 * s, 4 * s, on ? "#f2b24c" : "#5b6270");
  if (on) rect(ctx, x + 9 * s, y + 13 * s, 7 * s, s, "#fff3c4");
}

function drawPerson(ctx: CanvasRenderingContext2D, desk: PlacedDesk, frame: number): void {
  const { x, y, scale: s, employee } = desk;
  const bob = employee.pose === "asleep" || finished(employee) ? s : 0;
  rect(ctx, x + 20 * s, y + (31 + bob / s) * s, 16 * s, 10 * s, SHIRTS[employee.colour]);
  rect(ctx, x + 23 * s, y + 29 * s + bob, 10 * s, 3 * s, C.skin);
  rect(ctx, x + 22 * s, y + 20 * s + bob, 12 * s, 11 * s, HAIR[employee.colour]);
  rect(ctx, x + 21 * s, y + 23 * s + bob, s, 4 * s, C.skin);
  rect(ctx, x + 34 * s, y + 23 * s + bob, s, 4 * s, C.skin);
  drawPose(ctx, desk, frame);
}

/** A magnifier in the office's header corner: click the office to zoom in ("-" when already zoomed). */
function drawZoomIcon(ctx: CanvasRenderingContext2D, room: PlacedRoom, zoomed: boolean): void {
  const s = room.scale;
  const cx = room.x + room.width - 9 * s;
  const cy = room.y + 7 * s;
  ctx.save();
  ctx.fillStyle = "#151b26";
  ctx.fillRect(cx - 6 * s, cy - 5 * s, 12 * s, 10 * s);
  ctx.strokeStyle = "#f2b24c";
  ctx.lineWidth = Math.max(1, s);
  ctx.beginPath();
  ctx.arc(cx - s, cy - s, 3 * s, 0, Math.PI * 2);
  ctx.moveTo(cx + 1.2 * s, cy + 1.2 * s);
  ctx.lineTo(cx + 4 * s, cy + 4 * s);
  ctx.moveTo(cx - 2.5 * s, cy - s);
  ctx.lineTo(cx + 0.5 * s, cy - s);
  if (!zoomed) {
    ctx.moveTo(cx - s, cy - 2.5 * s);
    ctx.lineTo(cx - s, cy + 0.5 * s);
  }
  ctx.stroke();
  ctx.restore();
}

/** A speech bubble over the desk with the first three lines of the agent's answer. */
function drawAnswer(ctx: CanvasRenderingContext2D, desk: PlacedDesk): void {
  const lines = desk.employee.answer || [];
  if (!lines.length) return;
  const { x, y, scale: s } = desk;
  const width = 110 * s;
  const height = (lines.length * 7 + 6) * s;
  const left = x + 28 * s - width / 2;
  const top = y - height - 4 * s;
  rect(ctx, left - s, top - s, width + 2 * s, height + 2 * s, "#1b1b22");
  rect(ctx, left, top, width, height, "#fffbea");
  rect(ctx, x + 30 * s, top + height, 4 * s, 3 * s, "#fffbea");
  rect(ctx, x + 31 * s, top + height + 3 * s, 2 * s, 2 * s, "#fffbea");
  ctx.fillStyle = "#1b1b22";
  ctx.font = `${5 * s}px monospace`;
  ctx.textBaseline = "top";
  lines.forEach((line, index) => {
    const text = line.length > 34 ? `${line.slice(0, 33)}…` : line;
    ctx.fillText(text, left + 3 * s, top + (3 + index * 7) * s, width - 6 * s);
  });
  ctx.textBaseline = "alphabetic";
}

function drawPose(ctx: CanvasRenderingContext2D, desk: PlacedDesk, frame: number): void {
  const { x, y, scale: s, employee } = desk;
  if (employee.pose === "typing") {
    rect(ctx, x + (18 + frame) * s, y + (27 - frame) * s, 4 * s, 4 * s, C.skin);
    rect(ctx, x + (34 - frame) * s, y + (26 + frame) * s, 4 * s, 4 * s, C.skin);
  } else if (employee.pose === "reading") {
    rect(ctx, x + 24 * s, y + 21 * s, 8 * s, 6 * s, "#f0e1b5");
    rect(ctx, x + 28 * s, y + 21 * s, 4 * s, 6 * s, frame ? "#d7c594" : "#f0e1b5");
  } else if (employee.pose === "waiting") {
    rect(ctx, x + 40 * s, y + (18 - frame) * s, 8 * s, 10 * s, "#ffffff");
    rect(ctx, x + 43 * s, y + (20 - frame) * s, 2 * s, 4 * s, C.gold);
    rect(ctx, x + 43 * s, y + (25 - frame) * s, 2 * s, 2 * s, C.gold);
  } else if (employee.pose === "asleep" || finished(employee)) {
    ctx.fillStyle = "#80b5ff";
    ctx.font = `bold ${6 * s}px monospace`;
    ctx.fillText(frame ? "z" : "Z", x + 38 * s, y + 22 * s);
  }
}

function drawLabel(
  ctx: CanvasRenderingContext2D,
  desk: { x: number; y: number; scale: number; employee: PlacedDesk["employee"] },
): void {
  const { x, y, scale: s, employee } = desk;
  const clip = (value: string) => (value.length > 18 ? `${value.slice(0, 17)}…` : value);
  // A named person shows the name, with the session below; otherwise the session name alone. Bold so it reads at
  // whole-floor zoom.
  const lead = employee.role === "lead" && !employee.fixed;
  const p = lead ? employee.progress : undefined;
  const name = p ? `${clip(employee.name)} ${p.done}/${p.total}` : clip(employee.name);
  const lines = employee.person ? [employee.person, name] : [name];
  ctx.font = `bold ${7 * s}px monospace`;
  const first = ctx.measureText(lines[0]).width;
  ctx.font = `${6 * s}px monospace`;
  const second = lines[1] ? ctx.measureText(lines[1]).width : 0;
  const width = Math.min(84 * s, Math.max(first, second) + 6 * s);
  const height = lines.length > 1 ? 18 * s : 11 * s;
  const left = x + 28 * s - width / 2;
  if (lead) {
    // A leader's plate is coloured by its state and filled from the left by the share of its tasks done.
    const { base, band } = plateColours(employee);
    rect(ctx, left, y + 47 * s, width, height, base);
    if (p) rect(ctx, left, y + 47 * s, (width * p.done) / p.total, height, band);
  } else {
    rect(ctx, left, y + 47 * s, width, height, C.label);
  }
  ctx.fillStyle = C.text;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = `bold ${7 * s}px monospace`;
  ctx.fillText(lines[0], x + 28 * s, y + 52.5 * s, width - 4 * s);
  if (lines[1]) {
    ctx.fillStyle = "#c7d2e4";
    ctx.font = `${6 * s}px monospace`;
    ctx.fillText(lines[1], x + 28 * s, y + 60 * s, width - 4 * s);
  }
  ctx.textAlign = "start";
  ctx.textBaseline = "alphabetic";
}

function drawSelection(ctx: CanvasRenderingContext2D, desk: { x: number; y: number; scale: number }): void {
  const { x, y, scale: s } = desk;
  ctx.strokeStyle = C.gold;
  ctx.lineWidth = 2 * s;
  ctx.strokeRect(x + 3 * s, y + s, 50 * s, 56 * s);
}

export function drawOffice(
  ctx: CanvasRenderingContext2D,
  layout: OfficeLayout,
  tMs: number,
  selectedId: string | null,
  walkers: Map<string, Walker> = new Map(),
  envelopes: Envelope[] = [],
): void {
  ctx.imageSmoothingEnabled = false;
  drawOutside(ctx);
  if (layout.building) drawBuilding(ctx, layout.building);
  if (layout.lobby && layout.building) drawLobby(ctx, layout.lobby, layout.building);
  for (const hall of layout.halls) {
    if (hall.key === CTO_TEAM) {
      drawExecutiveRoom(ctx, hall);
      drawGlassWall(ctx, hall, layout.halls);
    } else drawHall(ctx, hall);
    drawDoor(ctx, hall);
  }
  // Sessions share one open floor, so only the CTO office carries a magnifier; the team bar zooms to a session.
  for (const room of layout.rooms) if (room.key === CTO_TEAM) drawZoomIcon(ctx, room, layout.rooms.length === 1);
  const frame = Math.floor(tMs / 375) % 2;
  const now = Date.now() / 1000;
  for (const desk of layout.desks) {
    const walker = walkers.get(desk.employee.id);
    // An agent still on its way in is carrying its desk; it appears here when it arrives.
    if (walker?.arriving) continue;
    drawDesk(ctx, desk, frame);
    if (desk.employee.role === "lead" && !desk.employee.fixed) drawLamp(ctx, desk);
    drawChair(ctx, desk);
    if (walker) continue;
    drawRing(ctx, desk, tMs);
    if (stuckOf(desk.employee, now)) drawFlag(ctx, desk, tMs);
    drawPerson(ctx, desk, frame);
    if (desk.employee.id === selectedId) drawSelection(ctx, desk);
  }
  drawLightsOut(ctx, layout);
  for (const desk of layout.desks) if (!walkers.has(desk.employee.id)) drawLabel(ctx, desk);
  drawWalkers(ctx, walkers);
  for (const envelope of envelopes) drawEnvelope(ctx, envelope);
  for (const desk of layout.desks) {
    if (desk.employee.pose === "done" && !walkers.has(desk.employee.id)) drawAnswer(ctx, desk);
  }
}

/** Sessions that have finished: the lights over their desks are out, a shadow fading into the shared floor around
 * them (labels stay readable). */
function drawLightsOut(ctx: CanvasRenderingContext2D, layout: OfficeLayout): void {
  const dark = new Set(layout.desks.filter((desk) => finished(desk.employee)).map((desk) => desk.employee.cardKey));
  ctx.save();
  for (const room of layout.rooms) {
    if (!dark.has(room.key)) continue;
    // An elliptical pool of shadow that fades to nothing before the group's edges.
    const shade = ctx.createRadialGradient(0, 0, 0.2, 0, 0, 1);
    shade.addColorStop(0, "rgba(3, 5, 10, 0.62)");
    shade.addColorStop(1, "rgba(3, 5, 10, 0)");
    ctx.save();
    ctx.translate(room.x + room.width / 2, room.y + room.height / 2);
    ctx.scale(room.width / 2, room.height / 2);
    ctx.fillStyle = shade;
    ctx.fillRect(-1, -1, 2, 2);
    ctx.restore();
  }
  ctx.restore();
}

/** Agents on their way in or out, carrying their desks. */
function drawWalkers(ctx: CanvasRenderingContext2D, walkers: Map<string, Walker>): void {
  for (const walker of walkers.values()) {
    const s = walker.scale;
    drawWalking(ctx, walker.x, walker.y, s, walker.employee.colour, walker.step, walker.carrying);
    drawLabel(ctx, { x: walker.x - 28 * s, y: walker.y - 42 * s, scale: s, employee: walker.employee });
  }
}

/** A sealed envelope with its flap, a task handed from a leader to a worker. */
function drawEnvelope(ctx: CanvasRenderingContext2D, envelope: Envelope): void {
  const { scale: s } = envelope;
  const x = Math.round(envelope.x - 6 * s);
  const y = Math.round(envelope.y - 4 * s);
  rect(ctx, x + s, y + s, 12 * s, 8 * s, "rgba(0, 0, 0, 0.35)");
  rect(ctx, x, y, 12 * s, 8 * s, C.pc);
  rect(ctx, x, y + 7 * s, 12 * s, s, C.pcShade);
  for (let i = 0; i < 6; i += 1) {
    rect(ctx, x + i * s, y + (i * 2 * s) / 3, s, s, C.pcShade);
    rect(ctx, x + (11 - i) * s, y + (i * 2 * s) / 3, s, s, C.pcShade);
  }
  rect(ctx, x + 5 * s, y + 3 * s, 2 * s, 2 * s, "#c0392b");
}

/** The running computer of an agent at its desk, for opening that agent's session console. */
export function pcHit(layout: OfficeLayout, x: number, y: number): string | null {
  const desk = layout.desks.find(
    (item) =>
      x >= item.x + 16 * item.scale && x <= item.x + 40 * item.scale && y >= item.y && y <= item.y + 18 * item.scale,
  );
  return desk ? desk.employee.id : null;
}

/** The magnifier in an office's header corner (see drawZoomIcon): clicking it zooms in or back out. */
export function zoomIconHit(layout: OfficeLayout, x: number, y: number): string | null {
  const room = layout.rooms.find(
    (item) =>
      item.key === CTO_TEAM &&
      Math.abs(x - (item.x + item.width - 9 * item.scale)) <= 7 * item.scale &&
      Math.abs(y - (item.y + 7 * item.scale)) <= 6 * item.scale,
  );
  return room?.key ?? null;
}

/** The office under the point. */
export function roomHit(layout: OfficeLayout, x: number, y: number): string | null {
  const room = layout.rooms.find(
    (item) => x >= item.x && x <= item.x + item.width && y >= item.y && y <= item.y + item.height,
  );
  return room?.key ?? null;
}

export function hitTest(layout: OfficeLayout, x: number, y: number): string | null {
  const placed = layout.desks;
  for (let index = placed.length - 1; index >= 0; index -= 1) {
    const desk = placed[index];
    if (x >= desk.x && x <= desk.x + 56 * desk.scale && y >= desk.y && y <= desk.y + 58 * desk.scale) {
      return desk.employee.id;
    }
  }
  return null;
}
