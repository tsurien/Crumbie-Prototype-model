/** Backend API types. Field names match the OpenAPI schema (docs/api/openapi.json) as-is. */

export type Species = "dog" | "cat";
export type AgeUnit = "year" | "month";
export type ActivityType = "walk" | "vet" | "grooming" | "other";
export type DateSource = "user" | "posting_default";

export type Me = {
  id: string;
  login_email: string | null;
  has_password: boolean;
  notification_email: string | null;
  notification_email_verified: boolean;
  pet_id?: string | null;
};

export type AuthResponse = { user: Me; access_token: string; token_type?: string; expires_in: number };

export type PetOut = {
  id: string;
  name: string;
  species: Species;
  age_value: number;
  age_unit: AgeUnit;
  age_reference_date: string;
  birth_date: string | null;
  adoption_date: string | null;
  display_age: { value: number; unit: AgeUnit; text: string };
  profile_photo_url?: string | null;
};

export type PetCreate = { name: string; species: Species; age_value: number; age_unit: AgeUnit; birth_date?: string | null; adoption_date?: string | null };
export type PetUpdate = Partial<PetCreate>;

export type ActivityBrief = { id: string; type: ActivityType; title: string; occurred_on: string };

export type PhotoOut = {
  id: string;
  pet_id: string;
  url: string;
  thumbnail_url: string;
  width: number;
  height: number;
  activity_date: string;
  activity_date_source: DateSource;
  taken_at: string | null;
  posted_at: string;
  comment: string;
  tags: string[];
  activity_id: string | null;
  activity: ActivityBrief | null;
  created_at: string;
};

export type ActivityOut = {
  id: string;
  pet_id: string;
  type: ActivityType;
  title: string;
  description: string;
  occurred_on: string;
  date_source: DateSource;
  time_of_day: "morning" | "afternoon" | "evening" | null;
  tags: string[];
  photo_ids?: string[];
};

export type Page<T> = { items: T[]; next_cursor: string | null };

export type CardKind = "saved" | "question" | "failed" | "notice" | "draft" | "warning" | "answer" | "search_result" | "range_confirm";
export type CardAction = { id: string; label: string; kind: "choice" | "cancel" | "open" | "edit" | "delete" };
export type CardRef = { type: string; id: string; date?: string | null };
export type Card = {
  kind: CardKind;
  title: string;
  body?: string | null;
  refs?: CardRef[];
  fields?: Record<string, unknown>;
  actions?: CardAction[];
  sources?: Record<string, unknown>[];
};

export type MessageOut = {
  id: string;
  role: "user" | "assistant";
  content: string;
  input_source: "text" | "voice" | null;
  intent: string | null;
  photo_ids?: string[];
  cards: Card[];
  created_at: string;
};

export type ConversationState = "idle" | "awaiting_clarification";
export type ConversationOut = {
  id: string;
  pet_id: string;
  title: string;
  state: ConversationState;
  pending_question: Card | null;
  created_at: string;
  last_message_at: string | null;
};
export type ConversationCreated = ConversationOut & { welcome: { message: string; examples: string[] } };
export type ConversationSummary = { id: string; title: string; created_at: string; last_message_at: string };
export type ChatReply = { conversation: ConversationOut; user_message: MessageOut; assistant_message: MessageOut };

export type ShareLinkOut = {
  id: string;
  target_type: string;
  target_id: string;
  shared_fields: string[];
  expires_at: string;
  created_at: string;
  url?: string | null;
};

/* ---------- health (step 9) ---------- */

export type WeightOut = { id: string; measured_on: string; weight_kg: string; source: "chat" | "manual" | "document"; medical_visit_id: string | null };
export type NoteKind = "symptom" | "medication" | "other";
export type NoteOut = { id: string; noted_on: string; kind: NoteKind; text: string; medical_visit_id: string | null };
export type VisitKind = "consultation" | "test" | "prescription" | "vaccination";
export type VisitItem = { name: string; value: string; note: string };
export type VisitOut = { id: string; visited_on: string; hospital_name: string; kind: VisitKind; summary: string; items: VisitItem[]; approved_at: string };

