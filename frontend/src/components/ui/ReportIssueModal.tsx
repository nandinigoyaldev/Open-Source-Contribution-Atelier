import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useFocusTrap } from "../../hooks/useFocusTrap";
import api from "../../api";
import toast from "react-hot-toast";

export type SimilarIssueMatch = {
  id: number;
  title: string;
  status: string;
  issue_type?: string;
  url: string;
  url_path?: string;
  similarity: number;
};

type Props = {
  open: boolean;
  onClose: () => void;
  urlPath?: string;
};

export default function ReportIssueModal({
  open,
  onClose,
  urlPath = window.location.pathname,
}: Props) {
  const modalRef = useRef<HTMLDivElement>(null);
  useFocusTrap(modalRef, open);

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [issueType, setIssueType] = useState("Bug");
  const [image, setImage] = useState<File | null>(null);
  const [isCheckingDuplicates, setIsCheckingDuplicates] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [similarIssues, setSimilarIssues] = useState<SimilarIssueMatch[]>([]);
  const [hasAcknowledgedDuplicates, setHasAcknowledgedDuplicates] =
    useState(false);

  useEffect(() => {
    if (!open) {
      // Reset form
      setTitle("");
      setDescription("");
      setIssueType("Bug");
      setImage(null);
      setSimilarIssues([]);
      setHasAcknowledgedDuplicates(false);
      setIsCheckingDuplicates(false);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const handleTitleChange = (value: string) => {
    setTitle(value);
    if (similarIssues.length > 0) {
      setSimilarIssues([]);
      setHasAcknowledgedDuplicates(false);
    }
  };

  const handleDescriptionChange = (value: string) => {
    setDescription(value);
    if (similarIssues.length > 0) {
      setSimilarIssues([]);
      setHasAcknowledgedDuplicates(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title || !description) return;

    if (similarIssues.length > 0 && !hasAcknowledgedDuplicates) {
      return;
    }

    if (similarIssues.length === 0) {
      setIsCheckingDuplicates(true);
      try {
        const checkResponse = await api.post("/issues/check-duplicates/", {
          title,
          description,
        });
        const matches: SimilarIssueMatch[] = Array.isArray(
          checkResponse?.data?.matches,
        )
          ? checkResponse.data.matches.slice(0, 3)
          : [];
        if (matches.length > 0) {
          setSimilarIssues(matches);
          setHasAcknowledgedDuplicates(false);
          return;
        }
      } catch {
        // Fall through to normal submission if duplicate pre-check fails
      } finally {
        setIsCheckingDuplicates(false);
      }
    }

    setIsSubmitting(true);
    const formData = new FormData();
    formData.append("title", title);
    formData.append("description", description);
    formData.append("issue_type", issueType);
    formData.append("url_path", urlPath);
    if (hasAcknowledgedDuplicates) {
      formData.append("confirm_distinct", "true");
    }
    if (image) {
      formData.append("image", image);
    }

    try {
      await api.post("/issues/", formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      toast.success("Issue reported successfully. Thank you!");
      setTimeout(() => {
        onClose();
      }, 1000);
    } catch (error: unknown) {
      const maybeConflict = error as {
        response?: {
          status?: number;
          data?: { matches?: SimilarIssueMatch[] };
        };
      };
      if (
        maybeConflict?.response?.status === 409 &&
        Array.isArray(maybeConflict.response.data?.matches) &&
        maybeConflict.response.data.matches.length > 0
      ) {
        setSimilarIssues(maybeConflict.response.data.matches.slice(0, 3));
        setHasAcknowledgedDuplicates(false);
      } else {
        toast.error("Failed to submit issue. Please try again.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  if (!open) return null;

  const isSubmitDisabled =
    isSubmitting ||
    isCheckingDuplicates ||
    (similarIssues.length > 0 && !hasAcknowledgedDuplicates);

  const submitLabel = isCheckingDuplicates
    ? "Checking for duplicates..."
    : isSubmitting
      ? "Submitting..."
      : similarIssues.length > 0
        ? "Continue & Submit Report"
        : "Submit Report";

  return createPortal(
    <>
      <div
        className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
        aria-hidden={!open}
      >
        <div
          ref={modalRef}
          role="dialog"
          aria-modal="true"
          aria-labelledby="report-issue-modal-title"
          className="bg-white p-6 border-4 border-black max-w-lg w-full rounded-2xl shadow-[6px_6px_0px_0px_#000000] flex flex-col max-h-[90vh]"
        >
          <div className="flex justify-between items-center mb-4">
            <h2 id="report-issue-modal-title" className="font-bold text-xl">
              Report an Issue
            </h2>
            <div className="flex shrink-0 items-center gap-2">
              <kbd
                title="Press Escape to close"
                className="rounded border border-gray-300 bg-gray-100 px-1.5 py-0.5 font-mono text-xs text-gray-700 dark:border-gray-600 dark:bg-gray-800 dark:text-gray-200"
              >
                Esc
              </kbd>
              <button
                onClick={onClose}
                className="text-gray-500 hover:text-black"
              >
                ✕
              </button>
            </div>
          </div>

          <form
            onSubmit={handleSubmit}
            className="flex flex-col gap-4 overflow-y-auto pr-2"
          >
            <div>
              <label className="block text-sm font-bold mb-1">Issue Type</label>
              <select
                value={issueType}
                onChange={(e) => setIssueType(e.target.value)}
                className="w-full p-2 border-2 border-black rounded-lg focus:outline-none focus:ring-2 focus:ring-black"
              >
                <option value="Bug">Bug</option>
                <option value="Content">Incorrect Content / Typo</option>
                <option value="UI">UI/UX Issue</option>
                <option value="Sandbox">Coding Sandbox Issue</option>
                <option value="Other">Other</option>
              </select>
            </div>

            <div>
              <label className="block text-sm font-bold mb-1">Title</label>
              <input
                type="text"
                required
                value={title}
                onChange={(e) => handleTitleChange(e.target.value)}
                className="w-full p-2 border-2 border-black rounded-lg focus:outline-none focus:ring-2 focus:ring-black"
                placeholder="Brief summary of the issue"
              />
            </div>

            <div>
              <label className="block text-sm font-bold mb-1">
                Description
              </label>
              <textarea
                required
                value={description}
                onChange={(e) => handleDescriptionChange(e.target.value)}
                className="w-full p-2 border-2 border-black rounded-lg focus:outline-none focus:ring-2 focus:ring-black min-h-[100px] resize-y"
                placeholder="Detailed steps to reproduce the issue..."
              />
            </div>

            <div>
              <label className="block text-sm font-bold mb-1">
                Attach Image (Optional)
              </label>
              <input
                type="file"
                accept="image/*"
                onChange={(e) => {
                  if (e.target.files && e.target.files.length > 0) {
                    setImage(e.target.files[0]);
                  }
                }}
                className="w-full p-2 border-2 border-gray-300 border-dashed rounded-lg focus:outline-none text-sm"
              />
            </div>

            {similarIssues.length > 0 && (
              <div
                role="region"
                aria-live="polite"
                aria-label="Similar open issues"
                className="rounded-xl border-2 border-black bg-[#fff7cc] p-3 text-sm"
              >
                <p className="font-bold text-black">
                  Similar open issues found
                </p>
                <p className="mt-1 text-xs text-gray-800">
                  Review these existing reports before submitting a new issue:
                </p>
                <ul className="mt-2 flex flex-col gap-1.5">
                  {similarIssues.map((issue) => (
                    <li
                      key={issue.id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-black/20 bg-white px-2.5 py-1.5"
                    >
                      <a
                        href={issue.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="font-semibold text-blue-700 underline hover:text-blue-900"
                      >
                        #{issue.id}: {issue.title}
                      </a>
                      <span className="shrink-0 text-xs text-gray-600">
                        {Math.round(issue.similarity * 100)}% match
                      </span>
                    </li>
                  ))}
                </ul>
                <label className="mt-3 flex items-start gap-2 cursor-pointer text-xs font-semibold text-black">
                  <input
                    type="checkbox"
                    checked={hasAcknowledgedDuplicates}
                    onChange={(e) =>
                      setHasAcknowledgedDuplicates(e.target.checked)
                    }
                    className="mt-0.5 h-4 w-4 accent-black"
                  />
                  <span>
                    I have reviewed these suggestions and confirm my issue is
                    distinct.
                  </span>
                </label>
              </div>
            )}

            <div className="flex gap-3 justify-end mt-4">
              <button
                type="button"
                className="px-4 py-2 rounded-lg border-2 border-black text-sm font-bold bg-white hover:bg-gray-100 shadow-[3px_3px_0px_0px_#000] active:shadow-none active:translate-x-[3px] active:translate-y-[3px] transition-all"
                onClick={onClose}
              >
                Cancel
              </button>

              <button
                type="submit"
                disabled={isSubmitDisabled}
                className="px-4 py-2 rounded-lg border-2 border-black text-sm font-black bg-[#b5e8ff] text-black shadow-[3px_3px_0px_0px_#000] active:shadow-none active:translate-x-[3px] active:translate-y-[3px] transition-all disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {submitLabel}
              </button>
            </div>
          </form>
        </div>
      </div>
    </>,
    document.body,
  );
}
