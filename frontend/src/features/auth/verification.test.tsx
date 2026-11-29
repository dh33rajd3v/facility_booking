import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../../auth/AuthContext";
import { RequireAuth } from "../../auth/RequireAuth";
import { RequireRole } from "../../auth/RequireRole";
import { meBody, mockApi } from "../../test/mockApi";
import type { AdminVerification } from "../../types/verification";
import { AccountPage } from "../account/AccountPage";
import { AdminPage } from "../admin/AdminPage";
import { CategoryPage } from "./CategoryPage";

afterEach(() => vi.unstubAllGlobals());

const PENDING = {
  id: 7,
  status: "PENDING",
  requested_category: "GOVT",
  original_filename: "letter.pdf",
  content_type: "application/pdf",
  size_bytes: 2048,
  uploaded_at: "2026-11-10T09:00:00Z",
  review_remark: null,
  reviewed_at: null,
};

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <Routes>
          <Route
            path="/profile/category"
            element={
              <RequireAuth allowMissingCategory>
                <CategoryPage />
              </RequireAuth>
            }
          />
          <Route path="/account" element={<RequireAuth>{<AccountPage />}</RequireAuth>} />
          <Route path="/home" element={<p>Home page</p>} />
          <Route
            path="/admin"
            element={
              <RequireRole roles={["ADMIN"]}>
                <AdminPage />
              </RequireRole>
            }
          />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

const pdf = () => new File(["%PDF-1.4 proof"], "letter.pdf", { type: "application/pdf" });

describe("Govt./PSU proof upload", () => {
  it("needs a document, then uploads it and keeps the account Private", async () => {
    let me = meBody({ rate_category: null, needs_category: true });
    const fetchMock = mockApi({
      "GET /users/me": () => ({ body: me }),
      "POST /users/me/verification": () => {
        me = meBody({ rate_category: "PRIVATE", verification: PENDING });
        return { status: 201, body: me };
      },
    });
    renderAt("/profile/category");

    await userEvent.click(await screen.findByLabelText(/^Govt\. \/ Semi Govt\. \/ PSU/));
    const submit = screen.getByRole("button", { name: "Upload and continue" });
    await userEvent.click(submit);
    expect(screen.getByRole("alert")).toHaveTextContent("Choose a proof document");

    await userEvent.upload(screen.getByLabelText("Proof document"), pdf());
    await userEvent.click(submit);

    expect(await screen.findByText("Home page")).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
    const body = post?.[1]?.body;
    expect(body).toBeInstanceOf(FormData);
    expect((body as FormData).get("file")).toBeInstanceOf(File);
    expect((post?.[1]?.headers as Record<string, string>)["X-CSRF-Token"]).toBe("csrf-123");
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);
  });

  it("refuses files that aren't PDF, JPG or PNG before uploading", async () => {
    const fetchMock = mockApi({ "GET /users/me": { body: meBody({ rate_category: null, needs_category: true }) } });
    renderAt("/profile/category");
    await userEvent.click(await screen.findByLabelText(/^Govt\. \/ Semi Govt\. \/ PSU/));
    const input = screen.getByLabelText("Proof document");
    // A real file picker would filter by the accept attribute; "All files" lets it through anyway.
    const user = userEvent.setup({ applyAccept: false });
    await user.upload(input, new File(["x"], "notes.txt", { type: "text/plain" }));
    await user.click(screen.getByRole("button", { name: "Upload and continue" }));
    expect(screen.getByRole("alert")).toHaveTextContent("PDF, JPG or PNG");
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  });

  it("shows a pending document and doesn't ask for another", async () => {
    mockApi({ "GET /users/me": { body: meBody({ verification: PENDING }) } });
    renderAt("/profile/category");
    expect(await screen.findByText("Govt./PSU verification pending")).toBeInTheDocument();
    expect(screen.queryByLabelText("Proof document")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "letter.pdf" })).toHaveAttribute(
      "href",
      expect.stringContaining("/users/me/verification/document"),
    );
  });

  it("shows the rejection reason on the account page", async () => {
    mockApi({
      "GET /users/me": {
        body: meBody({
          verification: { ...PENDING, status: "REJECTED", review_remark: "Letter is unsigned", reviewed_at: PENDING.uploaded_at },
        }),
      },
    });
    renderAt("/account");
    expect(await screen.findByRole("alert")).toHaveTextContent("Letter is unsigned");
    expect(screen.getByRole("link", { name: "Request the Govt./PSU rate" })).toHaveAttribute("href", "/profile/category");
  });
});

describe("Admin verification tab", () => {
  const ADMIN = meBody({ email: "admin@iitrpr.ac.in", rate_category: "IIT", is_iit: true, roles: ["ADMIN"] });
  const row = (overrides: Partial<AdminVerification> = {}): AdminVerification => ({
    ...(PENDING as AdminVerification),
    user_id: 4,
    user_name: "R. Mehta",
    user_email: "r.mehta@psu.example",
    current_category: "PRIVATE",
    reviewed_by_name: null,
    ...overrides,
  });

  it("approves a document", async () => {
    let items = [row()];
    const fetchMock = mockApi({
      "GET /users/me": { body: ADMIN },
      "GET /admin/verifications": () => ({ body: { items, total: items.length, pending: items.length } }),
      "POST /admin/verifications/7/approve": () => {
        items = [];
        return { body: row({ status: "APPROVED" }) };
      },
    });
    renderAt("/admin?tab=verifications");
    expect(await screen.findByRole("link", { name: "letter.pdf" })).toHaveAttribute(
      "href",
      expect.stringContaining("/admin/verifications/7/document"),
    );
    await userEvent.click(screen.getByRole("button", { name: "Approve R. Mehta" }));
    expect(await screen.findByText(/now has the Govt\.\/PSU rate/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/approve"))).toBe(true);
  });

  it("needs a reason to reject", async () => {
    const fetchMock = mockApi({
      "GET /users/me": { body: ADMIN },
      "GET /admin/verifications": { body: { items: [row()], total: 1, pending: 1 } },
      "POST /admin/verifications/7/reject": { body: row({ status: "REJECTED", review_remark: "Not a PSU" }) },
    });
    renderAt("/admin?tab=verifications");
    await userEvent.click(await screen.findByRole("button", { name: "Reject R. Mehta" }));
    await userEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Give a reason");

    await userEvent.type(screen.getByLabelText("Reason for rejecting"), "Not a PSU");
    await userEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(await screen.findByText(/emailed the reason/)).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ reason: "Not a PSU" });
  });
});
