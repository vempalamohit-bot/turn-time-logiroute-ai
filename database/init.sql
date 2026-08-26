CREATE TABLE facilities (facility_id varchar(20) PRIMARY KEY, facility_name varchar(120) NOT NULL, city varchar(60), state char(2), latitude numeric(9,6), longitude numeric(9,6), active boolean DEFAULT true);
CREATE TABLE docks (dock_id varchar(20) PRIMARY KEY, facility_id varchar(20) REFERENCES facilities, dock_name varchar(60) NOT NULL, status varchar(30) NOT NULL, utilization_pct numeric(5,2) DEFAULT 0, available_at timestamptz);
CREATE TABLE carriers (carrier_id varchar(20) PRIMARY KEY, carrier_name varchar(120) NOT NULL, reliability_score numeric(5,2), on_time_pct numeric(5,2), total_loads integer DEFAULT 0);
CREATE TABLE loads (load_id varchar(20) PRIMARY KEY, origin_name varchar(120), origin_city varchar(60), origin_state char(2), destination_name varchar(120), destination_city varchar(60), destination_state char(2), carrier_id varchar(20) REFERENCES carriers, status varchar(30), planned_departure timestamptz, actual_departure timestamptz, estimated_arrival timestamptz, distance_miles integer, risk_score numeric(5,2), risk_level varchar(20), root_cause varchar(120), financial_exposure numeric(12,2));
CREATE TABLE appointments (appointment_id varchar(20) PRIMARY KEY, load_id varchar(20) REFERENCES loads, facility_id varchar(20) REFERENCES facilities, dock_id varchar(20) REFERENCES docks, scheduled_time timestamptz NOT NULL, estimated_arrival timestamptz, actual_arrival timestamptz, status varchar(30), sla_minutes integer DEFAULT 120, predicted_duration_minutes integer DEFAULT 30, detention_cost_per_hour numeric(10,2) DEFAULT 100);
CREATE TABLE recommendations (recommendation_id varchar(30) PRIMARY KEY, appointment_id varchar(20) REFERENCES appointments, title varchar(180), rationale text, action_type varchar(50), target_dock_id varchar(20), delay_recovered_minutes integer, cost_avoided numeric(12,2), loads_protected integer, confidence numeric(5,2), status varchar(20) DEFAULT 'pending', created_at timestamptz DEFAULT now(), decided_at timestamptz);
CREATE TABLE alerts (alert_id varchar(30) PRIMARY KEY, appointment_id varchar(20) REFERENCES appointments, severity varchar(20), title varchar(160), message text, acknowledged boolean DEFAULT false, created_at timestamptz DEFAULT now());
CREATE TABLE activity_log (activity_id bigserial PRIMARY KEY, entity_type varchar(30), entity_id varchar(30), action varchar(50), details jsonb, created_at timestamptz DEFAULT now());
CREATE TABLE route_telemetry (telemetry_id bigserial PRIMARY KEY, load_id varchar(20) REFERENCES loads, latitude numeric(9,6), longitude numeric(9,6), speed_mph numeric(6,2), heading_degrees integer, distance_remaining_miles numeric(8,2), traffic_delay_minutes integer DEFAULT 0, weather_delay_minutes integer DEFAULT 0, route_status varchar(30), current_location varchar(140), next_waypoint varchar(140), recorded_at timestamptz DEFAULT now());

