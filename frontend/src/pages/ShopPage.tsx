import { useState, useMemo, useEffect, useRef } from "react";
import { Trans, useTranslation } from "react-i18next";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { fetchApi } from "../lib/api";
import toast from "react-hot-toast";
import {
  Coins,
  Gift,
  Loader2,
  CheckCircle2,
  Sparkles,
  ShoppingBag,
  Lock,
  ArrowLeft,
  Zap,
  Palette,
  Award,
  Crown,
  Package,
  ShieldAlert,
  Flame,
  Check,
  X,
} from "lucide-react";
import { Link } from "react-router-dom";
import { CARD_FOCUS_RING } from "../lib/a11yFocus";
import { Skeleton } from "../components/ui/Skeleton";

export interface ShopItemData {
  id: number;
  name: string;
  description: string;
  item_type: string;
  cost: number;
  icon_emoji: string;
  is_limited: boolean;
  already_purchased: boolean;
  rarity?: "COMMON" | "RARE" | "EPIC" | "LEGENDARY" | "MYTHIC";
  benefit?: string;
  min_level?: number;
  unlock_requirement?: string;
}

export interface PurchaseResponse {
  success: boolean;
  item: string;
  xp_spent: number;
  remaining_xp: number;
}

const DEFAULT_SHOP_ITEMS: ShopItemData[] = [
  {
    id: 101,
    name: "item101.name",
    description: "item101.description",
    item_type: "streak_freeze",
    cost: 150,
    icon_emoji: "🔥",
    is_limited: true,
    already_purchased: false,
    rarity: "EPIC",
    benefit: "item101.benefit",
    min_level: 1,
  },
  {
    id: 102,
    name: "item102.name",
    description: "item102.description",
    item_type: "xp_boost",
    cost: 300,
    icon_emoji: "⚡",
    is_limited: false,
    already_purchased: false,
    rarity: "RARE",
    benefit: "item102.benefit",
    min_level: 2,
  },
  {
    id: 103,
    name: "item103.name",
    description: "item103.description",
    item_type: "profile_theme",
    cost: 500,
    icon_emoji: "🎨",
    is_limited: true,
    already_purchased: false,
    rarity: "LEGENDARY",
    benefit: "item103.benefit",
    min_level: 4,
  },
  {
    id: 105,
    name: "item105.name",
    description: "item105.description",
    item_type: "custom_title",
    cost: 250,
    icon_emoji: "👑",
    is_limited: false,
    already_purchased: false,
    rarity: "RARE",
    benefit: "item105.benefit",
    min_level: 3,
  },
  {
    id: 106,
    name: "item106.name",
    description: "item106.description",
    item_type: "perk",
    cost: 400,
    icon_emoji: "🚀",
    is_limited: true,
    already_purchased: false,
    rarity: "EPIC",
    benefit: "item106.benefit",
    min_level: 3,
  },
  {
    id: 107,
    name: "item107.name",
    description: "item107.description",
    item_type: "cosmetic",
    cost: 350,
    icon_emoji: "✨",
    is_limited: false,
    already_purchased: false,
    rarity: "RARE",
    benefit: "item107.benefit",
    min_level: 2,
  },
  {
    id: 108,
    name: "item108.name",
    description: "item108.description",
    item_type: "perk",
    cost: 200,
    icon_emoji: "📦",
    is_limited: false,
    already_purchased: false,
    rarity: "COMMON",
    benefit: "item108.benefit",
    min_level: 1,
  },
];

const RARITY_BADGE_STYLES: Record<string, string> = {
  COMMON: "bg-gray-200 text-gray-900 border-black",
  RARE: "bg-blue-300 text-black border-black",
  EPIC: "bg-purple-300 text-black border-black",
  LEGENDARY: "bg-amber-300 text-black border-black",
  MYTHIC: "bg-pink-400 text-black border-black",
};

const CATEGORIES = [
  { id: "all", label: "shop.category.all" },
  { id: "streak_freeze", label: "shop.category.streak_freeze" },
  { id: "xp_boost", label: "shop.category.xp_boost" },
  { id: "profile_theme", label: "shop.category.profile_theme" },
  { id: "badge_unlock", label: "shop.category.badge_unlock" },
  { id: "custom_title", label: "shop.category.custom_title" },
  { id: "perk", label: "shop.category.perk" },
];

