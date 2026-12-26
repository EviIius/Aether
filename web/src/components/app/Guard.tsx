import { Component, type ErrorInfo, type ReactNode } from "react";
import { isRouteErrorResponse, Link, useRouteError } from "react-router";
import { RotateCw } from "lucide-react";
import { Button } from "@/components/ui/button";

type Props = {
  /** What it's about: with something else, it tries again. */
  of?: unknown;
  /** What's there instead, when it can't be drawn. */
  fallback: ReactNode;
  children: ReactNode;
};

/** Keeps a fault in one part of the page in that part. The rest stays as it is, with what's
 * typed there. */
export class Guard extends Component<Props, { failed: boolean; of: unknown }> {
  state = { failed: false, of: this.props.of };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  static getDerivedStateFromProps(props: Props, state: { of: unknown }) {
    return Object.is(props.of, state.of)
      ? null
      : { failed: false, of: props.of };
  }

  componentDidCatch(problem: Error, info: ErrorInfo) {
    console.error(problem, info.componentStack);
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

/** A page that can't be drawn: what to do, and what went wrong for whoever looks into it. */
export function PageTrouble() {
  const problem = useRouteError();
  const place =
    "grid min-h-[60dvh] flex-1 place-content-center justify-items-center gap-3 p-6 text-center";
  if (isRouteErrorResponse(problem) && problem.status === 404)
    return (
      <main className={place}>
        <h1 className="text-lg font-medium">There's no page here</h1>
        <p className="max-w-sm text-sm text-fg-2">
          The address may be an old one, or have a slip in it.
        </p>
        <Button asChild className="mt-2">
          <Link to="/">Go to the start</Link>
        </Button>
      </main>
    );
  const said = problem instanceof Error ? problem.message : String(problem);
  return (
    <main role="alert" className={place}>
      <h1 className="text-lg font-medium">This page couldn't be shown</h1>
      <p className="max-w-sm text-sm text-fg-2">
        Nothing of yours is lost. Load it again; if it comes back, this is what
        went wrong:
      </p>
      <p className="max-w-md text-xs break-words text-fg-3">{said}</p>
      <Button className="mt-2" onClick={() => window.location.reload()}>
        <RotateCw aria-hidden /> Load again
      </Button>
    </main>
  );
}
