export type RouteLoad = {
  load_id: string;
  appointment_id: string;
  carrier: string;
  customer_name: string | null;
  facility_id: string;
  facility_name: string;
  scheduled_time: string;
  live_eta: string;
  latitude: number;
  longitude: number;
  speed_mph: number;
  distance_remaining_miles: number;
  traffic_delay_minutes: number;
  weather_delay_minutes: number;
  route_status: "major_disruption" | "delayed" | "weather_watch" | "on_route";
  current_location: string;
  next_waypoint: string;
  last_ping: string;
  eta_confidence: number;
  signal_source: string;
  late_minutes: number;
  risk_level: "Critical" | "High" | "Medium" | "Low";
};

const API_BASE_URL = import.meta.env.VITE_API_URL ?? "";

export async function getLiveRoutes(facilityId?: string): Promise<RouteLoad[]> {
  const query = new URLSearchParams();
  if (facilityId) query.set("facility_id", facilityId);
  query.set("limit", "180");
  const response = await fetch(`${API_BASE_URL}/api/logiroute/live-loads?${query}`);
  if (!response.ok) throw new Error(`Unable to load LogiRoute telemetry: ${response.status}`);
  return response.json();
}
