import * as maplibregl from "maplibre-gl";
import type { GeoJSONSource, Map as MLMap, StyleSpecification } from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { colorFor, hm, type Customer, type Depot, type ScenarioData, type Solution, VERIFICATION_COLOR, VERIFICATION_LABEL } from "../api";
import { buildTimeline, drivenPath, poseAt, type Timeline } from "../sim/animation";
import { useApp } from "../store";

const ONLINE_STYLE = "https://tiles.openfreemap.org/styles/liberty";
const DEM_TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
const SEVILLA: [number, number] = [-5.984, 37.389];

const OFFLINE_STYLE: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: "bg", type: "background", paint: { "background-color": "#0b1220" } }],
};

export interface MapCanvasProps {
  scenario: ScenarioData | null;
  solution?: Solution | null;
  mode: "2d" | "3d";
  highlight?: string | null; // vehicle id
  onlyHighlighted?: boolean;
  simTime?: number | null; // seconds of day; null = static routes
  follow?: boolean;
  onSelectVehicle?: (id: string | null) => void;
  onPick?: (lngLat: { lng: number; lat: number }) => void;
  catalog?: Depot[]; // extra depots to show (catalogue) in pick views
  className?: string;
}

const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

function scenarioBBox(s: ScenarioData | null, margin = 0.01): [number, number, number, number] {
  if (!s || (!s.depots.length && !s.customers.length)) return [-6.03, 37.34, -5.92, 37.43];
  const pts = [...s.depots, ...s.customers];
  const xs = pts.map((p) => p.longitude);
  const ys = pts.map((p) => p.latitude);
  return [Math.min(...xs) - margin, Math.min(...ys) - margin, Math.max(...xs) + margin, Math.max(...ys) + margin];
}