INSERT INTO facilities VALUES ('FAC001','Atlanta Distribution Center','Atlanta','GA',33.749000,-84.388000,true),('FAC002','Savannah Crossdock','Savannah','GA',32.080900,-81.091200,true),('FAC003','Charlotte Fulfillment Center','Charlotte','NC',35.227100,-80.843100,true);
INSERT INTO carriers VALUES ('CAR001','Southeast Freight',76.4,82.1,418),('CAR002','BlueLine Logistics',88.7,91.2,326),('CAR003','NorthStar Transport',92.6,94.0,281),('CAR004','Coastal Express',85.2,88.5,233);
INSERT INTO docks VALUES ('D-01','FAC001','Dock 01','loading',71,now()+interval '35 minutes'),('D-02','FAC001','Dock 02','ready',34,now()),('D-04','FAC001','Dock 04','at_risk',92,now()+interval '47 minutes'),('D-07','FAC001','Dock 07','loading',78,now()+interval '31 minutes'),('D-09','FAC001','Dock 09','scheduled',61,now()+interval '24 minutes'),('S-02','FAC002','Dock 02','ready',22,now()),('C-03','FAC003','Dock 03','loading',67,now()+interval '28 minutes');
INSERT INTO loads VALUES
('LD-9842','Savannah Port Terminal','Savannah','GA','Atlanta Distribution Center','Atlanta','GA','CAR001','in_transit',now()-interval '4 hours',now()-interval '3 hours 42 minutes',now()+interval '38 minutes',248,94,'Critical','I-16 congestion',4280),
('LD-9848','Memphis Consolidation Hub','Memphis','TN','Atlanta Distribution Center','Atlanta','GA','CAR002','in_transit',now()-interval '6 hours',now()-interval '5 hours 36 minutes',now()+interval '74 minutes',384,79,'High','Late departure',2150),
('LD-9856','Charlotte Fulfillment Center','Charlotte','NC','Atlanta Distribution Center','Atlanta','GA','CAR003','in_transit',now()-interval '3 hours',now()-interval '2 hours 51 minutes',now()+interval '125 minutes',244,58,'Medium','Weather cell',980),
('LD-9861','Jacksonville Cold Storage','Jacksonville','FL','Atlanta Distribution Center','Atlanta','GA','CAR004','in_transit',now()-interval '2 hours',now()-interval '1 hour 57 minutes',now()+interval '168 minutes',346,21,'Low','On schedule',0),
('LD-9868','Macon Regional Hub','Macon','GA','Atlanta Distribution Center','Atlanta','GA','CAR003','at_facility',now()-interval '2 hours',now()-interval '2 hours',now()-interval '12 minutes',84,14,'Low','Arrived',0);
INSERT INTO appointments VALUES
('APP-1042','LD-9842','FAC001','D-04',now(),now()+interval '38 minutes',NULL,'expected_late',120,45,180),
('APP-1048','LD-9848','FAC001','D-07',now()+interval '50 minutes',now()+interval '74 minutes',NULL,'expected_late',120,35,150),
('APP-1052','LD-9856','FAC001','D-09',now()+interval '108 minutes',now()+interval '125 minutes',NULL,'scheduled',120,40,125),
('APP-1061','LD-9861','FAC001','D-02',now()+interval '180 minutes',now()+interval '168 minutes',NULL,'on_track',120,30,140),
('APP-1068','LD-9868','FAC001','D-01',now()-interval '15 minutes',now()-interval '12 minutes',now()-interval '12 minutes','loading',120,38,110);
INSERT INTO recommendations VALUES ('REC-1042-01','APP-1042','Reassign to Dock D-02 on arrival','D-02 is available and avoids the D-04 conflict. Advancing APP-1052 protects two downstream appointments.','dock_reassignment','D-02',32,3420,2,94,'pending',now(),NULL),('REC-1048-01','APP-1048','Resequence loading team','Shift one loading team from D-01 after current completion to reduce service time.','labor_reallocation','D-07',18,1240,1,87,'pending',now(),NULL);
INSERT INTO alerts VALUES ('ALT-001','APP-1042','critical','Predicted dock conflict','LD-9842 will arrive while D-04 remains occupied.',false,now()),('ALT-002','APP-1048','high','Expected late arrival','Estimated arrival exceeds the scheduled appointment time by 24 minutes.',false,now()),('ALT-003','APP-1052','medium','Weather risk','Weather may affect the Charlotte inbound lane.',false,now());

INSERT INTO loads
SELECT 'LD-'||(9900+g),
  (ARRAY['Nashville Distribution Campus','Orlando Cold Storage','Birmingham Regional Hub','Columbia Crossdock','Chattanooga Supplier Park'])[1+((g-1)%5)],
  (ARRAY['Nashville','Orlando','Birmingham','Columbia','Chattanooga'])[1+((g-1)%5)],
  (ARRAY['TN','FL','AL','SC','TN'])[1+((g-1)%5)],
  'Atlanta Distribution Center','Atlanta','GA',
  (ARRAY['CAR001','CAR002','CAR003','CAR004'])[1+((g-1)%4)],
  CASE WHEN g%7=0 THEN 'at_facility' ELSE 'in_transit' END,
  now()-((5+(g%4))||' hours')::interval,
  now()-((4+(g%4))||' hours')::interval,
  now()+((g*11-85)||' minutes')::interval,
  130+(g*13),
  CASE WHEN g%8=0 THEN 93 WHEN g%5=0 THEN 78 WHEN g%3=0 THEN 56 ELSE 22+(g%15) END,
  CASE WHEN g%8=0 THEN 'Critical' WHEN g%5=0 THEN 'High' WHEN g%3=0 THEN 'Medium' ELSE 'Low' END,
  CASE WHEN g%8=0 THEN 'Severe traffic incident' WHEN g%5=0 THEN 'Late origin departure' WHEN g%3=0 THEN 'Weather slowdown' ELSE 'On schedule' END,
  CASE WHEN g%8=0 THEN 3600+(g*45) WHEN g%5=0 THEN 1450+(g*28) WHEN g%3=0 THEN 620+(g*15) ELSE 0 END
