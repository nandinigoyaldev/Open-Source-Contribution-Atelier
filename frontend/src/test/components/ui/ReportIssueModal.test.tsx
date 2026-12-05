import {
  render,
  screen,
  fireEvent,
  waitFor,
  cleanup,
} from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import ReportIssueModal from "../../../components/ui/ReportIssueModal";
import api from "../../../api";
import toast from "react-hot-toast";

// Mock the API
vi.mock("../../../api", () => ({
  default: {
    post: vi.fn(),
  },
}));

// Mock toast
vi.mock("react-hot-toast", () => ({
  default: {
    success: vi.fn(),
    error: vi.fn(),
  },
}));

describe("ReportIssueModal", () => {
  const mockOnClose = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("does not render when open is false", () => {
    render(<ReportIssueModal open={false} onClose={mockOnClose} />);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("renders when open is true", () => {
    render(<ReportIssueModal open={true} onClose={mockOnClose} />);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("Report an Issue")).toBeInTheDocument();
  });

  it("calls onClose when Cancel button is clicked", () => {
    render(<ReportIssueModal open={true} onClose={mockOnClose} />);
    fireEvent.click(screen.getByText("Cancel"));
    expect(mockOnClose).toHaveBeenCalledTimes(1);
  });

  it("shows the Escape hint and closes with Escape or the close button", () => {
    render(<ReportIssueModal open={true} onClose={mockOnClose} />);
    expect(screen.getByTitle("Press Escape to close")).toHaveTextContent("Esc");
    fireEvent.keyDown(document, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "✕" }));
    expect(mockOnClose).toHaveBeenCalledTimes(2);
  });

  it("submits the form with provided data when no duplicates exist", async () => {
    (api.post as any)
      .mockResolvedValueOnce({ data: { has_duplicates: false, matches: [] } })
      .mockResolvedValueOnce({ data: { id: 1 } });

    render(
      <ReportIssueModal
        open={true}
        onClose={mockOnClose}
        urlPath="/test-url"
      />,
    );

    fireEvent.change(
      screen.getByPlaceholderText("Brief summary of the issue"),
      { target: { value: "Test Title" } },
    );
    fireEvent.change(
      screen.getByPlaceholderText("Detailed steps to reproduce the issue..."),
      { target: { value: "Test Description" } },
    );

    // Select Issue Type
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "UI" } });

    fireEvent.click(screen.getByText("Submit Report"));

    await waitFor(() => {
      expect(api.post).toHaveBeenCalledTimes(2);
      expect(api.post).toHaveBeenNthCalledWith(1, "/issues/check-duplicates/", {
        title: "Test Title",
        description: "Test Description",
      });
      const formData = (api.post as any).mock.calls[1][1];
      expect(formData.get("title")).toBe("Test Title");
      expect(formData.get("description")).toBe("Test Description");
      expect(formData.get("issue_type")).toBe("UI");
      expect(formData.get("url_path")).toBe("/test-url");
    });
  });

  it("shows top three similar issues with links and lets reporter confirm before continuing", async () => {
    (api.post as any)
      .mockResolvedValueOnce({
        data: {
          has_duplicates: true,
          matches: [
            {
              id: 11,
              title: "Login button broken on Safari",
              status: "Open",
              url: "/issues/11",
              similarity: 0.85,
            },
            {
              id: 12,
              title: "Safari login button does not respond",
              status: "Open",
              url: "/issues/12",
              similarity: 0.72,
            },
            {
              id: 13,
              title: "Mobile Safari login issue",
              status: "Open",
              url: "/issues/13",
              similarity: 0.55,
            },
          ],
        },
      })
      .mockResolvedValueOnce({ data: { id: 99 } });

    render(
      <ReportIssueModal open={true} onClose={mockOnClose} urlPath="/login" />,
    );

    fireEvent.change(
      screen.getByPlaceholderText("Brief summary of the issue"),
      { target: { value: "Login button not working on Safari" } },
    );
    fireEvent.change(
      screen.getByPlaceholderText("Detailed steps to reproduce the issue..."),
      { target: { value: "Clicking login button on Safari fails" } },
    );

    fireEvent.click(screen.getByText("Submit Report"));

    await waitFor(() => {
      expect(screen.getByText("Similar open issues found")).toBeInTheDocument();
    });

    // Issue has NOT been created yet
    expect(api.post).toHaveBeenCalledTimes(1);

    const link11 = screen.getByRole("link", {
      name: /#11: Login button broken on Safari/,
    });
    expect(link11).toHaveAttribute("href", "/issues/11");
    expect(
      screen.getByRole("link", {
        name: /#12: Safari login button does not respond/,
      }),
    ).toHaveAttribute("href", "/issues/12");
    expect(
      screen.getByRole("link", {
        name: /#13: Mobile Safari login issue/,
      }),
    ).toHaveAttribute("href", "/issues/13");

    const continueButton = screen.getByRole("button", {
      name: "Continue & Submit Report",
    });
    expect(continueButton).toBeDisabled();

    // Reporter acknowledges the suggestions
    fireEvent.click(
      screen.getByRole("checkbox", {
        name: /confirm my issue is distinct/i,
      }),
    );
    expect(continueButton).toBeEnabled();

    fireEvent.click(continueButton);

    await waitFor(() => {
      expect(api.post).toHaveBeenCalledTimes(2);
      const formData = (api.post as any).mock.calls[1][1];
      expect(formData.get("confirm_distinct")).toBe("true");
      expect(toast.success).toHaveBeenCalledWith(
        "Issue reported successfully. Thank you!",
      );
    });
  });

  it("resets duplicate suggestions when the reporter edits title or description", async () => {
    (api.post as any)
      .mockResolvedValueOnce({
        data: {
          has_duplicates: true,
          matches: [
            {
              id: 11,
              title: "Login button broken",
              status: "Open",
              url: "/issues/11",
              similarity: 0.85,
            },
          ],
        },
      })
      .mockResolvedValueOnce({ data: { has_duplicates: false, matches: [] } })
      .mockResolvedValueOnce({ data: { id: 100 } });

    render(<ReportIssueModal open={true} onClose={mockOnClose} />);

    const titleInput = screen.getByPlaceholderText(
      "Brief summary of the issue",
    );
    const descInput = screen.getByPlaceholderText(
      "Detailed steps to reproduce the issue...",
    );

    fireEvent.change(titleInput, { target: { value: "Login button broken" } });
    fireEvent.change(descInput, { target: { value: "Clicking fails" } });
    fireEvent.click(screen.getByText("Submit Report"));

    await waitFor(() => {
      expect(screen.getByText("Similar open issues found")).toBeInTheDocument();
    });

    fireEvent.change(titleInput, {
      target: { value: "Signup password meter clips on mobile" },
    });

    expect(
      screen.queryByText("Similar open issues found"),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByText("Submit Report"));

    await waitFor(() => {
      expect(api.post).toHaveBeenCalledTimes(3);
      expect(toast.success).toHaveBeenCalledWith(
        "Issue reported successfully. Thank you!",
      );
    });
  });

  it("shows an error message if the submission fails", async () => {
    (api.post as any)
      .mockResolvedValueOnce({ data: { has_duplicates: false, matches: [] } })
      .mockRejectedValueOnce(new Error("Network Error"));
    render(<ReportIssueModal open={true} onClose={mockOnClose} />);

    fireEvent.change(
      screen.getByPlaceholderText("Brief summary of the issue"),
      { target: { value: "Test Title" } },
    );
    fireEvent.change(
      screen.getByPlaceholderText("Detailed steps to reproduce the issue..."),
      { target: { value: "Test Description" } },
    );

    fireEvent.click(screen.getByText("Submit Report"));

    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith(
        "Failed to submit issue. Please try again.",
      );
    });
  });

  it("prevents submission if required fields are missing", async () => {
    render(<ReportIssueModal open={true} onClose={mockOnClose} />);

    fireEvent.click(screen.getByText("Submit Report"));

    await waitFor(() => {
      expect(api.post).not.toHaveBeenCalled();
    });
  });
});
