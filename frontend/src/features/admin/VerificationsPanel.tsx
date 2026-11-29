import { useCallback, useEffect, useState } from "react";
import { errorMessage } from "../../api/client";
import { adminDocumentUrl, approveVerification, listVerifications, rejectVerification } from "../../api/verification";
import { ErrorState, LoadingState } from "../../components/States";
import type { AdminVerification, AdminVerificationList, VerificationStatus } from "../../types/verification";
import { formatDateTime } from "../../utils/format";

const FILTERS: { value: VerificationStatus | ""; label: string }[] = [
  { value: "PENDING", label: "Waiting" },
  { value: "APPROVED", label: "Approved" },
  { value: "REJECTED", label: "Rejected" },
  { value: "", label: "All" },
];
const STATUS_TEXT: Record<VerificationStatus, string> = {
  PENDING: "Waiting",
  APPROVED: "Approved",
  REJECTED: "Rejected",
};

const STATUS_CLASS: Record<VerificationStatus, string> = { PENDING: "pending", APPROVED: "sent", REJECTED: "failed" };

function kb(bytes: number) {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** Govt./PSU proof documents. Approving switches the user to the Govt./PSU rate; rejecting needs a reason. */
export function VerificationsPanel() {
  const [filter, setFilter] = useState<VerificationStatus | "">("PENDING");
  const [list, setList] = useState<AdminVerificationList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    setError(null);
    listVerifications(filter || undefined)
      .then(setList)
      .catch((err) => setError(errorMessage(err)));
  }, [filter]);
  useEffect(load, [load]);

  async function act(row: AdminVerification, action: "approve" | "reject") {
    if (action === "reject" && !reason.trim()) {
      setError("Give a reason so the user knows what to fix.");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      if (action === "approve") await approveVerification(row.id);
      else await rejectVerification(row.id, reason.trim());
      setNotice(
        action === "approve"
          ? `${row.user_name} now has the Govt./PSU rate. They have been emailed.`
          : `${row.user_name}'s document was rejected. They have been emailed the reason.`,
      );
      setRejecting(null);
      setReason("");
      load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (error && !list) return <ErrorState title="Couldn't load the documents" message={error} onRetry={load} />;
  if (!list) return <LoadingState label="Loading documents…" />;

  return (
    <div className="panel">
      <div className="panel__header">
        <h2>Govt./PSU verification</h2>
        <span className="muted">{list.pending} waiting</span>
      </div>
      <p className="muted">
        Open the document, check that it shows the person works for a government body or PSU, then approve or reject.
        Until approved, the user books at the Private rate. Requests already submitted keep the rate they were
        submitted with.
      </p>
      <div className="filters" role="group" aria-label="Show">
        {FILTERS.map((f) => (
          <button
            key={f.label}
            type="button"
            className={`filter${filter === f.value ? " filter--active" : ""}`}
            aria-pressed={filter === f.value}
            onClick={() => setFilter(f.value)}
          >
            {f.label}
          </button>
        ))}
      </div>
      {notice && (
        <div className="alert alert--info" role="status">
          {notice}
        </div>
      )}
      {error && (
        <div className="alert alert--error" role="alert">
          {error}
        </div>
      )}
      {list.items.length === 0 ? (
        <p className="muted">No documents here.</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">User</th>
                <th scope="col">Document</th>
                <th scope="col">Uploaded</th>
                <th scope="col">Status</th>
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.items.map((row) => (
                <tr key={row.id}>
                  <td>
                    {row.user_name}
                    <span className="desk-sub">{row.user_email}</span>
                  </td>
                  <td>
                    <a href={adminDocumentUrl(row.id)} target="_blank" rel="noreferrer">
                      {row.original_filename}
                    </a>
                    <span className="desk-sub">{kb(row.size_bytes)}</span>
                  </td>
                  <td>{formatDateTime(row.uploaded_at)}</td>
                  <td>
                    <span className={`email-status email-status--${STATUS_CLASS[row.status]}`}>
                      {STATUS_TEXT[row.status]}
                    </span>
                    {row.reviewed_by_name && <span className="desk-sub">by {row.reviewed_by_name}</span>}
                    {row.review_remark && <span className="desk-sub">{row.review_remark}</span>}
                  </td>
                  <td>
                    {row.status === "PENDING" &&
                      (rejecting === row.id ? (
                        <div className="field">
                          <label htmlFor={`reason-${row.id}`}>Reason for rejecting</label>
                          <textarea
                            id={`reason-${row.id}`}
                            rows={2}
                            maxLength={500}
                            value={reason}
                            onChange={(e) => setReason(e.target.value)}
                          />
                          <span className="form-actions">
                            <button
                              type="button"
                              className="button button--danger"
                              disabled={busy}
                              onClick={() => void act(row, "reject")}
                            >
                              Reject
                            </button>
                            <button
                              type="button"
                              className="button button--secondary"
                              onClick={() => {
                                setRejecting(null);
                                setReason("");
                              }}
                            >
                              Cancel
                            </button>
                          </span>
                        </div>
                      ) : (
                        <span className="form-actions">
                          <button
                            type="button"
                            className="button"
                            disabled={busy}
                            aria-label={`Approve ${row.user_name}`}
                            onClick={() => void act(row, "approve")}
                          >
                            Approve
                          </button>
                          <button
                            type="button"
                            className="button button--secondary"
                            aria-label={`Reject ${row.user_name}`}
                            onClick={() => {
                              setRejecting(row.id);
                              setReason("");
                              setError(null);
                            }}
                          >
                            Reject…
                          </button>
                        </span>
                      ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
