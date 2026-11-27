import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { errorMessage } from "../../api/client";
import { fetchFacilities } from "../../api/facilities";
import { addDays, getSchedule } from "../../api/schedule";
import { ErrorState, LoadingState } from "../../components/States";
import type { Facility, FacilityGroup } from "../../types/facility";
import type { CellStatus, Schedule, ScheduleCell, ScheduleFacility, ScheduleSlot } from "../../types/schedule";
import { GROUP_LABELS, STATUS_LABELS, formatDate, todayInIndia } from "../../utils/format";
import type { RequestStatus } from "../../types/request";
import "../../styles/schedule.css";

const WEEK = 7;
const GROUPS: (FacilityGroup | "")[] = ["", "LHC", "AUDITORIUM", "SPORTS"];

export const CELL_TEXT: Record<CellStatus, string> = {
  OPEN: "Open",
  BOOKED: "Booked",
  REQUESTED: "Requested",
  UNAVAILABLE: "Past",
};
const CELL_HELP: Record<CellStatus, string> = {
  OPEN: "Nobody has asked for this slot. You can request it.",
  BOOKED: "A section has confirmed a booking here, so the slot is taken.",
  REQUESTED: "Someone has asked for this slot and it isn't decided yet. You can still request it; the section decides.",
  UNAVAILABLE: "This date has passed.",
};

interface Selected {
  facility: ScheduleFacility;
  slot: ScheduleSlot;
  cell: ScheduleCell;
}

function shortDay(iso: string) {
  const [y, m, d] = iso.split("-").map(Number);
  const date = new Date(y, m - 1, d);
  return {
    weekday: date.toLocaleDateString("en-IN", { weekday: "short" }),
    day: date.toLocaleDateString("en-IN", { day: "numeric", month: "short" }),
  };
}

