export interface FormattedSlotTime {
  formatted: string;
  zoneName: string;
  timeZone: string;
}

export interface ConvertedAvailabilitySlot {
  mentor: FormattedSlotTime;
  viewer: FormattedSlotTime;
}

export function getViewerTimeZone(profileTimeZone?: string | null): string {
  const trimmed = profileTimeZone?.trim();
  if (trimmed) return trimmed;
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export function formatSlotInTimeZone(
  isoUtc: string,
  timeZone: string,
): FormattedSlotTime {
  const date = new Date(isoUtc);
  if (Number.isNaN(date.getTime())) {
    throw new Error(`Invalid slot timestamp: ${isoUtc}`);
  }

  const formatted = new Intl.DateTimeFormat("en-US", {
    timeZone,
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  }).format(date);

  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    timeZoneName: "short",
  }).formatToParts(date);
  const zoneName =
    parts.find((p) => p.type === "timeZoneName")?.value ?? timeZone;

  return { formatted, zoneName, timeZone };
}

export function convertAvailabilitySlot(
  slotIsoUtc: string,
  mentorTimeZone: string,
  viewerProfileTimeZone?: string | null,
): ConvertedAvailabilitySlot {
  const viewerTz = getViewerTimeZone(viewerProfileTimeZone);
  return {
    mentor: formatSlotInTimeZone(slotIsoUtc, mentorTimeZone),
    viewer: formatSlotInTimeZone(slotIsoUtc, viewerTz),
  };
}
