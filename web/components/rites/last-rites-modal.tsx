'use client';

import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { ApiError, type Client } from '@/lib/api/client';
import type { RitePlan, RitePullRequest } from '@/lib/api/types';
import { copyForRiteError, type RiteCopy } from '@/lib/model/rites-copy';
import { DiffView, patchText } from './diff-view';

type View =
  | { step: 'planning' }
  | { step: 'preview'; plan: RitePlan }
  | { step: 'opening'; plan: RitePlan }
  | { step: 'opened'; plan: RitePlan; pr: RitePullRequest }
  | { step: 'error'; copy: RiteCopy; plan: RitePlan | null };

const errorShape = (error: unknown) =>
  error instanceof ApiError
    ? { kind: error.kind, code: error.code, status: error.status }
    : { kind: 'network' };

/** Download a text as a file, in the browser only. The patch never leaves the page. */
function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/x-patch' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/**
 * The Last Rites modal (weekend-rites WR-UI-2 to WR-UI-8): plan, preview the diff, confirm, open a draft pull request.
 * One rite at the MVP (Reincarnate). It is a native `<dialog>` opened with `showModal`, so the browser traps focus,
 * closes on Esc and keeps the page behind it inert. Nothing is written to GitHub until the user ticks the box and presses
 * the button, and the request carries the digest of the plan they looked at (WR-PR-6).
 */
