import { useEffect, useState } from "react";

import "./App.css";
import "./styles/07-logiroute.css";

import { DashboardLayout } from "./layouts/DashboardLayout";
import { OperationsPage } from "./pages/OperationsPage";
import { LogiRoutePage } from "./pages/LogiRoutePage";
import { useAppointmentReferenceData } from "./hooks/useAppointmentReferenceData";
import type { AppointmentReferenceItem } from "./types/appointments";

const DEFAULT_FACILITY_ID = "FAC001";

function App() {
  const [activeView, setActiveView] =
    useState<"operations" | "logiroute">("operations");
  const [appointmentToOpen, setAppointmentToOpen] =
    useState<string | undefined>();
  const [facilityId, setFacilityId] =
    useState<string | undefined>(DEFAULT_FACILITY_ID);
  const [availableFacilities, setAvailableFacilities] =
    useState<AppointmentReferenceItem[] | null>(null);
  const { referenceData } = useAppointmentReferenceData();

  const facilityOptions = availableFacilities ?? referenceData.facilities;

  useEffect(() => {
    if (
      availableFacilities &&
      facilityId &&
      !availableFacilities.some((facility) => facility.id === facilityId)
    ) {
      setFacilityId(undefined);
    }
  }, [availableFacilities, facilityId]);

  return (
    <DashboardLayout
      facilityId={facilityId}
      facilities={facilityOptions}
      onFacilityChange={setFacilityId}
      activeView={activeView}
      onNavigate={setActiveView}
    >
      {activeView === "operations" ? (
        <OperationsPage
          facilityId={facilityId}
          referenceData={referenceData}
          onAvailableFacilitiesChange={setAvailableFacilities}
          openAppointmentId={appointmentToOpen}
        />
      ) : (
        <LogiRoutePage
          facilityId={facilityId}
          onOpenAppointment={(appointmentId) => {
            setAppointmentToOpen(appointmentId);
            setActiveView("operations");
          }}
        />
      )}
    </DashboardLayout>
  );
}

export default App;
