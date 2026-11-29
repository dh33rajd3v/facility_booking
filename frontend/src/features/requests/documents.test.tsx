import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../../auth/AuthContext";
import { meBody, mockApi } from "../../test/mockApi";
import type { BookingRequest, RequestDocument } from "../../types/request";
import type { StaffRequest } from "../../types/workflow";
import { StaffRequestPage } from "../staff/StaffRequestPage";
import { RequestDetailPage } from "./RequestDetailPage";
import { ReviewSubmitPage } from "./ReviewSubmitPage";

afterEach(() => vi.unstubAllGlobals());

const DOC: RequestDocument = {
  original_filename: "authorisation.pdf",
  content_type: "application/pdf",
  size_bytes: 2048,
  uploaded_at: "2026-11-12T09:00:00Z",
};
const TERMS = { version: "v1-placeholder", text: "1. Be nice.", is_placeholder: true };

function govtDraft(overrides: Partial<BookingRequest> = {}): BookingRequest {
  return {
    id: 5,
    ref_no: null,
    status: "DRAFT",
    editable: true,
    event: {
      organisation_name_address: "Ministry of Education, New Delhi",
      applicant_name: "R. Officer",
      contact_email: "officer@gov.in",
      office_contact: "011-2345678",
      mobile: "+91 98765 43210",
      purpose: "Regional workshop",
      participants: 120,
    },
    lines: [
      {
        id: 11,
        facility_id: 3,
        facility_code: "M5",
        facility_name: "LHC Classroom M5",
        section: "ACADEMIC",
        booking_date: "2026-11-20",
        slot_key: "FULL_DAY",
        slot_label: "Full day",
        slot_type: "FULL_DAY",
        start: null,
        end: null,
        rate: { category: "GOVT", unit: "FULL_DAY", amount: 10000, display_label: "₹10,000 / full day" },
        decision: "PENDING",
        decision_remark: null,
        decided_by_name: null,
        decided_at: null,
      },
    ],
    charges_preview: { category: "GOVT", booking_subtotal: 10000, lines_without_rate: 0, is_final: false, note: "" },
    created_at: "2026-11-12T08:00:00Z",
    updated_at: "2026-11-12T08:00:00Z",
    submitted_at: null,
    rate_category_snapshot: null,
    terms_version: null,
    return_reason: null,
    returned_at: null,
    needs_document: true,
    document: null,
    ...overrides,
  };
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <Routes>
          <Route path="/requests/:id" element={<RequestDetailPage />} />
          <Route path="/requests/:id/review" element={<ReviewSubmitPage />} />
          <Route path="/desk/requests/:id" element={<StaffRequestPage />} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

const pdf = () => new File(["%PDF-1.4 proof"], "authorisation.pdf", { type: "application/pdf" });

describe("Govt./PSU proof document on a request", () => {
  it("can't be submitted until the proof is uploaded", async () => {
    const fetchMock = mockApi({
      "GET /users/me": { body: meBody({ email: "officer@gov.in", rate_category: "GOVT" }) },
      "GET /requests/terms": { body: TERMS },
      "GET /requests/5": { body: govtDraft() },
      "POST /requests/5/document": { status: 201, body: govtDraft({ document: DOC }) },
    });
    renderAt("/requests/5/review");

    expect(await screen.findByText(/No document yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText(/I have read and accept/));
    const submit = screen.getByRole("button", { name: "Submit to Facilities" });
    expect(submit).toBeDisabled();

    await userEvent.upload(screen.getByLabelText("Proof document"), pdf());
    await userEvent.click(screen.getByRole("button", { name: "Upload document" }));

    expect(await screen.findByRole("link", { name: "authorisation.pdf" })).toHaveAttribute(
      "href",
      expect.stringContaining("/requests/5/document"),
    );
    expect(submit).toBeEnabled();
    const post = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/requests/5/document"));
    expect(post?.[1]?.body).toBeInstanceOf(FormData);
    expect(((post?.[1]?.body as FormData).get("file") as File).name).toBe("authorisation.pdf");
    expect((post?.[1]?.headers as Record<string, string>)["X-CSRF-Token"]).toBe("csrf-123");
  });

  it("checks the file type before uploading", async () => {
    const fetchMock = mockApi({
      "GET /users/me": { body: meBody({ rate_category: "GOVT" }) },
      "GET /requests/terms": { body: TERMS },
      "GET /requests/5": { body: govtDraft() },
    });
    renderAt("/requests/5/review");
    const user = userEvent.setup({ applyAccept: false }); // a real picker filters by type; "All files" doesn't
    await user.upload(await screen.findByLabelText("Proof document"), new File(["x"], "notes.txt"));
    await user.click(screen.getByRole("button", { name: "Upload document" }));
    expect(screen.getByRole("alert")).toHaveTextContent("PDF, JPG or PNG");
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  });

  it("is shown read-only once submitted", async () => {
    mockApi({
      "GET /users/me": { body: meBody({ rate_category: "GOVT" }) },
      "GET /requests/5": {
        body: govtDraft({
          status: "SUBMITTED",
          editable: false,
          ref_no: "FB-2026-010",
          submitted_at: "2026-11-12T09:05:00Z",
          document: DOC,
        }),
      },
      "GET /requests/5/events": { body: [] },
    });
    renderAt("/requests/5");
    expect(await screen.findByRole("link", { name: "authorisation.pdf" })).toBeInTheDocument();
    expect(screen.queryByLabelText(/Proof document|Replace the document/)).not.toBeInTheDocument();
  });

  it("lets Facilities open the proof before forwarding", async () => {
    const view: StaffRequest = {
      request: govtDraft({
        status: "SUBMITTED",
        editable: false,
        ref_no: "FB-2026-010",
        submitted_at: "2026-11-12T09:05:00Z",
        rate_category_snapshot: "GOVT",
        document: DOC,
      }),
      requester_name: "R. Officer",
      requester_email: "officer@gov.in",
      timeline: [],
      can_forward: true,
      can_return: true,
      decidable_line_ids: [],
      can_enter_electricity: false,
      can_intimate: false,
      payment_url_configured: false,
    };
    mockApi({
      "GET /users/me": { body: meBody({ email: "facilities@iitrpr.ac.in", roles: ["FACILITY"] }) },
      "GET /workflow/requests/5": { body: view },
    });
    renderAt("/desk/requests/5");
    expect(await screen.findByRole("link", { name: "authorisation.pdf" })).toHaveAttribute(
      "href",
      expect.stringContaining("/workflow/requests/5/document"),
    );
    expect(screen.getByText(/open the proof document above and check it/)).toBeInTheDocument();
  });
});