export type DocStatus = "uploaded" | "processing" | "needs_confirmation" | "review" | "approved" | "rejected" | "failed" | "expired";
export type DocDraft = { visited_on: string | null; hospital_name: string; kind: VisitKind; summary: string; items: VisitItem[]; weight_kg: string | number | null };
export type DocumentOut = {
  id: string;
  status: DocStatus;
  masking: { masked_count: number; needs_confirmation: string[] };
  draft: DocDraft | null;
  duplicates: { id: string; visited_on: string; hospital_name: string }[];
  error_code: string | null;
  expires_at: string;
  visit_id: string | null;
};

/* ---------- schedules, calendar, stats (step 12) ---------- */

export type ScheduleType = "walk" | "vet" | "grooming" | "health" | "other";
export type OccurrenceStatus = "planned" | "done" | "skipped";
export type ScheduleOut = {
  id: string;
  title: string;
  type: ScheduleType;
  starts_at: string;
  all_day: boolean;
  rrule: string | null;
  rrule_text: string | null;
  reminder_offset_minutes: number | null;
  generated_until: string;
};
export type OccurrenceOut = {
  id: string;
  schedule_id: string;
  title: string;
  type: ScheduleType;
  starts_at: string;
  local_date: string;
  all_day: boolean;
  status: OccurrenceStatus;
  activity_id: string | null;
  repeat_text: string | null;
};
export type CalendarActivity = { id: string; type: ActivityType; title: string; time_of_day: string | null };
export type CalendarDay = { date: string; activities: CalendarActivity[]; occurrences: OccurrenceOut[] };
export type CalendarOut = { month: string; days: CalendarDay[] };
export type StatsOut = {
  range: { start: string; end: string };
  has_records: boolean;
  counts: { walk: number; vet: number; grooming: number };
  days_without_records: number;
};
export type TrendPoint = { week_start: string; count: number };

/* ---------- notifications (step 13) ---------- */
export type NotificationTarget = { type: "occurrence" | "message"; id: string; date: string | null };
export type NotificationOut = {
  id: string;
  title: string;
  body: string;
  notify_at: string;
  read_at: string | null;
  email_status: "none" | "pending" | "sent" | "failed" | "cancelled";
  target: NotificationTarget;
};
export type NotificationSettings = { default_reminder: string; email_enabled: boolean };
export type NotificationEmailStatus = { email: string | null; verified: boolean };

/* ---------- diaries (step 11) ---------- */
export type DiarySource = { type: "activity" | "health_note" | "weight" | "medical_visit" | "photo"; id: string };
export type DiaryParagraph = { text: string; sources: DiarySource[] };
export type DiaryPhoto = { id: string; url: string; caption: string };
export type DiaryCandidate = DiaryPhoto & { date: string };
export type Diary = {
  id: string; status: "generating" | "draft" | "approved" | "failed"; title: string;
  period_start: string; period_end: string; topic: string; paragraphs: DiaryParagraph[];
  photos: DiaryPhoto[]; candidates: DiaryCandidate[]; failure_code: string | null;
  created_at: string; approved_at: string | null;
};
export type DiarySummary = { id: string; title: string; period_start: string; period_end: string; topic: string; cover_photo_url: string | null; created_at: string };
export type DiaryPending = { id: string; status: "generating" | "draft" | "failed"; title: string; period_start: string; period_end: string; topic: string; created_at: string };
export type DiaryCreateOut = { status: "generating" | "range_confirm"; diary_id: string | null; record_count: number };
export type DiaryShare = { id: string; expires_at: string; created_at: string; url: string | null; include_title: boolean; include_body: boolean; photo_ids: string[] };
