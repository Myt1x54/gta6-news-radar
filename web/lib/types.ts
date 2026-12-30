export type Category =
  | "official"
  | "leak"
  | "rumor"
  | "trailer_media"
  | "price_date"
  | "gameplay_detail"
  | "community_drama"
  | "other";

export type Status = "new" | "shortlisted" | "pitched" | "used" | "rejected";

export type VideoFormat =
  | "news_breakdown"
  | "reaction"
  | "theory"
  | "everything_we_know"
  | "comparison"
  | "short";

export const STATUSES: Status[] = [
  "new",
  "shortlisted",
  "pitched",
  "used",
  "rejected",
];

export const CATEGORIES: Category[] = [
  "official",
  "leak",
  "rumor",
  "trailer_media",
  "price_date",
  "gameplay_detail",
  "community_drama",
  "other",
];

export interface Story {
  id: string;
  headline: string;
  summary: string | null;
  category: Category | null;
  credibility: number | null;
  credibility_reason: string | null;
  video_score: number | null;
  video_score_reason: string | null;
  rank_score: number;
  source_count: number;
  first_seen_at: string;
  last_updated_at: string;
  status: Status;
  notes: string | null;
  ai_model_used: string | null;
}

export interface VideoIdea {
  id: number;
  story_id: string;
  title: string;
  hook: string | null;
  format: VideoFormat | null;
  angle: string | null;
  generated_on_demand: boolean;
}

export type SecretStatus = "todo" | "found" | "skipped";
export type Verification = "confirmed" | "single_source" | "disputed" | "rumour";

export interface SecretRequirements {
  time?: string | null;
  chapter?: string | null;
  character?: string | null;
  alone?: boolean | null;
  vehicle?: string | null;
  weather?: string | null;
  items?: string[];
  other?: string[];
}

export interface SecretImage {
  url: string;
  kind: "map" | "photo";
  alt?: string;
  credit?: string;
  credit_url?: string;
  video_id?: string;
}

export interface SecretSource {
  url: string;
  site?: string;
  title?: string;
}

/** Fields needed for the Secrets list (kept small: ~500 rows load at once). */
export interface SecretListItem {
  slug: string;
  title: string;
  category: string;
  is_paranormal: boolean;
  scare_level: number | null;
  summary: string | null;
  requirements: SecretRequirements | null;
  region: string | null;
  region_inferred: boolean;
  place: string | null;
  where_text: string | null;
  images: SecretImage[] | null;
  verification: Verification;
  confirmed_count: number;
  user_status: SecretStatus;
  first_listed: string | null;
  video_id?: string | null;
  videos?: VideoEntry[];
}

export interface Secret extends SecretListItem {
  reward: string | null;
  steps: string[] | null;
  sources: SecretSource[] | null;
  verification_notes: string | null;
  map_x: number | null;
  map_y: number | null;
  source_url: string | null;
  enriched_at: string | null;
}

export type IdeaStatus = "new" | "saved" | "used" | "skipped";

export interface ChannelIdea {
  id: number;
  batch_at: string;
  kind: "long" | "short";
  title: string;
  hook: string | null;
  angle: string | null;
  outline: string[] | null;
  why_now: string | null;
  potential: number | null;
  based_on: { category?: string; trends?: string[] } | null;
  status: IdeaStatus;
  ai_model_used: string | null;
  created_at: string;
}

export interface YouTubeTrend {
  id: number;
  video_id: string;
  channel: string | null;
  title: string | null;
  views: number | null;
  view_velocity: number | null;
  topic_keywords: string[] | null;
  captured_at: string;
}

export interface Article {
  id: number;
  url: string;
  title: string | null;
  snippet: string | null;
  published_at: string | null;
  source_id: number | null;
  reddit_score: number | null;
  reddit_comments: number | null;
}

// ---- Glitches & Tricks tab ----
export type GlitchKind = "glitch" | "cheat" | "trick" | "bug" | "fake";
export type GlitchStatus = "works" | "reported" | "patched" | "fake" | "bug_fixed" | "bug_open" | "official";
export type GlitchConfidence = "several" | "single" | "official" | "disputed" | "contradicted";
export type GlitchUserStatus = "todo" | "tried" | "skipped";

export interface GlitchListItem {
  slug: string;
  kind: GlitchKind;
  category: string;
  title: string;
  summary: string | null;
  effect: string | null;
  code: string | null;
  requirements: SecretRequirements | null;
  status: GlitchStatus;
  status_note: string | null;
  last_tested: string | null;
  status_changed_at: string | null;
  confidence: GlitchConfidence;
  place: string | null;
  region: string | null;
  video_id: string | null;
  origin: "curated" | "tracker" | "news" | "youtube";
  user_status: GlitchUserStatus;
  first_listed: string | null;
  videos?: VideoEntry[];
}

export type CommentVerdict = "works" | "mixed" | "fails" | "patched" | "fake" | "unknown";

export interface VideoStep {
  at_s: number | null;
  text: string;
}

/** One YouTube video as it relates to one entry (glitch, trick or secret):
 *  video facts from yt_videos + "where in the video" from video_links. */
export interface VideoEntry {
  video_id: string;
  title: string;
  channel: string | null;
  thumbnail_url: string | null;
  duration_s: number | null;
  views: number | null;
  topic: "glitch" | "trick" | "secret";
  verdict: CommentVerdict;
  works_7d: number;
  fails_7d: number;
  patched_7d: number;
  works_total: number;
  fails_total: number;
  patched_total: number;
  scam_risk: boolean;
  start_s: number | null;           // where this entry starts in the video
  place: string | null;
  location_at_s: number | null;     // where the spot is shown/named
  location_confidence: string | null;
}

/** Everything the detail pages show about a video. */
export interface VideoDetail extends VideoEntry {
  name: string | null;
  summary: string | null;
  region: string | null;
  location_how: string | null;
  steps: VideoStep[] | null;
  is_compilation: boolean;
  likes: number | null;
  published_at: string | null;
  comments_read: number;
  last_works_at: string | null;
  platform_notes: string | null;
  comments_summary: string | null;
  comments_checked_at: string | null;
  scam_note: string | null;
  platforms: string | null;
}

export interface Glitch extends GlitchListItem {
  steps: string[];
  warning: string | null;
  unlock: string | null;
  notes: string | null;
  sources: SecretSource[];
  enriched_at: string | null;
  location_how: string | null;
}
