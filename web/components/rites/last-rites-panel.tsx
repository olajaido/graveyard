'use client';

import { useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import type { Client } from '@/lib/api/client';
import { getClient } from '@/lib/api/config';
import type { Certificate } from '@/lib/api/types';
import { useFeature } from '@/lib/features/features';
import { displayOf } from '@/lib/model/grave';
import { parseDisplayPurl } from '@/lib/model/purl';
import { LastRitesModal } from './last-rites-modal';

/**
 * "Last Rites" on the certificate (DC-1, weekend-rites WR-UI-1). It exists only while the flag `rites` is on and the
 * package is Dead, Ailing or Cursed; with the flag off nothing is drawn, not even a hint.
 */
export function LastRitesPanel({
  certificate,
  scanId,
  client = getClient(),
}: {
  certificate: Certificate;
  scanId: string;
  client?: Client;
}) {
  const enabled = useFeature('rites');
  const [open, setOpen] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  const display = displayOf(certificate);
  const eligible =
    display.base === 'dead' || display.base === 'ailing' || display.overlays[0] === 'cursed';
  if (!enabled || !eligible) return null;
  const name = parseDisplayPurl(certificate.purl).fullName;
  return (
    <section aria-labelledby="last-rites-title" className="flex flex-col gap-3">
      <h2 id="last-rites-title" className="m-0 font-display text-2xl font-semibold">
        Last rites
      </h2>
      <p className="m-0 text-[15px] text-ink-soft">
        Graveyard can prepare the change that lays this package to rest, show you the exact diff,
        and open a draft pull request for a person to review. It never merges anything.
      </p>
      <div>
        <Button ref={opener} onClick={() => setOpen(true)}>
          Prepare the last rites
        </Button>
      </div>
      {open && (
        <LastRitesModal
          client={client}
          scanId={scanId}
          purl={certificate.purl}
          packageName={name}
          onClose={() => {
            setOpen(false);
            opener.current?.focus();
          }}
        />
      )}
    </section>
  );
}
