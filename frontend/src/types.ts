export type Rule = "volume" | "position" | "traffic";

export interface Health {
  mock: boolean;
  credentials_set: boolean;
  default_country_iso: string;
  default_language_code: string;
  max_urls: number;
  max_urls_from_env?: boolean;
  keywords_limit: number;
  serp_depth: number;
  serp_device: string;
  labs_concurrency: number;
  serp_concurrency: number;
  cache_ttl_days: number;
  daily_cap_usd: number;
  spent_today_usd: number;
  prices: { labs_each_usd: number; live_each_usd: number };
}

export interface Market {
  location_code: number;
  name: string;
  iso: string;
  languages: { code: string; name: string }[];
}

export interface Keyword {
  keyword: string;
  position: number | null;
  volume: number | null;
  traffic: number | null;
  cpc: number | null;
  intent: string | null;
  url: string | null;
  features: string[];
}

export interface LiveResult {
  status: "pending" | "ok" | "not_found" | "error" | "skipped";
  keyword?: string;
  rank?: number | null;
  change?: number | null;
  other_url?: string | null;
  other_rank?: number | null;
  error?: string;
  reason?: string;
  checked_at?: string;
}

export type RowStatus = "pending" | "ok" | "no_keywords" | "invalid" | "error" | "skipped";

export interface Row {
  i: number;
  input: string;
  url: string | null;
  host: string | null;
  status: RowStatus;
  error: string | null;
  keywords: Keyword[];
  ranked_count: number;
  top: Keyword | null;
  snapshot?: string | null;
  cached?: boolean;
  live: LiveResult | null;
  v?: number;
}

export interface Estimate {
  labs_lookups: number;
  live_checks: number;
  labs_usd: number;
  live_usd: number;
  total_usd: number;
  labs_each_usd: number;
  live_each_usd: number;
}

export interface BatchParams {
  location_code: number;
  location_name: string;
  country_iso: string;
  language_code: string;
  language_name: string;
  rule: Rule;
  rule_label: string;
  live: boolean;
  device: string;
  serp_depth: number;
  keywords_limit: number;
  estimate: Estimate;
  created_at: string;
}

export interface Progress {
  urls: number;
  invalid: number;
  dupes: number;
  labs_done: number;
  labs_total: number;
  live_done: number;
  live_total: number;
}

export type BatchStatus = "running" | "done" | "cancelled" | "failed" | "interrupted";

export interface Batch {
  id: number;
  status: BatchStatus;
  params: BatchParams | null;
  cost: number;
  progress: Progress | null;
  stop_reason: string | null;
  rows: Row[];
  label?: string;
  pinned?: boolean;
  finished_at?: string | null;
  version?: number;
  partial?: boolean;
  runs?: number;
  resumable?: { labs: number; live: number; estimate_usd: number };
}

export interface BatchListRow {
  id: number;
  created_at: string;
  finished_at: string | null;
  status: BatchStatus;
  label: string;
  pinned: boolean;
  country_iso: string | null;
  location_name: string | null;
  language_code: string | null;
  language_name: string | null;
  rule: Rule;
  live: boolean;
  url_count: number;
  ok_count: number;
  first_host: string | null;
  cost: number;
}

export interface CredStatus { login: string; password_set: boolean; source: "app" | "env" | "none"; mock: boolean }
