// Types mirror backend/vrpplatform/model.py.
export type ProblemType = "cvrp" | "vrptw" | "mdvrp" | "mdvrptw" | "hfvrp";
export type Verification =
  | "verified_distribution_center"
  | "verified_logistics_facility"
  | "industrial_area"
  | "illustrative"
  | "custom";

export interface Depot {
  depot_id: string;
  name: string;
  address: string;
  latitude: number;
  longitude: number;
  opening_time: number;
  closing_time: number;
  verification: Verification;
  evidence: string[];
  notes: string;
}

export interface Vehicle {
  vehicle_id: string;
  depot_id: string;
  capacity: number;
  vehicle_type: string;
  maximum_distance: number | null;
  maximum_duration: number | null;
  operating_cost: number;
  cost_per_km: number;
  average_speed: number | null;
  shift_start: number | null;
  shift_end: number | null;
}

export interface Customer {
  customer_id: string;
  name: string;
  address: string;
  latitude: number;
  longitude: number;
  demand: number;
  service_duration: number;
  priority: number;
  earliest_delivery: number | null;
  latest_delivery: number | null;
  synthetic: boolean;
}

export interface ScenarioData {
  name: string;
  description: string;
  depots: Depot[];
  vehicles: Vehicle[];
  customers: Customer[];
}

export interface OptimizationConfig {
  problem_type: ProblemType;
  algorithm: string;
  objective: "distance" | "duration" | "cost";
  time_limit_s: number;
  seed: number;
  allow_unserved: boolean;
  unserved_penalty: number;
  routing: "road" | "euclidean";
  options: Record<string, unknown>;
}

export interface Stop {
  customer_id: string;
  arrival: number;
  service_start: number;
  departure: number;
  waiting: number;
  load_after: number;
  earliest: number | null;
  latest: number | null;
  lateness: number;
}

export interface RouteSolution {
  vehicle_id: string;
  depot_id: string;
  ordered_customers: string[];
  stops: Stop[];
  route_geometry: [number, number][];
  leg_offsets: number[];
  total_distance: number;
  estimated_duration: number;
  travel_time: number;
  service_time: number;
  total_demand: number;
  waiting_time: number;
  start_time: number;
  end_time: number;
  vehicle_capacity: number;
  vehicle_utilization: number;
  time_window_violations: number;
  feasibility_status: "feasible" | "infeasible";
  violations: string[];
  cost: number;
}

export interface Metrics {
  total_distance: number;
  total_travel_time: number;
  total_duration: number;
  total_waiting_time: number;
  vehicles_used: number;
  vehicles_available: number;
  fleet_utilization: number;
  average_deliveries_per_vehicle: number;
  total_cost: number;
  objective_value: number;
  customers: number;
  unserved_customers: number;
  time_window_violations: number;
  capacity_violations: number;
  execution_time_s: number;
}

export interface Solution {
  solution_id: string;
  scenario_name: string;
  problem_type: ProblemType;
  algorithm: string;
  algorithm_label: string;
  status: "optimal" | "feasible" | "partial" | "infeasible" | "no_solution" | "proven_infeasible";
  status_detail: string;
  routes: RouteSolution[];
  unserved: string[];
  unserved_reasons: Record<string, string>;
  metrics: Metrics;
  config: OptimizationConfig;
  routing_source: string;
  optimality_note: string;
  warnings: string[];
}

export interface AlgorithmInfo {
  key: string;
  label: string;
  family: string;
  origin: string;
  supports: ProblemType[];
  single_depot_only: boolean;
  homogeneous_fleet_only: boolean;
}

export interface Meta {
  problem_types: { key: ProblemType; solvers: AlgorithmInfo[] }[];
  algorithms: AlgorithmInfo[];
  road_network: { bbox: [number, number, number, number]; nodes: number; edges: number; speed_factor: number; source: string; release: string };
  buildings_available: boolean;
  storage: string;
  comparability_note: string;
}

export interface Preset {
  key: string;
  title: string;
  problem_type: ProblemType;
}

export interface CompareRow extends Partial<Metrics> {
  scenario: string;
  problem_type: ProblemType;
  algorithm: string;
  label: string;
  status: string;
  detail?: string;
  solution_id?: string;
  warnings?: string[];
}

export interface GeocodeHit {
  label: string;
  latitude: number;
  longitude: number;
  score: number;
  source: string;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, {
    ...init,
    headers: init?.body instanceof FormData ? undefined : { "Content-Type": "application/json" },
  });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}

