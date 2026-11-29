import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { CertificatePage } from '@/components/certificate/certificate-page';
import { createClient } from '@/lib/api/client';
import { Feature, FeaturesProvider, useFeature } from '@/lib/features/features';
import { RITE_COPY } from '@/lib/model/rites-copy';
import { expectNoViolations } from '@/lib/test/axe';
import { HAUNTED_SCAN_ID } from '@/mocks/fixtures/haunted-house';
import { PR_URL, ritePlan } from '@/mocks/fixtures/rites';
import { mockApi, server } from '@/mocks/node';
import { http, HttpResponse } from 'msw';
import { DiffView, diffRows, patchText } from './diff-view';

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }));

const client = createClient({ baseUrl: 'https://api.test' });
const PURL = 'pkg:npm/lodash.template@3.6.2'; // Dead and Cursed in the real capture
const open = (purl = PURL) =>
  window.history.replaceState(
    null,
    '',
    `/grave?${new URLSearchParams({ scan: HAUNTED_SCAN_ID, purl }).toString()}`,
  );

beforeEach(() => {
  window.localStorage.clear();
  open();
});

async function certificate(
  flags: Record<string, boolean>,
  options: Parameters<typeof mockApi>[0] = {},
) {
  const api = mockApi({ flags, ...options });
  render(
    <FeaturesProvider flags={flags}>
      <CertificatePage client={client} />
    </FeaturesProvider>,
  );
  await screen.findByRole('heading', { level: 1 });
  return api;
}

const prepare = () => screen.findByRole('button', { name: 'Prepare the last rites' });

describe('the flag', () => {
  it('draws no Last Rites at all while the flag is off', async () => {
    await certificate({ rites: false });
    expect(screen.queryByText('Last rites')).toBeNull();
    expect(screen.queryByRole('button', { name: /last rites/i })).toBeNull();
  });

  it('draws the panel when the flag is on and the package is dead or cursed', async () => {
    await certificate({ rites: true });
    expect(await screen.findByRole('heading', { name: 'Last rites' })).toBeInTheDocument();
    expect(await prepare()).toBeInTheDocument();
  });

  it('draws no panel for a package that is neither dead, ailing nor cursed', async () => {
    const alive = 'pkg:npm/express@4.17.1';
    open(alive);
    await certificate(
      { rites: true },
      {
        graves: { [HAUNTED_SCAN_ID]: [] },
        certificates: {
          [HAUNTED_SCAN_ID]: {
            [alive]: {
              ...(await import('@/mocks/fixtures/haunted-house')).lodashCertificate,
              purl: alive,
              state: 'alive',
              cursed: false,
              wounded: false,
              deadReason: null,
            },
          },
        },
      },
    );
    expect(screen.queryByRole('heading', { name: 'Last rites' })).toBeNull();
  });
});

describe('the features provider', () => {
  function Probe() {
    return (
      <>
        <span>{useFeature('rites') ? 'rites on' : 'rites off'}</span>
        <Feature name="seal">
          <span>seal shown</span>
        </Feature>
      </>
    );
  }

  it('reads the flags once from the API and shows only the ones that are on', async () => {
    const api = mockApi({ flags: { rites: true } });
    render(
      <FeaturesProvider client={client}>
        <Probe />
      </FeaturesProvider>,
    );
    expect(screen.getByText('rites off')).toBeInTheDocument(); // off until the answer arrives
    expect(await screen.findByText('rites on')).toBeInTheDocument();
    expect(screen.queryByText('seal shown')).toBeNull();
    expect(api.calls.filter((c) => c === 'GET /v1/features')).toHaveLength(1);
  });

  it('keeps every flag off when the request fails', async () => {
    server.use(http.get(/\/v1\/features$/, () => HttpResponse.error()));
    render(
      <FeaturesProvider client={client}>
        <Probe />
      </FeaturesProvider>,
    );
    await new Promise((r) => setTimeout(r, 30));
    expect(screen.getByText('rites off')).toBeInTheDocument();
  });

  it('is off outside a provider', () => {
    render(<Probe />);
    expect(screen.getByText('rites off')).toBeInTheDocument();
  });
});

