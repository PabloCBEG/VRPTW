import { useState } from "react";
import { api, PROBLEM_LABEL, type ProblemType } from "../api";
import { Bars, Empty, Section, StatusBadge } from "../components/ui";
import { useApp } from "../store";

export default function Comparison() {
  const { scenario, meta, comparison, setComparison, addSolution, setError } = useApp();
  const multiDepot = scenario ? new Set(scenario.vehicles.map((v) => v.depot_id)).size > 1 : false;
  const types: ProblemType[] = multiDepot ? ["mdvrp", "mdvrptw"] : ["cvrp", "vrptw"];
  const [chosen, setChosen] = useState<string[]>(["nearest_neighbor", "legacy_cvrp_ls", "legacy_cvrp_vnd", "legacy_vrptw_ls", "legacy_vrptw_vnd", "ortools", "ortools_tabu"]);
  const [limit, setLimit] = useState(5);
  const [busy, setBusy] = useState(false);
  if (!scenario) return null;

  const run = async () => {
    setBusy(true);
    try {
      const r = await api.compare(scenario, types, null, limit);
      const rows = r.results.filter((x) => chosen.includes(x.algorithm));
      setComparison({ note: r.note, rows });
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };
  const ok = (comparison?.rows ?? []).filter((r) => r.status !== "unsupported");
  const lbl = (r: (typeof ok)[number]) => `${PROBLEM_LABEL[r.problem_type]} · ${r.label}`;

  return (
    <div className="space-y-4">
      <Section title="Algorithm comparison on the current records" actions={<button className="btn-primary" disabled={busy} onClick={run}>{busy ? "Running…" : "Run comparison"}</button>}>
        <div className="grid gap-4 md:grid-cols-3">
          <div className="text-sm">
            <div className="label mb-1">Algorithms</div>
            {meta?.algorithms.map((a) => (
              <label key={a.key} className="flex items-center gap-2 text-xs">
                <input type="checkbox" checked={chosen.includes(a.key)} onChange={(e) => setChosen(e.target.checked ? [...chosen, a.key] : chosen.filter((k) => k !== a.key))} />
                {a.label} <span className="text-slate-500">({a.family})</span>
              </label>
            ))}
          </div>
          <div className="text-sm">
            <div className="label mb-1">Models</div>
            <div className="text-xs text-slate-300">{types.map((t) => PROBLEM_LABEL[t]).join(" and ")} (same depots, vehicles and customers)</div>
            <label className="mt-3 block text-xs">OR-Tools time limit (s)<input className="input w-24" type="number" min={1} max={120} value={limit} onChange={(e) => setLimit(+e.target.value)} /></label>
          </div>
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-200/90">{meta?.comparability_note}</div>
        </div>
      </Section>
      {comparison ? (
        <>
          <Section title="Results">
            <div className="overflow-auto">
              <table className="data">
                <thead><tr><th>Model</th><th>Algorithm</th><th>Status</th><th>Distance</th><th>Travel</th><th>Duration</th><th>Waiting</th><th>Vehicles</th><th>Utilization</th><th>Unserved</th><th>TW viol.</th><th>Objective</th><th>Time</th><th /></tr></thead>
                <tbody>
                  {comparison.rows.map((r) => (
                    <tr key={r.problem_type + r.algorithm}>
                      <td>{PROBLEM_LABEL[r.problem_type]}</td><td>{r.label}</td><td><StatusBadge status={r.status} /></td>
                      {r.status === "unsupported" ? <td colSpan={11} className="text-xs text-slate-500">{r.detail}</td> : (
                        <>
                          <td>{((r.total_distance ?? 0) / 1000).toFixed(1)} km</td><td>{((r.total_travel_time ?? 0) / 3600).toFixed(1)} h</td><td>{((r.total_duration ?? 0) / 3600).toFixed(1)} h</td>
                          <td>{((r.total_waiting_time ?? 0) / 60).toFixed(0)} min</td><td>{r.vehicles_used}</td><td>{((r.fleet_utilization ?? 0) * 100).toFixed(0)}%</td>
                          <td className={r.unserved_customers ? "text-amber-400" : ""}>{r.unserved_customers}</td><td>{r.time_window_violations}</td>
                          <td>{r.objective_value?.toLocaleString()}</td><td>{r.execution_time_s?.toFixed(2)} s</td>
                          <td>{r.solution_id && <button className="btn-ghost" onClick={async () => addSolution(await api.solution(r.solution_id!))}>Open</button>}</td>
                        </>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>
          <div className="grid gap-4 lg:grid-cols-2">
            <Section title="Total distance (km)"><Bars data={ok.map((r) => ({ label: lbl(r), value: (r.total_distance ?? 0) / 1000, color: r.unserved_customers ? "#f59e0b" : undefined }))} /></Section>
            <Section title="Unserved customers"><Bars color="#f59e0b" data={ok.map((r) => ({ label: lbl(r), value: r.unserved_customers ?? 0 }))} /></Section>
            <Section title="Total route duration (h)"><Bars color="#a3e635" data={ok.map((r) => ({ label: lbl(r), value: (r.total_duration ?? 0) / 3600 }))} /></Section>
            <Section title="Computation time (s)"><Bars color="#c084fc" data={ok.map((r) => ({ label: lbl(r), value: r.execution_time_s ?? 0 }))} /></Section>
          </div>
          <p className="text-xs text-slate-500">Orange distance bars serve fewer customers, so their distance is not comparable. No algorithm here proves optimality.</p>
        </>
      ) : (
        <Empty>Run the comparison to evaluate baseline, legacy and OR-Tools algorithms side by side.</Empty>
      )}
    </div>
  );
}
