/* TypeScript types mirroring backend schemas. */

export interface RollupMetrics {
  rollup_id: string;
  pyramid_tag: string;
  pyramid_subtag: string;
  subsidiary: string | null;
  group: string | null;
  seniority: string | null;
  rollup_total_hours: number;
  rollup_total_base_priority: number;
  rollup_total_priority: number;
  rollup_unique_people_affected: number;
  rollup_constraint_count: number;
}

export interface RollupTableRow {
  pyramid_tag: string;
  pyramid_subtag: string;
  total_hours: number;
  total_priority: number;
  unique_people_affected: number;
  constraint_count: number;
}

export interface CanonicalDrilldown {
  canonical_id: string;
  title: string;
  pyramid_tag: string;
  pyramid_subtag: string;
  confidence_level: string;
  total_hours_lost: number;
  canonical_priority_score: number;
  unique_reporter_count: number;
  top_evidence_quotes: string[];
  trend_label: string;
}

export interface CanonicalConstraint {
  canonical_id: string;
  title: string;
  pyramid_tag: string;
  pyramid_subtag: string;
  occurrence_ids: string[];
  unique_reporter_count: number;
  artifact_count: number;
  confidence_level: string;
  confidence_multiplier: number;
  total_hours_lost: number;
  base_priority_score: number;
  canonical_priority_score: number;
  top_evidence_quotes: string[];
  canonical_aliases: string[];
  stable_key: string | null;
  trend_label: string;
}

export interface SubtagDrilldown {
  pyramid_tag: string;
  pyramid_subtag: string;
  rollup: RollupMetrics | null;
  top_canonicals: CanonicalConstraint[];
  evidence_samples: string[];
}

export interface DashboardData {
  rollups: RollupMetrics[];
  rollup_table: RollupTableRow[];
  top_constraints: CanonicalDrilldown[];
  total_hours: number;
  total_priority: number;
  total_people_affected: number;
  total_constraints: number;
}

export interface OccurrenceListItem {
  occurrence_id: string;
  meeting_id: string;
  pyramid_tag: string;
  pyramid_subtag: string;
  subsidiary: string;
  group: string;
  seniority: string;
  reported_constraint: string;
  evidence_quote_redacted: string | null;
  evidence_strength: string;
  status: string;
  created_at: string;
}

export interface InsightOutput {
  pyramid_tag: string;
  pyramid_subtag: string;
  what_people_experience: string;
  common_variations: string;
  what_it_affects: string;
  representative_evidence: string[];
  open_questions: string[];
  data_quality_note: string;
  canonical_count: number;
  unique_reporters: number;
}

export interface DashboardFilters {
  time_start?: string;
  time_end?: string;
  tag?: string;
  subtag?: string;
  subsidiary?: string;
  group?: string;
  seniority?: string;
  confidence?: string;
}
