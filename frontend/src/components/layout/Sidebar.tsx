import { NavLink } from "react-router-dom";
import { BarChart3, FileText, Inbox, Download } from "lucide-react";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: BarChart3 },
  { to: "/drafts", label: "Draft Queue", icon: Inbox },
  { to: "/exports", label: "Exports", icon: Download },
] as const;

export default function Sidebar() {
  return (
    <aside className="w-56 shrink-0 border-r border-gray-200 bg-white">
      <div className="flex h-14 items-center gap-2 border-b border-gray-200 px-4">
        <FileText className="h-5 w-5 text-indigo-600" />
        <span className="text-sm font-semibold text-gray-900">
          Constraint Agent
        </span>
      </div>

      <nav className="space-y-1 p-2">
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                isActive
                  ? "bg-indigo-50 text-indigo-700"
                  : "text-gray-600 hover:bg-gray-50 hover:text-gray-900",
              )
            }
          >
            <Icon className="h-4 w-4" />
            {label}
          </NavLink>
        ))}
      </nav>
    </aside>
  );
}
