import { useEffect, useState } from "react";
import Analytics from "./pages/Analytics";
import Comparison from "./pages/Comparison";
import Deliveries from "./pages/Deliveries";
import Depots from "./pages/Depots";
import Fleet from "./pages/Fleet";
import Optimize from "./pages/Optimize";
import Overview from "./pages/Overview";
import RouteView from "./pages/RouteView";
import { useApp } from "./store";

const SECTIONS = [
  { key: "overview", label: "Overview" },
  { key: "depots", label: "Distribution Centers" },
  { key: "deliveries", label: "Delivery Management" },
  { key: "fleet", label: "Fleet Management" },
  { key: "cvrp", label: "CVRP Optimization" },
  { key: "vrptw", label: "VRPTW Optimization" },
  { key: "map", label: "2D Map" },
  { key: "sim", label: "3D Simulator" },
  { key: "compare", label: "Algorithm Comparison" },
  { key: "analytics", label: "Performance Analytics" },
] as const;
type Key = (typeof SECTIONS)[number]["key"];

export default function App() {
  const [page, setPage] = useState<Key>(() => (location.hash.slice(1) as Key) || "overview");
  const { scenario, error, setError } = useApp();
  useEffect(() => {
    location.hash = page;
  }, [page]);
  useEffect(() => {
    const f = () => setPage((location.hash.slice(1) as Key) || "overview");
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  const title = SECTIONS.find((s) => s.key === page)?.label;

  return (
    <div className="flex h-full text-slate-100">
      <nav className="flex w-56 shrink-0 flex-col border-r border-slate-800 bg-slate-950 p-3">
        <div className="mb-5 px-2">
          <div className="text-sm font-bold tracking-tight">Sevilla Logistics</div>
          <div className="text-xs text-slate-500">CVRP · VRPTW optimizer</div>
        </div>
        {SECTIONS.map((s, i) => (
          <button key={s.key} onClick={() => setPage(s.key)}
            className={`mb-0.5 flex items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm ${page === s.key ? "bg-sky-500/15 text-sky-300" : "text-slate-300 hover:bg-slate-900"}`}>
            <span className="w-4 text-right text-[11px] text-slate-500">{i + 1}</span>{s.label}
          </button>
        ))}
        <div className="mt-auto px-2 text-[10px] leading-snug text-slate-600">Road data © OpenStreetMap contributors via Overture Maps (ODbL). No result is presented as optimal unless proven.</div>
      </nav>
      <main className="min-w-0 flex-1 overflow-auto">
        <header className="sticky top-0 z-10 flex items-center justify-between border-b border-slate-800 bg-slate-950/90 px-5 py-3 backdrop-blur">
          <h1 className="text-base font-semibold">{title}</h1>
          <div className="truncate text-xs text-slate-400">{scenario ? `${scenario.name} · ${scenario.depots.length} depots · ${scenario.vehicles.length} vehicles · ${scenario.customers.length} customers` : ""}</div>
        </header>
        {error && (
          <div className="mx-5 mt-3 flex items-start justify-between rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-sm text-red-200">
            <span>{error}</span><button onClick={() => setError(null)}>✕</button>
          </div>
        )}
        <div className="p-5">
          {page === "overview" && <Overview />}
          {page === "depots" && <Depots />}
          {page === "deliveries" && <Deliveries />}
          {page === "fleet" && <Fleet />}
          {page === "cvrp" && <Optimize key="cvrp" family="cvrp" />}
          {page === "vrptw" && <Optimize key="vrptw" family="vrptw" />}
          {page === "map" && <RouteView initialMode="2d" />}
          {page === "sim" && <RouteView initialMode="3d" />}
          {page === "compare" && <Comparison />}
          {page === "analytics" && <Analytics />}
        </div>
      </main>
    </div>
  );
}
