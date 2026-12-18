import { describe, expect, it } from "vitest";
import type { RouteSolution } from "../api";
import { buildTimeline, drivenPath, haversine, poseAt } from "./animation";

// Two legs: depot(0) -> customer (index 2) -> depot (index 4).
const geom: [number, number][] = [
  [-5.99, 37.38],
  [-5.98, 37.38],
  [-5.98, 37.39],
  [-5.985, 37.385],
  [-5.99, 37.38],
];
const route = {
  vehicle_id: "V1",
  depot_id: "D",
  ordered_customers: ["C1"],
  stops: [{ customer_id: "C1", arrival: 1000, service_start: 1100, departure: 1400, waiting: 100, load_after: 3, earliest: 1100, latest: 2000, lateness: 0 }],
  route_geometry: geom,
  leg_offsets: [0, 2],
  start_time: 0,
  end_time: 2400,
} as unknown as RouteSolution;

function onSegment(p: [number, number], a: [number, number], b: [number, number]) {
  return Math.abs(haversine(a, p) + haversine(p, b) - haversine(a, b)) < 0.05;
}

describe("vehicle animation follows the solver geometry", () => {
  const tl = buildTimeline(route);

  it("starts at the depot and ends at the depot", () => {
    expect(poseAt(route, tl, -10).lonlat).toEqual(geom[0]);
    expect(poseAt(route, tl, 99999).lonlat).toEqual(geom[4]);
  });

  it("is at the customer while waiting and serving", () => {
    for (const t of [1000, 1100, 1399]) expect(poseAt(route, tl, t).lonlat).toEqual(geom[2]);
    expect(poseAt(route, tl, 1200).state).toBe("serving");
  });

  it("every animated position lies on a segment of route_geometry", () => {
    for (let t = 0; t <= 2400; t += 7) {
      const p = poseAt(route, tl, t).lonlat;
      const ok = geom.some((a, i) => i < geom.length - 1 && onSegment(p, a, geom[i + 1]));
      expect(ok).toBe(true);
    }
  });

  it("driven trail is a prefix of the geometry", () => {
    const trail = drivenPath(route, tl, 1700);
    expect(trail.slice(0, -1)).toEqual(geom.slice(0, trail.length - 1));
  });
});
