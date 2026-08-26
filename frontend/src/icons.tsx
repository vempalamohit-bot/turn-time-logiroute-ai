import type {HTMLAttributes} from "react";
type Props=HTMLAttributes<HTMLSpanElement>;
const icon=(symbol:string)=>function Icon(props:Props){return <span {...props} aria-hidden="true">{symbol}</span>};
export const Activity=icon("◉"),AlertTriangle=icon("!"),BarChart3=icon("▥"),Bell=icon("♢"),BrainCircuit=icon("✦"),Building2=icon("⌂"),CalendarClock=icon("▦"),Check=icon("✓"),ChevronRight=icon("›"),CircleDollarSign=icon("$"),ClipboardCheck=icon("✓"),Container=icon("▰"),LayoutDashboard=icon("⌘"),Map=icon("⌁"),RefreshCw=icon("↻"),Route=icon("⌁"),Truck=icon("▱"),Warehouse=icon("▤");
