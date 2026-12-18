import { useState } from "react";
import { api, hm, parseHm, VERIFICATION_COLOR, VERIFICATION_LABEL, type Depot, type GeocodeHit } from "../api";
import MapCanvas from "../components/MapCanvas";
import { Section } from "../components/ui";
import { useApp } from "../store";

export default function Depots() {
  const { scenario, setScenario, catalog, catalogAbout, setError } = useApp();
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<GeocodeHit[]>([]);
  const [picking, setPicking] = useState(false);
  if (!scenario) return null;
  const inScenario = new Set(scenario.depots.map((d) => d.depot_id));

  const update = (depots: Depot[]) => {
    const ids = new Set(depots.map((d) => d.depot_id));
    setScenario({ ...scenario, depots, vehicles: scenario.vehicles.filter((v) => ids.has(v.depot_id)) });
  };
  const toggle = (d: Depot) => {
    if (inScenario.has(d.depot_id)) update(scenario.depots.filter((x) => x.depot_id !== d.depot_id));
    else {
      const add = { ...d, opening_time: 8 * 3600, closing_time: 18 * 3600 };
      const vehicles = [...scenario.vehicles, ...[1, 2, 3].map((i) => ({ vehicle_id: `${d.depot_id}-V${String(i).padStart(2, "0")}`, depot_id: d.depot_id, capacity: 120, vehicle_type: "van", maximum_distance: null, maximum_duration: null, operating_cost: 100, cost_per_km: 0.35, average_speed: null, shift_start: null, shift_end: null }))];
      setScenario({ ...scenario, depots: [...scenario.depots, add], vehicles });
    }
  };
  const addCustom = (lat: number, lon: number, address: string) => {
    const n = scenario.depots.filter((d) => d.verification === "custom").length + 1;
    const d: Depot = { depot_id: `CUSTOM-${n}`, name: `Custom depot ${n}`, address, latitude: lat, longitude: lon, opening_time: 8 * 3600, closing_time: 18 * 3600, verification: "custom", evidence: [], notes: "Created by the user." };
    setScenario({ ...scenario, depots: [...scenario.depots, d], vehicles: [...scenario.vehicles, { vehicle_id: `${d.depot_id}-V01`, depot_id: d.depot_id, capacity: 120, vehicle_type: "van", maximum_distance: null, maximum_duration: null, operating_cost: 100, cost_per_km: 0.35, average_speed: null, shift_start: null, shift_end: null }] });
  };
  const search = async () => {
    try {
      setHits((await api.geocode(q)).results);
    } catch (e) {
      setError(String(e));
    }
  };
  const edit = (id: string, patch: Partial<Depot>) => update(scenario.depots.map((d) => (d.depot_id === id ? { ...d, ...patch } : d)));

  return (
    <div className="grid gap-4 xl:grid-cols-5">
      <div className="space-y-4 xl:col-span-3">
        <Section title="Depots in this scenario">
          <table className="data">
            <thead><tr><th>ID</th><th>Name / address</th><th>Status</th><th>Opens</th><th>Closes</th><th>Vehicles</th><th>Capacity</th><th /></tr></thead>
            <tbody>
              {scenario.depots.map((d) => {
                const vs = scenario.vehicles.filter((v) => v.depot_id === d.depot_id);
                return (
                  <tr key={d.depot_id}>
                    <td className="font-mono text-xs">{d.depot_id}</td>
                    <td><div>{d.name}</div><div className="text-xs text-slate-500">{d.address} · {d.latitude.toFixed(5)}, {d.longitude.toFixed(5)}</div></td>
                    <td><span className="text-xs" style={{ color: VERIFICATION_COLOR[d.verification] }}>{VERIFICATION_LABEL[d.verification]}</span></td>
                    <td><input className="input w-20" type="time" value={hm(d.opening_time)} onChange={(e) => edit(d.depot_id, { opening_time: parseHm(e.target.value) ?? d.opening_time })} /></td>
                    <td><input className="input w-20" type="time" value={hm(d.closing_time)} onChange={(e) => edit(d.depot_id, { closing_time: parseHm(e.target.value) ?? d.closing_time })} /></td>
                    <td>{vs.length}</td>
                    <td>{vs.reduce((a, v) => a + v.capacity, 0)}</td>
                    <td><button className="btn-ghost" onClick={() => toggle(d)}>Remove</button></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Section>
        <Section title="Sevilla logistics locations (catalogue)">
          <p className="mb-3 text-xs text-slate-400">{catalogAbout}</p>
          <div className="space-y-2">
            {catalog.map((d) => (
              <div key={d.depot_id} className="flex items-start gap-3 rounded-lg border border-slate-800 p-2.5">
                <span className="mt-1 h-3 w-3 shrink-0 rounded-full" style={{ background: VERIFICATION_COLOR[d.verification] }} />
                <div className="min-w-0 flex-1 text-sm">
                  <div className="font-medium">{d.name} <span className="ml-1 text-xs" style={{ color: VERIFICATION_COLOR[d.verification] }}>{VERIFICATION_LABEL[d.verification]}</span></div>
                  <div className="text-xs text-slate-400">{d.address}</div>
                  <div className="text-xs text-slate-500">{d.notes}</div>
                  <div className="mt-0.5 flex flex-wrap gap-2 text-xs">
                    {d.evidence.map((e) => (e.startsWith("http") ? <a key={e} className="text-sky-400 hover:underline" href={e} target="_blank" rel="noreferrer">{new URL(e).hostname}</a> : <span key={e} className="text-slate-500">{e}</span>))}
                  </div>
                </div>
                <button className="btn-ghost shrink-0" onClick={() => toggle(d)}>{inScenario.has(d.depot_id) ? "Remove" : "Add"}</button>
              </div>
            ))}
          </div>
        </Section>
      </div>
      <div className="space-y-4 xl:col-span-2">
        <Section title="Create a custom depot" actions={<button className={picking ? "btn-primary" : "btn-ghost"} onClick={() => setPicking(!picking)}>{picking ? "Click the map…" : "Pick on map"}</button>}>
          <div className="flex gap-2">
            <input className="input" placeholder="Address, e.g. Avenida de la Raza 8" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && search()} />
            <button className="btn-ghost" onClick={search}>Search</button>
          </div>
          <ul className="mt-2 space-y-1 text-sm">
            {hits.map((h) => (
              <li key={h.label + h.latitude} className="flex items-center justify-between gap-2">
                <span className="truncate">{h.label} <span className="text-xs text-slate-500">({h.source})</span></span>
                <button className="btn-ghost" onClick={() => { addCustom(h.latitude, h.longitude, h.label); setHits([]); }}>Add</button>
              </li>
            ))}
          </ul>
        </Section>
        <div className="h-[520px]">
          <MapCanvas scenario={scenario} mode="2d" catalog={catalog}
            onPick={picking ? async ({ lat, lng }) => {
              setPicking(false);
              let address = `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
              try { address = (await api.reverse(lat, lng)).label; } catch { /* keep coordinates */ }
              addCustom(lat, lng, address);
            } : undefined} />
        </div>
      </div>
    </div>
  );
}
