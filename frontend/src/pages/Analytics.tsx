import { useMemo } from "react";
import { colorFor, hm, PROBLEM_LABEL } from "../api";
import { Bars, Empty, Section, SolutionKpis } from "../components/ui";
import { useApp } from "../store";

export default function Analytics() {
  const { active, scenario } = useApp();
  const tw = active?.problem_type === "vrptw" || active?.problem_type === "mdvrptw";

  const slack = useMemo(() => {
    if (!active || !tw) return [];
    const buckets = [0, 15, 30, 60, 120, 240];
    const counts = buckets.map(() => 0);
    active.routes.forEach((r) => r.stops.forEach((s) => {
      if (s.latest === null) return;
      const m = (s.latest - s.service_start) / 60;
      let i = buckets.length - 1;
      while (i > 0 && m < buckets[i]) i--;
      counts[i]++;
    }));
    return buckets.map((b, i) => ({ label: i + 1 < buckets.length ? `${b}–${buckets[i + 1]} min before window end` : `> ${b} min`, value: counts[i] }));
  }, [active, tw]);

  if (!active) return <Empty>Run an optimisation first.</Empty>;
  const routes = active.routes;
  return (
    <div className="space-y-4">
      <Section title={`Performance analytics · ${PROBLEM_LABEL[active.problem_type]} · ${active.algorithm_label}`}>
        <SolutionKpis s={active} scenario={scenario} />
      </Section>
      <div className="grid gap-4 lg:grid-cols-2">
        <Section title="Capacity utilization per vehicle (%)"><Bars max={100} data={routes.map((r, i) => ({ label: r.vehicle_id, value: Math.round(r.vehicle_utilization * 100), color: colorFor(i) }))} unit="%" /></Section>
        <Section title="Distance per vehicle (km)"><Bars data={routes.map((r, i) => ({ label: r.vehicle_id, value: r.total_distance / 1000, color: colorFor(i) }))} /></Section>
        <Section title="Deliveries per vehicle"><Bars data={routes.map((r, i) => ({ label: r.vehicle_id, value: r.ordered_customers.length, color: colorFor(i) }))} /></Section>
        <Section title={tw ? "Time split per vehicle (h): travel / service / waiting" : "Travel time per vehicle (h)"}>
          <div className="space-y-1">
            {routes.map((r) => {
              const total = Math.max(1, r.travel_time + r.service_time + r.waiting_time);
              return (
                <div key={r.vehicle_id} className="flex items-center gap-2 text-xs">
                  <div className="w-40 truncate text-slate-300">{r.vehicle_id}</div>
                  <div className="flex h-3.5 flex-1 overflow-hidden rounded bg-slate-800">
                    <div style={{ width: `${(100 * r.travel_time) / total}%` }} className="bg-sky-400" />
                    <div style={{ width: `${(100 * r.service_time) / total}%` }} className="bg-emerald-400" />
                    <div style={{ width: `${(100 * r.waiting_time) / total}%` }} className="bg-amber-400" />
                  </div>
                  <div className="w-16 text-right tabular-nums">{(total / 3600).toFixed(1)} h</div>
                </div>
              );
            })}
            {tw && <div className="pt-1 text-[11px] text-slate-500"><span className="text-sky-400">■</span> travel <span className="text-emerald-400">■</span> service <span className="text-amber-400">■</span> waiting</div>}
          </div>
        </Section>
        {tw && <Section title="Time-window slack at service start"><Bars color="#2dd4bf" data={slack} /></Section>}
        {tw && (
          <Section title="Vehicle timelines">
            <div className="space-y-1 text-xs">
              {routes.map((r, i) => (
                <div key={r.vehicle_id} className="flex items-center gap-2">
                  <div className="w-40 truncate">{r.vehicle_id}</div>
                  <div className="relative h-3 flex-1 rounded bg-slate-800">
                    <div className="absolute h-3 rounded" style={{ left: `${((r.start_time - 6 * 3600) / (16 * 3600)) * 100}%`, width: `${((r.end_time - r.start_time) / (16 * 3600)) * 100}%`, background: colorFor(i) }} />
                  </div>
                  <div className="w-24 text-right tabular-nums text-slate-400">{hm(r.start_time)}–{hm(r.end_time)}</div>
                </div>
              ))}
              <div className="flex justify-between pl-42 text-[10px] text-slate-500"><span>06:00</span><span>14:00</span><span>22:00</span></div>
            </div>
          </Section>
        )}
      </div>
    </div>
  );
}