export function ShopPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState<"store" | "vault">("store");
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [purchasingId, setPurchasingId] = useState<number | null>(null);
  const [previewItem, setPreviewItem] = useState<ShopItemData | null>(null);
  // Element that opened the preview, so focus can return to it on close.
  const previewTriggerRef = useRef<HTMLElement | null>(null);
  const previewDialogRef = useRef<HTMLDivElement | null>(null);
  const [equippedItemIds, setEquippedItemIds] = useState<number[]>(() => {
    try {
      const saved = localStorage.getItem("equipped_shop_items");
      return saved ? JSON.parse(saved) : [101];
    } catch {
      return [101];
    }
  });

  // Local Storage Inventory for Demo & Offline support
  const [localInventory, setLocalInventory] = useState<number[]>(() => {
    try {
      const saved = localStorage.getItem("purchased_shop_items");
      return saved ? JSON.parse(saved) : [];
    } catch {
      return [];
    }
  });

  // Fetch shop items from backend with DEFAULT_SHOP_ITEMS fallback
  const { data: apiItems, isLoading } = useQuery<ShopItemData[]>({
    queryKey: ["shopItems"],
    queryFn: async () => {
      try {
        const res = (await fetchApi("/gamification/shop/", {
          suppressErrorToast: true,
        })) as ShopItemData[];
        return Array.isArray(res) && res.length > 0 ? res : DEFAULT_SHOP_ITEMS;
      } catch {
        return DEFAULT_SHOP_ITEMS;
      }
    },
  });

  // Fetch total user XP
  const { data: userXpData } = useQuery<{ total_xp: number }>({
    queryKey: ["myTotalXp"],
    queryFn: async () => {
      try {
        return (await fetchApi("/gamification/my-xp/", {
          suppressErrorToast: true,
        })) as { total_xp: number };
      } catch {
        return { total_xp: 1250 };
      }
    },
  });

  const [availableXp, setAvailableXp] = useState<number>(() => {
    const savedXp = localStorage.getItem("user_custom_xp");
    return savedXp ? parseInt(savedXp, 10) : (userXpData?.total_xp ?? 1250);
  });

  // Sync API XP if available
  const currentXp = userXpData?.total_xp ?? availableXp;
  const currentLevel = Math.max(1, Math.floor(currentXp / 200) + 1);

  const catalogItems = useMemo(() => {
    const items = apiItems || DEFAULT_SHOP_ITEMS;
    return items.map((item) => ({
      ...item,
      ...(items === DEFAULT_SHOP_ITEMS
        ? {
            name: t(`shop.${item.name}`),
            description: t(`shop.${item.description}`),
            benefit: item.benefit ? t(`shop.${item.benefit}`) : undefined,
          }
        : {}),
      already_purchased:
        item.already_purchased || localInventory.includes(item.id),
      rarity: item.rarity || "RARE",
    }));
  }, [apiItems, localInventory, t]);

  const filteredItems = useMemo(() => {
    if (selectedCategory === "all") return catalogItems;
    return catalogItems.filter((i) => i.item_type === selectedCategory);
  }, [catalogItems, selectedCategory]);

  const ownedItems = useMemo(() => {
    return catalogItems.filter((i) => i.already_purchased);
  }, [catalogItems]);

  // Preview modal: shows the item details, balance and post-purchase
  // balance, and acts as the confirmation step before a purchase fires.
  // The purchase is blocked inside the modal when the learner is short
  // on XP or below the item's minimum level.
  const previewShortfall = previewItem
    ? Math.max(0, previewItem.cost - currentXp)
    : 0;
  const previewLevelLocked = Boolean(
    previewItem?.min_level && currentLevel < previewItem.min_level,
  );
  const previewAlreadyOwned = Boolean(previewItem?.already_purchased);
  const previewCanPurchase = Boolean(
    previewItem &&
      !previewAlreadyOwned &&
      previewShortfall === 0 &&
      !previewLevelLocked,
  );

  const openPreview = (item: ShopItemData, trigger?: HTMLElement | null) => {
    previewTriggerRef.current = trigger ?? null;
    setPreviewItem(item);
  };

  const closePreview = () => {
    setPreviewItem(null);
    previewTriggerRef.current?.focus();
    previewTriggerRef.current = null;
  };

  // Move focus into the modal when it opens, keep Tab inside it, and
  // let Escape close it. Focus returns to the opening card on close
  // (see closePreview), so containment is handled here rather than
  // with useFocusTrap, whose automatic restore would fight that.
  useEffect(() => {
    if (!previewItem) return;
    previewDialogRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        closePreview();
        return;
      }
      if (event.key !== "Tab") return;
      const dialog = previewDialogRef.current;
      if (!dialog) return;
      const focusable = Array.from(
        dialog.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      );
      if (focusable.length === 0) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey) {
        if (
          document.activeElement === first ||
          document.activeElement === dialog
        ) {
          event.preventDefault();
          last.focus();
        }
      } else if (
        document.activeElement === last ||
        document.activeElement === dialog
      ) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [previewItem]);

  const purchaseMutation = useMutation({
    mutationFn: async (itemId: number) => {
      try {
        return (await fetchApi("/gamification/shop/purchase/", {
          method: "POST",
          body: JSON.stringify({ item_id: itemId }),
          headers: { "Content-Type": "application/json" },
        })) as PurchaseResponse;
      } catch {
        // Fallback optimistic purchase
        const target = catalogItems.find((i) => i.id === itemId);
        if (!target) throw new Error(t("shop.notFound"));
        if (currentXp < target.cost) {
          throw new Error(
            t("shop.insufficientPurchase", { count: target.cost - currentXp }),
          );
        }
        return {
          success: true,
          item: target.name,
          xp_spent: target.cost,
          remaining_xp: currentXp - target.cost,
        };
      }
    },
    onSuccess: (data, itemId) => {
      const target = catalogItems.find((i) => i.id === itemId);
      const updatedInv = [...localInventory, itemId];
      setLocalInventory(updatedInv);
      localStorage.setItem("purchased_shop_items", JSON.stringify(updatedInv));

      const newXp = currentXp - (target?.cost || 0);
      setAvailableXp(newXp);
      localStorage.setItem("user_custom_xp", newXp.toString());

      queryClient.invalidateQueries({ queryKey: ["shopItems"] });
      queryClient.invalidateQueries({ queryKey: ["myTotalXp"] });
      queryClient.invalidateQueries({ queryKey: ["contributorStats"] });

      toast.success(t("shop.success", { name: data.item || target?.name }));
      closePreview();
    },
    onError: (err: Error) => {
      toast.error(err.message || t("shop.failed"));
    },
    onSettled: () => setPurchasingId(null),
  });

  const executePurchase = () => {
    if (!previewItem || !previewCanPurchase) return;
    setPurchasingId(previewItem.id);
    purchaseMutation.mutate(previewItem.id);
  };

  const toggleEquipItem = (id: number) => {
    let next: number[];
    if (equippedItemIds.includes(id)) {
      next = equippedItemIds.filter((i) => i !== id);
      toast(t("shop.unequippedToast"), { icon: "🎒" });
    } else {
      next = [...equippedItemIds, id];
      toast.success(t("shop.equippedToast"));
    }
    setEquippedItemIds(next);
    localStorage.setItem("equipped_shop_items", JSON.stringify(next));
  };

  return (
    <div className="max-w-5xl mx-auto px-4 pt-28 pb-16 space-y-10 font-sans">
      {/* Back Link */}
      <div>
        <Link
          to="/dashboard"
          className="inline-flex items-center gap-2 rounded-full bg-white dark:bg-[#1f1c18] dark:text-[#f0ebe2] px-4 py-2 text-xs font-black border-2 border-black shadow-card-sm hover:bg-gray-100 transition-colors"
        >
          <ArrowLeft className="w-4 h-4" />
          {t("shop.back")}
        </Link>
      </div>

      {/* Hero Banner */}
      <section className="rounded-[2.5rem] border-4 border-black bg-gradient-to-br from-amber-400 via-orange-500 to-pink-500 p-8 sm:p-10 text-white shadow-card relative overflow-hidden">
        <div className="absolute -right-10 -bottom-10 text-[12rem] opacity-10 select-none pointer-events-none">
          🛍️
        </div>
        <div className="relative z-10 flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div className="space-y-3 max-w-xl">
            <span className="font-black text-xs bg-white/90 text-black px-4 py-2 rounded-full border-2 border-black inline-block shadow-card-sm">
              {t("shop.marketplace")}
            </span>
            <h1 className="text-3xl sm:text-5xl font-black text-white drop-shadow-[2px_2px_0_rgba(0,0,0,0.3)] tracking-tight">
              {t("shop.title")}
            </h1>
            <p className="text-white/90 font-bold text-base sm:text-lg leading-relaxed">
              {t("shop.intro")}
            </p>
          </div>

          {/* XP Balance Widget */}
          <div className="bg-white/95 text-black border-4 border-black rounded-[2rem] p-6 text-center shadow-card shrink-0 space-y-1 min-w-[200px]">
            <div className="flex items-center justify-center gap-2 text-amber-500 font-black text-3xl drop-shadow-[1px_1px_0_rgba(0,0,0,1)]">
              <Coins className="w-8 h-8 fill-amber-400 text-black stroke-[2.5]" />
              {currentXp}
            </div>
            <p className="text-xs font-black uppercase tracking-widest text-gray-600">
              {t("shop.balance", { level: currentLevel })}
            </p>
          </div>
        </div>
      </section>

      {/* Store vs Vault Navigation Tabs */}
      <div className="flex items-center justify-between gap-4 border-b-4 border-black dark:border-[#2e2924] pb-4 flex-wrap">
        <div className="flex items-center gap-3">
          <button
            onClick={() => setActiveTab("store")}
            className={`px-6 py-3 rounded-2xl border-4 border-black font-black text-sm transition-all shadow-card ${
              activeTab === "store"
                ? "bg-amber-300 text-black shadow-card-sm translate-y-0.5"
                : "bg-white text-black dark:bg-[#1f1c18] dark:text-[#f0ebe2] dark:border-[#2e2924] hover:bg-gray-100"
            }`}
          >
            <ShoppingBag className="w-4 h-4 inline mr-2" />
            {t("shop.store")}
          </button>

          <button
            onClick={() => setActiveTab("vault")}
            className={`px-6 py-3 rounded-2xl border-4 border-black font-black text-sm transition-all shadow-card ${
              activeTab === "vault"
                ? "bg-amber-300 text-black shadow-card-sm translate-y-0.5"
                : "bg-white text-black dark:bg-[#1f1c18] dark:text-[#f0ebe2] dark:border-[#2e2924] hover:bg-gray-100"
            }`}
          >
            <Package className="w-4 h-4 inline mr-2" />
            {t("shop.vault", { count: ownedItems.length })}
          </button>
        </div>

        {/* Category Pills (Store Mode) */}
        {activeTab === "store" && (
          <div className="flex items-center gap-1.5 flex-wrap">
            {CATEGORIES.map((cat) => (
              <button
                key={cat.id}
                onClick={() => setSelectedCategory(cat.id)}
                className={`px-3 py-1.5 rounded-full border-2 border-black text-xs font-black transition-all shadow-card-sm ${
                  selectedCategory === cat.id
                    ? "bg-black text-white dark:bg-white dark:text-black"
                    : "bg-white text-black dark:bg-[#1f1c18] dark:text-[#c4bbae] dark:border-[#2e2924] hover:bg-gray-100"
                }`}
              >
                {t(cat.label)}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Main Catalog View */}
      {activeTab === "store" && (
        <section className="space-y-6">
          {isLoading ? (
            <div
              className="grid grid-cols-1 md:grid-cols-2 gap-6"
              data-testid="shop-loading-skeleton"
            >
              {Array.from({ length: 4 }).map((_, i) => (
                <div
                  key={i}
                  className="rounded-[2rem] border-4 border-black bg-white dark:bg-[#1f1c18] dark:border-[#2e2924] p-6 shadow-card space-y-4"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-4">
                      <Skeleton className="w-16 h-16 rounded-2xl shrink-0" />
                      <div className="space-y-2">
                        <Skeleton className="h-4 w-20 rounded-full" />
                        <Skeleton className="h-6 w-40 rounded" />
                      </div>
                    </div>
                    <Skeleton className="h-8 w-20 rounded-full" />
                  </div>
                  <Skeleton className="h-4 w-full rounded" />
                  <Skeleton className="h-4 w-3/4 rounded" />
                  <div className="pt-2 flex items-center justify-between border-t-2 border-dashed border-gray-200 dark:border-[#2e2924]">
                    <Skeleton className="h-4 w-28 rounded" />
                    <Skeleton className="h-10 w-28 rounded-xl" />
                  </div>
                </div>
              ))}
            </div>
          ) : filteredItems.length === 0 ? (
            <div className="rounded-[2rem] border-4 border-black bg-white dark:bg-[#1f1c18] dark:border-[#2e2924] p-12 text-center shadow-card space-y-3">
              <Gift className="w-12 h-12 mx-auto text-gray-400" />
              <h3 className="text-xl font-black dark:text-[#f0ebe2]">
                {t("shop.empty")}
              </h3>
              <p className="text-xs font-bold text-gray-500">
                {t("shop.emptyHint")}
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              {filteredItems.map((item) => {
                const isOwned = item.already_purchased;
                const isLevelLocked = Boolean(
                  item.min_level && currentLevel < item.min_level,
                );
                const isXpLocked = currentXp < item.cost;
                const isLocked = !isOwned && (isLevelLocked || isXpLocked);
                const canAfford = !isOwned && !isLevelLocked && !isXpLocked;
                const rarityStyle = RARITY_BADGE_STYLES[item.rarity || "RARE"];

                const reqParts: string[] = [];
                if (item.unlock_requirement) {
                  reqParts.push(item.unlock_requirement);
                } else if (item.min_level) {
                  reqParts.push(t("shop.level", { level: item.min_level }));
                }
                reqParts.push(t("shop.requires", { cost: item.cost }));
                if (isXpLocked) {
                  const needed = item.cost - currentXp;
                  reqParts.push(t("shop.need", { count: needed }));
                }

                const lockRequirementText = isOwned
                  ? t("shop.owned")
                  : reqParts.join(" • ");

                return (
                  <div
                    key={item.id}
                    data-testid={`shop-item-card-${item.id}`}
                    tabIndex={0}
                    role="button"
                    aria-label={`Preview ${item.name}`}
                    onClick={(event) => openPreview(item, event.currentTarget)}
                    onKeyDown={(event) => {
                      if (event.target !== event.currentTarget) return;
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        openPreview(item, event.currentTarget);
                      }
                    }}
                    className="group relative rounded-[2rem] border-4 border-black bg-white dark:bg-[#1f1c18] dark:border-[#2e2924] p-6 shadow-card hover:-translate-y-1 transition-transform flex flex-col justify-between space-y-4 overflow-visible cursor-pointer"
                    title={isLocked ? lockRequirementText : undefined}
                  >
                    <div className="space-y-3">
                      {/* Header Row */}
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-center gap-4">
                          <div className="relative bg-amber-100 dark:bg-amber-900/30 border-2 border-black p-3.5 rounded-2xl text-4xl shadow-card-sm flex items-center justify-center shrink-0">
                            {item.icon_emoji}
                            {isLocked && (
                              <span
                                className="absolute -top-2 -right-2 bg-amber-400 text-black border-2 border-black rounded-full p-1 shadow-card-sm"
                                title={lockRequirementText}
                              >
                                <Lock className="w-3.5 h-3.5" />
                              </span>
                            )}
                          </div>
                          <div>
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <span
                                className={`text-[10px] font-black uppercase px-2.5 py-0.5 rounded-full border shadow-card-sm ${rarityStyle}`}
                              >
                                {t(`shop.rarity.${item.rarity || "RARE"}`)}
                              </span>
                              {isLocked && (
                                <span
                                  className="text-[10px] font-black uppercase px-2 py-0.5 rounded-full bg-amber-300 text-black border border-black shadow-card-sm flex items-center gap-1"
                                  title={lockRequirementText}
                                >
                                  <Lock className="w-3 h-3" />
                                  {t("shop.locked")}
                                </span>
                              )}
                            </div>
                            <h3 className="text-lg font-black dark:text-[#f0ebe2] mt-1">
                              {item.name}
                            </h3>
                          </div>
                        </div>

                        <div className="bg-amber-300 text-black border-2 border-black px-3.5 py-1.5 rounded-full font-black text-sm flex items-center gap-1.5 shadow-card-sm shrink-0">
                          <Coins className="w-4 h-4 fill-amber-500 stroke-[2]" />
                          {item.cost}
                        </div>
                      </div>

                      <p className="text-xs font-bold text-gray-600 dark:text-[#c4bbae] leading-relaxed">
                        {item.description}
                      </p>

                      <div className="flex items-center gap-2 flex-wrap">
                        {item.benefit && (
                          <div className="inline-flex items-center gap-1.5 px-3 py-1 bg-indigo-50 dark:bg-indigo-950/40 text-indigo-900 dark:text-indigo-200 border-2 border-black rounded-xl text-xs font-extrabold shadow-card-sm">
                            <Sparkles className="w-3.5 h-3.5 text-amber-500 shrink-0" />{" "}
                            {item.benefit}
                          </div>
                        )}

                        {isLocked && (
                          <div
                            className="inline-flex items-center gap-1.5 px-3 py-1 bg-amber-100 dark:bg-amber-950/50 text-amber-900 dark:text-amber-200 border-2 border-black rounded-xl text-xs font-extrabold shadow-card-sm"
                            title={lockRequirementText}
                          >
                            <Lock className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400 shrink-0" />
                            <span>
                              {item.min_level
                                ? t("shop.level", { level: item.min_level })
                                : t("shop.requires", { cost: item.cost })}
                            </span>
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Action Button & Hover Tooltip */}
                    <div className="pt-2 relative group/btn">
                      {isLocked && (
                        <div className="absolute -top-3 left-1/2 -translate-x-1/2 -translate-y-full opacity-0 group-hover/btn:opacity-100 group-hover:opacity-100 transition-all pointer-events-none z-30 w-max max-w-xs">
                          <div className="bg-black text-white dark:bg-amber-300 dark:text-black border-2 border-black font-black text-xs px-3.5 py-2 rounded-xl shadow-card flex items-center gap-1.5">
                            <Lock className="w-3.5 h-3.5 text-amber-400 dark:text-black shrink-0" />
                            <span>{lockRequirementText}</span>
                          </div>
                          <div className="w-2.5 h-2.5 bg-black dark:bg-amber-300 border-r-2 border-b-2 border-black transform rotate-45 mx-auto -mt-1" />
                        </div>
                      )}

                      {isOwned ? (
                        <div className="w-full py-3 bg-green-400 text-black font-black text-xs rounded-2xl border-2 border-black shadow-card-sm flex items-center justify-center gap-2">
                          <CheckCircle2 className="w-4 h-4 text-black" />
                          {t("shop.owned")}
                        </div>
                      ) : (
                        <button
                          onClick={(event) => {
                            event.stopPropagation();
                            // Return focus to the card, not this button:
                            // after a purchase the button is replaced by
                            // the "Unlocked & Owned" indicator, so it
                            // would no longer exist to receive focus.
                            const card =
                              event.currentTarget.closest<HTMLElement>(
                                "[data-testid^='shop-item-card-']",
                              );
                            openPreview(item, card ?? event.currentTarget);
                          }}
                          disabled={!canAfford}
                          title={lockRequirementText}
                          aria-label={
                            lockRequirementText ||
                            t("shop.buyLabel", { name: item.name })
                          }
                          className={`w-full py-3 px-5 font-black text-xs rounded-2xl border-2 border-black transition-colors flex items-center justify-center gap-2 shadow-card-sm ${
                            canAfford
                              ? "bg-black text-white dark:bg-white dark:text-black hover:bg-gray-800 dark:hover:bg-gray-200"
                              : "bg-gray-200 text-gray-500 border-gray-400 cursor-not-allowed"
                          } ${CARD_FOCUS_RING}`}
                        >
                          {isLocked ? (
                            <>
                              <Lock className="w-4 h-4 text-amber-600 dark:text-amber-500" />
                              {isLevelLocked
                                ? t("shop.level", { level: item.min_level })
                                : t("shop.needButton", {
                                    count: item.cost - currentXp,
                                  })}
                            </>
                          ) : (
                            <>
                              <ShoppingBag className="w-4 h-4" />
                              {t("shop.buy")}
                            </>
                          )}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* Vault Inventory View */}
      {activeTab === "vault" && (
        <section className="space-y-6">
          {ownedItems.length === 0 ? (
            <div className="rounded-[2rem] border-4 border-black bg-white dark:bg-[#1f1c18] dark:border-[#2e2924] p-12 text-center shadow-card space-y-3">
              <Package className="w-12 h-12 mx-auto text-gray-400" />
              <h3 className="text-xl font-black dark:text-[#f0ebe2]">
                {t("shop.vaultEmpty")}
              </h3>
              <p className="text-xs font-bold text-gray-500">
                {t("shop.vaultHint")}
              </p>
              <button
                onClick={() => setActiveTab("store")}
                className="mt-3 inline-flex items-center gap-2 px-5 py-2.5 bg-black text-white dark:bg-white dark:text-black font-black text-xs rounded-full border-2 border-black shadow-card-sm"
              >
                {t("shop.browse")}
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              {ownedItems.map((item) => {
                const isEquipped = equippedItemIds.includes(item.id);

                return (
                  <div
                    key={item.id}
                    className="rounded-[2rem] border-4 border-black bg-white dark:bg-[#1f1c18] dark:border-[#2e2924] p-6 shadow-card flex flex-col justify-between space-y-4"
                  >
                    <div className="space-y-3">
                      <div className="flex items-center justify-between gap-3">
                        <div className="flex items-center gap-3">
                          <div className="bg-amber-100 dark:bg-amber-900/30 border-2 border-black p-3.5 rounded-2xl text-3xl shadow-card-sm">
                            {item.icon_emoji}
                          </div>
                          <div>
                            <span className="text-[10px] font-black uppercase px-2.5 py-0.5 rounded-full bg-green-400 text-black border border-black shadow-card-sm">
                              {t("shop.ownedItem")}
                            </span>
                            <h3 className="text-lg font-black dark:text-[#f0ebe2] mt-1">
                              {item.name}
                            </h3>
                          </div>
                        </div>
                        {isEquipped && (
                          <span className="font-black text-xs bg-indigo-500 text-white px-3 py-1 rounded-full border-2 border-black shadow-card-sm">
                            {t("shop.equipped")}
                          </span>
                        )}
                      </div>
                      <p className="text-xs font-bold text-gray-600 dark:text-[#c4bbae]">
                        {item.description}
                      </p>
                    </div>

                    <button
                      onClick={() => toggleEquipItem(item.id)}
                      className={`w-full py-2.5 px-4 font-black text-xs rounded-2xl border-2 border-black transition-colors shadow-card-sm flex items-center justify-center gap-2 ${
                        isEquipped
                          ? "bg-gray-200 text-black hover:bg-gray-300"
                          : "bg-amber-300 text-black hover:bg-amber-400"
                      }`}
                    >
                      {isEquipped ? (
                        <Check className="w-4 h-4" />
                      ) : (
                        <Sparkles className="w-4 h-4" />
                      )}
                      {isEquipped ? t("shop.unequip") : t("shop.equip")}
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* Preview Modal: item details, effect, balance and confirmation */}
      {previewItem && (
        <div
          className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50 flex items-center justify-center p-4"
          onMouseDown={(event) => {
            // Dismiss on mousedown, not click: a text-selection drag
            // that starts inside the panel and ends on the backdrop
            // must not close the preview.
            if (event.target === event.currentTarget) {
              // Stop the default mousedown focus change so the card
              // keeps the focus closePreview restores to it.
              event.preventDefault();
              closePreview();
            }
          }}
        >
          <div
            ref={previewDialogRef}
            tabIndex={-1}
            role="dialog"
            aria-modal="true"
            aria-labelledby="shop-preview-title"
            onMouseDown={(event) => event.stopPropagation()}
            className="rounded-[2.5rem] border-4 border-black bg-white dark:bg-[#1f1c18] dark:border-[#2e2924] p-8 shadow-card max-w-md w-full space-y-6 animate-fadeIn relative"
          >
            <button
              onClick={closePreview}
              aria-label="Close preview"
              className="absolute top-4 right-4 p-2 rounded-full border-2 border-black bg-white dark:bg-[#25211c] dark:text-[#f0ebe2] hover:bg-gray-100 transition-colors"
            >
              <X className="w-4 h-4" />
            </button>

            <div className="text-center space-y-3">
              <div className="w-20 h-20 bg-amber-100 dark:bg-amber-900/30 border-4 border-black rounded-3xl mx-auto flex items-center justify-center text-5xl shadow-card">
                {previewItem.icon_emoji}
              </div>
              <h3
                id="shop-preview-title"
                className="text-2xl font-black dark:text-[#f0ebe2]"
              >
                {t("shop.unlock", { name: previewItem.name })}
              </h3>
              <p className="text-xs font-bold text-gray-600 dark:text-[#c4bbae] leading-relaxed">
                {previewItem.description}
              </p>
              <p className="text-xs font-bold text-gray-600 dark:text-[#c4bbae]">
                <Trans
                  i18nKey="shop.deduct"
                  values={{ cost: previewItem.cost }}
                  components={{
                    amount: (
                      <span className="font-black text-amber-600 dark:text-amber-400" />
                    ),
                  }}
                />
              </p>
              {previewItem.benefit && (
                <div className="inline-flex items-center gap-1.5 px-3 py-1 bg-indigo-50 dark:bg-indigo-950/40 text-indigo-900 dark:text-indigo-200 border-2 border-black rounded-xl text-xs font-extrabold shadow-card-sm">
                  <Sparkles className="w-3.5 h-3.5 text-amber-500 shrink-0" />{" "}
                  Effect: {previewItem.benefit}
                </div>
              )}
            </div>

            <div className="rounded-2xl border-2 border-black bg-amber-50 dark:bg-amber-950/30 p-4 space-y-2 text-xs font-bold">
              <div className="flex items-center justify-between">
                <span className="text-gray-600 dark:text-[#c4bbae]">
                  Current balance
                </span>
                <span className="font-black dark:text-[#f0ebe2]">
                  {currentXp} XP
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-gray-600 dark:text-[#c4bbae]">Cost</span>
                <span className="font-black text-amber-600 dark:text-amber-400">
                  {previewItem.cost} XP
                </span>
              </div>
              <div className="flex items-center justify-between border-t-2 border-dashed border-gray-300 dark:border-[#2e2924] pt-2">
                <span className="text-gray-600 dark:text-[#c4bbae]">
                  Balance after purchase
                </span>
                {previewShortfall > 0 ? (
                  <span className="font-black text-red-600 dark:text-red-400">
                    Need {previewShortfall} more XP
                  </span>
                ) : (
                  <span className="font-black dark:text-[#f0ebe2]">
                    {currentXp - previewItem.cost} XP
                  </span>
                )}
              </div>
              {previewLevelLocked && (
                <p className="text-amber-700 dark:text-amber-300 pt-1">
                  Unlocks at Level {previewItem.min_level} — you are Level{" "}
                  {currentLevel}.
                </p>
              )}
              {previewAlreadyOwned && (
                <p className="text-green-700 dark:text-green-300 pt-1">
                  You already own this item.
                </p>
              )}
            </div>

            <div className="flex gap-3">
              <button
                onClick={closePreview}
                className="flex-1 py-3 px-4 bg-gray-100 dark:bg-[#25211c] text-black dark:text-[#f0ebe2] font-black text-xs rounded-2xl border-2 border-black hover:bg-gray-200 transition-colors"
              >
                {t("shop.cancel")}
              </button>
              <button
                onClick={executePurchase}
                disabled={!previewCanPurchase || purchaseMutation.isPending}
                className="flex-1 py-3 px-4 bg-amber-400 hover:bg-amber-300 text-black font-black text-xs rounded-2xl border-2 border-black transition-colors flex items-center justify-center gap-2 shadow-card-sm disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {purchaseMutation.isPending ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : previewAlreadyOwned ? (
                  <CheckCircle2 className="w-4 h-4" />
                ) : (
                  <Sparkles className="w-4 h-4 fill-black" />
                )}
                {previewAlreadyOwned ? "Already Owned" : "Confirm Unlock"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default ShopPage;
