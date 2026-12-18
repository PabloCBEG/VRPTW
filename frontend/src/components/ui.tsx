import type { ReactNode } from "react";
import { colorFor, dur, hm, km, pct, PROBLEM_LABEL, type RouteSolution, type ScenarioData, type Solution } from "../api";

export function Kpi({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "good" | "bad" | "warn" }) {
  const c = tone === "good" ? "text-emerald-400" : tone === "bad" ? "text-red-400" : tone === "warn" ? "text-amber-400" : "text-slate-50";
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 px-3 py-2.5">
      <div className="text-[11px] font-medium uppercase tracking-wide text-slate-400">{label}</div>
      <div className={`mt-0.5 text-xl font-semibold tabular-nums ${c}`}>{value}</div>
      {sub && <div className="text-xs text-slate-500">{sub}</div>}
    </div>
  );
}

export function Section({ title, actions, children, className }: { title: string; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className ?? ""}`}>
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-100">{title}</h2>
        <div className="flex flex-wrap gap-2">{actions}</div>
      </div>
      {children}
    </section>
  );
}

const STATUS_STYLE: Record<string, string> = {
  optimal: "bg-emerald-500/20 text-emerald-300",
  feasible: "bg-emerald-500/20 text-emerald-300",
  partial: "bg-amber-500/20 text-amber-300",
  infeasible: "bg-red-500/20 text-red-300",
  no_solution: "bg-red-500/20 text-red-300",
  proven_infeasible: "bg-red-500/20 text-red-300",
  unsupported: "bg-slate-700 text-slate-300",
};

export function StatusBadge({ status }: { status: string }) {
  return <span className={`rounded px-1.5 py-0.5 text-xs font-medium ${STATUS_STYLE[status] ?? "bg-slate-700"}`}>{status.replace("_", " ")}</span>;
}

export function SolutionKpis({ s, scenario }: { s: Solution; scenario: ScenarioData | null }) {
  const m = s.metrics;
  return (
    <div className="grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-6">
      <Kpi label="Vehicles used" value={`${m.vehicles_used}/${m.vehicles_available}`} />
      <Kpi label="Customers" value={m.customers} sub={`${scenario?.depots.length ?? 0} depots`} />
      <Kpi label="Total distance" value={km(m.total_distance)} />
      <Kpi label="Travel time" value={dur(m.total_travel_time)} />
      <Kpi label="Waiting time" value={dur(m.total_waiting_time)} />
      <Kpi label="Fleet utilization" value={pct(m.fleet_utilization)} sub="load / capacity of used vehicles" />
      <Kpi label="Deliveries / vehicle" value={m.average_deliveries_per_vehicle.toFixed(1)} />
      <Kpi label="Operational cost" value={`€${m.total_cost.toFixed(0)}`} sub="fixed + per-km" />
      <Kpi label="Unserved" value={m.unserved_customers} tone={m.unserved_customers ? "warn" : "good"} />
      <Kpi label="TW violations" value={m.time_window_violations} tone={m.time_window_violations ? "bad" : "good"} />
      <Kpi label="Objective" value={m.objective_value.toLocaleString()} sub={s.config.objective} />
      <Kpi label="Solver time" value={`${m.execution_time_s.toFixed(2)} s`} />
    </div>
  );
}

export function SolutionHeader({ s }: { s: Solution }) {
  return (
    <div className="space-y-1 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold text-slate-100">{s.algorithm_label}</span>
        <span className="text-slate-500">·</span>
        <span className="text-slate-300">{PROBLEM_LABEL[s.problem_type]}</span>
        <StatusBadge status={s.status} />
      </div>
      <div className="text-xs text-slate-400">{s.status_detail} {s.optimality_note}</div>
      <div className="text-xs text-slate-500">Distances: {s.routing_source}</div>
      {s.warnings.length > 0 && <ul className="text-xs text-amber-400">{s.warnings.map((w) => <li key={w}>⚠ {w}</li>)}</ul>}
    </div>
  );
}

export function RouteTable({ s, selected, onSelect }: { s: Solution; selected?: string | null; onSelect?: (id: string) => void }) {
  const tw = s.problem_type === "vrptw" || s.problem_type === "mdvrptw";
  return (
    <div className="overflow-auto">
      <table className="data">
        <thead>
          <tr>
            <th>Vehicle</th><th>Depot</th><th>Stops</th><th>Distance</th><th>Duration</th><th>Load</th><th>Util.</th>
            {tw && <><th>Start</th><th>End</th><th>Wait</th><th>TW</th></>}<th>Status</th>
          </tr>
        </thead>
        <tbody>
          {s.routes.map((r, i) => (
            <tr key={r.vehicle_id} onClick={() => onSelect?.(r.vehicle_id)} className={`cursor-pointer hover:bg-slate-800/60 ${selected === r.vehicle_id ? "bg-slate-800" : ""}`}>
              <td><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full" style={{ background: colorFor(i) }} />{r.vehicle_id}</td>
              <td>{r.depot_id}</td>
              <td>{r.ordered_customers.length}</td>
              <td>{km(r.total_distance)}</td>
              <td>{dur(r.estimated_duration)}</td>
              <td>{r.total_demand}/{r.vehicle_capacity}</td>
              <td>{pct(r.vehicle_utilization)}</td>
              {tw && <><td>{hm(r.start_time)}</td><td>{hm(r.end_time)}</td><td>{dur(r.waiting_time)}</td><td>{r.time_window_violations ? <span className="text-red-400">{r.time_window_violations}</span> : "ok"}</td></>}
              <td><StatusBadge status={r.feasibility_status} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      {s.unserved.length > 0 && (
        <div className="mt-3 text-xs">
          <div className="mb-1 font-medium text-amber-400">Unserved customers ({s.unserved.length})</div>
          <ul className="space-y-0.5 text-slate-300">{s.unserved.map((c) => <li key={c}><b>{c}</b>: {s.unserved_reasons[c]}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

export function VehicleCard({ r, index, s }: { r: RouteSolution; index: number; s: Solution }) {
  const tw = s.problem_type === "vrptw" || s.problem_type === "mdvrptw";
  return (
    <div className="space-y-2 text-sm">
      <div className="flex items-center gap-2">
        <span className="h-3 w-3 rounded-full" style={{ background: colorFor(index) }} />
        <span className="font-semibold">{r.vehicle_id}</span>
        <StatusBadge status={r.feasibility_status} />
      </div>
      <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
        <dt className="text-slate-400">Starting depot</dt><dd>{r.depot_id}</dd>
        <dt className="text-slate-400">Total distance</dt><dd>{km(r.total_distance)}</dd>
        <dt className="text-slate-400">Estimated duration</dt><dd>{dur(r.estimated_duration)}</dd>
        <dt className="text-slate-400">Total demand</dt><dd>{r.total_demand}</dd>
        <dt className="text-slate-400">Capacity utilization</dt><dd>{pct(r.vehicle_utilization)} of {r.vehicle_capacity}</dd>
        <dt className="text-slate-400">Waiting time</dt><dd>{tw ? dur(r.waiting_time) : "n/a (CVRP)"}</dd>
        <dt className="text-slate-400">Time-window feasibility</dt>
        <dd>{tw ? (r.time_window_violations ? <span className="text-red-400">{r.time_window_violations} violations</span> : <span className="text-emerald-400">all met</span>) : "n/a (CVRP)"}</dd>
      </dl>
      <div>
        <div className="label mb-1">Delivery sequence</div>
        <ol className="max-h-56 space-y-0.5 overflow-auto text-xs">
          <li className="text-slate-400">{tw ? hm(r.start_time) : ""} depart {r.depot_id}</li>
          {r.stops.map((st, i) => (
            <li key={st.customer_id} className="flex justify-between gap-2">
              <span>{i + 1}. {st.customer_id}</span>
              {tw && <span className="tabular-nums text-slate-400">{hm(st.service_start)}{st.earliest !== null || st.latest !== null ? ` [${hm(st.earliest)}–${hm(st.latest)}]` : ""}{st.waiting > 0 ? ` +${Math.round(st.waiting / 60)}′ wait` : ""}</span>}
            </li>
          ))}
          <li className="text-slate-400">{tw ? hm(r.end_time) : ""} back at {r.depot_id}</li>
        </ol>
      </div>
      {r.violations.length > 0 && <ul className="text-xs text-red-400">{r.violations.map((v) => <li key={v}>{v}</li>)}</ul>}
    </div>
  );
}

export function Bars({ data, unit, color = "#38bdf8", max }: { data: { label: string; value: number; color?: string }[]; unit?: string; color?: string; max?: number }) {
  const m = max ?? Math.max(1, ...data.map((d) => d.value));
  return (
    <div className="space-y-1">
      {data.map((d) => (
        <div key={d.label} className="flex items-center gap-2 text-xs">
          <div className="w-40 shrink-0 truncate text-slate-300" title={d.label}>{d.label}</div>
          <div className="h-3.5 flex-1 rounded bg-slate-800">
            <div className="h-3.5 rounded" style={{ width: `${Math.min(100, (100 * d.value) / m)}%`, background: d.color ?? color }} />
          </div>
          <div className="w-20 shrink-0 text-right tabular-nums text-slate-300">{Number.isInteger(d.value) ? d.value : d.value.toFixed(1)}{unit ?? ""}</div>
        </div>
      ))}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-lg border border-dashed border-slate-700 p-6 text-center text-sm text-slate-400">{children}</div>;
}
