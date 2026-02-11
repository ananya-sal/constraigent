import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useRollups } from "@/api/hooks";
import { Card, CardContent } from "@/components/ui/Card";
import { Select } from "@/components/ui/Select";
import { formatHours, formatScore } from "@/lib/utils";
import type { DashboardFilters, RollupTableRow } from "@/types";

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

const GROUP_OPTIONS = [
  { value: "Product", label: "Product" },
  { value: "Software/Eng", label: "Software/Eng" },
  { value: "Sales", label: "Sales" },
  { value: "Marketing", label: "Marketing" },
  { value: "ExternalAdvisory", label: "External Advisory" },
  { value: "InternalExpertAdvisory", label: "Internal Expert Advisory" },
];

const SENIORITY_OPTIONS = [
  { value: "IC", label: "IC" },
  { value: "TeamLeader", label: "Team Leader" },
  { value: "BusinessLeader", label: "Business Leader" },
];

function SummaryCard({ label, value }: { label: string; value: string }) {
  return (
    <Card>
      <CardContent className="py-4">
        <p className="text-xs font-medium text-gray-500">{label}</p>
        <p className="mt-1 text-2xl font-bold text-gray-900">{value}</p>
      </CardContent>
    </Card>
  );
}

export default function Overview() {
  const navigate = useNavigate();
  const [filters, setFilters] = useState<DashboardFilters>({});
  const { data, isLoading, error } = useRollups(filters);

  const updateFilter = (key: keyof DashboardFilters, val: string) => {
    setFilters((prev) => ({ ...prev, [key]: val || undefined }));
  };

  if (error) {
    return (
      <div className="rounded-md bg-red-50 p-4 text-sm text-red-700">
        Failed to load dashboard data: {(error as Error).message}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold text-gray-900">Dashboard Overview</h1>

      {/* Filter bar */}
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
        <Select
          label="Group"
          options={GROUP_OPTIONS}
          value={filters.group ?? ""}
          onChange={(e) => updateFilter("group", e.target.value)}
        />
        <Select
          label="Seniority"
          options={SENIORITY_OPTIONS}
          value={filters.seniority ?? ""}
          onChange={(e) => updateFilter("seniority", e.target.value)}
        />
      </div>

      {/* Summary cards */}
      {isLoading ? (
        <div className="grid grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <div
              key={i}
              className="h-20 animate-pulse rounded-lg bg-gray-200"
            />
          ))}
        </div>
      ) : data ? (
        <>
          <div className="grid grid-cols-4 gap-4">
            <SummaryCard
              label="Total Hours Lost"
              value={formatHours(data.total_hours)}
            />
            <SummaryCard
              label="Total Priority"
              value={formatScore(data.total_priority)}
            />
            <SummaryCard
              label="People Affected"
              value={String(data.total_people_affected)}
            />
            <SummaryCard
              label="Constraints"
              value={String(data.total_constraints)}
            />
          </div>

          {/* Rollup table */}
          <Card>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-gray-200 bg-gray-50 text-xs font-medium uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-3">Tag</th>
                    <th className="px-4 py-3">Subtag</th>
                    <th className="px-4 py-3 text-right">Hours</th>
                    <th className="px-4 py-3 text-right">Priority</th>
                    <th className="px-4 py-3 text-right">People</th>
                    <th className="px-4 py-3 text-right">Constraints</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {data.rollup_table.length === 0 ? (
                    <tr>
                      <td
                        colSpan={6}
                        className="px-4 py-8 text-center text-gray-400"
                      >
                        No data for selected filters
                      </td>
                    </tr>
                  ) : (
                    data.rollup_table.map((row: RollupTableRow) => (
                      <tr
                        key={`${row.pyramid_tag}-${row.pyramid_subtag}`}
                        className="cursor-pointer hover:bg-gray-50"
                        onClick={() =>
                          navigate(
                            `/drilldown/${row.pyramid_tag}/${row.pyramid_subtag}`,
                          )
                        }
                      >
                        <td className="px-4 py-3 font-medium">
                          {row.pyramid_tag}
                        </td>
                        <td className="px-4 py-3">{row.pyramid_subtag}</td>
                        <td className="px-4 py-3 text-right">
                          {formatHours(row.total_hours)}
                        </td>
                        <td className="px-4 py-3 text-right">
                          {formatScore(row.total_priority)}
                        </td>
                        <td className="px-4 py-3 text-right">
                          {row.unique_people_affected}
                        </td>
                        <td className="px-4 py-3 text-right">
                          {row.constraint_count}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      ) : null}
    </div>
  );
}
