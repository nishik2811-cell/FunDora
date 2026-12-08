// Response types, mirroring backend/app/schemas.py (check against src/api/schema.d.ts after `npm run api:types`).
// `analysis` is typed as a free dict by the backend; its shape is the inference contract in
// backend/app/inference/__init__.py (AnalysisResult), mirrored here.
export type User = { id: string; name: string; role: 'screener' | 'reviewer' | 'admin' }
export interface Patient {
  id: string
  reference: string
  screenings: number
  last_screened_at: string | null
  last_status: string | null
}
export type Eye = 'left' | 'right' | 'unknown'
export type Grade = 'no_dr' | 'mild' | 'moderate' | 'severe_pdr'
export type QualityIssue = 'blur' | 'too_dark' | 'overexposed' | 'low_retina_coverage' | 'not_fundus' | 'low_quality'

export interface Quality {
  gradable: boolean
  score: number | null
  issues: QualityIssue[]
  method: string
  measurements: Record<string, number>
}

export interface Analysis {
  pipeline_version?: string | null
  model_version: string
  preprocess_version: string
  quality: Quality
  referable_dr: boolean | null
  referable_threshold?: number | null
  dme_threshold?: number | null
  referable_prob: number | null
  grade: Grade | null
  grade_probs: Record<Grade, number> | null
  dme: boolean | null
  dme_prob: number | null
  uncertainty: 'low' | 'moderate' | 'high' | null
  uncertainty_reasons: string[]
  needs_review: boolean
  cam_method: string | null
  cam_target: string | null
  cam_unavailable_reason: string | null
}

export interface EyeResult {
  image_id: string
  eye: Eye
  status: 'queued' | 'processing' | 'completed' | 'failed'
  analysis: Analysis | null
  original_url: string
  cam_url: string | null
  error: { code: string; message: string } | null
}

export interface Referral {
  category: string
  reason_codes: string[]
  rule_id: string
  rule_version: string
  source_refs?: string[]
  requires_clinician_review: boolean
}

export interface Review {
  id: string
  screening_id: string
  revision: number
  reviewer_id: string
  created_at: string
  eye_results: { image_id: string; grade: string | null; comment: string }[]
  referral_status: 'none' | 'referred' | 'seen' | 'declined'
  comment: string
}

export interface Screening {
  id: string
  patient_id: string | null
  patient_ref: string | null
  created_at: string
  status: 'queued' | 'processing' | 'completed' | 'partially_failed' | 'failed'
  revision: number
  eyes: EyeResult[]
  referral: Referral | null
  review_status: 'not_required' | 'pending' | 'reviewed'
  reviews: Review[]
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface Batch {
  id: string
  status: string
  total: number
  completed: number
  failed: number
  items: { index: number; screening_id: string; status: string; error: { code: string; message: string } | null }[]
}

export interface Analytics {
  screenings: number
  images: number
  ungradable_images: number
  by_grade: Partial<Record<Grade, number>>
  by_referral: Record<string, number>
  by_review: Record<string, number>
  by_day: Record<string, number>
}

export interface ModelInfo {
  ready: boolean
  reason?: string
  version: string | null
  backbone?: string
  input_size?: number
  supported_grades: Grade[]
  grade_definitions?: Record<Grade, string>
  preprocessing_version: string
  quality_method: string
  thresholds?: { referable: number; dme: number; gradable: number; [k: string]: unknown }
  calibration_status?: string
  metrics?: Record<string, Record<string, unknown>>
  explanation_method?: string
  trained_on?: string
  limitations?: string[]
  threshold_policy?: {
    referable: number
    target_sensitivity: number
    nested_validation: { sensitivity: number; specificity: number; sens_ci: [number, number]; spec_ci: [number, number]; n: number; positives: number }
  } | null
}
