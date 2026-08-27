import { useEffect, useMemo, useRef, useState } from "react";
import {
    Circle,
    CircleMarker,
    MapContainer,
    Marker,
    Polyline,
    Popup,
    TileLayer,
    Tooltip,
    useMap,
    useMapEvents,
} from "react-leaflet";
import L from "leaflet";
import type { RouteLoad } from "./api";
import type { LogiRouteIntelligence } from "./logirouteApi";
import "leaflet/dist/leaflet.css";

type Props = {
    trucks: RouteLoad[];
    selectedLoadId?: string;
    facilityId: string;
    facilityName?: string;
    onSelectTruck: (truck: RouteLoad) => void;
    intelligence?: LogiRouteIntelligence | null;
};

const FACILITY_CENTERS: Record<string, [number, number]> = {
    FAC001: [33.7490, -84.3880],
    FAC002: [32.7767, -96.7970],
    FAC003: [41.8781, -87.6298],
    FAC004: [40.7357, -74.1724],
    FAC005: [34.0522, -118.2437],
    FAC006: [25.7617, -80.1918],
    FAC007: [47.6062, -122.3321],
    FAC008: [33.4484, -112.0740],
    FAC009: [39.7392, -104.9903],
    FAC010: [29.7604, -95.3698],
};

function statusColor(status?: string) {
    if (status === "major_disruption") return "#dc2626";
    if (status === "delayed") return "#ea580c";
    if (status === "weather_watch") return "#d97706";
    if (status === "arriving") return "#7c3aed";
    if (status === "arrived") return "#059669";
    return "#2563eb";
}

function truckIcon(truck: RouteLoad, selected: boolean) {
    const color = statusColor(truck.route_status);
    return L.divIcon({
        className: "loct-truck-icon-shell",
        iconSize: [42, 42],
        iconAnchor: [21, 21],
        popupAnchor: [0, -22],
        html: `
            <div class="loct-map-truck ${selected ? "is-selected" : ""}" style="--truck-color:${color}">
                ${selected ? '<span class="loct-map-truck-pulse"></span>' : ""}
                <span class="loct-map-truck-body">
                    <svg viewBox="0 0 28 22" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">
                        <path d="M2 4.5h14v11H2z" fill="white"/>
                        <path d="M16 8h5.1l4.2 4.1v3.4H16z" fill="white"/>
                        <path d="M18 9.6h2.5l2.2 2.2H18z" fill="var(--truck-color)"/>
                        <circle cx="7" cy="17.5" r="2.6" fill="white"/>
                        <circle cx="21" cy="17.5" r="2.6" fill="white"/>
                        <circle cx="7" cy="17.5" r="1.15" fill="var(--truck-color)"/>
                        <circle cx="21" cy="17.5" r="1.15" fill="var(--truck-color)"/>
                    </svg>
                </span>
            </div>
        `,
    });
}

function clusterIcon(count: number, critical: number) {
    return L.divIcon({
        className: "lr-cluster-shell",
        iconSize: [44, 44],
        iconAnchor: [22, 22],
        html: `<div class="lr-cluster ${critical ? "has-critical" : ""}"><b>${count}</b><small>${critical ? `${critical} !` : "trucks"}</small></div>`,
    });
}

function MapResizeController() {
    const map = useMap();
    useEffect(() => {
        const refresh = () => requestAnimationFrame(() => map.invalidateSize({ pan: false, animate: false }));
        refresh();
        const secondPass = window.setTimeout(refresh, 150);
        const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(refresh) : null;
        observer?.observe(map.getContainer());
        window.addEventListener("resize", refresh);
        return () => {
            window.clearTimeout(secondPass);
            observer?.disconnect();
            window.removeEventListener("resize", refresh);
        };
    }, [map]);
    return null;
}