describe('the modal', () => {
  it('plans, previews the diff, waits for the tick, opens a draft pull request and shows its link', async () => {
    const user = userEvent.setup();
    const api = await certificate({ rites: true });
    await user.click(await prepare());
    const dialog = await screen.findByRole('dialog', { name: /Last rites for lodash.template/ });
    expect(await within(dialog).findByText('Replacement')).toBeInTheDocument();
    expect(within(dialog).getByText(/URLSearchParams/)).toBeInTheDocument();
    expect(within(dialog).getByRole('table', { name: /package\.json/ })).toBeInTheDocument();
    expect(
      within(dialog).getByText('querystring', { exact: false, selector: 'td' }),
    ).toBeInTheDocument();
    expect(api.riteBodies[0]).toEqual({ purl: PURL, type: 'reincarnate' });

    const openPr = within(dialog).getByRole('button', { name: 'Open draft PR' });
    expect(openPr).toBeDisabled();
    await user.click(
      within(dialog).getByRole('checkbox', { name: /opens a draft pull request on/ }),
    );
    expect(openPr).toBeEnabled();
    await expectNoViolations(dialog);

    await user.click(openPr);
    const link = await within(dialog).findByRole('link', {
      name: /Open the pull request on GitHub/,
    });
    expect(link).toHaveAttribute('href', PR_URL);
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    expect(within(dialog).getByText(/stays a draft/)).toBeInTheDocument();
    // The request carried the digest the user looked at and an explicit confirmation.
    expect(api.riteBodies[1]).toEqual({ confirm: true, planDigest: ritePlan.planDigest });
    expect(within(dialog).queryByRole('button', { name: 'Open draft PR' })).toBeNull();
  });

  it('returns focus to the button that opened it', async () => {
    const user = userEvent.setup();
    await certificate({ rites: true });
    const button = await prepare();
    await user.click(button);
    const dialog = await screen.findByRole('dialog');
    await within(dialog).findByText('Replacement');
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(button).toHaveFocus();
  });

  it('offers only the patch for a repository that is not on the allow-list', async () => {
    const user = userEvent.setup();
    await certificate(
      { rites: true },
      {
        ritePlan: {
          ...ritePlan,
          repo: 'someone/else',
          prEligible: false,
          prBlockedReason: 'REPO_NOT_ALLOWED',
        },
      },
    );
    await user.click(await prepare());
    const dialog = await screen.findByRole('dialog');
    await within(dialog).findByText('Replacement');
    expect(within(dialog).queryByRole('button', { name: 'Open draft PR' })).toBeNull();
    expect(within(dialog).queryByRole('checkbox')).toBeNull();
    expect(within(dialog).getByText(/not on it/)).toBeInTheDocument();
    const create = vi.fn(() => 'blob:x');
    URL.createObjectURL = create;
    URL.revokeObjectURL = vi.fn();
    await user.click(within(dialog).getByRole('button', { name: 'Download patch' }));
    expect(create).toHaveBeenCalledTimes(1);
  });

  it.each([
    [422, 'CALL_SITES_FOUND'],
    [422, 'APP_NOT_INSTALLED'],
    [422, 'NO_ALTERNATIVE'],
    [503, 'PR_DISABLED'],
  ])(
    'says why when the plan is refused (%s %s) and offers no pull request',
    async (status, code) => {
      const user = userEvent.setup();
      await certificate({ rites: true }, { riteError: { status, code } });
      await user.click(await prepare());
      const alert = await screen.findByRole('alert');
      expect(alert).toHaveTextContent(RITE_COPY[code as keyof typeof RITE_COPY].title);
      expect(screen.queryByRole('button', { name: 'Open draft PR' })).toBeNull();
    },
  );

  it('offers a refresh when the repository moved on, and plans again', async () => {
    const user = userEvent.setup();
    const api = await certificate(
      { rites: true },
      { prError: { status: 409, code: 'PLAN_STALE' } },
    );
    await user.click(await prepare());
    const dialog = await screen.findByRole('dialog');
    await within(dialog).findByText('Replacement');
    await user.click(within(dialog).getByRole('checkbox'));
    await user.click(within(dialog).getByRole('button', { name: 'Open draft PR' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('The repository moved on');
    await user.click(within(dialog).getByRole('button', { name: 'Refresh the plan' }));
    await within(dialog).findByText('Replacement');
    expect(api.calls.filter((c) => c.endsWith('/rites'))).toHaveLength(2);
  });

  it('says to wait when the hourly limit is reached and keeps the plan', async () => {
    const user = userEvent.setup();
    await certificate({ rites: true }, { prError: { status: 429, code: 'RATE_LIMITED' } });
    await user.click(await prepare());
    const dialog = await screen.findByRole('dialog');
    await within(dialog).findByText('Replacement');
    await user.click(within(dialog).getByRole('checkbox'));
    await user.click(within(dialog).getByRole('button', { name: 'Open draft PR' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Too many pull requests');
    expect(within(dialog).getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('shows a network error with a retry', async () => {
    const user = userEvent.setup();
    await certificate({ rites: true });
    server.use(http.post(/\/rites$/, () => HttpResponse.error()));
    await user.click(await prepare());
    expect(await screen.findByRole('alert')).toHaveTextContent('The crypt did not answer');
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });
});

describe('the diff view', () => {
  it('marks every added and removed line with a sign in text and skips the file headers', () => {
    const rows = diffRows(ritePlan.files[0]!.diff);
    expect(rows.map((r) => r.kind)).toEqual(['hunk', 'ctx', 'del', 'ctx']);
    render(<DiffView files={ritePlan.files} />);
    const table = screen.getByRole('table', { name: /package\.json/ });
    const removed = within(table).getByRole('cell', { name: 'removed' });
    expect(removed).toHaveTextContent('−');
    expect(within(table).getByText(/"querystring": "0.2.1",/)).toBeInTheDocument();
    expect(screen.getAllByRole('table')).toHaveLength(2);
  });

  it('joins the file diffs into one patch that git apply reads', () => {
    const patch = patchText(ritePlan.files);
    expect(patch.startsWith('--- a/package.json\n+++ b/package.json\n')).toBe(true);
    expect(patch).toContain('--- a/package-lock.json\n+++ b/package-lock.json\n');
  });

  it('keeps the no-newline note out of the signs', () => {
    expect(
      diffRows('--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n\\ No newline at end of file\n+b\n').map(
        (r) => r.kind,
      ),
    ).toEqual(['hunk', 'del', 'note', 'add']);
  });
});
