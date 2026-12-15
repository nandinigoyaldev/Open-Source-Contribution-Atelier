import React from "react";
import { Users } from "lucide-react";

export interface StudyGroupCardGroup {
  id: number | string;
  name: string;
  description?: string;
  icon_emoji?: string;
  /** Member count from the API (`member_count`), not the avatar list length. */
  member_count: number;
  /** Capacity limit from the API (`max_members`). */
  max_members: number;
  is_member?: boolean;
}

interface StudyGroupCardProps {
  group: StudyGroupCardGroup;
  onJoin?: (group: StudyGroupCardGroup) => void;
}

/** A group counts as almost full once 90% of its seats are taken. */
export const ALMOST_FULL_RATIO = 0.9;

export function getCapacityState(memberCount: number, maxMembers: number) {
  const limit = Math.max(maxMembers, 0);
  const joined = Math.max(memberCount, 0);
  const isFull = limit > 0 && joined >= limit;
  const ratio = limit > 0 ? Math.min(joined / limit, 1) : 0;
  const isAlmostFull = !isFull && limit > 0 && ratio >= ALMOST_FULL_RATIO;
  return { joined, limit, ratio, isFull, isAlmostFull };
}

export function StudyGroupCard({ group, onJoin }: StudyGroupCardProps) {
  const { joined, limit, ratio, isFull, isAlmostFull } = getCapacityState(
    group.member_count,
    group.max_members,
  );
  const joinDisabled = isFull || Boolean(group.is_member);
  const joinLabel = group.is_member ? "Joined" : isFull ? "Full" : "Join group";
  const joinTitle = isFull
    ? "This group is full"
    : group.is_member
      ? "You are already a member of this group"
      : undefined;

  return (
    <article className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-700 dark:bg-slate-900">
      <header className="flex items-start gap-3">
        {group.icon_emoji ? (
          <span aria-hidden="true" className="text-2xl leading-none">
            {group.icon_emoji}
          </span>
        ) : null}
        <div className="min-w-0">
          <h3 className="truncate font-semibold text-slate-900 dark:text-slate-100">
            {group.name}
          </h3>
          {group.description ? (
            <p className="mt-1 line-clamp-2 text-sm text-slate-600 dark:text-slate-400">
              {group.description}
            </p>
          ) : null}
        </div>
        {isFull ? (
          <span className="ml-auto shrink-0 rounded-full bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-700 dark:bg-red-500/15 dark:text-red-300">
            Full
          </span>
        ) : isAlmostFull ? (
          <span className="ml-auto shrink-0 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-700 dark:bg-amber-500/15 dark:text-amber-300">
            Almost full
          </span>
        ) : null}
      </header>

      <div>
        <div className="flex items-center gap-1.5 text-sm text-slate-600 dark:text-slate-400">
          <Users aria-hidden="true" className="h-4 w-4" />
          <span>
            {joined} / {limit} members
          </span>
        </div>
        <div
          role="progressbar"
          aria-label={`${group.name} capacity`}
          aria-valuemin={0}
          aria-valuemax={limit}
          aria-valuenow={Math.min(joined, limit)}
          className="mt-2 h-2 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700"
        >
          <div
            data-testid="capacity-fill"
            className={`h-full rounded-full transition-[width] ${
              isFull
                ? "bg-red-500"
                : isAlmostFull
                  ? "bg-amber-500"
                  : "bg-emerald-500"
            }`}
            style={{ width: `${Math.round(ratio * 100)}%` }}
          />
        </div>
      </div>

      <button
        type="button"
        disabled={joinDisabled}
        title={joinTitle}
        onClick={() => onJoin?.(group)}
        className="mt-auto rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-semibold text-white transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-600 dark:disabled:bg-slate-700 dark:disabled:text-slate-400"
      >
        {joinLabel}
      </button>
    </article>
  );
}

export default StudyGroupCard;
