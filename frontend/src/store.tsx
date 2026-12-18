import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  api,
  type CompareRow,
  type Depot,
  type Meta,
  type OptimizationConfig,
  type ProblemType,
  type ScenarioData,
  type Solution,
} from "./api";

export const defaultConfig = (problem_type: ProblemType): OptimizationConfig => ({
  problem_type,
  algorithm: "ortools",
  objective: "distance",
  time_limit_s: 5,
  seed: 0,
  allow_unserved: true,
  unserved_penalty: 1_000_000,
  routing: "road",
  options: {},
});

interface Ctx {
  meta: Meta | null;
  catalog: Depot[];
  catalogAbout: string;
  scenario: ScenarioData | null;
  setScenario: (s: ScenarioData) => void;
  scenarioVersion: number;
  solutions: Solution[];
  addSolution: (s: Solution) => void;
  clearSolutions: () => void;
  active: Solution | null;
  setActive: (id: string | null) => void;
  comparison: { note: string; rows: CompareRow[] } | null;
  setComparison: (c: { note: string; rows: CompareRow[] } | null) => void;
  loadPreset: (key: string) => Promise<void>;
  error: string | null;
  setError: (e: string | null) => void;
  basemap: "online" | "offline";
  setBasemap: (b: "online" | "offline") => void;
}

const AppCtx = createContext<Ctx | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [catalog, setCatalog] = useState<Depot[]>([]);
  const [catalogAbout, setAbout] = useState("");
  const [scenario, setScenarioRaw] = useState<ScenarioData | null>(null);
  const [scenarioVersion, setVersion] = useState(0);
  const [solutions, setSolutions] = useState<Solution[]>([]);
  const [activeId, setActive] = useState<string | null>(null);
  const [comparison, setComparison] = useState<{ note: string; rows: CompareRow[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [basemap, setBasemap] = useState<"online" | "offline">(
    (localStorage.getItem("basemap") as "online" | "offline") ?? "online",
  );

  useEffect(() => {
    api.meta().then(setMeta).catch((e) => setError(String(e)));
    api.depots().then((d) => {
      setCatalog(d.depots);
      setAbout(d.about);
    });
  }, []);
  useEffect(() => localStorage.setItem("basemap", basemap), [basemap]);

  const setScenario = useCallback((s: ScenarioData) => {
    setScenarioRaw(s);
    setVersion((v) => v + 1);
    // results computed on other records must not be shown as if they belonged to the new ones
    setSolutions([]);
    setActive(null);
    setComparison(null);
  }, []);

  const loadPreset = useCallback(
    async (key: string) => {
      const p = await api.preset(key);
      setScenario(p.scenario);
    },
    [setScenario],
  );

  useEffect(() => {
    loadPreset("A").catch((e) => setError(String(e)));
  }, [loadPreset]);

  const addSolution = useCallback((s: Solution) => {
    setSolutions((prev) => [s, ...prev.filter((p) => !(p.algorithm === s.algorithm && p.problem_type === s.problem_type))]);
    setActive(s.solution_id);
  }, []);

  const active = useMemo(() => solutions.find((s) => s.solution_id === activeId) ?? solutions[0] ?? null, [solutions, activeId]);

  const value: Ctx = {
    meta,
    catalog,
    catalogAbout,
    scenario,
    setScenario,
    scenarioVersion,
    solutions,
    addSolution,
    clearSolutions: () => setSolutions([]),
    active,
    setActive,
    comparison,
    setComparison,
    loadPreset,
    error,
    setError,
    basemap,
    setBasemap,
  };
  return <AppCtx.Provider value={value}>{children}</AppCtx.Provider>;
}

export function useApp() {
  const c = useContext(AppCtx);
  if (!c) throw new Error("useApp outside provider");
  return c;
}
