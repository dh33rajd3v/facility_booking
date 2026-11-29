import type { AdminVerification, AdminVerificationList, VerificationStatus } from "../types/verification";
import type { Me } from "../types/user";
import { API_BASE_URL, apiGet, apiRequest } from "./client";

export const MAX_UPLOAD_MB = 5;
export const ACCEPTED_TYPES = ".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png";

/** Upload a proof document to ask for the Govt./PSU rate. The account stays Private until approved. */
export function uploadVerification(file: File): Promise<Me> {
  const form = new FormData();
  form.append("file", file);
  return apiRequest<Me>("POST", "/users/me/verification", form);
}

/** Opens in a new tab; the session cookie proves who is asking. */
export const MY_DOCUMENT_URL = `${API_BASE_URL}/users/me/verification/document`;
export const adminDocumentUrl = (id: number) => `${API_BASE_URL}/admin/verifications/${id}/document`;

export const listVerifications = (status?: VerificationStatus) =>
  apiGet<AdminVerificationList>(status ? `/admin/verifications?status=${status}` : "/admin/verifications");
export const approveVerification = (id: number, remark?: string) =>
  apiRequest<AdminVerification>("POST", `/admin/verifications/${id}/approve`, { remark: remark || null });
export const rejectVerification = (id: number, reason: string) =>
  apiRequest<AdminVerification>("POST", `/admin/verifications/${id}/reject`, { reason });

/** Client-side check before uploading (the server checks again, by the file's contents). */
export function checkProofFile(file: File | null): string | null {
  if (!file) return "Choose a proof document to upload.";
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) return `The file is larger than ${MAX_UPLOAD_MB} MB.`;
  if (!/\.(pdf|jpe?g|png)$/i.test(file.name)) return "Upload a PDF, JPG or PNG file.";
  return null;
}
