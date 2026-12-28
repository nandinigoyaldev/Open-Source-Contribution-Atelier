import { Component, ErrorInfo, ReactNode } from "react";
import * as Sentry from "@sentry/react";
import { AlertTriangle, RefreshCw } from "lucide-react";
import { useLocation } from "react-router-dom";
import { logger } from "../../lib/logger";

interface RouteErrorBoundaryInnerProps {
  children: ReactNode;
  resetKey: string;
}

interface RouteErrorBoundaryState {
  hasError: boolean;
  error: Error | null;
  supportRef: string | null;
}

function generateSupportReference(sentryEventId?: string): string {
  if (sentryEventId) {
    return sentryEventId;
  }
  const randomPart = Math.random().toString(36).slice(2, 8).toUpperCase();
  return `ERR-${randomPart}`;
}

class RouteErrorBoundaryInner extends Component<
  RouteErrorBoundaryInnerProps,
  RouteErrorBoundaryState
> {
  public state: RouteErrorBoundaryState = {
    hasError: false,
    error: null,
    supportRef: null,
  };

  public static getDerivedStateFromError(error: Error): Partial<RouteErrorBoundaryState> {
    return { hasError: true, error };
  }

  public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    const eventId = Sentry.captureException(error, {
      extra: {
        componentStack: errorInfo.componentStack,
      },
    });

    this.setState({
      supportRef: generateSupportReference(eventId),
    });

    logger.error(error, errorInfo);
  }

  public componentDidUpdate(prevProps: RouteErrorBoundaryInnerProps) {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.setState({
        hasError: false,
        error: null,
        supportRef: null,
      });
    }
  }

  private handleRetry = () => {
    this.setState({
      hasError: false,
      error: null,
      supportRef: null,
    });
  };

  public render() {
    if (this.state.hasError) {
      return (
        <div
          role="alert"
          className="mx-auto my-12 max-w-lg rounded-2xl border border-gray-200 bg-white p-8 text-center shadow-sm dark:border-gray-800 dark:bg-gray-900"
        >
          <div className="mx-auto mb-5 flex h-12 w-12 items-center justify-center rounded-full bg-red-100 text-red-600 dark:bg-red-900/30 dark:text-red-400">
            <AlertTriangle className="h-6 w-6" aria-hidden="true" />
          </div>

          <h2 className="mb-2 text-xl font-semibold text-gray-900 dark:text-gray-100">
            This page ran into an unexpected error
          </h2>
          <p className="mb-6 text-sm text-gray-600 dark:text-gray-400">
            The rest of the application is still available. You can retry loading this page or
            navigate to another section.
          </p>

          {this.state.supportRef && (
            <p className="mb-6 text-xs text-gray-500 dark:text-gray-400">
              Support reference:{" "}
              <code className="rounded bg-gray-100 px-2 py-0.5 font-mono text-gray-800 dark:bg-gray-800 dark:text-gray-200">
                {this.state.supportRef}
              </code>
            </p>
          )}

          <button
            type="button"
            onClick={this.handleRetry}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2 dark:focus:ring-offset-gray-900"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Retry
          </button>
        </div>
      );
    }

    return this.props.children;
  }
}

export function RouteErrorBoundary({ children }: { children: ReactNode }) {
  const location = useLocation();
  const resetKey = `${location.pathname}${location.search}`;

  return (
    <RouteErrorBoundaryInner resetKey={resetKey}>
      {children}
    </RouteErrorBoundaryInner>
  );
}
