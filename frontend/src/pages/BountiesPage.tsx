import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import toast from "react-hot-toast";
import { fetchBounties, claimBounty, submitBounty, Bounty } from "../lib/api";
import { useAuth } from "../features/auth/AuthContext";
import { SectionCard } from "../components/ui/SectionCard";
import { CheckCircle, Target, Loader2, XCircle } from "lucide-react";
import { DataStateWrapper } from "../components/ui/DataStateWrapper";
import { filterBounties } from "../lib/bountyFilters";

export function BountiesPage() {
  const { user } = useAuth();
  const [bounties, setBounties] = useState<Bounty[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [claimingId, setClaimingId] = useState<number | null>(null);
  const [submittingId, setSubmittingId] = useState<number | null>(null);
  const [searchParams, setSearchParams] = useSearchParams();

  const difficultyFilter = searchParams.get("difficulty") || "all";
  const statusFilter = searchParams.get("status") || "all";

  const setFilter = (key: string, value: string) => {
    const newParams = new URLSearchParams(searchParams);
    if (value === "all") newParams.delete(key);
    else newParams.set(key, value);
    setSearchParams(newParams);
  };

  const clearFilters = () => {
    setSearchParams(new URLSearchParams());
  };

  const filteredBounties = filterBounties(bounties, statusFilter, difficultyFilter);

  const loadBounties = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchBounties();
      setBounties(data);
    } catch (err: any) {
      console.error(err);
      setError(
        err?.message ||
          "Failed to load open-source bounties. Please try again.",
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadBounties();
  }, []);

  const handleClaim = async (id: number) => {
    setClaimingId(id);
    try {
      await claimBounty(id);
      toast.success("Bounty claimed successfully!");
      loadBounties();
    } catch (err: any) {
      console.error(err);
      toast.error(err?.message || "Failed to claim bounty");
    } finally {
      setClaimingId(null);
    }
  };

  const handleSubmit = async (id: number) => {
    setSubmittingId(id);
    try {
      const res = await submitBounty(id, "fixed bug in main.js");
      toast.success(`Bounty completed! +${res.xp_earned} XP`);
      loadBounties();
    } catch (err: any) {
      console.error(err);
      toast.error(err?.message || "Failed to submit code");
    } finally {
      setSubmittingId(null);
    }
  };

  const skeletonNode = (
    <div className="grid gap-6 md:grid-cols-2">
      {Array.from({ length: 4 }).map((_, idx) => (
        <div
          key={idx}
          className="p-6 bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2e2924] rounded-2xl animate-pulse flex flex-col gap-4"
        >
          <div className="flex justify-between items-center">
            <div className="h-5 w-16 bg-gray-200 dark:bg-gray-800 rounded"></div>
            <div className="h-5 w-14 bg-gray-200 dark:bg-gray-800 rounded"></div>
          </div>
          <div className="h-6 w-3/4 bg-gray-200 dark:bg-gray-800 rounded"></div>
          <div className="h-4 w-full bg-gray-200 dark:bg-gray-800 rounded"></div>
          <div className="h-4 w-2/3 bg-gray-200 dark:bg-gray-800 rounded"></div>
          <div className="h-10 w-full bg-gray-200 dark:bg-gray-800 rounded mt-4"></div>
        </div>
      ))}
    </div>
  );

  return (
    <div className="container mx-auto px-4 py-8 max-w-5xl">
      <div className="mb-8 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-text dark:text-[#fff8ef]">
            Help Wanted Bounties
          </h1>
          <p className="mt-2 text-muted dark:text-[#d7cec0]">
            Claim open-source issues, fix them in the sandbox, and earn XP and
            badges!
          </p>
        </div>
        <div className="flex gap-2">
          <select 
            aria-label="Filter by difficulty"
            value={difficultyFilter} 
            onChange={(e) => setFilter("difficulty", e.target.value)}
            className="px-3 py-2 rounded-lg border-2 border-black bg-white dark:bg-[#151411] dark:text-white"
          >
            <option value="all">All Difficulties</option>
            <option value="beginner">Beginner</option>
            <option value="intermediate">Intermediate</option>
            <option value="advanced">Advanced</option>
            <option value="expert">Expert</option>
          </select>
          <select 
            aria-label="Filter by status"
            value={statusFilter} 
            onChange={(e) => setFilter("status", e.target.value)}
            className="px-3 py-2 rounded-lg border-2 border-black bg-white dark:bg-[#151411] dark:text-white"
          >
            <option value="all">All Statuses</option>
            <option value="open">Open</option>
            <option value="claimed">Claimed</option>
            <option value="completed">Completed</option>
          </select>
        </div>
      </div>

      <DataStateWrapper
        loading={loading}
        error={error}
        empty={bounties.length === 0}
        onRetry={loadBounties}
        skeleton={skeletonNode}
        emptyTitle="No Bounties Available"
        emptyDescription="There are currently no active help wanted bounties. Check back soon for new opportunities!"
        emptyIcon={Target}
      >
        {filteredBounties.length === 0 && !loading && !error && bounties.length > 0 ? (
          <div className="flex flex-col items-center justify-center p-8 text-center bg-white dark:bg-[#151411] border-2 border-black/10 dark:border-[#2e2924] rounded-2xl">
            <Target className="w-12 h-12 text-gray-400 mb-4" />
            <h3 className="text-lg font-bold dark:text-white">No Bounties Found</h3>
            <p className="text-muted dark:text-gray-400 mb-4">No bounties match your current filters.</p>
            <button onClick={clearFilters} className="px-4 py-2 bg-primary text-black font-bold rounded-lg border-2 border-black flex items-center gap-2 hover:-translate-y-0.5 transition-all">
              <XCircle size={18} /> Clear Filters
            </button>
          </div>
        ) : (
          <div className="grid gap-6 md:grid-cols-2">
            {filteredBounties.map((bounty) => (
            <SectionCard key={bounty.id} className="flex flex-col h-full">
              <div className="flex-1">
                <div className="flex items-center justify-between mb-4">
                  <span
                    className={`px-2 py-1 text-xs font-bold uppercase rounded-md ${
                      bounty.status === "Open"
                        ? "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400"
                        : bounty.status === "Claimed"
                          ? "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/30 dark:text-yellow-400"
                          : "bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400"
                    }`}
                  >
                    {bounty.status}
                  </span>
                  <div className="flex items-center gap-1 font-bold text-amber-500">
                    <Target size={16} />
                    {bounty.xp_reward} XP
                  </div>
                </div>
                <h3 className="text-xl font-bold mb-2 dark:text-white">
                  {bounty.title}
                </h3>
                <p className="text-sm text-muted dark:text-gray-400 line-clamp-3">
                  {bounty.description}
                </p>
              </div>

              <div className="mt-6 pt-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
                {bounty.status === "Open" ? (
                  <button
                    onClick={() => handleClaim(bounty.id)}
                    disabled={claimingId === bounty.id}
                    className="w-full px-4 py-2 bg-primary text-black font-bold rounded-lg border-4 border-black shadow-card hover:-translate-y-0.5 active:translate-y-0.5 active:shadow-card-sm transition-all disabled:opacity-60"
                  >
                    {claimingId === bounty.id ? (
                      <Loader2 className="h-4 w-4 animate-spin mr-2 inline" />
                    ) : null}
                    Claim Bounty
                  </button>
                ) : bounty.status === "Claimed" &&
                  bounty.claimed_by === user?.id ? (
                  <div className="flex w-full gap-2">
                    <Link
                      to="/sandbox"
                      className="flex-1 px-4 py-2 text-center bg-white text-black font-bold rounded-lg border-4 border-black shadow-card hover:-translate-y-0.5 active:translate-y-0.5 active:shadow-card-sm transition-all"
                    >
                      Sandbox
                    </Link>
                    <button
                      className="flex-1 px-4 py-2 bg-primary text-black font-bold rounded-lg border-4 border-black shadow-card hover:-translate-y-0.5 active:translate-y-0.5 active:shadow-card-sm transition-all disabled:opacity-60"
                      onClick={() => handleSubmit(bounty.id)}
                      disabled={submittingId === bounty.id}
                    >
                      {submittingId === bounty.id ? (
                        <Loader2 className="h-4 w-4 animate-spin mr-2 inline" />
                      ) : null}
                      Submit Code
                    </button>
                  </div>
                ) : bounty.status === "Claimed" ? (
                  <p className="text-sm text-muted w-full text-center">
                    Claimed by {bounty.claimed_by_username}
                  </p>
                ) : (
                  <div className="flex items-center justify-center w-full gap-2 text-green-500 font-bold">
                    <CheckCircle size={18} />
                    Completed by {bounty.claimed_by_username}
                  </div>
                )}
              </div>
            </SectionCard>
            ))}
          </div>
        )}
      </DataStateWrapper>
    </div>
  );
}
