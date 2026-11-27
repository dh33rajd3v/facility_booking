import type { FacilityGroup } from "../types/facility";
import type { Schedule } from "../types/schedule";
import { apiGet } from "./client";

export interface ScheduleQuery {
  start: string;
  days?: number;
  group?: FacilityGroup | "";
  facilityId?: string;
}

export function getSchedule({ start, days = 7, group, facilityId }: ScheduleQuery, signal?: AbortSignal) {
  const params = new URLSearchParams({ start, days: String(days) });
  if (group) params.set("group", group);
  if (facilityId) params.set("facility_id", facilityId);
  return apiGet<Schedule>(`/schedule?${params.toString()}`, { signal });
}

/** Add whole days to an ISO date (YYYY-MM-DD), without time-zone surprises. */
export function addDays(isoDate: string, days: number): string {
  const d = new Date(`${isoDate}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}