export default function MapCanvas(props: MapCanvasProps) {
  const { scenario, solution, mode, highlight, onlyHighlighted, simTime, follow, onSelectVehicle, onPick, catalog } = props;
  const { basemap, meta } = useApp();
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MLMap | null>(null);
  const [styleReady, setStyleReady] = useState(0);
  const [styleError, setStyleError] = useState<string | null>(null);
  const vehicleLayer = useRef<VehicleLayer | null>(null);
  const markers = useRef<maplibregl.Marker[]>([]);
  const propsRef = useRef(props);
  propsRef.current = props;

  const colorByVehicle = useMemo(() => {
    const m = new Map<string, string>();
    solution?.routes.forEach((r, i) => m.set(r.vehicle_id, colorFor(i)));
    return m;
  }, [solution]);

  const timelines = useMemo(() => {
    const m = new Map<string, Timeline>();
    solution?.routes.forEach((r) => m.set(r.vehicle_id, buildTimeline(r)));
    return m;
  }, [solution]);

  // ------------------------------------------------------------ create map / switch basemap
  useEffect(() => {
    if (!container.current) return;
    setStyleError(null);
    const map = new maplibregl.Map({
      container: container.current,
      style: basemap === "online" ? ONLINE_STYLE : OFFLINE_STYLE,
      center: SEVILLA,
      zoom: 12,
      pitch: mode === "3d" ? 60 : 0,
      maxPitch: 80,
      canvasContextAttributes: { antialias: true, preserveDrawingBuffer: true },
      attributionControl: { compact: true, customAttribution: "Roads, addresses & buildings: © OpenStreetMap contributors, Overture Maps" },
    });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
    map.on("error", (e: unknown) => {
      const msg = String((e as { error?: Error }).error?.message ?? "");
      if (basemap === "online" && /fetch|style|Failed|NetworkError|load/i.test(msg) && !map.isStyleLoaded()) {
        setStyleError("Online basemap unreachable; switch to the offline basemap (local OSM data).");
      }
    });
    map.on("load", () => {
      setStyleReady((v) => v + 1);
    });
    map.on("click", (e: maplibregl.MapMouseEvent) => {
      const p = propsRef.current;
      if (p.onPick) {
        p.onPick(e.lngLat);
        return;
      }
      const feats = map.queryRenderedFeatures(e.point, { layers: ["routes-line", "customers-circle", "depots-circle"].filter((l) => map.getLayer(l)) });
      const f = feats[0];
      if (!f) {
        p.onSelectVehicle?.(null);
        return;
      }
      if (f.layer.id === "routes-line") p.onSelectVehicle?.(String(f.properties.vehicle_id));
      else popupFor(map, f.properties as Record<string, unknown>, e.lngLat);
    });
    for (const l of ["routes-line", "customers-circle", "depots-circle"]) {
      map.on("mouseenter", l, () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", l, () => (map.getCanvas().style.cursor = propsRef.current.onPick ? "crosshair" : ""));
    }
    if (onPick) map.getCanvas().style.cursor = "crosshair";
    return () => {
      markers.current.forEach((m) => m.remove());
      markers.current = [];
      vehicleLayer.current = null;
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [basemap]);

  // ------------------------------------------------------------ base layers (offline roads/buildings, terrain, data sources)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !styleReady) return;
    if (!map.getSource("dem")) {
      map.addSource("dem", { type: "raster-dem", tiles: [DEM_TILES], encoding: "terrarium", tileSize: 256, maxzoom: 14 });
    }
    if (basemap === "offline" && !map.getSource("roads")) {
      const bb = scenarioBBox(scenario, 0.02);
      map.addSource("roads", { type: "geojson", data: `/api/geo/roads?bbox=${bb.join(",")}` });
      map.addLayer({
        id: "roads",
        type: "line",
        source: "roads",
        paint: {
          "line-color": ["match", ["get", "class"], ["motorway", "trunk"], "#64748b", ["primary", "secondary"], "#475569", "#334155"],
          "line-width": ["interpolate", ["linear"], ["zoom"], 11, ["match", ["get", "class"], ["motorway", "trunk", "primary"], 1.6, 0.5], 16, ["match", ["get", "class"], ["motorway", "trunk", "primary"], 6, 3]],
        },
      });
      if (meta?.buildings_available) {
        map.addSource("buildings", { type: "geojson", data: `/api/geo/buildings?bbox=${bb.join(",")}&limit=80000` });
        map.addLayer({
          id: "buildings-3d",
          type: "fill-extrusion",
          source: "buildings",
          minzoom: 12,
          paint: { "fill-extrusion-color": "#334155", "fill-extrusion-height": ["get", "height"], "fill-extrusion-opacity": 0.9 },
        });
      }
    }
    const add = (id: string) => !map.getSource(id) && map.addSource(id, { type: "geojson", data: EMPTY });
    ["routes", "trails", "customers", "depots", "catalog", "vehicles"].forEach(add);
    if (!map.getLayer("routes-line")) {
      map.addLayer({
        id: "routes-casing",
        type: "line",
        source: "routes",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": "#020617", "line-width": ["interpolate", ["linear"], ["zoom"], 11, 3, 16, 9], "line-opacity": ["get", "opacity"] },
      });
      map.addLayer({
        id: "routes-line",
        type: "line",
        source: "routes",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": ["get", "color"], "line-width": ["interpolate", ["linear"], ["zoom"], 11, ["*", 1.5, ["get", "w"]], 16, ["*", 5, ["get", "w"]]], "line-opacity": ["get", "opacity"] },
      });
      map.addLayer({
        id: "trails-line",
        type: "line",
        source: "trails",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: { "line-color": ["get", "color"], "line-width": ["interpolate", ["linear"], ["zoom"], 11, 3, 16, 9], "line-opacity": 1 },
      });
      map.addLayer({
        id: "catalog-circle",
        type: "circle",
        source: "catalog",
        paint: { "circle-radius": 6, "circle-color": ["get", "color"], "circle-opacity": 0.35, "circle-stroke-color": ["get", "color"], "circle-stroke-width": 1.5 },
      });
      map.addLayer({
        id: "customers-circle",
        type: "circle",
        source: "customers",
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, 4, 16, 8],
          "circle-color": ["get", "color"],
          "circle-stroke-color": ["case", ["get", "unserved"], "#ef4444", "#020617"],
          "circle-stroke-width": ["case", ["get", "unserved"], 3, 1.5],
          "circle-opacity": ["get", "opacity"],
          "circle-stroke-opacity": ["get", "opacity"],
        },
      });
      map.addLayer({
        id: "depots-circle",
        type: "circle",
        source: "depots",
        paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, 8, 16, 14], "circle-color": ["get", "color"], "circle-stroke-color": "#f8fafc", "circle-stroke-width": 3 },
      });
      map.addLayer({
        id: "vehicles-halo",
        type: "circle",
        source: "vehicles",
        paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, 6, 16, 4], "circle-color": ["get", "color"], "circle-stroke-color": "#f8fafc", "circle-stroke-width": 2, "circle-opacity": ["interpolate", ["linear"], ["zoom"], 13, 1, 15, 0], "circle-stroke-opacity": ["interpolate", ["linear"], ["zoom"], 13, 1, 15, 0] },
      });
    }
    if (!vehicleLayer.current) {
      vehicleLayer.current = new VehicleLayer();
      map.addLayer(vehicleLayer.current as unknown as maplibregl.CustomLayerInterface);
    }
    fitToScenario(map, scenario);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [styleReady]);

  // ------------------------------------------------------------ 2D / 3D
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !styleReady) return;
    if (mode === "3d") {
      map.easeTo({ pitch: 60, bearing: map.getBearing() || -20, duration: 800 });
      try {
        map.setTerrain({ source: "dem", exaggeration: 1.5 });
      } catch {
        /* terrain optional */
      }
      for (const id of ["building-3d", "buildings-3d"]) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", "visible");
    } else {
      map.easeTo({ pitch: 0, bearing: 0, duration: 600 });
      try {
        map.setTerrain(null);
      } catch {
        /* ignore */
      }
      for (const id of ["building-3d", "buildings-3d"]) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", "none");
    }
  }, [mode, styleReady]);

  // ------------------------------------------------------------ data
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !styleReady || !map.getSource("routes")) return;
    const routes: GeoJSON.Feature[] = (solution?.routes ?? []).map((r) => {
      const hl = !highlight || highlight === r.vehicle_id;
      return {
        type: "Feature",
        properties: {
          vehicle_id: r.vehicle_id,
          color: colorByVehicle.get(r.vehicle_id),
          opacity: onlyHighlighted && !hl ? 0 : (hl ? 0.95 : 0.18) * (simTime === null || simTime === undefined ? 1 : 0.45),
          w: highlight === r.vehicle_id ? 1.6 : 1,
        },
        geometry: { type: "LineString", coordinates: r.route_geometry },
      };
    });
    (map.getSource("routes") as GeoJSONSource).setData({ type: "FeatureCollection", features: routes });

    const assignment = new Map<string, { vehicle: string; seq: number }>();
    solution?.routes.forEach((r) => r.ordered_customers.forEach((c, i) => assignment.set(c, { vehicle: r.vehicle_id, seq: i + 1 })));
    const stopBy = new Map<string, { arrival: number; start: number; waiting: number }>();
    solution?.routes.forEach((r) => r.stops.forEach((s) => stopBy.set(s.customer_id, { arrival: s.arrival, start: s.service_start, waiting: s.waiting })));
    const unserved = new Set(solution?.unserved ?? []);
    const customers: GeoJSON.Feature[] = (scenario?.customers ?? []).map((c: Customer) => {
      const a = assignment.get(c.customer_id);
      const visible = !onlyHighlighted || !highlight || a?.vehicle === highlight;
      const st = stopBy.get(c.customer_id);
      return {
        type: "Feature",
        properties: {
          kind: "customer",
          id: c.customer_id,
          address: c.address,
          demand: c.demand,
          window: c.earliest_delivery !== null || c.latest_delivery !== null ? `${hm(c.earliest_delivery)}–${hm(c.latest_delivery)}` : "none",
          service: Math.round(c.service_duration / 60),
          vehicle: a?.vehicle ?? "",
          seq: a?.seq ?? "",
          arrival: st ? hm(st.arrival) : "",
          start: st ? hm(st.start) : "",
          synthetic: c.synthetic,
          unserved: unserved.has(c.customer_id),
          reason: solution?.unserved_reasons[c.customer_id] ?? "",
          color: a ? colorByVehicle.get(a.vehicle) : "#94a3b8",
          opacity: visible ? 1 : 0.15,
        },
        geometry: { type: "Point", coordinates: [c.longitude, c.latitude] },
      };
    });
    (map.getSource("customers") as GeoJSONSource).setData({ type: "FeatureCollection", features: customers });
    const depots: GeoJSON.Feature[] = (scenario?.depots ?? []).map((d) => ({
      type: "Feature",
      properties: { kind: "depot", id: d.depot_id, name: d.name, address: d.address, verification: VERIFICATION_LABEL[d.verification], hours: `${hm(d.opening_time)}–${hm(d.closing_time)}`, color: VERIFICATION_COLOR[d.verification], vehicles: scenario?.vehicles.filter((v) => v.depot_id === d.depot_id).length ?? 0 },
      geometry: { type: "Point", coordinates: [d.longitude, d.latitude] },
    }));
    (map.getSource("depots") as GeoJSONSource).setData({ type: "FeatureCollection", features: depots });
    const inScenario = new Set(scenario?.depots.map((d) => d.depot_id));
    (map.getSource("catalog") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: (catalog ?? []).filter((d) => !inScenario.has(d.depot_id)).map((d) => ({
        type: "Feature",
        properties: { kind: "depot", id: d.depot_id, name: d.name, address: d.address, verification: VERIFICATION_LABEL[d.verification], color: VERIFICATION_COLOR[d.verification], hours: "", vehicles: 0 },
        geometry: { type: "Point", coordinates: [d.longitude, d.latitude] },
      })),
    });

    // sequence-number markers for the highlighted vehicle
    markers.current.forEach((m) => m.remove());
    markers.current = [];
    const r = solution?.routes.find((x) => x.vehicle_id === highlight);
    if (r && scenario) {
      const byId = new Map(scenario.customers.map((c) => [c.customer_id, c]));
      r.ordered_customers.forEach((cid, i) => {
        const c = byId.get(cid);
        if (!c) return;
        const el = document.createElement("div");
        el.className = "rounded-full text-[10px] font-bold text-slate-950 px-1.5 shadow";
        el.style.background = colorByVehicle.get(r.vehicle_id) ?? "#fff";
        el.textContent = String(i + 1);
        markers.current.push(new maplibregl.Marker({ element: el, offset: [0, -14] }).setLngLat([c.longitude, c.latitude]).addTo(map));
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scenario, solution, highlight, onlyHighlighted, styleReady, colorByVehicle, catalog, simTime === null || simTime === undefined]);

  useEffect(() => {
    const map = mapRef.current;
    if (map && styleReady) fitToScenario(map, scenario);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scenario?.name, scenario?.customers.length, scenario?.depots.length, styleReady]);

  // ------------------------------------------------------------ animation frame
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !styleReady || !map.getSource("vehicles")) return;
    const routes = solution?.routes ?? [];
    const show = routes.filter((r) => !onlyHighlighted || !highlight || r.vehicle_id === highlight);
    const poses = simTime === null || simTime === undefined ? [] : show.map((r) => ({ r, p: poseAt(r, timelines.get(r.vehicle_id)!, simTime) }));
    (map.getSource("vehicles") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: poses.map(({ r, p }) => ({ type: "Feature", properties: { color: colorByVehicle.get(r.vehicle_id), id: r.vehicle_id }, geometry: { type: "Point", coordinates: p.lonlat } })),
    });
    (map.getSource("trails") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features:
        simTime === null || simTime === undefined
          ? []
          : show.map((r) => ({ type: "Feature", properties: { color: colorByVehicle.get(r.vehicle_id) }, geometry: { type: "LineString", coordinates: drivenPath(r, timelines.get(r.vehicle_id)!, simTime) } })),
    });
    vehicleLayer.current?.setVehicles(
      map,
      poses.map(({ r, p }) => ({ id: r.vehicle_id, lonlat: p.lonlat, bearing: p.bearing, color: colorByVehicle.get(r.vehicle_id) ?? "#fff", selected: r.vehicle_id === highlight })),
    );
    if (follow && highlight) {
      const hp = poses.find((x) => x.r.vehicle_id === highlight);
      if (hp && hp.p.state === "driving") map.easeTo({ center: hp.p.lonlat, bearing: mode === "3d" ? hp.p.bearing : 0, duration: 250 });
    }
    map.triggerRepaint();
  }, [simTime, solution, highlight, onlyHighlighted, follow, styleReady, timelines, colorByVehicle, mode]);

  return (
    <div className={`relative ${props.className ?? "h-full w-full"}`}>
      <div ref={container} className="h-full w-full overflow-hidden rounded-xl" data-testid="map" />
      {styleError && <div className="absolute left-3 top-3 max-w-sm rounded-md bg-amber-500/90 px-3 py-2 text-xs text-slate-950">{styleError}</div>}
    </div>
  );
}

