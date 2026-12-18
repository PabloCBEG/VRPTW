import { hm, parseHm, type Vehicle } from "../api";
import { Section } from "../components/ui";
import { useApp } from "../store";

export default function Fleet() {
  const { scenario, setScenario } = useApp();
  if (!scenario) return null;
  const setVehicles = (vehicles: Vehicle[]) => setScenario({ ...scenario, vehicles });
  const edit = (id: string, patch: Partial<Vehicle>) => setVehicles(scenario.vehicles.map((v) => (v.vehicle_id === id ? { ...v, ...patch } : v)));
  const add = (depot_id: string) => {
    const n = scenario.vehicles.filter((v) => v.depot_id === depot_id).length + 1;
    let id = `${depot_id}-V${String(n).padStart(2, "0")}`;
    while (scenario.vehicles.some((v) => v.vehicle_id === id)) id += "b";
    setVehicles([...scenario.vehicles, { vehicle_id: id, depot_id, capacity: 120, vehicle_type: "van", maximum_distance: null, maximum_duration: null, operating_cost: 100, cost_per_km: 0.35, average_speed: null, shift_start: null, shift_end: null }]);
  };
  const total = scenario.vehicles.reduce((a, v) => a + v.capacity, 0);
  const demand = scenario.customers.reduce((a, c) => a + c.demand, 0);

  return (
    <div className="space-y-4">
      <div className={`text-sm ${total < demand ? "text-red-400" : "text-slate-400"}`}>
        Fleet capacity {total} vs. total demand {demand}{total < demand ? ": some customers must stay unserved." : "."}
      </div>
      {scenario.depots.map((d) => (
        <Section key={d.depot_id} title={`${d.name} (${d.depot_id})`} actions={<button className="btn-ghost" onClick={() => add(d.depot_id)}>Add vehicle</button>}>
          <table className="data">
            <thead><tr><th>Vehicle</th><th>Type</th><th>Capacity</th><th>Max km</th><th>Max hours</th><th>Fixed €</th><th>€/km</th><th>Shift start</th><th>Shift end</th><th /></tr></thead>
            <tbody>
              {scenario.vehicles.filter((v) => v.depot_id === d.depot_id).map((v) => (
                <tr key={v.vehicle_id}>
                  <td className="font-mono text-xs">{v.vehicle_id}</td>
                  <td><select className="input w-24" value={v.vehicle_type} onChange={(e) => edit(v.vehicle_id, { vehicle_type: e.target.value })}>{["van", "truck", "e-cargo-bike", "e-van"].map((t) => <option key={t}>{t}</option>)}</select></td>
                  <td><input className="input w-20" type="number" min={1} value={v.capacity} onChange={(e) => edit(v.vehicle_id, { capacity: Math.max(1, +e.target.value) })} /></td>
                  <td><input className="input w-20" type="number" min={0} placeholder="–" value={v.maximum_distance ? v.maximum_distance / 1000 : ""} onChange={(e) => edit(v.vehicle_id, { maximum_distance: e.target.value ? +e.target.value * 1000 : null })} /></td>
                  <td><input className="input w-20" type="number" min={0} step={0.5} placeholder="–" value={v.maximum_duration ? v.maximum_duration / 3600 : ""} onChange={(e) => edit(v.vehicle_id, { maximum_duration: e.target.value ? Math.round(+e.target.value * 3600) : null })} /></td>
                  <td><input className="input w-20" type="number" min={0} value={v.operating_cost} onChange={(e) => edit(v.vehicle_id, { operating_cost: +e.target.value })} /></td>
                  <td><input className="input w-20" type="number" min={0} step={0.05} value={v.cost_per_km} onChange={(e) => edit(v.vehicle_id, { cost_per_km: +e.target.value })} /></td>
                  <td><input className="input w-24" type="time" value={v.shift_start === null ? hm(d.opening_time) : hm(v.shift_start)} onChange={(e) => edit(v.vehicle_id, { shift_start: parseHm(e.target.value) })} /></td>
                  <td><input className="input w-24" type="time" value={v.shift_end === null ? hm(d.closing_time) : hm(v.shift_end)} onChange={(e) => edit(v.vehicle_id, { shift_end: parseHm(e.target.value) })} /></td>
                  <td><button className="text-xs text-slate-400 hover:text-red-400" onClick={() => setVehicles(scenario.vehicles.filter((x) => x.vehicle_id !== v.vehicle_id))}>✕</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>
      ))}
      <p className="text-xs text-slate-500">Shift times apply to VRPTW only. The same vehicles feed CVRP and VRPTW, so both models always plan with identical fleet records.</p>
    </div>
  );
}
