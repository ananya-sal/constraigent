import { useOccurrences, usePublishOccurrence } from "@/api/hooks";
import { Card } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";

export default function DraftQueue() {
  const { data, isLoading, error } = useOccurrences({ status: "Draft" });
  const publishMutation = usePublishOccurrence();

  if (error) {
    const msg = (error as Error).message;
    if (msg.includes("403")) {
      return (
        <div className="space-y-4">
          <h1 className="text-xl font-bold text-gray-900">Draft Queue</h1>
          <div className="rounded-md bg-yellow-50 p-4 text-sm text-yellow-700">
            Access restricted — HR Admin role required
          </div>
        </div>
      );
    }
    return (
      <div className="rounded-md bg-red-50 p-4 text-sm text-red-700">
        Failed to load drafts: {msg}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold text-gray-900">Draft Queue</h1>
      <p className="text-sm text-gray-500">
        Review and publish draft occurrences. Only occurrences with evidence
        quotes can be published.
      </p>

      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className="h-16 animate-pulse rounded-lg bg-gray-200"
            />
          ))}
        </div>
      ) : !data || data.length === 0 ? (
        <Card>
          <div className="px-4 py-8 text-center text-sm text-gray-400">
            No draft occurrences pending review
          </div>
        </Card>
      ) : (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-gray-200 bg-gray-50 text-xs font-medium uppercase text-gray-500">
                <tr>
                  <th className="px-4 py-3">Meeting</th>
                  <th className="px-4 py-3">Tag / Subtag</th>
                  <th className="px-4 py-3">Reported Constraint</th>
                  <th className="px-4 py-3">Evidence</th>
                  <th className="px-4 py-3">Created</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {data.map((occ) => (
                  <tr key={occ.occurrence_id}>
                    <td className="px-4 py-3 font-mono text-xs">
                      {occ.meeting_id}
                    </td>
                    <td className="px-4 py-3">
                      <span className="text-gray-700">
                        {occ.pyramid_tag}
                      </span>
                      <span className="text-gray-400"> / </span>
                      <span className="text-gray-500">
                        {occ.pyramid_subtag}
                      </span>
                    </td>
                    <td className="max-w-xs truncate px-4 py-3">
                      {occ.reported_constraint}
                    </td>
                    <td className="px-4 py-3">
                      {occ.evidence_quote_redacted ? (
                        <Badge variant="success">Has quote</Badge>
                      ) : (
                        <Badge variant="danger">Missing</Badge>
                      )}
                    </td>
                    <td className="px-4 py-3 text-xs text-gray-500">
                      {new Date(occ.created_at).toLocaleDateString()}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        onClick={() =>
                          publishMutation.mutate(occ.occurrence_id)
                        }
                        disabled={
                          !occ.evidence_quote_redacted ||
                          publishMutation.isPending
                        }
                        className="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {publishMutation.isPending ? "..." : "Publish"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
