import { convertAvailabilitySlot } from "../../lib/mentorshipTimezone";

interface MentorshipAvailabilitySlotProps {
  slotIsoUtc: string;
  mentorTimeZone: string;
  viewerProfileTimeZone?: string | null;
}

export function MentorshipAvailabilitySlot({
  slotIsoUtc,
  mentorTimeZone,
  viewerProfileTimeZone,
}: MentorshipAvailabilitySlotProps) {
  const { mentor, viewer } = convertAvailabilitySlot(
    slotIsoUtc,
    mentorTimeZone,
    viewerProfileTimeZone,
  );

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-3 text-sm dark:border-gray-800 dark:bg-gray-900">
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold text-gray-900 dark:text-gray-100">
          Your time: {viewer.formatted}{" "}
          <span className="font-mono text-xs text-blue-600 dark:text-blue-400">
            ({viewer.zoneName})
          </span>
        </span>
      </div>
      <div className="mt-1 text-xs text-gray-600 dark:text-gray-400">
        Mentor time: {mentor.formatted}{" "}
        <span className="font-mono">({mentor.zoneName})</span>
      </div>
    </div>
  );
}
