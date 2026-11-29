import type { RiteErrorCode } from '@/lib/api/types';

export interface RiteCopy {
  title: string;
  body: string;
  /** A retry of the same call can help. */
  retryable: boolean;
  /** The plan must be made again (the page shows "Refresh the plan"). */
  refresh?: boolean;
}

/**
 * One message for every fixed code a rite can be refused with (weekend-rites WR-UI-7). The type is a `Record` of the
 * enum, so `tsc` fails when the API gains a code without copy.
 */
export const RITE_COPY: Record<RiteErrorCode, RiteCopy> = {
  INVALID_INPUT: {
    title: 'That request was not valid',
    body: 'Close this window and open the last rites again.',
    retryable: false,
  },
  NOT_FOUND: {
    title: 'The rite cannot be found',
    body: 'It may have expired. Prepare the last rites again.',
    retryable: false,
    refresh: true,
  },
  NO_ALTERNATIVE: {
    title: 'No rite for this package yet',
    body: 'Graveyard has no curated replacement for this package, and it never invents one. The evidence above is still yours to act on.',
    retryable: false,
  },
  NOT_DIRECT: {
    title: 'Another package pulls this one in',
    body: 'Only a dependency that the repository lists itself can be changed here. Look at the line of descent to see who requires it.',
    retryable: false,
  },
  APP_NOT_INSTALLED: {
    title: 'The Graveyard Rites app is not installed here',
    body: 'Rites need the app on the repository. Until it is installed, nothing is prepared.',
    retryable: false,
  },
  REF_NOT_DEFAULT: {
    title: 'This scan is not of the default branch',
    body: 'Rites work on the default branch only. Scan the repository without a branch and try again.',
    retryable: false,
  },
  UNSUPPORTED_FORMAT: {
    title: 'A file would have to be reformatted',
    body: 'Graveyard edits a manifest only when it can leave every other byte as it is. One of this repository’s files is in a layout it will not rewrite.',
    retryable: false,
  },
  CALL_SITES_FOUND: {
    title: 'The repository still imports this package',
    body: 'Code rewrites are not available yet, so nothing was prepared. Remove the imports first and scan again.',
    retryable: false,
  },
  RITE_TOO_LARGE: {
    title: 'Too much to examine',
    body: 'The repository has more files than a rite looks through.',
    retryable: false,
  },
  RITE_TIMEOUT: {
    title: 'The rite took too long',
    body: 'Try again in a moment.',
    retryable: true,
  },
  REPO_NOT_ALLOWED: {
    title: 'Pull requests are limited to the demo repository',
    body: 'In the public demo, draft pull requests open only on olajaido/haunted-house. You can download the patch and apply it yourself.',
    retryable: false,
  },
  PR_DISABLED: {
    title: 'The crypt is resting',
    body: 'Opening pull requests is paused. The plan is still here; try again later.',
    retryable: true,
  },
  PLAN_CHANGED: {
    title: 'The plan changed',
    body: 'What you were shown is not what is stored any more.',
    retryable: false,
    refresh: true,
  },
  PLAN_STALE: {
    title: 'The repository moved on',
    body: 'A file changed after the plan was made, so the diff may no longer apply.',
    retryable: false,
    refresh: true,
  },
  BRANCH_CONFLICT: {
    title: 'A branch for this rite already exists',
    body: 'It holds other content, so Graveyard left it alone. Delete it on GitHub and try again.',
    retryable: false,
  },
  RATE_LIMITED: {
    title: 'Too many pull requests lately',
    body: 'Graveyard limits how many it opens each hour. Try again in a little while.',
    retryable: true,
  },
  GITHUB_FAILED: {
    title: 'GitHub did not answer well',
    body: 'Nothing was changed on your repository. Try again in a moment.',
    retryable: true,
  },
  INTERNAL: {
    title: 'The rite failed',
    body: 'Something broke on our side. Nothing was changed on your repository.',
    retryable: true,
  },
};

const NETWORK: RiteCopy = {
  title: 'The crypt did not answer',
  body: 'Check your connection and try again. Nothing was changed on your repository.',
  retryable: true,
};

export function copyForRiteError(error: {
  kind: string;
  code?: string;
  status?: number;
}): RiteCopy {
  if (error.code && error.code in RITE_COPY) return RITE_COPY[error.code as RiteErrorCode];
  if (error.kind === 'problem' && error.status === 503) {
    return {
      ...NETWORK,
      title: 'The crypt is resting',
      body: 'Rites are paused. Try again later.',
    };
  }
  return NETWORK;
}
