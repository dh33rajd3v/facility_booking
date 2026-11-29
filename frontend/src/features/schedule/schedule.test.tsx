import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../../auth/AuthContext";
import { meBody, mockApi } from "../../test/mockApi";
import type { Schedule, ScheduleCell } from "../../types/schedule";
import { SchedulePage } from "./SchedulePage";

afterEach(() => vi.unstubAllGlobals());

const DAYS = ["2026-11-20", "2026-11-21"];
const cell = (date: string, overrides: Partial<ScheduleCell> = {}): ScheduleCell => ({
  date,
  status: "OPEN",
  mine: false,
  requested_count: 0,
  bookable: true,
  bookings: [],
  ...overrides,
});

function schedule(isStaff = false): Schedule {
  return {
    start: DAYS[0],
    days: DAYS,
    today: DAYS[0],
    last_bookable_date: "2027-11-20",
    is_staff: isStaff,
    facilities: [
      {
        id: 3,
        code: "AUDI",
        name: "Main Auditorium",
        group: "AUDITORIUM",
        section: "ACADEMIC",
        slots: [
          {
            slot_key: "FULL_DAY",
            label: "Full day",
            slot_type: "FULL_DAY",
            start: "09:00",
            end: "18:00",
            cells: [
              cell(DAYS[0], {
                status: "BOOKED",
                bookable: false,
                bookings: isStaff
                  ? [
                      {
                        request_id: 9,
                        ref_no: "FB-2026-009",
                        purpose: "Convocation rehearsal",
                        applicant_name: "Dean Office",
                        request_status: "CONFIRMED",
                        decision: "CONFIRMED",
                      },
                    ]
                  : [],
              }),
              cell(DAYS[1], { status: "REQUESTED", requested_count: 1 }),
            ],
          },
        ],
      },
    ],
  };
}

function Where() {
  const { pathname, search } = useLocation();
  return <p>At {pathname + search}</p>;
}

function renderSchedule() {
  return render(
    <MemoryRouter initialEntries={["/schedule"]}>
      <AuthProvider>
        <Routes>
          <Route path="/schedule" element={<SchedulePage />} />
          <Route path="*" element={<Where />} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("SchedulePage", () => {
  it("shows each slot's status in words and books an open one", async () => {
    mockApi({
      "GET /users/me": { body: meBody() },
      "GET /facilities": { body: { items: [], total: 0 } },
      "GET /schedule": { body: schedule() },
    });
    renderSchedule();

    const booked = await screen.findByRole("button", { name: /Main Auditorium, Full day, .*: Booked/ });
    await userEvent.click(booked);
    const detail = screen.getByRole("complementary");
    expect(detail).toHaveTextContent("slot is taken");
    expect(within(detail).queryByRole("link", { name: "Book this slot" })).not.toBeInTheDocument();
    // Requesters don't see who booked it.
    expect(screen.queryByText(/Convocation rehearsal/)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /: Requested/ }));
    expect(screen.getByRole("complementary")).toHaveTextContent("1 other request is waiting");
    await userEvent.click(screen.getByRole("link", { name: "Book this slot" }));
    expect(await screen.findByText("At /requests/new?facility=3&date=2026-11-21&slot=FULL_DAY")).toBeInTheDocument();
  });

  it("shows staff who booked a slot", async () => {
    mockApi({
      "GET /users/me": { body: meBody({ roles: ["FACILITY"] }) },
      "GET /facilities": { body: { items: [], total: 0 } },
      "GET /schedule": { body: schedule(true) },
    });
    renderSchedule();
    await userEvent.click(await screen.findByRole("button", { name: /: Booked/ }));
    expect(screen.getByRole("link", { name: /FB-2026-009 · Convocation rehearsal/ })).toHaveAttribute(
      "href",
      "/desk/requests/9",
    );
  });

  it("asks the server for the chosen group and the next week", async () => {
    const fetchMock = mockApi({
      "GET /users/me": { body: meBody() },
      "GET /facilities": { body: { items: [], total: 0 } },
      "GET /schedule": { body: schedule() },
    });
    renderSchedule();
    await screen.findByRole("heading", { name: /Main Auditorium/ });
    await userEvent.click(screen.getByRole("button", { name: "Sports grounds" }));
    await userEvent.click(screen.getByRole("button", { name: "Next week →" }));
    const calls = fetchMock.mock.calls.filter(([url]) => String(url).includes("/schedule"));
    const last = calls[calls.length - 1];
    const params = new URL(String(last?.[0])).searchParams;
    expect(params.get("group")).toBe("SPORTS");
    expect(params.get("days")).toBe("7");
    expect(params.get("start")).not.toBe(null);
  });
});
