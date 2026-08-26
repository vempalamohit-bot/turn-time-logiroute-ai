import { useEffect, useMemo, useState } from "react";
import { getLiveRoutes, type RouteLoad } from "../services/logiroute";

type Props = { facilityId?: string; onOpenAppointment: (appointmentId: string) => void };

const statusLabels: Record<string, string> = {
  all: "All loads",
  major_disruption: "Major disruption",
  delayed: "Delayed",
  weather_watch: "Weather watch",
  on_route: "On route",
};

export function LogiRoutePage({ facilityId, onOpenAppointment }: Props) {
  const [routes, setRoutes] = useState<RouteLoad[]>([]);
  const [selected, setSelected] = useState<RouteLoad | null>(null);
  const [status, setStatus] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    getLiveRoutes(facilityId)
      .then((items) => { setRoutes(items); setSelected(items[0] ?? null); setError(null); })
      .catch((reason: Error) => setError(reason.message))
      .finally(() => setLoading(false));
  }, [facilityId]);

  const shown = useMemo(
    () => routes.filter((route) => status === "all" || route.route_status === status),
    [routes, status],
  );

  if (loading) return <section className="panel logiroute-state">Loading live vehicle telemetry…</section>;
  if (error) return <section className="panel logiroute-state error">{error}</section>;

  return (
    <div className="logiroute-workspace">
      <header className="logiroute-header">
        <div><span>LIVE VEHICLE INTELLIGENCE</span><h1>LogiRoute AI</h1><p>Precise vehicle location and arrival predictions feeding Turn Time decisions.</p></div>
        <div className="route-kpis"><b>{routes.length}<small>Tracked loads</small></b><b>{routes.filter((r) => r.late_minutes > 0).length}<small>Predicted late</small></b><b>{routes.filter((r) => r.route_status === "major_disruption").length}<small>Major disruptions</small></b></div>
      </header>

      <div className="route-filter-row">
        {Object.entries(statusLabels).map(([value, label]) => <button key={value} className={status === value ? "active" : ""} onClick={() => setStatus(value)}>{label}</button>)}
      </div>

      <section className="route-layout">
        <article className="network-map" aria-label="Interactive live truck map">
          <div className="map-grid"/><div className="route-road road-one"/><div className="route-road road-two"/><div className="route-road road-three"/>
          <span className="facility-marker">ATLANTA DC</span>
          {shown.slice(0, 30).map((route, index) => (
            <button
              key={route.load_id}
              className={`route-truck ${route.route_status} ${selected?.load_id === route.load_id ? "selected" : ""}`}
              style={{ left: `${6 + (index * 17) % 84}%`, top: `${9 + (index * 23) % 75}%` }}
              onMouseEnter={() => setSelected(route)}
              onFocus={() => setSelected(route)}
              onClick={() => onOpenAppointment(route.appointment_id)}
              aria-label={`Open appointment ${route.appointment_id} for ${route.load_id}`}
            >
              <span aria-hidden="true">▰</span>
              <span className="route-tooltip" role="tooltip">
                <strong>{route.load_id} · {route.carrier}</strong>
                <small>Appointment {route.appointment_id} · {formatDateTime(route.scheduled_time)}</small>
                <small>Live ETA {formatTime(route.live_eta)} · {route.late_minutes ? `${route.late_minutes} min late` : "On time"}</small>
                <small>{route.current_location} · {route.distance_remaining_miles} mi · {route.speed_mph} mph</small>
                <em>Click to open appointment →</em>
              </span>
            </button>
          ))}
        </article>

        {selected && <aside className="route-detail-panel panel">
          <div className="route-detail-top"><span className={`route-status ${selected.route_status}`}>{statusLabels[selected.route_status]}</span><small>Updated {formatTime(selected.last_ping)}</small></div>
          <h2>{selected.load_id}</h2><p>{selected.carrier} · {selected.customer_name}</p>
          <div className="live-eta"><span>LIVE ARRIVAL FORECAST</span><strong>{formatTime(selected.live_eta)}</strong><b className={selected.late_minutes ? "late" : "on-time"}>{selected.late_minutes ? `${selected.late_minutes} minutes late` : "On time"}</b><small>{selected.eta_confidence}% ETA confidence</small></div>
          <dl><div><dt>Appointment</dt><dd>{selected.appointment_id}</dd></div><div><dt>Scheduled</dt><dd>{formatDateTime(selected.scheduled_time)}</dd></div><div><dt>Current location</dt><dd>{selected.current_location}</dd></div><div><dt>Next waypoint</dt><dd>{selected.next_waypoint}</dd></div><div><dt>Speed</dt><dd>{selected.speed_mph} mph</dd></div><div><dt>Distance</dt><dd>{selected.distance_remaining_miles} mi</dd></div><div><dt>Traffic delay</dt><dd>{selected.traffic_delay_minutes} min</dd></div><div><dt>Weather delay</dt><dd>{selected.weather_delay_minutes} min</dd></div></dl>
          <div className="turn-time-impact"><b>TURN TIME IMPACT</b><p>{selected.late_minutes ? "The live ETA has moved beyond the appointment window. Turn Time has recalculated SLA risk, dock pressure, downstream impact, and recovery options." : "The truck remains inside its appointment window. Continue monitoring live telemetry."}</p></div>
          <button className="open-appointment-button" onClick={() => onOpenAppointment(selected.appointment_id)}>Open Turn Time appointment</button>
        </aside>}
      </section>
    </div>
  );
}

function formatTime(value: string) { return new Date(value).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }); }
function formatDateTime(value: string) { return new Date(value).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }); }
