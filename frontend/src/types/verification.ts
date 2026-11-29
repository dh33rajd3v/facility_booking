export type VerificationStatus = "PENDING" | "APPROVED" | "REJECTED";

/** A Govt./PSU proof document and its review. */
export interface Verification {
  id: number;
  status: VerificationStatus;
  requested_category: "GOVT";
  original_filename: string;
  content_type: string;
  size_bytes: number;
  uploaded_at: string;
  review_remark: string | null;
  reviewed_at: string | null;
}

export interface AdminVerification extends Verification {
  user_id: number;
  user_name: string;
  user_email: string;
  current_category: string | null;
  reviewed_by_name: string | null;
}

export interface AdminVerificationList {
  items: AdminVerification[];
  total: number;
  pending: number;
}
