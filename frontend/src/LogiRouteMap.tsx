import { useEffect, useMemo, useRef } from "react";
import {
    CircleMarker,
    MapContainer,
    Marker,
    Popup,
    TileLayer,
    Tooltip,
    useMap,
} from "react-leaflet";
import L from "leaflet";
import type { RouteLoad } from "./api";

/*
 * CRITICAL:
 * Leaflet's own stylesheet contains the pane/tile/marker positioning rules.
 * Without this import the tiles load, but appear as disconnected blocks.
 */
import "leaflet/dist/leaflet.css";

type Props = {
    trucks: RouteLoad[];
    selectedLoadId?: string;
    facilityId: string;
    facilityName?: string;
    onSelectTruck: (truck: RouteLoad) => void;
};

const FACILITY_CENTERS: Record<string, [number, number]> = {
    FAC001: [33.7490, -84.3880],   // Atlanta
    FAC002: [32.7767, -96.7970],   // Dallas
    FAC003: [41.8781, -87.6298],   // Chicago
    FAC004: [40.7357, -74.1724],   // Newark
    FAC005: [34.0522, -118.2437],  // Los Angeles
    FAC006: [25.7617, -80.1918],   // Miami
    FAC007: [47.6062, -122.3321],  // Seattle
    FAC008: [33.4484, -112.0740],  // Phoenix
    FAC009: [39.7392, -104.9903],  // Denver
    FAC010: [29.7604, -95.3698],   // Houston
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
            <div
                class="loct-map-truck ${selected ? "is-selected" : ""}"
                style="--truck-color:${color}"
            >
                ${selected ? '<span class="loct-map-truck-pulse"></span>' : ""}
                <span class="loct-map-truck-body">
                    <svg
                        viewBox="0 0 28 22"
                        aria-hidden="true"
                        xmlns="http://www.w3.org/2000/svg"
                    >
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

/**
 * Leaflet reads its host size when the map initializes.
 * The CT content panel can finish resizing a few frames later, so tell
 * Leaflet to recalculate whenever the map card size changes.
 */
function MapResizeController() {
    const map = useMap();

    useEffect(() => {
        const container = map.getContainer();

        const refresh = () => {
            requestAnimationFrame(() => {
                map.invalidateSize({
                    pan: false,
                    animate: false,
                });
            });
        };

        refresh();

        const secondPass = window.setTimeout(
            refresh,
            150
        );

        const observer =
            typeof ResizeObserver !== "undefined"
                ? new ResizeObserver(refresh)
                : null;

        observer?.observe(container);

        window.addEventListener(
            "resize",
            refresh
        );

        return () => {
            window.clearTimeout(secondPass);
            observer?.disconnect();
            window.removeEventListener(
                "resize",
                refresh
            );
        };
    }, [map]);

    return null;
}

/**
 * Fit the fleet only when the list of visible trucks changes because of
 * a facility/filter change. Live GPS coordinate changes do NOT refit the
 * map, so the operator's zoom/pan stays exactly where they left it.
 */
function FleetController({
    trucks,
    selected,
}: {
    trucks: RouteLoad[];
    selected?: RouteLoad;
}) {
    const map = useMap();

    const fleetSignature = useMemo(
        () =>
            trucks
                .map(t => t.load_id)
                .sort()
                .join("|"),
        [trucks]
    );

    const lastFleetSignature = useRef("");

    useEffect(() => {
        if (!trucks.length) return;

        if (
            lastFleetSignature.current ===
            fleetSignature
        ) {
            return;
        }

        const bounds = L.latLngBounds(
            trucks.map(
                t =>
                    [
                        t.latitude,
                        t.longitude,
                    ] as [number, number]
            )
        );

        window.setTimeout(() => {
            map.invalidateSize({
                pan: false,
                animate: false,
            });

            if (trucks.length === 1) {
                map.setView(
                    [
                        trucks[0].latitude,
                        trucks[0].longitude,
                    ],
                    10,
                    { animate: false }
                );
            } else {
                map.fitBounds(bounds, {
                    padding: [48, 48],
                    maxZoom: 9,
                    animate: false,
                });
            }
        }, 100);

        lastFleetSignature.current =
            fleetSignature;
    }, [
        fleetSignature,
        map,
        trucks,
    ]);

    useEffect(() => {
        if (!selected) return;

        const point: [number, number] = [
            selected.latitude,
            selected.longitude,
        ];

        /*
         * Keep a selected truck visible if its live telemetry eventually
         * moves it outside the current map view, but preserve user zoom.
         */
        if (
            !map
                .getBounds()
                .pad(-0.1)
                .contains(point)
        ) {
            map.panTo(point, {
                animate: true,
                duration: 0.5,
            });
        }
    }, [
        map,
        selected?.load_id,
        selected?.latitude,
        selected?.longitude,
    ]);

    return null;
}

export default function LogiRouteMap({
    trucks,
    selectedLoadId,
    facilityId,
    facilityName,
    onSelectTruck,
}: Props) {
    const center =
        FACILITY_CENTERS[facilityId] ||
        FACILITY_CENTERS.FAC001;

    const validTrucks = useMemo(
        () =>
            trucks.filter(
                truck =>
                    Number.isFinite(
                        truck.latitude
                    ) &&
                    Number.isFinite(
                        truck.longitude
                    )
            ),
        [trucks]
    );

    const selected = useMemo(
        () =>
            validTrucks.find(
                truck =>
                    truck.load_id ===
                    selectedLoadId
            ),
        [
            validTrucks,
            selectedLoadId,
        ]
    );

    return (
        <div className="logiroute-real-map">
            <MapContainer
                center={center}
                zoom={7}
                minZoom={3}
                maxZoom={18}
                zoomControl={true}
                scrollWheelZoom={true}
                doubleClickZoom={true}
                dragging={true}
                touchZoom={true}
                keyboard={true}
                className="logiroute-leaflet-map"
            >
                <TileLayer
                    attribution="&copy; OpenStreetMap contributors"
                    url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                    maxZoom={19}
                />

                <MapResizeController />

                <FleetController
                    trucks={validTrucks}
                    selected={selected}
                />

                <CircleMarker
                    center={center}
                    radius={8}
                    pathOptions={{
                        color: "#0f766e",
                        fillColor: "#14b8a6",
                        fillOpacity: 1,
                        weight: 3,
                    }}
                >
                    <Tooltip
                        direction="top"
                    >
                        <strong>
                            {facilityName ||
                                "Distribution Center"}
                        </strong>
                    </Tooltip>

                    <Popup>
                        <strong>
                            {facilityName ||
                                "Distribution Center"}
                        </strong>
                        <br />
                        Active Turn Time facility
                    </Popup>
                </CircleMarker>

                {validTrucks.map(truck => {
                    const isSelected =
                        truck.load_id ===
                        selectedLoadId;

                    return (
                        <Marker
                            key={truck.load_id}
                            position={[
                                truck.latitude,
                                truck.longitude,
                            ]}
                            icon={truckIcon(
                                truck,
                                isSelected
                            )}
                            zIndexOffset={
                                isSelected
                                    ? 1000
                                    : 0
                            }
                            eventHandlers={{
                                click: () =>
                                    onSelectTruck(
                                        truck
                                    ),
                            }}
                        >
                            <Tooltip
                                direction="top"
                                offset={[
                                    0,
                                    -20,
                                ]}
                                opacity={0.98}
                            >
                                <div className="loct-map-tooltip">
                                    <strong>
                                        {
                                            truck.load_id
                                        }{" "}
                                        ·{" "}
                                        {
                                            truck.carrier
                                        }
                                    </strong>

                                    <span>
                                        {truck.distance_remaining_miles.toFixed(
                                            1
                                        )}{" "}
                                        mi remaining ·{" "}
                                        {truck.speed_mph.toFixed(
                                            1
                                        )}{" "}
                                        mph
                                    </span>

                                    <span>
                                        ETA{" "}
                                        {new Date(
                                            truck.live_eta
                                        ).toLocaleTimeString(
                                            [],
                                            {
                                                hour: "numeric",
                                                minute: "2-digit",
                                            }
                                        )}
                                        {" · "}
                                        {truck.late_minutes >
                                        0
                                            ? `${truck.late_minutes} min late`
                                            : "On time"}
                                    </span>
                                </div>
                            </Tooltip>

                            <Popup>
                                <div className="loct-map-popup">
                                    <strong>
                                        {
                                            truck.load_id
                                        }
                                    </strong>

                                    <small>
                                        {
                                            truck.carrier
                                        }
                                    </small>

                                    <dl>
                                        <div>
                                            <dt>
                                                Location
                                            </dt>
                                            <dd>
                                                {
                                                    truck.current_location
                                                }
                                            </dd>
                                        </div>

                                        <div>
                                            <dt>
                                                Speed
                                            </dt>
                                            <dd>
                                                {truck.speed_mph.toFixed(
                                                    1
                                                )}{" "}
                                                mph
                                            </dd>
                                        </div>

                                        <div>
                                            <dt>
                                                Distance
                                            </dt>
                                            <dd>
                                                {truck.distance_remaining_miles.toFixed(
                                                    1
                                                )}{" "}
                                                mi
                                            </dd>
                                        </div>

                                        <div>
                                            <dt>
                                                Traffic
                                            </dt>
                                            <dd>
                                                {
                                                    truck.traffic_delay_minutes
                                                }{" "}
                                                min
                                            </dd>
                                        </div>

                                        <div>
                                            <dt>
                                                Weather
                                            </dt>
                                            <dd>
                                                {
                                                    truck.weather_delay_minutes
                                                }{" "}
                                                min
                                            </dd>
                                        </div>

                                        <div>
                                            <dt>
                                                Status
                                            </dt>
                                            <dd>
                                                {truck.route_status.replaceAll(
                                                    "_",
                                                    " "
                                                )}
                                            </dd>
                                        </div>
                                    </dl>
                                </div>
                            </Popup>
                        </Marker>
                    );
                })}
            </MapContainer>

            <div className="logiroute-map-status">
                <span className="logiroute-map-live-dot" />

                <strong>
                    LIVE GPS TELEMETRY
                </strong>

                <small>
                    {validTrucks.length} vehicles ·
                    15 sec refresh
                </small>
            </div>

            <div className="logiroute-map-help">
                Scroll to zoom · drag to pan ·
                click a truck for details
            </div>
        </div>
    );
}