/** Week view of every facility and slot: what is open, booked or already requested. */
export function SchedulePage() {
  const [start, setStart] = useState(todayInIndia);
  const [group, setGroup] = useState<FacilityGroup | "">("");
  const [facilityId, setFacilityId] = useState("");
  const [facilities, setFacilities] = useState<Facility[]>([]);
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Selected | null>(null);

  useEffect(() => {
    fetchFacilities()
      .then((data) => setFacilities(data.items))
      .catch(() => setFacilities([])); // the filter just stays short; the schedule still loads
  }, []);

  const load = useCallback(
    (signal?: AbortSignal) => {
      setError(null);
      getSchedule({ start, days: WEEK, group, facilityId }, signal)
        .then((data) => {
          setSchedule(data);
          setSelected(null);
        })
        .catch((err) => {
          if (!signal?.aborted) setError(errorMessage(err));
        });
    },
    [start, group, facilityId],
  );
  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const today = schedule?.today ?? todayInIndia();
  const last = schedule?.last_bookable_date ?? addDays(today, 365);
  const choices = facilities.filter((f) => !group || f.group === group);

  return (
    <section className="page" aria-labelledby="schedule-heading">
      <div className="page__header">
        <div>
          <p className="eyebrow">Schedule</p>
          <h1 id="schedule-heading">Facility schedule</h1>
          <p className="muted">
            See which slots are open, booked or already requested. Choose an open slot to start a request for it.
          </p>
        </div>
      </div>

      <div className="schedule-controls">
        <div className="schedule-nav" role="group" aria-label="Week">
          <button
            type="button"
            className="button button--secondary"
            disabled={start <= today}
            onClick={() => setStart((s) => (addDays(s, -WEEK) < today ? today : addDays(s, -WEEK)))}
          >
            ← Previous week
          </button>
          <button type="button" className="button button--secondary" onClick={() => setStart(today)}>
            Today
          </button>
          <button
            type="button"
            className="button button--secondary"
            disabled={addDays(start, WEEK) > last}
            onClick={() => setStart((s) => addDays(s, WEEK))}
          >
            Next week →
          </button>
          <label className="schedule-jump">
            <span>From</span>
            <input
              type="date"
              value={start}
              min={today}
              max={last}
              onChange={(e) => e.target.value && setStart(e.target.value)}
            />
          </label>
        </div>
        <div className="filters" role="group" aria-label="Facility group">
          {GROUPS.map((g) => (
            <button
              key={g || "all"}
              type="button"
              className={`filter${group === g ? " filter--active" : ""}`}
              aria-pressed={group === g}
              onClick={() => {
                setGroup(g);
                setFacilityId("");
              }}
            >
              {g ? GROUP_LABELS[g] : "All"}
            </button>
          ))}
        </div>
        <label className="schedule-facility">
          <span>Facility</span>
          <select value={facilityId} onChange={(e) => setFacilityId(e.target.value)}>
            <option value="">All facilities</option>
            {choices.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>
        </label>
      </div>

      <ul className="schedule-legend" aria-label="Legend">
        {(Object.keys(CELL_TEXT) as CellStatus[]).map((s) => (
          <li key={s}>
            <span className={`cell-chip cell--${s.toLowerCase()}`} aria-hidden="true" /> {CELL_TEXT[s]}
          </li>
        ))}
        <li>
          <span className="cell-chip cell--open cell--mine" aria-hidden="true" /> Yours
        </li>
      </ul>

      {error && !schedule ? (
        <ErrorState title="Couldn't load the schedule" message={error} onRetry={() => load()} />
      ) : !schedule ? (
        <LoadingState label="Loading schedule…" />
      ) : (
        <>
          {error && (
            <div className="alert alert--error" role="alert">
              {error}
            </div>
          )}
          {selected && <CellDetail selected={selected} isStaff={schedule.is_staff} onClose={() => setSelected(null)} />}
          {schedule.facilities.length === 0 && <p className="muted">No facilities match.</p>}
          {schedule.facilities.map((facility) => (
            <FacilityWeek
              key={facility.id}
              facility={facility}
              days={schedule.days}
              selected={selected}
              onSelect={setSelected}
            />
          ))}
        </>
      )}
    </section>
  );
}

function FacilityWeek({
  facility,
  days,
  selected,
  onSelect,
}: {
  facility: ScheduleFacility;
  days: string[];
  selected: Selected | null;
  onSelect: (s: Selected) => void;
}) {
  return (
    <div className="panel schedule-facility-panel">
      <h2>
        {facility.name} <span className={`tag tag--${facility.group.toLowerCase()}`}>{GROUP_LABELS[facility.group]}</span>
      </h2>
      <div className="table-wrap">
        <table className="schedule-table">
          <caption className="visually-hidden">{facility.name}: slots by day</caption>
          <thead>
            <tr>
              <th scope="col">Slot</th>
              {days.map((d) => {
                const { weekday, day } = shortDay(d);
                return (
                  <th key={d} scope="col">
                    <span className="schedule-weekday">{weekday}</span> {day}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {facility.slots.map((slot) => (
              <tr key={slot.slot_key}>
                <th scope="row">
                  {slot.label}
                  {slot.start && (
                    <span className="desk-sub">
                      {slot.start}–{slot.end}
                    </span>
                  )}
                </th>
                {slot.cells.map((cell) => {
                  const isSelected =
                    selected?.facility.id === facility.id &&
                    selected.slot.slot_key === slot.slot_key &&
                    selected.cell.date === cell.date;
                  return (
                    <td key={cell.date}>
                      <button
                        type="button"
                        className={`cell cell--${cell.status.toLowerCase()}${cell.mine ? " cell--mine" : ""}${
                          isSelected ? " is-selected" : ""
                        }`}
                        aria-pressed={isSelected}
                        aria-label={`${facility.name}, ${slot.label}, ${formatDate(cell.date)}: ${CELL_TEXT[cell.status]}${
                          cell.mine ? ", yours" : ""
                        }`}
                        onClick={() => onSelect({ facility, slot, cell })}
                      >
                        {CELL_TEXT[cell.status]}
                        {cell.mine && <span className="cell__mine">Yours</span>}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function CellDetail({ selected, isStaff, onClose }: { selected: Selected; isStaff: boolean; onClose: () => void }) {
  const { facility, slot, cell } = selected;
  const bookHref = `/requests/new?facility=${facility.id}&date=${cell.date}&slot=${encodeURIComponent(slot.slot_key)}`;
  const others = cell.requested_count - cell.bookings.filter((b) => b.decision === "PENDING").length;

  return (
    <aside className={`panel schedule-detail cell-detail--${cell.status.toLowerCase()}`} aria-labelledby="cell-heading">
      <div className="panel__header">
        <h2 id="cell-heading">
          {facility.name} · {slot.label} · {formatDate(cell.date)}
        </h2>
        <button type="button" className="button button--secondary" onClick={onClose}>
          Close
        </button>
      </div>
      <p>
        <strong>{CELL_TEXT[cell.status]}.</strong> {CELL_HELP[cell.status]}
      </p>
      {cell.requested_count > 0 && cell.status !== "BOOKED" && !isStaff && others > 0 && (
        <p className="muted">
          {others} other {others === 1 ? "request is" : "requests are"} waiting for this slot.
        </p>
      )}
      {cell.bookings.length > 0 && (
        <ul className="line-list">
          {cell.bookings.map((b) => (
            <li key={`${b.request_id}-${b.decision}`}>
              <div>
                <Link to={isStaff ? `/desk/requests/${b.request_id}` : `/requests/${b.request_id}`}>
                  {b.ref_no ?? "Draft"} · {b.purpose}
                </Link>
                <span className="muted">
                  {b.applicant_name} · {STATUS_LABELS[b.request_status as RequestStatus] ?? b.request_status} ·{" "}
                  {b.decision === "CONFIRMED" ? "Confirmed" : "Not decided yet"}
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
      {cell.bookable && (
        <p>
          <Link to={bookHref} className="button">
            Book this slot
          </Link>
        </p>
      )}
    </aside>
  );
}
