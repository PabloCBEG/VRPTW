import { useRef, useState } from "react";
import { api, hm, parseHm, type Customer, type GeocodeHit } from "../api";
import MapCanvas from "../components/MapCanvas";
import { Section } from "../components/ui";
import { useApp } from "../store";

export default function Deliveries() {
  const { scenario, setScenario, setError } = useApp();
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<GeocodeHit[]>([]);
  const [picking, setPicking] = useState(false);
  const [check, setCheck] = useState<Record<string, string>>({});
  const [importMsg, setImportMsg] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  if (!scenario) return null;

  const setCustomers = (customers: Customer[]) => setScenario({ ...scenario, customers });
  const edit = (id: string, patch: Partial<Customer>) => setCustomers(scenario.customers.map((c) => (c.customer_id === id ? { ...c, ...patch } : c)));
  const nextId = () => {
    let n = scenario.customers.length + 1;
    const ids = new Set(scenario.customers.map((c) => c.customer_id));
    while (ids.has(`N${n}`)) n++;
    return `N${n}`;
  };
  const add = (lat: number, lon: number, address: string) =>
    setCustomers([...scenario.customers, { customer_id: nextId(), name: "", address, latitude: lat, longitude: lon, demand: 10, service_duration: 300, priority: 1, earliest_delivery: null, latest_delivery: null, synthetic: false }]);

  const validate = async () => {
    try {
      const r = await api.validateLocations(scenario.customers.map((c) => ({ id: c.customer_id, latitude: c.latitude, longitude: c.longitude })));
      const m: Record<string, string> = {};
      r.results.forEach((x) => (m[x.id] = x.ok ? `ok (${x.snap_distance_m} m to road)` : x.message));
      setCheck(m);
    } catch (e) {
      setError(String(e));
    }
  };
  const doImport = async (f: File) => {
    try {
      const r = await api.importCustomers(f);
      setCustomers([...scenario.customers, ...r.customers]);
      setImportMsg(`Imported ${r.customers.length} customers${r.errors.length ? `; ${r.errors.length} rows rejected: ${r.errors.slice(0, 3).join("; ")}` : ""}`);
    } catch (e) {
      setError(String(e));
    }
  };

  return (
    <div className="grid gap-4 xl:grid-cols-5">
      <Section className="xl:col-span-3" title={`Delivery destinations (${scenario.customers.length})`}
        actions={<>
          <button className="btn-ghost" onClick={validate}>Validate locations</button>
          <button className="btn-ghost" onClick={() => fileRef.current?.click()}>Import CSV / Excel</button>
          <input ref={fileRef} type="file" accept=".csv,.xlsx,.xlsm,.txt" className="hidden" onChange={(e) => e.target.files?.[0] && doImport(e.target.files[0])} />
        </>}>
        {importMsg && <div className="mb-2 text-xs text-sky-300">{importMsg}</div>}
        <div className="max-h-[70vh] overflow-auto">
          <table className="data">
            <thead><tr><th>ID</th><th>Address</th><th>Demand</th><th>Service (min)</th><th>Priority</th><th>Earliest</th><th>Latest</th><th>Check</th><th /></tr></thead>
            <tbody>
              {scenario.customers.map((c) => (
                <tr key={c.customer_id}>
                  <td className="font-mono text-xs">{c.customer_id}{c.synthetic && <span className="ml-1 text-amber-400" title="synthetic demand / windows">*</span>}</td>
                  <td className="max-w-64 truncate text-xs" title={`${c.latitude}, ${c.longitude}`}>{c.address}</td>
                  <td><input className="input w-16" type="number" min={0} value={c.demand} onChange={(e) => edit(c.customer_id, { demand: +e.target.value })} /></td>
                  <td><input className="input w-16" type="number" min={0} value={Math.round(c.service_duration / 60)} onChange={(e) => edit(c.customer_id, { service_duration: +e.target.value * 60 })} /></td>
                  <td><select className="input w-14" value={c.priority} onChange={(e) => edit(c.customer_id, { priority: +e.target.value })}>{[1, 2, 3, 4, 5].map((p) => <option key={p}>{p}</option>)}</select></td>
                  <td><input className="input w-24" type="time" value={c.earliest_delivery === null ? "" : hm(c.earliest_delivery)} onChange={(e) => edit(c.customer_id, { earliest_delivery: parseHm(e.target.value) })} /></td>
                  <td><input className="input w-24" type="time" value={c.latest_delivery === null ? "" : hm(c.latest_delivery)} onChange={(e) => edit(c.customer_id, { latest_delivery: parseHm(e.target.value) })} /></td>
                  <td className={`text-xs ${check[c.customer_id]?.startsWith("ok") ? "text-emerald-400" : "text-red-400"}`}>{check[c.customer_id] ?? ""}</td>
                  <td><button className="text-xs text-slate-400 hover:text-red-400" onClick={() => setCustomers(scenario.customers.filter((x) => x.customer_id !== c.customer_id))}>✕</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-xs text-slate-500">* synthetic demand, service time and window on a real address. CSV columns: customer_id, address, latitude, longitude, demand, service_duration (s), priority, earliest_delivery, latest_delivery (HH:MM). Rows without coordinates are geocoded.</p>
      </Section>
      <div className="space-y-4 xl:col-span-2">
        <Section title="Add a destination" actions={<button className={picking ? "btn-primary" : "btn-ghost"} onClick={() => setPicking(!picking)}>{picking ? "Click the map…" : "Pick on map"}</button>}>
          <div className="flex gap-2">
            <input className="input" placeholder="Address, e.g. Calle Feria 120" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={async (e) => e.key === "Enter" && setHits((await api.geocode(q)).results)} />
            <button className="btn-ghost" onClick={async () => setHits((await api.geocode(q)).results)}>Geocode</button>
          </div>
          <ul className="mt-2 space-y-1 text-sm">
            {hits.map((h) => (
              <li key={h.label + h.latitude} className="flex items-center justify-between gap-2">
                <span className="truncate">{h.label} <span className="text-xs text-slate-500">{h.source}, score {h.score}</span></span>
                <button className="btn-ghost" onClick={() => { add(h.latitude, h.longitude, h.label); setHits([]); }}>Add</button>
              </li>
            ))}
          </ul>
        </Section>
        <div className="h-[520px]">
          <MapCanvas scenario={scenario} mode="2d"
            onPick={picking ? async ({ lat, lng }) => {
              let address = `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
              try { address = (await api.reverse(lat, lng)).label; } catch { /* keep */ }
              add(lat, lng, address);
            } : undefined} />
        </div>
      </div>
    </div>
  );
}
