import type { Meta, StoryObj } from "@storybook/react-vite";
import SkeletonCard from "./SkeletonCard";

const meta = {
  title: "Components/SkeletonCard",
  component: SkeletonCard,
  tags: ["autodocs"],
  args: {
    variant: "stats",
    count: 1,
  },
  argTypes: {
    variant: {
      control: "select",
      options: ["stats", "chart", "badge", "activity"],
      description: "Which loading placeholder layout to render.",
    },
    count: {
      control: { type: "number", min: 1, max: 8, step: 1 },
      description: "How many skeleton cards to render in a grid (above 1).",
    },
    className: {
      control: "text",
      description: "Extra classes applied to each skeleton card.",
    },
  },
} satisfies Meta<typeof SkeletonCard>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Stats: Story = {
  args: { variant: "stats" },
};

export const Chart: Story = {
  args: { variant: "chart" },
};

export const Badge: Story = {
  args: { variant: "badge" },
};

export const Activity: Story = {
  args: { variant: "activity" },
};

export const Multiple: Story = {
  args: { variant: "stats", count: 4 },
};

export const DarkMode: Story = {
  args: { variant: "stats" },
  decorators: [
    (Story) => (
      <div
        className="dark"
        style={{
          background: "#0f172a",
          padding: "24px",
          borderRadius: "8px",
        }}
      >
        <Story />
      </div>
    ),
  ],
};

export const ReducedMotion: Story = {
  args: { variant: "stats" },
  decorators: [
    (Story) => (
      <>
        <style>
          {`
            .skeleton-card-story-no-motion .skeleton-shimmer::after {
              animation: none;
              display: none;
            }
          `}
        </style>
        <div className="skeleton-card-story-no-motion">
          <Story />
        </div>
      </>
    ),
  ],
};
