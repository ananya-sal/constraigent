import { useState } from "react";
import { useParams, useNavigate, Link } from "react-router-dom";
import { useDrilldown, useInsights } from "@/api/hooks";
import { Card, CardContent, CardHeader } from "@/components/ui/Card";
import { Badge, confidenceBadgeVariant } from "@/components/ui/Badge";
import { formatHours, formatScore } from "@/lib/utils";
import type { CanonicalConstraint } from "@/types";

export default function Drilldown() {
  const { tag = "", subtag = "" } = useParams<{
    tag: string;
    subtag: string;
  }>();
  const navigate = useNavigate();
  const { data, isLoading, error } = useDrilldown(tag, subtag);
  const [showInsights, setShowInsights] = useState(false);
  const insights = useInsights(tag, subtag);

  if (error) {
    return (
      <div className="rounded-md bg-red-50 p-4 text-sm text-red-700">
        Failed to load drilldown: {(error as Error).message}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Breadcrumb */}
      <nav className="flex items-center gap-2 text-sm text-gray-500">
        <Link to="/" className="hover:text-gray-900">
          Overview
        </Link>
        <span>/</span>
        <span className="font-medium text-gray-900">{tag}</span>
        <span>/</span>
        <span className="font-medium text-gray-900">{subtag}</span>
      </nav>

      {isLoading ? (
        <div className="space-y-4">
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className="h-16 animate-pulse rounded-lg bg-gray-200"
            />
          ))}
        </div>
      ) : data ? (
        <>
          {/* Rollup summary */}
          {data.rollup && (
            <div className="grid grid-cols-4 gap-4">
              <Card>
                <CardContent className="py-3">
                  <p className="text-xs text-gray-500">Total Hours</p>
                  <p className="text-lg font-bold">
                    {formatHours(data.rollup.rollup_total_hours)}
                  </p>
                </CardContent>
              </Card>
              <Card>
                <CardContent className="py-3">
                  <p className="text-xs text-gray-500">Priority</p>
                  <p className="text-lg font-bold">
                    {formatScore(data.rollup.rollup_total_priority)}
                  </p>
                </CardContent>
              </Card>
              <Card>
                <CardContent className="py-3">
                  <p className="text-xs text-gray-500">People</p>
                  <p className="text-lg font-bold">
                    {data.rollup.rollup_unique_people_affected}
                  </p>
                </CardContent>
              </Card>
              <Card>
                <CardContent className="py-3">
                  <p className="text-xs text-gray-500">Constraints</p>
                  <p className="text-lg font-bold">
                    {data.rollup.rollup_constraint_count}
                  </p>
                </CardContent>
              </Card>
            </div>
          )}

          {/* Top canonicals table */}
          <Card>
            <CardHeader>
              <h2 className="text-sm font-semibold text-gray-900">
                Top Canonical Constraints
              </h2>
            </CardHeader>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-gray-200 bg-gray-50 text-xs font-medium uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-3">Title</th>
                    <th className="px-4 py-3">Confidence</th>
                    <th className="px-4 py-3 text-right">Hours</th>
                    <th className="px-4 py-3 text-right">Priority</th>
                    <th className="px-4 py-3 text-right">Reporters</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {data.top_canonicals.length === 0 ? (
                    <tr>
                      <td
                        colSpan={5}
                        className="px-4 py-8 text-center text-gray-400"
                      >
                        No constraints for this subtag
                      </td>
                    </tr>
                  ) : (
                    data.top_canonicals.map((c: CanonicalConstraint) => (
                      <tr
                        key={c.canonical_id}
                        className="cursor-pointer hover:bg-gray-50"
                        onClick={() =>
                          navigate(
                            `/drilldown/${tag}/${subtag}/canonical/${c.canonical_id}`,
                          )
                        }
                      >
                        <td className="px-4 py-3 font-medium">{c.title}</td>
                        <td className="px-4 py-3">
                          <Badge
                            variant={confidenceBadgeVariant(
                              c.confidence_level,
                            )}
                          >
                            {c.confidence_level}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-right">
                          {formatHours(c.total_hours_lost)}
                        </td>
                        <td className="px-4 py-3 text-right">
                          {formatScore(c.canonical_priority_score)}
                        </td>
                        <td className="px-4 py-3 text-right">
                          {c.unique_reporter_count}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </Card>

          {/* Insights panel */}
          <Card>
            <CardHeader>
              <button
                onClick={() => setShowInsights(!showInsights)}
                className="flex w-full items-center justify-between text-sm font-semibold text-gray-900"
              >
                <span>AI Insights</span>
                <span className="text-gray-400">
                  {showInsights ? "Hide" : "Show"}
                </span>
              </button>
            </CardHeader>
            {showInsights && (
              <CardContent>
                {insights.isLoading ? (
                  <div className="animate-pulse space-y-2">
                    <div className="h-4 w-3/4 rounded bg-gray-200" />
                    <div className="h-4 w-1/2 rounded bg-gray-200" />
                  </div>
                ) : insights.data ? (
                  <div className="space-y-4 text-sm text-gray-700">
                    {insights.data.what_people_experience && (
                      <div>
                        <h4 className="font-medium text-gray-900">
                          What people are experiencing
                        </h4>
                        <p>{insights.data.what_people_experience}</p>
                      </div>
                    )}
                    {insights.data.common_variations && (
                      <div>
                        <h4 className="font-medium text-gray-900">
                          Variations
                        </h4>
                        <p>{insights.data.common_variations}</p>
                      </div>
                    )}
                    {insights.data.what_it_affects && (
                      <div>
                        <h4 className="font-medium text-gray-900">
                          Impact areas
                        </h4>
                        <p>{insights.data.what_it_affects}</p>
                      </div>
                    )}
                    {insights.data.representative_evidence.length > 0 && (
                      <div>
                        <h4 className="font-medium text-gray-900">
                          Evidence
                        </h4>
                        <ul className="mt-1 list-disc space-y-1 pl-5 text-gray-600">
                          {insights.data.representative_evidence.map(
                            (q, i) => (
                              <li key={i}>"{q}"</li>
                            ),
                          )}
                        </ul>
                      </div>
                    )}
                    {insights.data.open_questions.length > 0 && (
                      <div>
                        <h4 className="font-medium text-gray-900">
                          Open questions
                        </h4>
                        <ul className="mt-1 list-disc space-y-1 pl-5 text-gray-600">
                          {insights.data.open_questions.map((q, i) => (
                            <li key={i}>{q}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {insights.data.data_quality_note && (
                      <p className="text-xs italic text-gray-400">
                        {insights.data.data_quality_note}
                      </p>
                    )}
                  </div>
                ) : (
                  <p className="text-sm text-gray-400">
                    No insights available
                  </p>
                )}
              </CardContent>
            )}
          </Card>
        </>
      ) : (
        <p className="text-gray-400">No data found</p>
      )}
    </div>
  );
}
