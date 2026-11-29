import type { RitePlan } from '@/lib/api/types';

const DIFF_PACKAGE_JSON = [
  '--- a/package.json',
  '+++ b/package.json',
  '@@ -9,7 +9,6 @@',
  '     "material-design-lite": "1.3.0",',
  '-    "querystring": "0.2.1",',
  '     "request-promise": "4.2.6",',
  '',
].join('\n');

const DIFF_LOCK = [
  '--- a/package-lock.json',
  '+++ b/package-lock.json',
  '@@ -1,3 +1,2 @@',
  ' {',
  '-  "name": "haunted-house",',
  ' }',
  '',
].join('\n');

/** A plan of the querystring rite on the demo repository, as the API returns it. */
export const ritePlan: RitePlan = {
  riteId: 'abcdefghijklmnopqrstuvwxyz',
  type: 'reincarnate',
  status: 'PLANNED',
  class: 'native',
  effort: 'S',
  risk: 'low',
  package: 'querystring',
  repo: 'olajaido/haunted-house',
  defaultBranch: 'main',
  alternative: {
    replacement: 'URLSearchParams (built into Node.js and the browser)',
    note: 'The npm package querystring is a copy of the Node.js querystring module.',
  },
  files: [
    {
      path: 'package.json',
      status: 'modified',
      additions: 0,
      deletions: 1,
      diff: DIFF_PACKAGE_JSON,
    },
    { path: 'package-lock.json', status: 'modified', additions: 0, deletions: 1, diff: DIFF_LOCK },
  ],
  lockfile: {
    mode: 'edited',
    note: 'The package entry was removed from the lockfile (it had no dependencies of its own and nothing depends on it).',
  },
  warnings: [],
  searchedFiles: 0,
  prEligible: true,
  prBlockedReason: null,
  planDigest: 'a'.repeat(64),
  pullRequest: null,
};

export const PR_URL = 'https://github.com/olajaido/haunted-house/pull/7';
