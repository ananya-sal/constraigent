import { useState } from "react";
import { Card, CardContent, CardHeader } from "@/components/ui/Card";
import { Select } from "@/components/ui/Select";
import { Download } from "lucide-react";
import { buildQueryString } from "@/api/client";
import type { DashboardFilters } from "@/types";

const TAG_OPTIONS = [
  { value: "Strategy", label: "Strategy" },
  { value: "Governance", label: "Governance" },
  { value: "Structure", label: "Structure" },
  { value: "Capability", label: "Capability" },
  { value: "Capacity", label: "Capacity" },
  { value: "WaysOfWorking", label: "Ways of Working" },
  { value: "Systems", label: "Systems" },
  { value: "Policy", label: "Policy" },
];

const SUBSIDIARY_OPTIONS = [
  { value: "AVC", label: "AVC" },
  { value: "Draftable", label: "Draftable" },
  { value: "Pathfindr", label: "Pathfindr" },
  { value: "AffinidaPlatform", label: "Affinda Platform" },
];

interface ExportCardProps {
  title: string;
  description: string;
  endpoint: string;
  filename: string;
  filters: DashboardFilters;
}

function ExportCard({
  title,
  description,
  endpoint,
  filename,
  filters,
}: ExportCardProps) {
  const [downloading, setDownloading] = useState(false);

  const handleDownload = async () => {
    setDownloading(true);
    try {
      const baseUrl = import.meta.env.VITE_API_URL ?? "";
      const qs = buildQueryString(
        filters as Record<string, string | undefined>,
      );
      const token =
        import.meta.env.VITE_API_TOKEN ??
        localStorage.getItem("dashboard_token");
      const headers: Record<string, string> = {};
      if (token) headers["Authorization"] = `Bearer ${token}`;

      const res = await fetch(`${baseUrl}${endpoint}${qs}`, { headers });
      if (!res.ok) throw new Error(`Export failed: ${res.status}`);

      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      console.error("Export failed:", err);
    } finally {
      setDownloading(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <h3 className="text-sm font-semibold text-gray-900">{title}</h3>
      </CardHeader>
      <CardContent>
        <p className="mb-4 text-sm text-gray-500">{description}</p>
        <button
          onClick={handleDownload}
          disabled={downloading}
          className="flex items-center gap-2 rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-indigo-700 disabled:opacity-50"
        >
          <Download className="h-4 w-4" />
          {downloading ? "Downloading..." : "Download CSV"}
        </button>
      </CardContent>
    </Card>
  );
}

export default function Exports() {
  const [filters, setFilters] = useState<DashboardFilters>({});

  const updateFilter = (key: keyof DashboardFilters, val: string) => {
    setFilters((prev) => ({ ...prev, [key]: val || undefined }));
  };

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold text-gray-900">Exports</h1>
      <p className="text-sm text-gray-500">
        Download filtered data as CSV files. No PII is included in exports.
      </p>

      {/* Shared filters */}
      <div className="flex flex-wrap gap-3">
        <Select
          label="Tag"
          options={TAG_OPTIONS}
          value={filters.tag ?? ""}
          onChange={(e) => updateFilter("tag", e.target.value)}
        />
        <Select
          label="Subsidiary"
          options={SUBSIDIARY_OPTIONS}
          value={filters.subsidiary ?? ""}
          onChange={(e) => updateFilter("subsidiary", e.target.value)}
        />
      </div>

      {/* Export cards */}
      <div className="grid gap-4 md:grid-cols-3">
        <ExportCard
          title="Occurrences CSV"
          description="All occurrence records (no names). Includes pyramid tags, scoring inputs, and computed scores."
          endpoint="/api/dashboard/export/occurrences"
          filename="occurrences.csv"
          filters={filters}
        />
        <ExportCard
          title="Canonicals CSV"
          description="Canonical constraints with confidence levels, totals, and aliases."
          endpoint="/api/dashboard/export/canonicals"
          filename="canonicals.csv"
          filters={filters}
        />
        <ExportCard
          title="Rollups CSV"
          description="Aggregated metrics by tag/subtag. Hours, priority, people affected, constraint counts."
          endpoint="/api/dashboard/export/rollups"
          filename="rollups.csv"
          filters={filters}
        />
      </div>
    </div>
  );
}
