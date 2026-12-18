import { useMemo, useState } from "react";
import { api, PROBLEM_LABEL, type ProblemType } from "../api";
import MapCanvas from "../components/MapCanvas";
import { Empty, RouteTable, Section, SolutionHeader, SolutionKpis } from "../components/ui";
import { defaultConfig, useApp } from "../store";

const MODEL_TEXT: Record<"cvrp" | "vrptw", string> = {
  cvrp: "Capacitated VRP: every route starts and ends at its depot, the load of a vehicle never exceeds its capacity, optional maximum route distance/duration. No clock: time windows, service times and shifts in the records are ignored.",
  vrptw: "VRP with time windows: all CVRP constraints plus service-start windows [earliest, latest], service durations, waiting when early, vehicle working hours (shift) and road travel times.",
};

export default function Optimize({ family }: { family: "cvrp" | "vrptw" }) {
  const { scenario, meta, addSolution, solutions, setError } = useApp();
  const multiDepot = (scenario ? new Set(scenario.vehicles.map((v) => v.depot_id)).size : 1) > 1;
  const mixedFleet = scenario ? new Set(scenario.vehicles.map((v) => v.capacity)).size > 1 : false;
  const variants: ProblemType[] = family === "cvrp" ? (multiDepot ? ["mdvrp"] : mixedFleet ? ["hfvrp", "cvrp"] : ["cvrp", "hfvrp"]) : multiDepot ? ["mdvrptw"] : ["vrptw"];
  const [pt, setPt] = useState<ProblemType>(variants[0]);
  const problemType = variants.includes(pt) ? pt : variants[0];
  const [cfg, setCfg] = useState(defaultConfig(problemType));
  const [busy, setBusy] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  const algos = useMemo(() => meta?.problem_types.find((p) => p.key === problemType)?.solvers ?? [], [meta, problemType]);
  const usable = (a: (typeof algos)[number]) => !(a.single_depot_only && multiDepot) && !(a.homogeneous_fleet_only && mixedFleet);
  const mine = solutions.filter((s) => s.problem_type === problemType);
  const shown = mine[0] ?? null;

  const run = async (algorithm: string) => {
    if (!scenario) return;
    setBusy(algorithm);
    try {
      addSolution(await api.solve(scenario, { ...cfg, problem_type: problemType, algorithm }));
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(null);
    }
  };

  if (!scenario) return null;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 xl:grid-cols-3">
        <Section title={`${family.toUpperCase()} optimisation`}>
          <p className="mb-3 text-xs text-slate-400">{MODEL_TEXT[family]}</p>
          <div className="space-y-2 text-sm">
            <label className="block">Problem variant
              <select className="input" value={problemType} onChange={(e) => setPt(e.target.value as ProblemType)}>
                {variants.map((v) => <option key={v} value={v}>{PROBLEM_LABEL[v]}</option>)}
              </select>
            </label>
            <label className="block">Algorithm
              <select className="input" value={cfg.algorithm} onChange={(e) => setCfg({ ...cfg, algorithm: e.target.value })}>
                {algos.map((a) => <option key={a.key} value={a.key} disabled={!usable(a)}>{a.label}{!usable(a) ? " (single depot / one capacity only)" : ""}</option>)}
              </select>
            </label>
            <div className="text-xs text-slate-500">{algos.find((a) => a.key === cfg.algorithm)?.origin}</div>
            <div className="grid grid-cols-2 gap-2">
              <label>Objective
                <select className="input" value={cfg.objective} onChange={(e) => setCfg({ ...cfg, objective: e.target.value as typeof cfg.objective })}>
                  <option value="distance">Distance</option><option value="duration">Duration</option><option value="cost">Cost</option>
                </select>
              </label>
              <label>Time limit (s)
                <input className="input" type="number" min={1} max={600} value={cfg.time_limit_s} onChange={(e) => setCfg({ ...cfg, time_limit_s: +e.target.value })} />
              </label>
            </div>
            <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={cfg.allow_unserved} onChange={(e) => setCfg({ ...cfg, allow_unserved: e.target.checked })} /> allow unserved customers (penalised by priority)</label>
            <div className="flex flex-wrap gap-2 pt-1">
              <button className="btn-primary" disabled={!!busy} onClick={() => run(cfg.algorithm)}>{busy === cfg.algorithm ? "Optimising…" : "Optimise"}</button>
              <button className="btn-ghost" disabled={!!busy} onClick={() => run("nearest_neighbor")}>{busy === "nearest_neighbor" ? "Running…" : "Baseline (nearest neighbour)"}</button>
            </div>
          </div>
        </Section>
        <div className="h-[460px] xl:col-span-2">
          <MapCanvas scenario={scenario} solution={shown} mode="2d" highlight={selected} onSelectVehicle={setSelected} />
        </div>
      </div>
      {shown ? (
        <>
          {mine.length > 1 && (
            <Section title="Baseline vs optimised (same records)">
              <table className="data">
                <thead><tr><th>Algorithm</th><th>Distance</th><th>Duration</th><th>Vehicles</th><th>Unserved</th><th>TW violations</th><th>Time</th><th>Δ distance vs baseline</th></tr></thead>
                <tbody>
                  {mine.map((s) => {
                    const base = mine.find((x) => x.algorithm === "nearest_neighbor");
                    const d = base ? (100 * (s.metrics.total_distance - base.metrics.total_distance)) / base.metrics.total_distance : null;
                    return (
                      <tr key={s.solution_id}>
                        <td>{s.algorithm_label}</td><td>{(s.metrics.total_distance / 1000).toFixed(1)} km</td><td>{(s.metrics.total_duration / 3600).toFixed(1)} h</td>
                        <td>{s.metrics.vehicles_used}</td><td>{s.metrics.unserved_customers}</td><td>{s.metrics.time_window_violations}</td><td>{s.metrics.execution_time_s.toFixed(2)} s</td>
                        <td className={d !== null && d < 0 ? "text-emerald-400" : ""}>{d === null || s.algorithm === "nearest_neighbor" ? "–" : `${d.toFixed(1)}%`}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <p className="mt-2 text-xs text-slate-500">Distances are only comparable when both runs serve the same customers.</p>
            </Section>
          )}
          <Section title="Result"><div className="space-y-3"><SolutionHeader s={shown} /><SolutionKpis s={shown} scenario={scenario} /></div></Section>
          <Section title="Routes"><RouteTable s={shown} selected={selected} onSelect={setSelected} /></Section>
        </>
      ) : (
        <Empty>No {family.toUpperCase()} solution for the current records yet.</Empty>
      )}
    </div>
  );
}
