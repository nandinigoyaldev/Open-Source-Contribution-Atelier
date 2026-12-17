
import React from "react";

export function LeaderboardRowSkeleton() {
  return (
    <div
      className="flex w-full items-center gap-4 border-b border-black/10 px-4 py-4"
      aria-hidden="true"
    >
      {/* Rank placeholder */}
      <div className="h-5 w-8 shrink-0 animate-pulse rounded bg-surface-high" />

      {/* Avatar placeholder */}
      <div className="h-10 w-10 shrink-0 animate-pulse rounded-full bg-surface-high" />

      {/* User details placeholder */}
      <div className="min-w-0 flex-1 space-y-2">
        <div className="h-4 w-32 max-w-full animate-pulse rounded bg-surface-high" />
        <div className="h-3 w-24 max-w-full animate-pulse rounded bg-surface-high" />
      </div>

      {/* Badge placeholder */}
      <div className="h-6 w-16 shrink-0 animate-pulse rounded-full bg-surface-high" />

      {/* Score placeholder */}
      <div className="h-5 w-14 shrink-0 animate-pulse rounded bg-surface-high" />
    </div>
  );
}

/**
 * Renders the ten placeholder rows used while leaderboard data is loading.
 * The page can render this component in its loading branch once leaderboard
 * data is available from a supported backend endpoint.
 */
export function LeaderboardRowsSkeleton() {
  return (
    <div aria-label="Loading leaderboard" aria-busy="true" role="status">
      {Array.from({ length: 10 }, (_, index) => (
        <LeaderboardRowSkeleton key={index} />
      ))}
    </div>
  );
}
