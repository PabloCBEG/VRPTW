// Vehicle animation along the exact geometry returned by the solver.
//
// A route's geometry is the concatenation of road legs (depot -> c1 -> ... -> depot) and
// leg_offsets[i] is the index where leg i starts. The timeline drives leg i from the departure
// of the previous stop to the arrival at the next one; inside a leg, the position advances in
// proportion to distance along that leg's polyline. Vehicles never leave the polyline: there is
// no interpolation between stops other than along the road path itself.
import type { RouteSolution } from "../api";

export interface LegTimeline {
  start: number; // seconds of day when the vehicle leaves the previous stop
  end: number; // arrival at the next stop
  from: number; // first index in route_geometry
  to: number; // last index in route_geometry (inclusive)
  cum: number[]; // cumulative metres along the leg, one per vertex from..to
}

export interface Timeline {
  legs: LegTimeline[];
  start: number;
  end: number;
}

const R = 6371008.8;
export function haversine(a: [number, number], b: [number, number]): number {
  const rad = Math.PI / 180;
  const dLat = (b[1] - a[1]) * rad;
  const dLon = (b[0] - a[0]) * rad;
  const s = Math.sin(dLat / 2) ** 2 + Math.cos(a[1] * rad) * Math.cos(b[1] * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(s));
}

export function buildTimeline(route: RouteSolution, travelOnly = false): Timeline {
  const g = route.route_geometry;
  const offs = route.leg_offsets;
  const legs: LegTimeline[] = [];
  // departure from the depot = start_time; then each stop's departure.
  let depart = route.start_time;
  const arrivals = route.stops.map((s) => s.arrival);
  const departures = route.stops.map((s) => (travelOnly ? s.arrival : s.departure));
  for (let i = 0; i < offs.length; i++) {
    const from = offs[i];
    const to = i + 1 < offs.length ? offs[i + 1] : g.length - 1;
    const end = i < arrivals.length ? arrivals[i] : route.end_time;
    const cum = [0];
    for (let k = from + 1; k <= to; k++) cum.push(cum[cum.length - 1] + haversine(g[k - 1], g[k]));
    legs.push({ start: depart, end, from, to, cum });
    if (i < departures.length) depart = departures[i];
  }
  return { legs, start: route.start_time, end: route.end_time };
}

export interface Pose {
  lonlat: [number, number];
  bearing: number; // degrees clockwise from north
  state: "depot" | "driving" | "serving" | "done";
  leg: number;
  index: number; // geometry vertex index at or before the position
}

export function poseAt(route: RouteSolution, tl: Timeline, t: number): Pose {
  const g = route.route_geometry;
  if (!tl.legs.length || t <= tl.start) return { lonlat: g[0], bearing: 0, state: "depot", leg: 0, index: 0 };
  if (t >= tl.end) return { lonlat: g[g.length - 1], bearing: 0, state: "done", leg: tl.legs.length - 1, index: g.length - 1 };
  for (let i = 0; i < tl.legs.length; i++) {
    const L = tl.legs[i];
    if (t < L.start) {
      // waiting / serving at the previous stop
      return { lonlat: g[L.from], bearing: 0, state: "serving", leg: i, index: L.from };
    }
    if (t <= L.end) {
      const total = L.cum[L.cum.length - 1];
      const frac = L.end > L.start ? (t - L.start) / (L.end - L.start) : 1;
      const d = frac * total;
      let k = 1;
      while (k < L.cum.length - 1 && L.cum[k] < d) k++;
      const a = g[L.from + k - 1];
      const b = g[L.from + k] ?? a;
      const seg = L.cum[k] - L.cum[k - 1];
      const f = seg > 0 ? (d - L.cum[k - 1]) / seg : 0;
      const lonlat: [number, number] = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
      return { lonlat, bearing: bearing(a, b), state: "driving", leg: i, index: L.from + k - 1 };
    }
  }
  return { lonlat: g[g.length - 1], bearing: 0, state: "done", leg: tl.legs.length - 1, index: g.length - 1 };
}

export function bearing(a: [number, number], b: [number, number]): number {
  const rad = Math.PI / 180;
  const y = Math.sin((b[0] - a[0]) * rad) * Math.cos(b[1] * rad);
  const x =
    Math.cos(a[1] * rad) * Math.sin(b[1] * rad) - Math.sin(a[1] * rad) * Math.cos(b[1] * rad) * Math.cos((b[0] - a[0]) * rad);
  return (Math.atan2(y, x) / rad + 360) % 360;
}

/** Portion of the route already driven at time t (for the "trail" layer). */
export function drivenPath(route: RouteSolution, tl: Timeline, t: number): [number, number][] {
  const p = poseAt(route, tl, t);
  const g = route.route_geometry;
  if (p.state === "depot") return [g[0]];
  if (p.state === "done") return g;
  return [...g.slice(0, p.index + 1), p.lonlat];
}
