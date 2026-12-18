import { useEffect, useMemo, useRef, useState } from "react";
import { colorFor, dur, hm, km, PROBLEM_LABEL } from "../api";
import MapCanvas from "../components/MapCanvas";
import { Empty, StatusBadge, VehicleCard } from "../components/ui";
import { useApp } from "../store";

const SPEEDS = [10, 30, 60, 120, 300, 600];

export default function RouteView({ initialMode }: { initialMode: "2d" | "3d" }) {
  const { scenario, active, solutions, setActive, basemap, setBasemap } = useApp();
  const [mode, setMode] = useState<"2d" | "3d">(initialMode);
  const [selected, setSelected] = useState<string | null>(null);
  const [onlySelected, setOnlySelected] = useState(false);
  const [follow, setFollow] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(120);
  const [animate, setAnimate] = useState(initialMode === "3d");
  useEffect(() => setMode(initialMode), [initialMode]);

  const span = useMemo(() => {
    if (!active?.routes.length) return { start: 0, end: 1 };
    return { start: Math.min(...active.routes.map((r) => r.start_time)), end: Math.max(...active.routes.map((r) => r.end_time)) };
  }, [active]);
  const [t, setT] = useState(span.start);
  useEffect(() => {
    setT(span.start);
    setPlaying(false);
  }, [span.start, active?.solution_id]);

  const last = useRef<number | null>(null);
  useEffect(() => {
    if (!playing) {
      last.current = null;
      return;
    }
    let raf = 0;
    const step = (now: number) => {
      if (last.current !== null) {
        const dt = ((now - last.current) / 1000) * speed;
        setT((prev) => {
          const next = prev + dt;
          if (next >= span.end) {
            setPlaying(false);
            return span.end;
          }
          return next;
        });
      }
      last.current = now;
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [playing, speed, span.end]);

  if (!scenario) return null;
  const route = active?.routes.find((r) => r.vehicle_id === selected);
  const routeIdx = active?.routes.findIndex((r) => r.vehicle_id === selected) ?? -1;
  const isTW = active?.problem_type === "vrptw" || active?.problem_type === "mdvrptw";

  return (
    <div className="flex h-[calc(100vh-7rem)] gap-4">
      <div className="relative min-w-0 flex-1">
        <MapCanvas scenario={scenario} solution={active} mode={mode} highlight={selected} onlyHighlighted={onlySelected}
          simTime={animate ? t : null} follow={follow} onSelectVehicle={setSelected} className="h-full w-full" />
        <div className="absolute left-3 top-3 flex flex-wrap gap-2">
          <div className="flex overflow-hidden rounded-lg border border-slate-700 bg-slate-900/90 text-sm">
            {(["2d", "3d"] as const).map((m) => (
              <button key={m} className={`px-3 py-1.5 ${mode === m ? "bg-sky-500 text-slate-950" : "text-slate-200"}`} onClick={() => setMode(m)}>{m.toUpperCase()}</button>
            ))}
          </div>
          <select className="rounded-lg border border-slate-700 bg-slate-900/90 px-2 text-sm" value={basemap} onChange={(e) => setBasemap(e.target.value as "online" | "offline")}>
            <option value="online">Basemap: OpenFreeMap (online)</option>
            <option value="offline">Basemap: local OSM roads + buildings</option>
          </select>
        </div>
        {active && (
          <div className="absolute bottom-6 left-1/2 w-[min(720px,90%)] -translate-x-1/2 rounded-xl border border-slate-700 bg-slate-900/90 p-3 text-sm shadow-xl">
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={animate} onChange={(e) => setAnimate(e.target.checked)} /> animate</label>
              <button className="btn-primary" disabled={!animate} onClick={() => { if (t >= span.end) setT(span.start); setPlaying(!playing); }}>{playing ? "Pause" : "Play"}</button>
              <button className="btn-ghost" disabled={!animate} onClick={() => { setT(span.start); setPlaying(false); }}>Restart</button>
              <input type="range" className="flex-1" min={span.start} max={span.end} step={1} value={t} disabled={!animate} onChange={(e) => setT(+e.target.value)} />
              <span className="w-12 tabular-nums">{isTW ? hm(t) : `+${hm(t)}`}</span>
              <select className="input w-20" value={speed} onChange={(e) => setSpeed(+e.target.value)}>{SPEEDS.map((s) => <option key={s} value={s}>{s}×</option>)}</select>
            </div>
            {!isTW && <div className="mt-1 text-[11px] text-slate-500">CVRP has no clock: the timeline shows driving time from departure, without service or waiting.</div>}
          </div>
        )}
      </div>
      <aside className="w-80 shrink-0 space-y-3 overflow-auto">
        {!active ? (
          <Empty>Run an optimisation to see routes.</Empty>
        ) : (
          <>
            {solutions.length > 1 && (
              <select className="input" value={active.solution_id} onChange={(e) => setActive(e.target.value)}>
                {solutions.map((s) => <option key={s.solution_id} value={s.solution_id}>{PROBLEM_LABEL[s.problem_type]} · {s.algorithm_label}</option>)}
              </select>
            )}
            <div className="card space-y-1 text-xs">
              <div className="flex items-center gap-2 text-sm font-semibold">{PROBLEM_LABEL[active.problem_type]} <StatusBadge status={active.status} /></div>
              <div className="text-slate-400">{active.algorithm_label}</div>
              <div>{km(active.metrics.total_distance)} · {dur(active.metrics.total_duration)} · {active.metrics.vehicles_used} vehicles · {active.metrics.unserved_customers} unserved</div>
              <div className="text-slate-500">Lines are the exact road paths returned by the solver.</div>
            </div>
            <div className="card">
              <div className="mb-2 flex items-center justify-between">
                <div className="label">Fleet</div>
                <div className="flex gap-2 text-xs">
                  <label className="flex items-center gap-1"><input type="checkbox" checked={onlySelected} disabled={!selected} onChange={(e) => setOnlySelected(e.target.checked)} /> only selected</label>
                  <label className="flex items-center gap-1"><input type="checkbox" checked={follow} disabled={!selected} onChange={(e) => setFollow(e.target.checked)} /> follow</label>
                </div>
              </div>
              <button className={`mb-1 w-full rounded px-2 py-1 text-left text-xs ${!selected ? "bg-slate-800" : "hover:bg-slate-800/60"}`} onClick={() => setSelected(null)}>Full fleet</button>
              {active.routes.map((r, i) => (
                <button key={r.vehicle_id} className={`flex w-full items-center justify-between rounded px-2 py-1 text-xs ${selected === r.vehicle_id ? "bg-slate-800" : "hover:bg-slate-800/60"}`} onClick={() => setSelected(r.vehicle_id)}>
                  <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full" style={{ background: colorFor(i) }} />{r.vehicle_id}</span>
                  <span className="tabular-nums text-slate-400">{r.ordered_customers.length} stops · {km(r.total_distance)}</span>
                </button>
              ))}
            </div>
            {route && <div className="card"><VehicleCard r={route} index={routeIdx} s={active} /></div>}
          </>
        )}
      </aside>
    </div>
  );
}