function FleetController({ trucks, selected }: { trucks: RouteLoad[]; selected?: RouteLoad }) {
    const map = useMap();
    const fleetSignature = useMemo(() => trucks.map(t => t.load_id).sort().join("|"), [trucks]);
    const lastFleetSignature = useRef("");

    useEffect(() => {
        if (!trucks.length || lastFleetSignature.current === fleetSignature) return;
        const bounds = L.latLngBounds(trucks.map(t => [t.latitude, t.longitude] as [number, number]));
        window.setTimeout(() => {
            map.invalidateSize({ pan: false, animate: false });
            if (trucks.length === 1) map.setView([trucks[0].latitude, trucks[0].longitude], 10, { animate: false });
            else map.fitBounds(bounds, { padding: [48, 48], maxZoom: 9, animate: false });
        }, 100);
        lastFleetSignature.current = fleetSignature;
    }, [fleetSignature, map, trucks]);

    useEffect(() => {
        if (!selected) return;
        const point: [number, number] = [selected.latitude, selected.longitude];
        if (!map.getBounds().pad(-0.1).contains(point)) {
            map.panTo(point, { animate: true, duration: 0.5 });
        }
    }, [map, selected?.load_id, selected?.latitude, selected?.longitude]);

    return null;
}

function TruckLayer({
    trucks,
    selectedLoadId,
    onSelectTruck,
}: {
    trucks: RouteLoad[];
    selectedLoadId?: string;
    onSelectTruck: (truck: RouteLoad) => void;
}) {
    const map = useMap();
    const [zoom, setZoom] = useState(map.getZoom());

    useMapEvents({
        zoomend: () => setZoom(map.getZoom()),
    });

    if (zoom >= 7 || trucks.length <= 16) {
        return (
            <>
                {trucks.map(truck => (
                    <Marker
                        key={truck.load_id}
                        position={[truck.latitude, truck.longitude]}
                        icon={truckIcon(truck, truck.load_id === selectedLoadId)}
                        zIndexOffset={truck.load_id === selectedLoadId ? 1000 : 0}
                        eventHandlers={{ click: () => onSelectTruck(truck) }}
                    >
                        <Tooltip direction="top" offset={[0, -20]} opacity={0.98}>
                            <div className="loct-map-tooltip">
                                <strong>{truck.load_id} · {truck.carrier}</strong>
                                <span>{truck.distance_remaining_miles.toFixed(1)} mi · {truck.speed_mph.toFixed(1)} mph</span>
                                <span>ETA {new Date(truck.live_eta).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })} · {truck.late_minutes > 0 ? `${truck.late_minutes} min late` : "On time"}</span>
                            </div>
                        </Tooltip>
                    </Marker>
                ))}
            </>
        );
    }

    const cell = zoom <= 4 ? 5 : zoom === 5 ? 2.5 : 1.1;
    const groups = new Map<string, RouteLoad[]>();
    trucks.forEach(truck => {
        const key = `${Math.round(truck.latitude / cell)}:${Math.round(truck.longitude / cell)}`;
        groups.set(key, [...(groups.get(key) || []), truck]);
    });

    return (
        <>
            {[...groups.entries()].map(([key, group]) => {
                if (group.length === 1) {
                    const truck = group[0];
                    return (
                        <Marker
                            key={truck.load_id}
                            position={[truck.latitude, truck.longitude]}
                            icon={truckIcon(truck, truck.load_id === selectedLoadId)}
                            eventHandlers={{ click: () => onSelectTruck(truck) }}
                        />
                    );
                }
                const lat = group.reduce((s, x) => s + x.latitude, 0) / group.length;
                const lon = group.reduce((s, x) => s + x.longitude, 0) / group.length;
                const critical = group.filter(x => ["Critical", "High"].includes(x.risk_level)).length;
                return (
                    <Marker
                        key={key}
                        position={[lat, lon]}
                        icon={clusterIcon(group.length, critical)}
                        eventHandlers={{
                            click: () => map.setView([lat, lon], Math.min(10, zoom + 2), { animate: true }),
                        }}
                    >
                        <Tooltip>{group.length} vehicles · {critical} High/Critical</Tooltip>
                    </Marker>
                );
            })}
        </>
    );
}

