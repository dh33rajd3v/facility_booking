import type { FacilityGroup, Section, SlotUnit } from "./facility";

/**
 * OPEN: free to request. BOOKED: a section confirmed a booking. REQUESTED: someone asked and it isn't
 * decided yet (it doesn't block you). UNAVAILABLE: the date has passed.
 */
export type CellStatus = "OPEN" | "BOOKED" | "REQUESTED" | "UNAVAILABLE";

export interface CellBooking {
  request_id: number;
  ref_no: string | null;
  purpose: string;
  applicant_name: string;
  request_status: string;
  decision: string;
}

export interface ScheduleCell {
  date: string;
  status: CellStatus;
  mine: boolean;
  requested_count: number;
  bookable: boolean;
  bookings: CellBooking[];
}

export interface ScheduleSlot {
  slot_key: string;
  label: string;
  slot_type: SlotUnit;
  start: string | null;
  end: string | null;
  cells: ScheduleCell[];
}

export interface ScheduleFacility {
  id: number;
  code: string;
  name: string;
  group: FacilityGroup;
  section: Section;
  slots: ScheduleSlot[];
}

export interface Schedule {
  start: string;
  days: string[];
  today: string;
  last_bookable_date: string;
  is_staff: boolean;
  facilities: ScheduleFacility[];
}