FROM generate_series(1,24) g;

INSERT INTO appointments
SELECT 'APP-'||(1100+g),'LD-'||(9900+g),'FAC001',
  (ARRAY['D-01','D-02','D-04','D-07','D-09'])[1+((g-1)%5)],
  now()+((g*10-75)||' minutes')::interval,
  now()+((g*11-85)||' minutes')::interval,
  CASE WHEN g%7=0 THEN now()-((g%20)||' minutes')::interval ELSE NULL END,
  CASE WHEN (g*11-85)>(g*10-75) THEN 'expected_late' WHEN g%7=0 THEN 'checked_in' ELSE 'on_track' END,
  120,28+(g%5)*6,100+(g%6)*20
FROM generate_series(1,24) g;

INSERT INTO route_telemetry(load_id,latitude,longitude,speed_mph,heading_degrees,distance_remaining_miles,traffic_delay_minutes,weather_delay_minutes,route_status,current_location,next_waypoint,recorded_at)
SELECT 'LD-'||(9900+g),
  30.8+(g*0.12),-88.2+(g*0.15),
  CASE WHEN g%8=0 THEN 18 WHEN g%5=0 THEN 42 ELSE 58+(g%7) END,
  18+(g*11)%340,
  18+(g*8),
  CASE WHEN g%8=0 THEN 38 WHEN g%5=0 THEN 19 ELSE g%6 END,
  CASE WHEN g%3=0 THEN 12 ELSE 0 END,
  CASE WHEN g%8=0 THEN 'major_disruption' WHEN g%5=0 THEN 'delayed' WHEN g%3=0 THEN 'weather_watch' ELSE 'on_route' END,
  (ARRAY['I-75 near Macon','I-85 near LaGrange','I-20 near Douglasville','I-285 East','I-16 near Dublin'])[1+((g-1)%5)],
  (ARRAY['Atlanta South Gate','Forest Park Interchange','I-285 Connector','Atlanta DC Gate 3','Macon Bypass'])[1+((g-1)%5)],
  now()-((g%9)||' minutes')::interval
FROM generate_series(1,24) g;

INSERT INTO route_telemetry(load_id,latitude,longitude,speed_mph,heading_degrees,distance_remaining_miles,traffic_delay_minutes,weather_delay_minutes,route_status,current_location,next_waypoint,recorded_at) VALUES
('LD-9842',32.842100,-83.632400,21,338,92,38,0,'major_disruption','I-16 near Macon','I-75 North connector',now()-interval '1 minute'),
('LD-9848',33.120400,-84.587100,44,71,51,19,0,'delayed','I-85 near LaGrange','Atlanta South Gate',now()-interval '2 minutes'),
('LD-9856',34.551200,-81.923100,53,231,118,4,12,'weather_watch','I-85 near Greenville','Commerce interchange',now()-interval '3 minutes'),
('LD-9861',32.356700,-82.091300,62,322,164,0,0,'on_route','I-16 near Vidalia','Macon interchange',now()-interval '1 minute'),
('LD-9868',33.744500,-84.401200,6,24,2,0,0,'arriving','Atlanta DC access road','Gate 2',now());

INSERT INTO recommendations
SELECT 'REC-'||(1100+g)||'-01','APP-'||(1100+g),
  CASE WHEN g%2=0 THEN 'Reassign to available dock' ELSE 'Prioritize unload sequence' END,
  CASE WHEN g%2=0 THEN 'Live route ETA indicates an arrival conflict. Move to the lowest-utilized compatible dock.' ELSE 'Arrival is inside the recovery window. Stage labor and advance the unload sequence.' END,
  CASE WHEN g%2=0 THEN 'dock_reassignment' ELSE 'sequence_priority' END,
  CASE WHEN g%2=0 THEN 'D-02' ELSE NULL END,
  12+(g%5)*5,540+(g*85),1+(g%3),82+(g%15),'pending',now(),NULL
FROM generate_series(1,10) g;

INSERT INTO alerts
SELECT 'ALT-'||(100+g),'APP-'||(1100+g),
  CASE WHEN g%4=0 THEN 'critical' WHEN g%3=0 THEN 'high' ELSE 'medium' END,
  CASE WHEN g%4=0 THEN 'Live ETA dock conflict' WHEN g%3=0 THEN 'Route disruption detected' ELSE 'Arrival window changed' END,
  'LogiRoute telemetry changed the predicted arrival and the appointment plan should be reviewed.',false,now()-((g*3)||' minutes')::interval
FROM generate_series(1,12) g;
