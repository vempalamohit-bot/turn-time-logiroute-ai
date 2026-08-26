import type { ReactNode } from "react";

import { Sidebar } from "../components/Sidebar";
import type { AppointmentReferenceItem } from "../types/appointments";

interface DashboardLayoutProps {
  children: ReactNode;
  facilityId?: string;
  facilities: AppointmentReferenceItem[];
  onFacilityChange: (facilityId?: string) => void;
  activeView: "operations" | "logiroute";
  onNavigate: (view: "operations" | "logiroute") => void;
}

export function DashboardLayout({
  children,
  facilityId,
  facilities,
  onFacilityChange,
  activeView,
  onNavigate,
}: DashboardLayoutProps) {
  return (
    <div className="app-layout">
      <Sidebar
        facilityId={facilityId}
        facilities={facilities}
        onFacilityChange={onFacilityChange}
        activeView={activeView}
        onNavigate={onNavigate}
      />

      <main className="main-content">
        {children}
      </main>
    </div>
  );
}