function fitToScenario(map: MLMap, s: ScenarioData | null) {
  if (!s || (!s.customers.length && !s.depots.length)) return;
  const b = scenarioBBox(s, 0.004);
  map.fitBounds([b[0], b[1], b[2], b[3]], { padding: 40, duration: 0, pitch: map.getPitch() });
}

function popupFor(map: MLMap, p: Record<string, unknown>, at: maplibregl.LngLat) {
  let html = "";
  if (p.kind === "depot") {
    html = `<div class="text-xs space-y-0.5"><div class="font-semibold text-sm">${p.name}</div><div>${p.address}</div><div class="text-slate-400">${p.verification}</div>${p.hours ? `<div>Hours ${p.hours} · ${p.vehicles} vehicles</div>` : ""}</div>`;
  } else {
    html = `<div class="text-xs space-y-0.5"><div class="font-semibold text-sm">${p.id}${p.synthetic ? ' <span class="text-amber-400">(synthetic demand)</span>' : ""}</div><div>${p.address}</div>
      <div>Demand ${p.demand} · service ${p.service} min · window ${p.window}</div>
      ${p.vehicle ? `<div>Vehicle <b>${p.vehicle}</b>, stop #${p.seq}${p.arrival ? ` · arrives ${p.arrival}, starts ${p.start}` : ""}</div>` : ""}
      ${p.unserved ? `<div class="text-red-400">Unserved: ${p.reason}</div>` : ""}</div>`;
  }
  new maplibregl.Popup({ closeButton: true, maxWidth: "320px" }).setLngLat(at).setHTML(html).addTo(map);
}

// ---------------------------------------------------------------- three.js vehicles
interface VehicleState {
  id: string;
  lonlat: [number, number];
  bearing: number;
  color: string;
  selected: boolean;
}

class VehicleLayer {
  id = "vehicles-3d";
  type = "custom" as const;
  renderingMode = "3d" as const;
  private camera = new THREE.Camera();
  private scene = new THREE.Scene();
  private renderer: THREE.WebGLRenderer | null = null;
  private meshes = new Map<string, THREE.Group>();
  private origin = maplibregl.MercatorCoordinate.fromLngLat(SEVILLA, 0);
  private unit = this.origin.meterInMercatorCoordinateUnits();
  private map: MLMap | null = null;

  onAdd(map: MLMap, gl: WebGL2RenderingContext) {
    this.map = map;
    this.scene.add(new THREE.AmbientLight(0xffffff, 1.6));
    const sun = new THREE.DirectionalLight(0xffffff, 2.2);
    sun.position.set(-60, -40, 120);
    this.scene.add(sun);
    this.renderer = new THREE.WebGLRenderer({ canvas: map.getCanvas(), context: gl, antialias: true });
    this.renderer.autoClear = false;
  }

  setVehicles(map: MLMap, vs: VehicleState[]) {
    const keep = new Set(vs.map((v) => v.id));
    for (const [id, g] of this.meshes) if (!keep.has(id)) {
      this.scene.remove(g);
      this.meshes.delete(id);
    }
    // models are drawn larger than life when zoomed out so they stay visible
    const scale = Math.max(1, Math.pow(2, 16 - map.getZoom()) * 0.9);
    for (const v of vs) {
      let g = this.meshes.get(v.id);
      if (!g) {
        g = truckModel(v.color);
        this.meshes.set(v.id, g);
        this.scene.add(g);
      }
      const mc = maplibregl.MercatorCoordinate.fromLngLat(v.lonlat, 0);
      const elev = map.getTerrain() ? map.queryTerrainElevation(v.lonlat) ?? 0 : 0;
      g.position.set((mc.x - this.origin.x) / this.unit, -(mc.y - this.origin.y) / this.unit, elev);
      g.rotation.set(0, 0, (-v.bearing * Math.PI) / 180);
      g.scale.setScalar(scale * (v.selected ? 1.35 : 1));
    }
  }

  render(_gl: WebGL2RenderingContext, args: { defaultProjectionData: { mainMatrix: ArrayLike<number> } }) {
    if (!this.renderer || !this.map) return;
    const m = new THREE.Matrix4().fromArray(Array.from(args.defaultProjectionData.mainMatrix));
    const l = new THREE.Matrix4()
      .makeTranslation(this.origin.x, this.origin.y, this.origin.z)
      .scale(new THREE.Vector3(this.unit, -this.unit, this.unit));
    this.camera.projectionMatrix = m.multiply(l);
    this.renderer.resetState();
    this.renderer.render(this.scene, this.camera);
  }
}

function truckModel(color: string): THREE.Group {
  // A small delivery van, z-up, facing +y (north) before rotation. Dimensions in metres.
  const g = new THREE.Group();
  const body = new THREE.Mesh(new THREE.BoxGeometry(2.2, 4.2, 2.4), new THREE.MeshStandardMaterial({ color, roughness: 0.5 }));
  body.position.set(0, -0.6, 1.6);
  const cab = new THREE.Mesh(new THREE.BoxGeometry(2.1, 1.6, 1.8), new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.4 }));
  cab.position.set(0, 2.2, 1.3);
  const glass = new THREE.Mesh(new THREE.BoxGeometry(1.9, 0.1, 0.8), new THREE.MeshStandardMaterial({ color: 0x0f172a }));
  glass.position.set(0, 3.0, 1.7);
  const wheelGeo = new THREE.CylinderGeometry(0.45, 0.45, 0.3, 14);
  const wheelMat = new THREE.MeshStandardMaterial({ color: 0x111827 });
  for (const [x, y] of [[-1.1, 1.9], [1.1, 1.9], [-1.1, -1.8], [1.1, -1.8]]) {
    const w = new THREE.Mesh(wheelGeo, wheelMat);
    w.rotation.z = Math.PI / 2;
    w.position.set(x, y, 0.45);
    g.add(w);
  }
  g.add(body, cab, glass);
  return g;
}
