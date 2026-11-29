import { MY_DOCUMENT_URL } from "../api/verification";
import type { Verification } from "../types/verification";
import { formatDateTime } from "../utils/format";
import "../styles/account.css";

const TEXT = {
  PENDING: {
    title: "Govt./PSU verification pending",
    body: "An admin is reviewing your document. Until it's approved, your account uses the Private rate and you can book as usual.",
  },
  APPROVED: {
    title: "Govt./PSU verified",
    body: "Your account uses the Govt./PSU rate.",
  },
  REJECTED: {
    title: "Govt./PSU verification not approved",
    body: "Your account uses the Private rate. You can upload a new document.",
  },
} as const;

/** The status of the user's latest proof document. */
export function VerificationStatus({ verification, compact = false }: { verification: Verification; compact?: boolean }) {
  const text = TEXT[verification.status];
  return (
    <div
      className={`verification verification--${verification.status.toLowerCase()}`}
      role={verification.status === "REJECTED" ? "alert" : "status"}
    >
      <strong>{text.title}</strong>
      <span>{text.body}</span>
      {verification.status === "REJECTED" && verification.review_remark && (
        <span>
          <strong>Reason:</strong> {verification.review_remark}
        </span>
      )}
      {!compact && (
        <span className="verification__meta">
          <a href={MY_DOCUMENT_URL} target="_blank" rel="noopener noreferrer">
            {verification.original_filename}
          </a>{" "}
          · uploaded {formatDateTime(verification.uploaded_at)}
          {verification.reviewed_at && ` · reviewed ${formatDateTime(verification.reviewed_at)}`}
        </span>
      )}
    </div>
  );
}