export const api = {
  meta: () => req<Meta>("/api/meta"),
  depots: () => req<{ about: string; depots: Depot[] }>("/api/depots"),
  presets: () => req<Preset[]>("/api/scenarios/presets"),
  preset: (key: string) => req<{ scenario: ScenarioData; config: OptimizationConfig }>(`/api/scenarios/presets/${key}`),
  generate: (params: Record<string, unknown>) =>
    req<ScenarioData>("/api/scenarios/generate", { method: "POST", body: JSON.stringify(params) }),
  geocode: (q: string) => req<{ results: GeocodeHit[] }>(`/api/geocode?q=${encodeURIComponent(q)}`),
  reverse: (lat: number, lon: number) => req<GeocodeHit>(`/api/reverse?lat=${lat}&lon=${lon}`),
  validateLocations: (points: { id: string; latitude: number; longitude: number }[]) =>
    req<{ all_ok: boolean; results: { id: string; ok: boolean; message: string; snap_distance_m?: number }[] }>(
      "/api/validate-locations",
      { method: "POST", body: JSON.stringify({ points }) },
    ),
  solve: (scenario: ScenarioData, config: OptimizationConfig) =>
    req<Solution>("/api/solve", { method: "POST", body: JSON.stringify({ scenario, config }) }),
  compare: (scenario: ScenarioData, problem_types: ProblemType[], algorithms: string[] | null, time_limit_s: number) =>
    req<{ benchmark_id: string; note: string; results: CompareRow[] }>("/api/compare", {
      method: "POST",
      body: JSON.stringify({ scenario, problem_types, algorithms, time_limit_s }),
    }),
  solution: (id: string) => req<Solution>(`/api/solutions/${id}`),
  saveScenario: (scenario: ScenarioData) =>
    req<{ id: string }>("/api/scenarios", { method: "POST", body: JSON.stringify({ scenario }) }),
  importCustomers: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return req<{ customers: Customer[]; errors: string[] }>("/api/import/customers", { method: "POST", body: fd });
  },
};

// ---------------------------------------------------------------- formatting helpers
export const hm = (s: number | null | undefined) => {
  if (s === null || s === undefined || Number.isNaN(s)) return "--:--";
  const t = Math.round(s);
  return `${String(Math.floor(t / 3600)).padStart(2, "0")}:${String(Math.floor((t % 3600) / 60)).padStart(2, "0")}`;
};
export const parseHm = (v: string): number | null => {
  if (!v) return null;
  const [h, m] = v.split(":").map(Number);
  return h * 3600 + (m || 0) * 60;
};
export const km = (m: number) => `${(m / 1000).toFixed(1)} km`;
export const dur = (s: number) => {
  const h = Math.floor(s / 3600);
  const m = Math.round((s % 3600) / 60);
  return h ? `${h} h ${String(m).padStart(2, "0")} min` : `${m} min`;
};
export const pct = (x: number) => `${(x * 100).toFixed(0)}%`;

export const PALETTE = [
  "#38bdf8", "#f97316", "#a3e635", "#f472b6", "#facc15", "#2dd4bf", "#c084fc", "#fb7185",
  "#60a5fa", "#4ade80", "#fbbf24", "#e879f9", "#22d3ee", "#f87171", "#a78bfa", "#34d399",
];
export const colorFor = (i: number) => PALETTE[i % PALETTE.length];

export const VERIFICATION_LABEL: Record<Verification, string> = {
  verified_distribution_center: "Verified distribution centre",
  verified_logistics_facility: "Verified logistics facility",
  industrial_area: "Industrial area (not a DC)",
  illustrative: "Illustrative depot",
  custom: "Custom depot",
};
export const VERIFICATION_COLOR: Record<Verification, string> = {
  verified_distribution_center: "#22c55e",
  verified_logistics_facility: "#38bdf8",
  industrial_area: "#f59e0b",
  illustrative: "#a855f7",
  custom: "#e2e8f0",
};

export const PROBLEM_LABEL: Record<ProblemType, string> = {
  cvrp: "CVRP",
  vrptw: "VRPTW",
  mdvrp: "Multi-depot CVRP",
  mdvrptw: "Multi-depot VRPTW",
  hfvrp: "Heterogeneous-fleet VRP",
};
