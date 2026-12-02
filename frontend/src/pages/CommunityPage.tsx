import { useQuery } from "@tanstack/react-query";
import { usePageMeta } from "../hooks/usePageMeta";
import { fetchApi } from "../lib/api";
import { ChatContainer } from "../components/chat/ChatContainer";
import { CommunityFeed } from "../components/community/CommunityFeed";
import { SectionCard } from "../components/ui/SectionCard";
import SkeletonStatGrid from "../components/ui/skeletons/SkeletonStatGrid";

export function CommunityPage() {
  usePageMeta(
    "Join the Atelier community: meet contributors, share progress, and collaborate on open source learning.",
  );

  const { data: stats, isLoading, isError } = useQuery({
    queryKey: ["communityStats"],
    queryFn: () =>
      fetchApi("/progress/community-stats/", { suppressErrorToast: true }),
  });

  const displayStats = [
    { label: "Weekly active contributors", value: stats?.active_contributors },
    { label: "Merged learning PRs", value: stats?.merged_prs },
    { label: "Mentor response SLA", value: stats?.response_sla },
    { label: "Open help requests", value: stats?.open_requests },
  ];

  return (
    <div className="space-y-8 pb-12">
      <SectionCard eyebrow="Community" title="Connect and collaborate">
        <p className="max-w-2xl text-sm leading-6 text-muted dark:text-[#c4bbae]">
          Find support, share what you are learning, and help others contribute
          to open source projects.
        </p>
      </SectionCard>

      {isLoading ? (
        <SkeletonStatGrid />
      ) : isError ? (
        <div className="rounded-2xl border-4 border-black bg-white p-4 shadow-card dark:border-[#2e2924] dark:bg-[#1f1c18]">
          <p className="text-sm font-bold text-muted dark:text-[#c4bbae]">
            Community statistics are currently unavailable.
          </p>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {displayStats.map((stat) => (
            <div
              key={stat.label}
              className="rounded-2xl border-4 border-black bg-white p-4 shadow-card dark:border-[#2e2924] dark:bg-[#1f1c18]"
            >
              <p className="text-xs font-black uppercase tracking-wider text-muted dark:text-[#c4bbae]">
                {stat.label}
              </p>
              <p className="mt-2 text-2xl font-black text-text dark:text-[#f0ebe2]">
                {stat.value ?? "Unavailable"}
              </p>
            </div>
          ))}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-2xl border-4 border-black bg-white p-4 shadow-card sm:p-6 dark:border-[#2e2924] dark:bg-[#1f1c18]">
          <h2 className="mb-4 text-2xl font-black text-text dark:text-[#f0ebe2]">
            Community chat
          </h2>
          <ChatContainer />
        </section>
        <CommunityFeed />
      </div>
    </div>
  );
}

export default CommunityPage;
