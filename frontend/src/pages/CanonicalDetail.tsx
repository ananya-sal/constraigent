import { useParams, Link } from "react-router-dom";
import { useDrilldown } from "@/api/hooks";
import { Card, CardContent, CardHeader } from "@/components/ui/Card";
import { Badge, confidenceBadgeVariant } from "@/components/ui/Badge";
import { formatHours, formatScore } from "@/lib/utils";

export default function CanonicalDetail() {
  const {
    tag = "",
    subtag = "",
    canonicalId = "",
  } = useParams<{ tag: string; subtag: string; canonicalId: string }>();

  const { data, isLoading, error } = useDrilldown(tag, subtag);

  const canonical = data?.top_canonicals.find(
    (c) => c.canonical_id === canonicalId,
  );

  if (error) {
    return (
      <div className="rounded-md bg-red-50 p-4 text-sm text-red-700">
        Failed to load: {(error as Error).message}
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
        <Link
          to={`/drilldown/${tag}/${subtag}`}
          className="hover:text-gray-900"
        >
          {tag} / {subtag}
        </Link>
        <span>/</span>
        <span className="font-medium text-gray-900">
          {canonical?.title ?? "Canonical"}
        </span>
      </nav>

      {isLoading ? (
        <div className="space-y-4">
          {[1, 2].map((i) => (
            <div
              key={i}
              className="h-24 animate-pulse rounded-lg bg-gray-200"
            />
          ))}
        </div>
      ) : canonical ? (
        <>
          {/* Metadata */}
          <Card>
            <CardHeader>
              <h2 className="text-lg font-bold text-gray-900">
                {canonical.title}
              </h2>
            </CardHeader>
            <CardContent>
              <div className="grid grid-cols-3 gap-4 text-sm">
                <div>
                  <p className="text-gray-500">Tag / Subtag</p>
                  <p className="font-medium">
                    {canonical.pyramid_tag} / {canonical.pyramid_subtag}
                  </p>
                </div>
                <div>
                  <p className="text-gray-500">Confidence</p>
                  <Badge
                    variant={confidenceBadgeVariant(
                      canonical.confidence_level,
                    )}
                  >
                    {canonical.confidence_level}
                  </Badge>
                </div>
                <div>
                  <p className="text-gray-500">Trend</p>
                  <p className="font-medium">{canonical.trend_label}</p>
                </div>
                <div>
                  <p className="text-gray-500">Hours Lost</p>
                  <p className="font-medium">
                    {formatHours(canonical.total_hours_lost)}
                  </p>
                </div>
                <div>
                  <p className="text-gray-500">Priority Score</p>
                  <p className="font-medium">
                    {formatScore(canonical.canonical_priority_score)}
                  </p>
                </div>
                <div>
                  <p className="text-gray-500">Reporters</p>
                  <p className="font-medium">
                    {canonical.unique_reporter_count}
                  </p>
                </div>
                <div>
                  <p className="text-gray-500">Occurrences</p>
                  <p className="font-medium">
                    {canonical.occurrence_ids.length}
                  </p>
                </div>
                <div>
                  <p className="text-gray-500">Artifacts</p>
                  <p className="font-medium">{canonical.artifact_count}</p>
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Evidence quotes */}
          <Card>
            <CardHeader>
              <h3 className="text-sm font-semibold text-gray-900">
                Evidence Quotes (Redacted)
              </h3>
            </CardHeader>
            <CardContent>
              {canonical.top_evidence_quotes.length === 0 ? (
                <p className="text-sm text-gray-400">
                  No evidence quotes available
                </p>
              ) : (
                <ul className="space-y-3">
                  {canonical.top_evidence_quotes.map((quote, i) => (
                    <li
                      key={i}
                      className="rounded-md border border-gray-100 bg-gray-50 p-3 text-sm italic text-gray-700"
                    >
                      "{quote}"
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </>
      ) : (
        <p className="text-gray-400">Canonical constraint not found</p>
      )}
    </div>
  );
}
