import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Activity, AlertTriangle, BarChart3, Bell, BrainCircuit, Building2, CalendarClock, Check, ChevronRight, CircleDollarSign, ClipboardCheck, Container, LayoutDashboard, Map, RefreshCw, Route, Truck, Warehouse } from "./icons";
import { api, type Alert, type Analytics, type Appointment, type Brief, type Carrier, type Dock, type Mission, type Recommendation, type Risk, type RouteLoad, type Simulation, type Summary, type Workspace, type Facility } from "./api";
import { AlertParityActions, AnalyticsParity, AppointmentParityActions, AppointmentParityDetails, MissionParityActions, RecommendationDecisionActions } from "./ttmParity";
import LogiRouteMap from "./LogiRouteMap";
import "./logiroute-map.css";
import LogiRouteIntelligencePanel from "./LogiRouteIntelligencePanel";
import { logiRouteApi, type LogiRouteIntelligence, type LogiRouteNetworkIntelligence } from "./logirouteApi";
import "./logiroute-intelligence.css";

const money = (n: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(n);
const time = (s: string) => new Date(s).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const dateTime = (s: string) => new Date(s).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const nav = [{ name: "Operations", icon: LayoutDashboard }, { name: "Appointments", icon: CalendarClock }, { name: "Recommendations", icon: BrainCircuit }, { name: "AI Missions", icon: Activity }, { name: "Docks", icon: Warehouse }, { name: "Carriers", icon: Truck }, { name: "Alerts", icon: Bell }, { name: "Analytics", icon: BarChart3 }, { name: "LogiRoute AI", icon: Route }];
const liveRemainingSla = (a: Appointment, nowMs: number) => { if ((a.status || "").toLowerCase() === "completed") return 0; const deadline = new Date(a.scheduled_time).getTime() + (a.sla_minutes || 0) * 60000; return Math.max(0, Math.min(a.sla_minutes || 0, Math.ceil((deadline - nowMs) / 60000))) };

export default function App() {
    const [active, setActive] = useState("Operations"), [summary, setSummary] = useState<Summary | null>(null), [risks, setRisks] = useState<Risk[]>([]), [appointments, setAppointments] = useState<Appointment[]>([]), [docks, setDocks] = useState<Dock[]>([]), [recs, setRecs] = useState<Recommendation[]>([]), [missions, setMissions] = useState<Mission[]>([]), [carriers, setCarriers] = useState<Carrier[]>([]), [alerts, setAlerts] = useState<Alert[]>([]), [routes, setRoutes] = useState<RouteLoad[]>([]), [analytics, setAnalytics] = useState<Analytics | null>(null), [loading, setLoading] = useState(true), [error, setError] = useState(""), [brief, setBrief] = useState<Brief | null>(null), [copilot, setCopilot] = useState(false), [selected, setSelected] = useState<Appointment | null>(null), [simulation, setSimulation] = useState<Simulation | null>(null), [facilities, setFacilities] = useState<Facility[]>([]), [facilityId, setFacilityId] = useState("FAC001"), [filters, setFilters] = useState({ carrier: "All", customer: "All", type: "All", risk: "All", minPallets: "", search: "", dateFrom: "", dateTo: "", timeFrom: "00:00", timeTo: "23:59", compare: false });
    const selectedFacility = facilities.find(f => f.facility_id === facilityId);
    const load = async (background = false) => { if (!background) setLoading(true); setError(""); try { const [f, s, r, a, d, rc, m, c, al, rt, an] = await Promise.all([api.facilities(), api.summary(facilityId), api.risks(facilityId), api.appointments(facilityId), api.docks(facilityId), api.recommendations(facilityId), api.missions(facilityId), api.carriers(facilityId), api.alerts(facilityId), api.routes(facilityId), api.analytics(facilityId)]); setFacilities(f); setSummary(s); setRisks(r); setAppointments(a); setDocks(d); setRecs(rc); setMissions(m); setCarriers(c); setAlerts(al); setRoutes(rt); setAnalytics(an); setSelected(v => v ? (a.find(x => x.appointment_id === v.appointment_id) || a[0] || null) : (a[0] || null)) } catch (e) { if (!background) setError(e instanceof Error ? e.message : "Unable to load data") } finally { if (!background) setLoading(false) } };
    useEffect(() => { load(); const timer = window.setInterval(() => load(true), 15000); return () => window.clearInterval(timer) }, [facilityId]);
    if (loading) return <State title="Connecting to Turn Time Management" note="Loading appointments, docks and live LogiRoute ETA signals…" />;
    if (error) return <div className="state error"><AlertTriangle /><h2>Unable to load operations data</h2><p>{error}</p><button onClick={() => load()}>Try again</button></div>;
    const unack = alerts.filter(a => !a.acknowledged).length;
    const visibleAppointments = appointments.filter(a => { const scheduled = new Date(a.scheduled_time), day = a.scheduled_time.slice(0, 10), clock = scheduled.toTimeString().slice(0, 5); return (filters.carrier === "All" || a.carrier === filters.carrier) && (filters.customer === "All" || a.customer === filters.customer) && (filters.type === "All" || a.appointment_type === filters.type) && (filters.risk === "All" || a.risk_level === filters.risk) && (!filters.minPallets || a.pallet_count >= Number(filters.minPallets)) && (!filters.dateFrom || day >= filters.dateFrom) && (!filters.dateTo || day <= filters.dateTo) && (!filters.timeFrom || clock >= filters.timeFrom) && (!filters.timeTo || clock <= filters.timeTo) && (!filters.search || `${a.appointment_id} ${a.load_id} ${a.carrier} ${a.customer}`.toLowerCase().includes(filters.search.toLowerCase())) }); const visibleIds = new Set(visibleAppointments.map(a => a.appointment_id)); const visibleRisks = risks.filter(r => visibleIds.has(r.appointment_id)); const visibleRoutes = routes.filter(r => visibleIds.has(r.appointment_id));
    return <div className="shell"><aside><div className="brand"><span>TT</span><div><b>TURN TIME</b><small>MANAGEMENT</small></div></div><nav>{nav.map(({ name, icon: Icon }) => <button className={active === name ? "active" : ""} onClick={() => setActive(name)} key={name}><Icon />{name}{name === "Alerts" && unack > 0 && <em>{unack}</em>}</button>)}</nav><div className="system"><i />Live operations<small>LogiRoute connected</small></div><div className="profile"><span>AS</span><div><b>Anuj Shukla</b><small>Operations Manager</small></div></div></aside><main><header><div><small>{(selectedFacility?.facility_name || "Atlanta Distribution Center").toUpperCase()}</small><h1>{active}</h1><p>{subtitle(active)}</p></div><div className="actions"><label><Building2 /><select value={facilityId} onChange={e => { setFacilityId(e.target.value); setSelected(null); setSimulation(null); setFilters(v => ({ ...v, carrier: "All", customer: "All", type: "All", risk: "All", minPallets: "", search: "" })) }}>{facilities.map(f => <option key={f.facility_id} value={f.facility_id}>{f.facility_name}</option>)}</select></label><button className="bell" onClick={() => setActive("Alerts")}><Bell /></button><button onClick={() => setCopilot(true)}><BrainCircuit />Copilot</button><button className="primary" onClick={async () => setBrief(await api.brief(facilityId))}><BrainCircuit />AI Brief</button><button onClick={() => load()}><RefreshCw />Refresh</button></div></header>
        {["Operations", "Appointments", "Analytics"].includes(active) && <FilterBar items={appointments} value={filters} onChange={setFilters} />}
        {active === "Operations" && <Operations summary={summary!} risks={visibleRisks} appointments={visibleAppointments} docks={docks} routes={visibleRoutes} onOpen={a => { setSelected(a); setActive("Appointments") }} />}
        {active === "Appointments" && <Appointments items={visibleAppointments} selected={selected} onSelect={setSelected} routes={visibleRoutes} recs={recs} onWhatIf={async a => { setSimulation(await api.simulate(a.appointment_id, "D-02")); setSelected(a) }} simulation={simulation} onRefresh={load} />}
        {active === "Recommendations" && <Recommendations items={recs} appointments={appointments} onDecision={async (id, d) => { await api.decide(id, d); setRecs(v => v.map(x => x.recommendation_id === id ? { ...x, status: d } : x)) }} onSimulate={async r => { setSimulation(await api.simulate(r.appointment_id, r.target_dock_id || "D-02")) }} simulation={simulation} />}
        {active === "AI Missions" && <Missions items={missions} appointments={appointments} onOpen={id => { setSelected(appointments.find(a => a.appointment_id === id) || null); setActive("Appointments") }} />}
        {active === "Docks" && <Docks items={docks} appointments={appointments} />} {active === "Carriers" && <Carriers items={carriers} routes={routes} />} {active === "Alerts" && <Alerts items={alerts} onAck={async id => { await api.acknowledge(id); setAlerts(v => v.map(a => a.alert_id === id ? { ...a, acknowledged: true } : a)) }} onOpen={id => { setSelected(appointments.find(a => a.appointment_id === id) || null); setActive("Appointments") }} />} {active === "Analytics" && analytics && <AnalyticsPage data={analytics} appointments={visibleAppointments} facilityId={facilityId} />} {active === "LogiRoute AI" && <LogiRoute items={routes} facilityId={facilityId} facilityName={selectedFacility?.facility_name} onAppointment={id => { setSelected(appointments.find(a => a.appointment_id === id) || null); setActive("Appointments") }} />}
    </main>{brief && <Modal onClose={() => setBrief(null)}><BrainCircuit /><small>AI OPERATIONS BRIEF</small><h2>{brief.headline}</h2><p>{brief.summary}</p><h3>Priority</h3><p>{brief.priority}</p><h3>Next action</h3><p>{brief.next_action}</p></Modal>}{copilot && <Copilot appointment={selected} onClose={() => setCopilot(false)} />}</div>
}

function subtitle(page: string) { return ({ Operations: "Monitor appointment flow, SLA exposure and route-informed arrival risk.", Appointments: "Review every appointment from live ETA through dock completion.", Recommendations: "Evaluate AI recovery actions, impact and What-If scenarios.", "AI Missions": "Coordinate prioritized operational recovery objectives.", Docks: "Balance dock assignments, utilization and appointment demand.", Carriers: "Compare carrier reliability with current route execution.", Alerts: "Resolve live appointment, ETA and dock exceptions.", Analytics: "Measure turn performance, risk, recovery and financial exposure.", "LogiRoute AI": "Track precise vehicle location, route disruption and live arrival forecasts." } as Record<string, string>)[page] }
function State({ title, note }: { title: string; note: string }) { return <div className="state"><RefreshCw className="spin" /><h2>{title}</h2><p>{note}</p></div> }
function Kpi({ label, value, note, tone, icon }: { label: string; value: string; note: string; tone: string; icon: ReactNode }) { return <article className="kpi"><div><small>{label}</small><span className={tone}>{icon}</span></div><b>{value}</b><p>{note}</p></article> }
function Title({ title, subtitle, icon, action }: { title: string; subtitle: string; icon?: ReactNode; action?: ReactNode }) { return <div className="title">{icon}<div><h2>{title}</h2><p>{subtitle}</p></div>{action && <span className="title-action">{action}</span>}</div> }
function Badge({ value }: { value: string }) { return <em className={`badge ${value.toLowerCase().replaceAll("_", "-")}`}>{value.replaceAll("_", " ")}</em> }
type GlobalFilters = { carrier: string; customer: string; type: string; risk: string; minPallets: string; search: string; dateFrom: string; dateTo: string; timeFrom: string; timeTo: string; compare: boolean };
function FilterBar({ items, value, onChange }: { items: Appointment[]; value: GlobalFilters; onChange: (v: GlobalFilters) => void }) { const carriers = [...new Set(items.map(a => a.carrier))], customers = [...new Set(items.map(a => a.customer))], types = [...new Set(items.map(a => a.appointment_type))]; const preset = (kind: string) => { const dates = items.map(a => a.scheduled_time.slice(0, 10)).sort(), first = dates[0] || "", last = dates.at(-1) || ""; if (kind === "all") onChange({ ...value, dateFrom: "", dateTo: "" }); else if (kind === "today") onChange({ ...value, dateFrom: new Date().toISOString().slice(0, 10), dateTo: new Date().toISOString().slice(0, 10) }); else onChange({ ...value, dateFrom: first, dateTo: last }) }; return <section className="filter-shell"><div className="operating-window"><div><small>OPERATING WINDOW</small><strong>{value.dateFrom || "All dates"}{value.dateTo && value.dateTo !== value.dateFrom ? ` → ${value.dateTo}` : ""} · {value.timeFrom}–{value.timeTo}</strong></div><label><small>Preset</small><select onChange={e => preset(e.target.value)} defaultValue="all"><option value="all">All seeded dates</option><option value="range">Full data range</option><option value="today">Today</option></select></label><label><small>Date from</small><input type="date" value={value.dateFrom} max={value.dateTo || undefined} onChange={e => onChange({ ...value, dateFrom: e.target.value, dateTo: value.dateTo && value.dateTo < e.target.value ? e.target.value : value.dateTo })} /></label><label><small>Date to</small><input type="date" value={value.dateTo} min={value.dateFrom || undefined} onChange={e => onChange({ ...value, dateTo: e.target.value })} /></label><label><small>Time from</small><input type="time" value={value.timeFrom} max={value.timeTo} onChange={e => onChange({ ...value, timeFrom: e.target.value, timeTo: value.timeTo < e.target.value ? e.target.value : value.timeTo })} /></label><label><small>Time to</small><input type="time" value={value.timeTo} min={value.timeFrom} onChange={e => onChange({ ...value, timeTo: e.target.value })} /></label><button className={value.compare ? "compare active" : "compare"} onClick={() => onChange({ ...value, compare: !value.compare })}><BarChart3 />{value.compare ? "Comparison on" : "Compare"}</button></div><div className="filter-bar"><label><small>Search</small><input value={value.search} placeholder="Appointment, load, carrier…" onChange={e => onChange({ ...value, search: e.target.value })} /></label><label><small>Carrier</small><select value={value.carrier} onChange={e => onChange({ ...value, carrier: e.target.value })}><option>All</option>{carriers.map(x => <option key={x}>{x}</option>)}</select></label><label><small>Customer</small><select value={value.customer} onChange={e => onChange({ ...value, customer: e.target.value })}><option>All</option>{customers.map(x => <option key={x}>{x}</option>)}</select></label><label><small>Type</small><select value={value.type} onChange={e => onChange({ ...value, type: e.target.value })}><option>All</option>{types.map(x => <option key={x}>{x}</option>)}</select></label><label><small>Risk</small><select value={value.risk} onChange={e => onChange({ ...value, risk: e.target.value })}><option>All</option>{["Critical", "High", "Medium", "Low"].map(x => <option key={x}>{x}</option>)}</select></label><label><small>Min pallets</small><input type="number" min="0" value={value.minPallets} onChange={e => onChange({ ...value, minPallets: e.target.value })} /></label><button className="clear" onClick={() => onChange({ carrier: "All", customer: "All", type: "All", risk: "All", minPallets: "", search: "", dateFrom: "", dateTo: "", timeFrom: "00:00", timeTo: "23:59", compare: false })}>Clear all</button></div></section> }

function Operations({ summary, risks, appointments, docks, routes, onOpen }: { summary: Summary; risks: Risk[]; appointments: Appointment[]; docks: Dock[]; routes: RouteLoad[]; onOpen: (a: Appointment) => void }) { const expected = appointments.filter(a => a.late_minutes > 0).length; return <><section className="kpis"><Kpi label="Appointments" value={`${appointments.length}`} note="Current operating window" icon={<CalendarClock />} tone="blue" /><Kpi label="Expected late arrivals" value={`${expected}`} note="Live ETA exceeds schedule" icon={<Route />} tone="red" /><Kpi label="SLA recovery probability" value="87%" note="Across recommended actions" icon={<Activity />} tone="green" /><Kpi label="Detention exposure" value={money(summary.total_exposure)} note="Current modeled exposure" icon={<CircleDollarSign />} tone="red" /><Kpi label="On-time turns" value={`${summary.on_time_performance}%`} note="Target ≥ 92%" icon={<ClipboardCheck />} tone="green" /></section><section className="grid"><article className="panel risks"><Title title="Live appointment queue" subtitle="Prioritized using LogiRoute ETA and warehouse impact" /><div>{risks.slice(0, 8).map(r => { const a = appointments.find(x => x.appointment_id === r.appointment_id); return <button key={r.appointment_id} onClick={() => a && onOpen(a)}><i className={r.risk_level.toLowerCase()} /><span><b>{r.appointment_id} <Badge value={r.risk_level} /></b><strong>{r.carrier}</strong><small>{r.origin.split(",").slice(-2).join(",")} → {r.destination.split(",").slice(-2).join(",")}</small></span><span><small>Live ETA</small><b>{time(r.estimated_arrival)}</b></span><span><small>Route signal</small><b>{r.root_cause}</b></span><span><small>Exposure</small><b className="danger">{money(r.financial_exposure)}</b></span><ChevronRight /></button> })}</div></article><article className="panel decision"><Title title="Arrival intelligence" subtitle="LogiRoute signals feeding Turn Time" icon={<Route />} />{routes.slice(0, 4).map(r => <div className="signal" key={r.load_id}><span className={`signal-icon ${r.route_status}`}><Truck /></span><div><b>{r.load_id} · {r.current_location}</b><small>{r.distance_remaining_miles} mi remaining · {r.speed_mph} mph</small></div><Badge value={r.late_minutes ? `${r.late_minutes} min late` : "on route"} /></div>)}</article><article className="panel docks"><Title title="Dock pulse" subtitle="Capacity aligned to predicted arrivals" />{docks.map(d => <div className="dock" key={d.dock_id}><span className={`dock-icon ${d.status}`}><Warehouse /></span><span><b>{d.dock_id}</b><small>{d.status.replace("_", " ")}</small></span><span><small>{d.utilization_pct}% utilized</small><i><em style={{ width: `${d.utilization_pct}%` }} /></i></span></div>)}</article><article className="panel"><Title title="Risk composition" subtitle="Current appointment portfolio" icon={<BarChart3 />} /><div className="bars">{["Critical", "High", "Medium", "Low"].map(level => { const count = risks.filter(r => r.risk_level === level).length; return <div key={level}><span>{level}<b>{count}</b></span><i><em className={level.toLowerCase()} style={{ width: `${Math.max(4, count / (risks.length || 1) * 100)}%` }} /></i></div> })}</div><div className="metric-strip"><span><b>{routes.filter(r => r.route_status !== "on_route").length}</b><small>Route exceptions</small></span><span><b>{docks.filter(d => Number(d.utilization_pct) > 75).length}</b><small>Busy docks</small></span><span><b>{summary.actions_available}</b><small>Recovery actions</small></span></div></article></section></> }

function Appointments({ items, selected, onSelect, routes, recs, onWhatIf, simulation, onRefresh }: { items: Appointment[]; selected: Appointment | null; onSelect: (a: Appointment) => void; routes: RouteLoad[]; recs: Recommendation[]; onWhatIf: (a: Appointment) => void; simulation: Simulation | null; onRefresh: () => void }) { const [filter, setFilter] = useState("All"), [sort, setSort] = useState<"schedule" | "risk">("schedule"), [page, setPage] = useState(1), [pageSize, setPageSize] = useState(10), [nowMs, setNowMs] = useState(Date.now()); useEffect(() => { const timer = window.setInterval(() => setNowMs(Date.now()), 1000); return () => window.clearInterval(timer) }, []); const filtered = items.filter(a => filter === "All" || a.risk_level === filter); const shown = [...filtered].sort((a, b) => sort === "risk" ? b.risk_score - a.risk_score : new Date(a.scheduled_time).getTime() - new Date(b.scheduled_time).getTime()); const pages = Math.max(1, Math.ceil(shown.length / pageSize)), paged = shown.slice((page - 1) * pageSize, page * pageSize); const current = selected || shown[0]; const route = routes.find(r => r.appointment_id === current?.appointment_id), rec = recs.find(r => r.appointment_id === current?.appointment_id && r.status === "pending"); return <section className="split-page"><article className="panel table-page"><Title title="Appointment queue" subtitle={`${shown.length} appointments · live ETA enabled`} action={<div className="parity-actions"><div className="filters">{["All", "Critical", "High", "Medium", "Low"].map(f => <button className={filter === f ? "active" : ""} onClick={() => { setFilter(f); setPage(1) }} key={f}>{f}</button>)}</div><AppointmentParityActions appointment={null} onChanged={onRefresh} /></div>} /><div className="page-toolbar"><div className="filters"><button className={sort === "schedule" ? "active" : ""} onClick={() => setSort("schedule")}>Schedule sort</button><button className={sort === "risk" ? "active" : ""} onClick={() => setSort("risk")}>Risk sort</button></div><label>Rows <select value={pageSize} onChange={e => { setPageSize(Number(e.target.value)); setPage(1) }}><option>10</option><option>25</option><option>50</option></select></label></div><div className="table-scroll"><table><thead><tr><th>Appointment</th><th>Facility</th><th>Customer</th><th>Carrier</th><th>Type</th><th>Status</th><th>Change</th><th>Pallets</th><th>Schedule</th><th>Live ETA</th><th>Late</th><th>Dock</th><th>Risk</th></tr></thead><tbody>{paged.map(a => <tr className={current?.appointment_id === a.appointment_id ? "selected-row" : ""} onClick={() => onSelect(a)} key={a.appointment_id}><td><b>{a.appointment_id}</b><small>{a.load_id}</small></td><td>{a.facility_id}</td><td>{a.customer}</td><td>{a.carrier}</td><td>{a.appointment_type}</td><td>{a.status}</td><td>{a.edit_count && a.reschedule_count ? "Edited + Rescheduled" : a.edit_count ? "Edited" : a.reschedule_count ? "Rescheduled" : "Original"}</td><td>{a.pallet_count}</td><td>{time(a.scheduled_time)}</td><td>{time(a.estimated_arrival)}</td><td className={a.late_minutes ? "danger" : "green-text"}>{a.late_minutes ? `${a.late_minutes} min` : "On time"}</td><td>{a.dock_id}</td><td><Badge value={a.risk_level} /></td></tr>)}</tbody></table></div><div className="page-toolbar"><span>Page {page} of {pages}</span><div className="filters"><button disabled={page <= 1} onClick={() => setPage(p => p - 1)}>Previous</button><button disabled={page >= pages} onClick={() => setPage(p => p + 1)}>Next</button></div></div></article>{current && <aside className="detail-card"><div className="detail-head"><div><small>APPOINTMENT DETAILS</small><h2>{current.appointment_id}</h2><p>{current.carrier} · {current.customer} · {current.load_id}</p></div><div className="parity-actions"><Badge value={current.risk_level} /><AppointmentParityActions appointment={current} onChanged={onRefresh} /></div></div><div className="sla-clock"><small>REMAINING SLA TIME</small><b>{liveRemainingSla(current, nowMs)} min</b><p>{current.late_minutes ? `${current.late_minutes} minutes behind appointment schedule` : "Arrival currently on schedule"}</p></div><dl><div><dt>Scheduled</dt><dd>{dateTime(current.scheduled_time)}</dd></div><div><dt>Live ETA</dt><dd>{dateTime(current.estimated_arrival)}</dd></div><div><dt>Assigned dock</dt><dd>{current.dock_id}</dd></div><div><dt>Predicted service</dt><dd>{current.predicted_duration_minutes} min</dd></div><div><dt>Route location</dt><dd>{route?.current_location || "At facility"}</dd></div><div><dt>Distance remaining</dt><dd>{route ? `${route.distance_remaining_miles} mi` : "—"}</dd></div></dl><AppointmentWorkspace appointmentId={current.appointment_id} /><AppointmentParityDetails appointment={current} onChanged={onRefresh} />{rec && <div className="detail-rec"><small>BEST NEXT ACTION</small><b>{rec.title}</b><p>{rec.rationale}</p><button className="primary" onClick={() => onWhatIf(current)}>Run What-If</button></div>}{simulation && <div className="scenario"><b>{simulation.sla_recovery_probability}% recovery probability</b><span>{simulation.recovered_minutes} min recovered · {money(simulation.estimated_cost_avoided)} avoided</span></div>}</aside>}</section> }
function AppointmentWorkspace({ appointmentId }: { appointmentId: string }) { const [workspace, setWorkspace] = useState<Workspace | null>(null); useEffect(() => { setWorkspace(null); const refresh = () => api.workspace(appointmentId).then(setWorkspace); refresh(); const timer = window.setInterval(refresh, 15000); return () => window.clearInterval(timer) }, [appointmentId]); if (!workspace) return <div className="workspace-loading">Loading operational timeline…</div>; return <div className="workspace-tabs"><section><h3>Operational timeline</h3>{workspace.timeline.map(e => <div className={`timeline-event ${e.status}`} key={e.label}><i /><span><b>{e.label}</b><small>{e.time ? time(e.time) : "Pending"}</small></span></div>)}</section><section><h3>Risk signals</h3><div className="risk-signal-grid">{workspace.risk_signals.map(s => <span key={s.label}><small>{s.label}</small><b>{s.unit === "USD" ? money(s.value) : `${s.value}${s.unit}`}</b></span>)}</div><h3>Impacted appointments</h3>{workspace.impacted_appointments.map(a => <div className="impacted" key={a.appointment_id}><b>{a.appointment_id}</b><small>{a.dock_id} · +{a.impact_minutes} min</small></div>)}</section></div> }

function Recommendations({ items, appointments, onDecision, onSimulate, simulation }: { items: Recommendation[]; appointments: Appointment[]; onDecision: (id: string, d: string) => void; onSimulate: (r: Recommendation) => void; simulation: Simulation | null }) { const [status, setStatus] = useState("pending"); const shown = items.filter(r => status === "all" || r.status === status); return <><div className="page-toolbar"><div className="filters">{["pending", "accepted", "rejected", "all"].map(s => <button className={status === s ? "active" : ""} onClick={() => setStatus(s)} key={s}>{s}</button>)}</div><span>{shown.length} actions</span></div><section className="recommend-grid">{shown.map(r => { const a = appointments.find(x => x.appointment_id === r.appointment_id); return <article className="rec-card" key={r.recommendation_id}><div><Badge value={r.status} /><span className="confidence">{r.confidence}% confidence</span></div><small>{r.appointment_id} · {a?.carrier}</small><h2>{r.title}</h2><p>{r.rationale}</p><div className="impact"><span><small>Minutes saved</small><b>{r.delay_recovered_minutes}</b></span><span><small>Cost avoided</small><b>{money(r.cost_avoided)}</b></span><span><small>Loads protected</small><b>{r.loads_protected}</b></span></div><div className="parity-mini-kpis"><span><small>Required resource</small><b>{r.action_type.replaceAll("_", " ")}</b></span><span><small>Action cost</small><b>{money(Math.round(r.cost_avoided * .12))}</b></span><span><small>Estimated savings</small><b>{money(r.cost_avoided)}</b></span><span><small>SLA impact</small><b>+{Math.min(99, Math.round(r.confidence * .94))}%</b></span></div><RecommendationDecisionActions rec={r} onDecision={onDecision} onSimulate={onSimulate} /></article> })}</section>{simulation && <div className="floating-result"><b>What-If complete</b><span>{simulation.sla_recovery_probability}% SLA recovery · {simulation.recovered_minutes} min saved · {money(simulation.estimated_cost_avoided)} avoided</span></div>}</> }
function Docks({ items, appointments }: { items: Dock[]; appointments: Appointment[] }) { return <section className="dock-grid">{items.map(d => { const queue = appointments.filter(a => a.dock_id === d.dock_id); return <article className="dock-card" key={d.dock_id}><div><span className={`dock-icon ${d.status}`}><Warehouse /></span><Badge value={d.status} /></div><h2>{d.dock_name}</h2><div className="gauge"><i><em style={{ width: `${d.utilization_pct}%` }} /></i><b>{d.utilization_pct}%</b></div><p>{queue.length} appointments assigned</p><div className="mini-queue">{queue.slice(0, 4).map(a => <span key={a.appointment_id}><b>{a.appointment_id}</b><small>{time(a.estimated_arrival)} · {a.carrier}</small></span>)}</div><footer>Available {d.available_at ? time(d.available_at) : "now"}</footer></article> })}</section> }
function Carriers({ items, routes }: { items: Carrier[]; routes: RouteLoad[] }) { return <article className="panel table-page"><Title title="Carrier reliability" subtitle="Historical performance with today's live route execution" /><div className="table-scroll"><table><thead><tr><th>Carrier</th><th>Reliability</th><th>On-time</th><th>Total loads</th><th>Live loads</th><th>Route exceptions</th><th>Assessment</th></tr></thead><tbody>{items.map(c => { const live = routes.filter(r => r.carrier === c.carrier_name), exceptions = live.filter(r => r.route_status !== "on_route").length; return <tr key={c.carrier_id}><td><b>{c.carrier_name}</b><small>{c.carrier_id}</small></td><td><div className="scorebar"><i><em style={{ width: `${c.reliability_score}%` }} /></i>{c.reliability_score}%</div></td><td>{c.on_time_pct}%</td><td>{c.total_loads}</td><td>{live.length}</td><td>{exceptions}</td><td><Badge value={c.reliability_score >= 90 ? "Strong" : c.reliability_score >= 84 ? "Monitor" : "At risk"} /></td></tr> })}</tbody></table></div></article> }
function Alerts({ items, onAck, onOpen }: { items: Alert[]; onAck: (id: string) => void; onOpen: (id: string) => void }) { return <section className="alert-list">{items.map(a => <article className={`alert-card ${a.acknowledged ? "resolved" : ""}`} key={a.alert_id}><span className={`alert-symbol ${a.severity}`}><AlertTriangle /></span><div><small>{a.severity.toUpperCase()} · {dateTime(a.created_at)}</small><h2>{a.title}</h2><p>{a.message}</p><b>{a.appointment_id}</b></div><AlertParityActions alert={a} onAck={onAck} onOpen={onOpen} /></article>)}</section> }
function AnalyticsPage({ data, appointments, facilityId }: { data: Analytics; appointments: Appointment[]; facilityId: string }) { const max = Math.max(...Object.values(data.risk_distribution), 1); return <><section className="kpis"><Kpi label="Total appointments" value={`${data.total_appointments}`} note="Current dataset" icon={<CalendarClock />} tone="blue" /><Kpi label="Expected late" value={`${data.expected_late_pct}%`} note={`${data.expected_late} live ETA exceptions`} icon={<Route />} tone="red" /><Kpi label="Average risk" value={`${data.average_risk_score}`} note="Portfolio score" icon={<Activity />} tone="purple" /><Kpi label="Traffic delay" value={`${data.average_traffic_delay} min`} note="Average active route" icon={<Truck />} tone="red" /><Kpi label="Exposure" value={money(data.total_exposure)} note="Potential detention and SLA cost" icon={<CircleDollarSign />} tone="green" /></section><section className="analytics-grid"><article className="panel chart"><Title title="Risk distribution" subtitle="Appointments by current operational risk" />{Object.entries(data.risk_distribution).map(([k, v]) => <div className="chart-row" key={k}><span>{k}</span><i><em className={k.toLowerCase()} style={{ width: `${v / max * 100}%` }} /></i><b>{v}</b></div>)}</article><article className="panel chart"><Title title="Route execution" subtitle="Live LogiRoute status distribution" />{Object.entries(data.route_status_distribution).map(([k, v]) => <div className="chart-row" key={k}><span>{k.replaceAll("_", " ")}</span><i><em className={k} style={{ width: `${v / Math.max(...Object.values(data.route_status_distribution), 1) * 100}%` }} /></i><b>{v}</b></div>)}</article><article className="panel table-page wide"><Title title="SLA exposure detail" subtitle="Highest impact appointments" /><div className="table-scroll"><table><thead><tr><th>Appointment</th><th>Carrier</th><th>Late minutes</th><th>Predicted duration</th><th>SLA</th><th>Exposure</th></tr></thead><tbody>{[...appointments].sort((a, b) => b.financial_exposure - a.financial_exposure).slice(0, 10).map(a => <tr key={a.appointment_id}><td><b>{a.appointment_id}</b></td><td>{a.carrier}</td><td>{a.late_minutes}</td><td>{a.predicted_duration_minutes}</td><td>{a.sla_minutes}</td><td className="danger">{money(a.financial_exposure)}</td></tr>)}</tbody></table></div></article></section><AnalyticsParity facilityId={facilityId} /></> }
function LogiRoute({ items, facilityId, facilityName, onAppointment }: { items: RouteLoad[]; facilityId: string; facilityName?: string; onAppointment: (id: string) => void }) {
    const [selected, setSelected] = useState<RouteLoad | undefined>(items[0]);
    const [filter, setFilter] = useState("all");
    const [riskFilter, setRiskFilter] = useState("all");
    const [carrierFilter, setCarrierFilter] = useState("all");
    const [search, setSearch] = useState("");
    const [intelligence, setIntelligence] = useState<LogiRouteIntelligence | null>(null);
    const [network, setNetwork] = useState<LogiRouteNetworkIntelligence | null>(null);

    useEffect(() => {
        setSelected(prev => prev ? (items.find(x => x.load_id === prev.load_id) || items[0]) : items[0]);
    }, [items]);

    useEffect(() => {
        if (!selected?.load_id) {
            setIntelligence(null);
            return;
        }
        let cancelled = false;
        const refresh = async () => {
            try {
                const value = await logiRouteApi.intelligence(selected.load_id);
                if (!cancelled) setIntelligence(value);
            } catch (error) {
                console.error("Unable to refresh LogiRoute intelligence", error);
            }
        };
        void refresh();
        const timer = window.setInterval(refresh, 15000);
        return () => {
            cancelled = true;
            window.clearInterval(timer);
        };
    }, [selected?.load_id]);

    useEffect(() => {
        let cancelled = false;
        const refresh = async () => {
            try {
                const value = await logiRouteApi.network(facilityId);
                if (!cancelled) setNetwork(value);
            } catch (error) {
                console.error("Unable to refresh LogiRoute network intelligence", error);
            }
        };
        void refresh();
        const timer = window.setInterval(refresh, 30000);
        return () => {
            cancelled = true;
            window.clearInterval(timer);
        };
    }, [facilityId]);

    const carriers = [...new Set(items.map(item => item.carrier))].sort();

    const hasSelectedIntelligence =
        intelligence !== null &&
        selected !== undefined &&
        intelligence.load_id === selected.load_id;

    const selectedLiveEta: string =
        hasSelectedIntelligence
            ? intelligence.live_eta
            : selected?.live_eta ?? "";

    const selectedLateMinutes: number =
        hasSelectedIntelligence
            ? intelligence.canonical_late_minutes
            : selected?.late_minutes ?? 0;

    const shown = items.filter(route =>
        (filter === "all" || route.route_status === filter) &&
        (riskFilter === "all" || route.risk_level === riskFilter) &&
        (carrierFilter === "all" || route.carrier === carrierFilter) &&
        (!search || `${route.load_id} ${route.appointment_id} ${route.carrier} ${route.current_location}`.toLowerCase().includes(search.toLowerCase()))
    );

    return <section className="route-page lr-route-page">
        <div className="lr-route-top-grid">
        <article className="route-map-panel">
            <div className="route-toolbar">
                <div>
                    <small>LIVE VEHICLE INTELLIGENCE</small>
                    <h2>Live inbound network</h2>
                </div>
                <div className="filters">
                    {["all", "major_disruption", "delayed", "weather_watch", "on_route", "arriving", "arrived"].map(f =>
                        <button className={filter === f ? "active" : ""} onClick={() => setFilter(f)} key={f}>{f.replaceAll("_", " ")}</button>
                    )}
                </div>
            </div>

            <div className="lr-map-filters">
                <label>
                    <small>Search map</small>
                    <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Load, appointment, carrier, location…" />
                </label>
                <label>
                    <small>Risk</small>
                    <select value={riskFilter} onChange={e => setRiskFilter(e.target.value)}>
                        <option value="all">All risks</option>
                        {["Critical", "High", "Medium", "Low"].map(value => <option key={value}>{value}</option>)}
                    </select>
                </label>
                <label>
                    <small>Carrier</small>
                    <select value={carrierFilter} onChange={e => setCarrierFilter(e.target.value)}>
                        <option value="all">All carriers</option>
                        {carriers.map(value => <option key={value}>{value}</option>)}
                    </select>
                </label>
                <span>{shown.length} visible vehicles</span>
            </div>

            <LogiRouteMap
                trucks={shown}
                selectedLoadId={selected?.load_id}
                facilityId={facilityId}
                facilityName={facilityName}
                onSelectTruck={setSelected}
                intelligence={intelligence}
            />

            <div className="route-summary">
                <span><b>{items.length}</b> tracked loads</span>
                <span><b>{items.filter(r => r.late_minutes > 0).length}</b> predicted late</span>
                <span><b>{items.filter(r => r.route_status === "major_disruption").length}</b> major disruptions</span>
                <span><b>{network?.inside_geofence ?? 0}</b> inside geofence</span>
                <span><b>15 sec</b> live refresh</span>
            </div>
        </article>

        {selected && <aside className="route-detail">
            <div>
                <Badge value={selected.route_status} />
                <small>Updated {time(selected.last_ping)}</small>
            </div>
            <h2>{selected.load_id}</h2>
            <p>{selected.carrier}</p>

            <div className="eta">
                <small>LIVE ARRIVAL FORECAST</small>
                <b>{time(selectedLiveEta)}</b>
                <span className={selectedLateMinutes ? "danger" : "green-text"}>
                    {selectedLateMinutes ? `${selectedLateMinutes} min late` : "On time"}
                </span>
            </div>

            <dl>
                <div><dt>Current location</dt><dd>{selected.current_location}</dd></div>
                <div><dt>Next waypoint</dt><dd>{selected.next_waypoint}</dd></div>
                <div><dt>Speed</dt><dd>{selected.speed_mph} mph</dd></div>
                <div><dt>Distance remaining</dt><dd>{selected.distance_remaining_miles} mi</dd></div>
                <div><dt>Traffic delay</dt><dd>{selected.traffic_delay_minutes} min</dd></div>
                <div><dt>Weather delay</dt><dd>{selected.weather_delay_minutes} min</dd></div>
                <div><dt>Coordinates</dt><dd>{selected.latitude.toFixed(4)}, {selected.longitude.toFixed(4)}</dd></div>
                <div><dt>Appointment</dt><dd>{selected.appointment_id}</dd></div>
            </dl>

            <div className="route-impact">
                <small>TURN TIME IMPACT</small>
                <p>{selectedLateMinutes
                    ? "Live ETA moved beyond the appointment schedule. Turn Time has recalculated dock conflict, SLA recovery and financial exposure."
                    : "Truck remains inside its appointment window. No recovery action is required."}
                </p>
            </div>

            <button className="primary full" onClick={() => onAppointment(selected.appointment_id)}>
                Open Turn Time appointment
            </button>
        </aside>}
        </div>

        <section className="lr-intelligence-workspace">
            <div className="lr-intelligence-workspace-head">
                <div>
                    <small>LOGIROUTE AI INTELLIGENCE</small>
                    <h2>Predictive route & dock intelligence</h2>
                    <p>
                        Live route progression, operational risk, ETA intelligence,
                        dock orchestration, lane analytics and AI decision support.
                    </p>
                </div>

                {selected && (
                    <div className="lr-selected-trip">
                        <span>
                            <small>Selected load</small>
                            <b>{selected.load_id}</b>
                        </span>
                        <span>
                            <small>Appointment</small>
                            <b>{selected.appointment_id}</b>
                        </span>
                        <span>
                            <small>Live ETA</small>
                            <b>{time(selectedLiveEta)}</b>
                        </span>
                    </div>
                )}
            </div>

            <LogiRouteIntelligencePanel
                intelligence={intelligence}
                network={network}
            />
        </section>
    </section>
}
function Missions({ items, appointments, onOpen }: { items: Mission[]; appointments: Appointment[]; onOpen: (id: string) => void }) { const [status, setStatus] = useState("all"); const shown = items.filter(m => status === "all" || m.status === status); return <><div className="page-toolbar"><div className="filters">{["all", "open", "monitoring"].map(s => <button className={status === s ? "active" : ""} onClick={() => setStatus(s)} key={s}>{s}</button>)}</div><span>{shown.length} operational missions</span></div><section className="mission-grid">{shown.map(m => { const a = appointments.find(x => x.appointment_id === m.appointment_id); return <article className="mission-card" key={m.mission_id}><div><Badge value={m.priority} /><Badge value={m.status} /></div><small>{m.mission_id} · DUE IN {m.due_minutes} MIN</small><h2>{m.title}</h2><p>{m.objective}</p><dl><div><dt>Appointment</dt><dd>{m.appointment_id}</dd></div><div><dt>Carrier</dt><dd>{a?.carrier}</dd></div><div><dt>Owner</dt><dd>{m.owner}</dd></div><div><dt>Dock</dt><dd>{a?.dock_id}</dd></div></dl><MissionParityActions mission={m} onOpen={onOpen} /></article> })}</section></> }
function Copilot({ appointment, onClose }: { appointment: Appointment | null; onClose: () => void }) { const [question, setQuestion] = useState("What needs my attention?"), [answer, setAnswer] = useState(""), [busy, setBusy] = useState(false); const ask = async (q = question, scoped = false) => { setQuestion(q); setBusy(true); try { const r = await api.copilot(q, scoped ? appointment?.appointment_id : undefined); setAnswer(r.answer) } finally { setBusy(false) } }; return <div className="copilot-panel"><div className="copilot-head"><span><BrainCircuit /></span><div><b>Operations Copilot</b><small>{appointment ? `Warehouse-wide · ${appointment.appointment_id} available` : "Warehouse-wide intelligence"}</small></div><button onClick={onClose}>×</button></div><div className="copilot-body"><p className="assistant-msg">Ask about late arrivals, SLA exposure, docks, carriers, costs or the selected appointment.</p>{answer && <p className="assistant-msg answer">{answer}</p>}{busy && <p className="assistant-msg">Analyzing live operations…</p>}<div className="prompt-chips">{["Show expected late arrivals", "What is our cost exposure?", "Which dock is constrained?", "Compare carriers"].map(q => <button onClick={() => ask(q)} key={q}>{q}</button>)}</div></div><div className="copilot-input"><input value={question} onChange={e => setQuestion(e.target.value)} onKeyDown={e => e.key === "Enter" && ask()} />{appointment && <button onClick={() => ask(`Explain ${appointment.appointment_id}`, true)}>Explain appointment</button>}<button className="primary" onClick={() => ask()}>Ask</button></div></div> }
function Modal({ children, onClose }: { children: ReactNode; onClose: () => void }) { return <div className="overlay" onClick={onClose}><article className="brief" onClick={e => e.stopPropagation()}><button onClick={onClose}>×</button>{children}</article></div> }