export default function LogiRouteMap({
    trucks,
    selectedLoadId,
    facilityId,
    facilityName,
    onSelectTruck,
    intelligence,
}: Props) {
    const center = FACILITY_CENTERS[facilityId] || FACILITY_CENTERS.FAC001;
    const validTrucks = useMemo(
        () => trucks.filter(t => Number.isFinite(t.latitude) && Number.isFinite(t.longitude)),
        [trucks]
    );
    const selected = validTrucks.find(t => t.load_id === selectedLoadId);

    const breadcrumb = intelligence?.breadcrumb?.map(
        p => [p.latitude, p.longitude] as [number, number]
    ) || [];
    const remainingCorridor =
        selected && intelligence
            ? [
                  [selected.latitude, selected.longitude] as [number, number],
                  [intelligence.geofence.facility_latitude, intelligence.geofence.facility_longitude] as [number, number],
              ]
            : [];

    return (
        <div className="logiroute-real-map">
            <MapContainer
                center={center}
                zoom={7}
                minZoom={3}
                maxZoom={18}
                zoomControl
                scrollWheelZoom
                doubleClickZoom
                dragging
                touchZoom
                keyboard
                className="logiroute-leaflet-map"
            >
                <TileLayer
                    attribution="&copy; OpenStreetMap contributors"
                    url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                    maxZoom={19}
                />

                <MapResizeController />
                <FleetController trucks={validTrucks} selected={selected} />

                {intelligence && (
                    <Circle
                        center={[
                            intelligence.geofence.facility_latitude,
                            intelligence.geofence.facility_longitude,
                        ]}
                        radius={intelligence.geofence.radius_miles * 1609.344}
                        pathOptions={{
                            color: "#0f766e",
                            fillColor: "#14b8a6",
                            fillOpacity: 0.07,
                            weight: 2,
                            dashArray: "6 5",
                        }}
                    />
                )}

                {breadcrumb.length >= 2 && (
                    <Polyline
                        positions={breadcrumb}
                        pathOptions={{
                            color: "#2563eb",
                            weight: 4,
                            opacity: 0.72,
                        }}
                    >
                        <Tooltip>Retained GPS breadcrumb trail</Tooltip>
                    </Polyline>
                )}

                {remainingCorridor.length === 2 && (
                    <Polyline
                        positions={remainingCorridor}
                        pathOptions={{
                            color: "#0f766e",
                            weight: 4,
                            opacity: 0.62,
                            dashArray: "9 8",
                        }}
                    >
                        <Tooltip>Remaining modeled arrival corridor</Tooltip>
                    </Polyline>
                )}

                {intelligence?.events
                    .filter(event => Number.isFinite(event.latitude) && Number.isFinite(event.longitude))
                    .map(event => (
                        <CircleMarker
                            key={`${event.recorded_at}-${event.type}`}
                            center={[event.latitude, event.longitude]}
                            radius={5}
                            pathOptions={{
                                color: event.severity === "high" ? "#dc2626" : "#d97706",
                                fillOpacity: 0.9,
                                weight: 2,
                            }}
                        >
                            <Tooltip>
                                <strong>{event.title}</strong><br />
                                {event.detail}
                            </Tooltip>
                        </CircleMarker>
                    ))}

                <CircleMarker
                    center={center}
                    radius={8}
                    pathOptions={{ color: "#0f766e", fillColor: "#14b8a6", fillOpacity: 1, weight: 3 }}
                >
                    <Tooltip direction="top"><strong>{facilityName || "Distribution Center"}</strong></Tooltip>
                    <Popup><strong>{facilityName || "Distribution Center"}</strong><br />Active Turn Time facility</Popup>
                </CircleMarker>

                <TruckLayer
                    trucks={validTrucks}
                    selectedLoadId={selectedLoadId}
                    onSelectTruck={onSelectTruck}
                />
            </MapContainer>

            <div className="logiroute-map-status">
                <span className="logiroute-map-live-dot" />
                <strong>LIVE GPS TELEMETRY</strong>
                <small>{validTrucks.length} vehicles · 15 sec refresh</small>
            </div>

            <div className="logiroute-map-help">
                Scroll to zoom · drag to pan · click a truck · clusters expand on click
            </div>
        </div>
    );
}
