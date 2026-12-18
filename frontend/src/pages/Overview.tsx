import { useEffect, useState } from "react";
import { api, PROBLEM_LABEL, type Preset } from "../api";
import { Empty, Kpi, Section, SolutionHeader, SolutionKpis, StatusBadge } from "../components/ui";
import { useApp } from "../store";

export default function Overview() {
  const { scenario, meta, active, solutions, setActive, loadPreset, setScenario, catalog, setError } = useApp();
  const [presets, setPresets] = useState<Preset[]>([]);
  const [gen, setGen] = useState({ customers: 30, vehicles_per_depot: 5, vehicle_capacity: 120, depot_ids: ["CTM-SEVILLA"], time_windows: true, seed: 7 });
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.presets().then(setPresets);
  }, []);

  const generate = async () => {
    setBusy(true);
    try {
      setScenario(await api.generate({ ...gen, name: `Generated (${gen.customers} customers)` }));
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-3">
        <Section title="Scenario" className="lg:col-span-2">
          {scenario ? (
            <div className="space-y-3">
              <div>
                <div className="text-lg font-semibold">{scenario.name}</div>
                <div className="text-sm text-slate-400">{scenario.description}</div>
              </div>
              <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
                <Kpi label="Distribution centres" value={scenario.depots.length} />
                <Kpi label="Vehicles" value={scenario.vehicles.length} sub={`total capacity ${scenario.vehicles.reduce((a, v) => a + v.capacity, 0)}`} />
                <Kpi label="Customers" value={scenario.customers.length} sub={`total demand ${scenario.customers.reduce((a, c) => a + c.demand, 0)}`} />
                <Kpi label="With time windows" value={scenario.customers.filter((c) => c.latest_delivery !== null).length} />
              </div>
              {scenario.customers.some((c) => c.synthetic) && (
                <p className="text-xs text-amber-400/90">
                  Demonstration data: customer addresses and coordinates are real Sevilla address points (Overture Maps); demand, service times, priorities and time windows are synthetic.
                </p>
              )}
            </div>
          ) : (
            <Empty>Loading…</Empty>
          )}
        </Section>
        <Section title="Reference scenarios">
          <div className="space-y-1.5">
            {presets.map((p) => (
              <button key={p.key} className="btn-ghost w-full justify-between text-left" onClick={() => loadPreset(p.key)}>
                <span className="truncate">{p.title}</span>
                <span className="text-xs text-slate-500">{PROBLEM_LABEL[p.problem_type]}</span>
              </button>
            ))}
          </div>
          <div className="mt-4 space-y-2 border-t border-slate-800 pt-3">
            <div className="label">Generate a scenario</div>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <label>Customers<input className="input" type="number" min={1} max={400} value={gen.customers} onChange={(e) => setGen({ ...gen, customers: +e.target.value })} /></label>
              <label>Vehicles / depot<input className="input" type="number" min={1} value={gen.vehicles_per_depot} onChange={(e) => setGen({ ...gen, vehicles_per_depot: +e.target.value })} /></label>
              <label>Capacity<input className="input" type="number" min={1} value={gen.vehicle_capacity} onChange={(e) => setGen({ ...gen, vehicle_capacity: +e.target.value })} /></label>
              <label>Seed<input className="input" type="number" value={gen.seed} onChange={(e) => setGen({ ...gen, seed: +e.target.value })} /></label>
            </div>
            <label className="block text-xs">Depots
              <select multiple className="input h-24" value={gen.depot_ids} onChange={(e) => setGen({ ...gen, depot_ids: Array.from(e.target.selectedOptions).map((o) => o.value) })}>
                {catalog.map((d) => <option key={d.depot_id} value={d.depot_id}>{d.name}</option>)}
              </select>
            </label>
            <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={gen.time_windows} onChange={(e) => setGen({ ...gen, time_windows: e.target.checked })} /> synthetic time windows</label>
            <button className="btn-primary" disabled={busy || !gen.depot_ids.length} onClick={generate}>Generate</button>
          </div>
        </Section>
      </div>

      <Section title="Latest optimisation">
        {active ? (
          <div className="space-y-3">
            <SolutionHeader s={active} />
            <SolutionKpis s={active} scenario={scenario} />
          </div>
        ) : (
          <Empty>No solution yet. Run CVRP or VRPTW optimisation from the sidebar.</Empty>
        )}
      </Section>

      {solutions.length > 1 && (
        <Section title="Solutions on this scenario">
          <table className="data">
            <thead><tr><th>Model</th><th>Algorithm</th><th>Status</th><th>Distance</th><th>Vehicles</th><th>Unserved</th><th /></tr></thead>
            <tbody>
              {solutions.map((s) => (
                <tr key={s.solution_id}>
                  <td>{PROBLEM_LABEL[s.problem_type]}</td><td>{s.algorithm_label}</td><td><StatusBadge status={s.status} /></td>
                  <td>{(s.metrics.total_distance / 1000).toFixed(1)} km</td><td>{s.metrics.vehicles_used}</td><td>{s.metrics.unserved_customers}</td>
                  <td><button className="btn-ghost" onClick={() => setActive(s.solution_id)}>Show</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>
      )}

      {meta && (
        <Section title="Road network">
          <div className="text-xs text-slate-400">
            {meta.road_network.source}, release {meta.road_network.release}: {meta.road_network.nodes.toLocaleString()} junctions, {meta.road_network.edges.toLocaleString()} drivable road segments with one-way restrictions and legal speed limits (×{meta.road_network.speed_factor} urban traffic factor). Storage: {meta.storage}.
          </div>
        </Section>
      )}
    </div>
  );
}