export function LastRitesModal({
  client,
  scanId,
  purl,
  packageName,
  onClose,
}: {
  client: Client;
  scanId: string;
  purl: string;
  packageName: string;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [view, setView] = useState<View>({ step: 'planning' });
  const [understood, setUnderstood] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const titleId = useId();

  useEffect(() => {
    const node = dialog.current;
    if (node && !node.open) {
      if (typeof node.showModal === 'function') node.showModal();
      else node.setAttribute('open', '');
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    client.planRite(scanId, purl, controller.signal).then(
      (plan) => {
        if (controller.signal.aborted) return;
        setUnderstood(false);
        setView({ step: 'preview', plan });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        setView({ step: 'error', copy: copyForRiteError(errorShape(error)), plan: null });
      },
    );
    return () => controller.abort();
  }, [client, scanId, purl, attempt]);

  // A new step is announced by moving focus to the heading.
  useEffect(() => {
    heading.current?.focus();
  }, [view.step]);

  const close = useCallback(() => {
    const node = dialog.current;
    if (node && typeof node.close === 'function')
      node.close(); // fires `close`, which calls onClose
    else {
      node?.removeAttribute('open');
      onClose();
    }
  }, [onClose]);

  const refresh = useCallback(() => {
    setView({ step: 'planning' });
    setAttempt((n) => n + 1);
  }, []);

  const open = useCallback(
    async (plan: RitePlan) => {
      setView({ step: 'opening', plan });
      try {
        const result = await client.openRitePullRequest(scanId, plan.riteId, plan.planDigest);
        setView({ step: 'opened', plan, pr: result.pullRequest });
      } catch (error) {
        setView({ step: 'error', copy: copyForRiteError(errorShape(error)), plan });
      }
    },
    [client, scanId],
  );

  const plan = 'plan' in view ? view.plan : null;
  return (
    <dialog
      ref={dialog}
      aria-labelledby={titleId}
      onClose={onClose}
      onCancel={(event) => {
        if (view.step === 'opening') event.preventDefault(); // do not walk away from a call in flight
      }}
      className="m-auto w-[min(920px,calc(100vw-24px))] max-h-[calc(100vh-24px)] overflow-y-auto rounded-md border border-control-line bg-ground p-0 text-bone shadow-[0_30px_80px_rgba(0,0,0,0.6)] backdrop:bg-[rgba(0,0,0,0.7)] [--focus:var(--color-bone)]"
    >
      <div className="flex flex-col gap-5 p-[clamp(18px,4vw,36px)]">
        <h2
          id={titleId}
          ref={heading}
          tabIndex={-1}
          className="m-0 font-display text-3xl font-semibold outline-none"
        >
          {view.step === 'opened' ? 'The pull request is open' : `Last rites for ${packageName}`}
        </h2>

        {view.step === 'planning' && (
          <p role="status" className="m-0 text-bone-muted">
            Reading the repository and preparing the change…
          </p>
        )}

        {view.step === 'opening' && (
          <p role="status" className="m-0 text-bone-muted">
            Opening a draft pull request…
          </p>
        )}

        {view.step === 'error' && (
          <div role="alert" className="flex flex-col gap-3">
            <p className="m-0 font-display text-xl font-semibold">{view.copy.title}</p>
            <p className="m-0 text-bone-muted">{view.copy.body}</p>
            <div className="flex flex-wrap gap-3">
              {view.copy.refresh && <Button onClick={refresh}>Refresh the plan</Button>}
              {view.copy.retryable && view.plan && (
                <Button onClick={() => void open(view.plan!)}>Try again</Button>
              )}
              {view.copy.retryable && !view.plan && <Button onClick={refresh}>Try again</Button>}
            </div>
          </div>
        )}

        {(view.step === 'preview' || view.step === 'opening') && plan && (
          <>
            <PlanSummary plan={plan} />
            <DiffView files={plan.files} />
            {plan.prEligible ? (
              <label className="flex items-start gap-3 text-[15px]">
                <input
                  type="checkbox"
                  checked={understood}
                  disabled={view.step === 'opening'}
                  onChange={(event) => setUnderstood(event.target.checked)}
                  className="mt-1 h-4 w-4"
                />
                <span>
                  I understand this opens a draft pull request on{' '}
                  <span className="font-mono">{plan.repo}</span>. Nothing is merged.
                </span>
              </label>
            ) : (
              <p className="m-0 text-bone-muted">
                Draft pull requests are limited to the repositories on the demo allow-list, and{' '}
                <span className="font-mono">{plan.repo}</span> is not on it. You can download the
                patch and apply it yourself.
              </p>
            )}
          </>
        )}

        {view.step === 'opened' && (
          <div className="flex flex-col gap-3">
            <p className="m-0">
              Draft pull request <span className="font-mono">#{view.pr.number}</span> on{' '}
              <span className="font-mono">{view.plan.repo}</span>. It stays a draft until a person
              reviews and merges it.
            </p>
            <p className="m-0">
              <a
                href={view.pr.url}
                rel="noopener noreferrer"
                target="_blank"
                className="text-bone underline underline-offset-2"
              >
                Open the pull request on GitHub
                <span className="sr-only"> (opens in a new tab)</span>
              </a>
            </p>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-hairline pt-4">
          <div className="flex flex-wrap gap-3">
            {view.step === 'preview' && plan?.prEligible && (
              <Button disabled={!understood} onClick={() => void open(plan)}>
                Open draft PR
              </Button>
            )}
            {plan && view.step !== 'opened' && (
              <Button
                variant="secondary"
                disabled={view.step === 'opening'}
                onClick={() => download(`graveyard-${plan.package}.patch`, patchText(plan.files))}
              >
                Download patch
              </Button>
            )}
          </div>
          <Button variant="secondary" disabled={view.step === 'opening'} onClick={close}>
            Close
          </Button>
        </div>
      </div>
    </dialog>
  );
}

function PlanSummary({ plan }: { plan: RitePlan }) {
  return (
    <dl className="m-0 grid grid-cols-1 gap-x-8 gap-y-3 text-[15px] sm:grid-cols-2">
      <div>
        <dt className="text-xs uppercase tracking-[0.14em] text-bone-quiet">Rite</dt>
        <dd className="m-0">
          Reincarnate · {plan.class === 'native' ? 'a built-in replaces it' : 'not needed any more'}
        </dd>
      </div>
      <div>
        <dt className="text-xs uppercase tracking-[0.14em] text-bone-quiet">Effort and risk</dt>
        <dd className="m-0">
          {plan.effort} · {plan.risk}
        </dd>
      </div>
      <div className="sm:col-span-2">
        <dt className="text-xs uppercase tracking-[0.14em] text-bone-quiet">Replacement</dt>
        <dd className="m-0">
          {plan.alternative.replacement}. {plan.alternative.note}
        </dd>
      </div>
      <div>
        <dt className="text-xs uppercase tracking-[0.14em] text-bone-quiet">Repository</dt>
        <dd className="m-0 font-mono">
          {plan.repo} <span className="text-bone-quiet">· branch {plan.defaultBranch}</span>
        </dd>
      </div>
      <div>
        <dt className="text-xs uppercase tracking-[0.14em] text-bone-quiet">Lockfile</dt>
        <dd className="m-0">{plan.lockfile.note || 'None for this file.'}</dd>
      </div>
      <div className="sm:col-span-2">
        <dt className="text-xs uppercase tracking-[0.14em] text-bone-quiet">Checked for imports</dt>
        <dd className="m-0">
          {plan.searchedFiles === 0
            ? 'No source files were found; no import of the package exists in the repository.'
            : `${plan.searchedFiles} source file${plan.searchedFiles === 1 ? '' : 's'} searched; none import the package.`}
        </dd>
      </div>
      {plan.warnings.length > 0 && (
        <div className="sm:col-span-2">
          <dt className="text-xs uppercase tracking-[0.14em] text-bone-quiet">Warnings</dt>
          <dd className="m-0">
            <ul className="m-0 list-disc pl-5">
              {plan.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </dd>
        </div>
      )}
    </dl>
  );
}
