'use client';

import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import type { Client } from '@/lib/api/client';
import { getClient } from '@/lib/api/config';

/** The flag names of the weekend specs (backend/core/flags.py). */
export type FlagName =
  | 'rites'
  | 'seal'
  | 'narrate'
  | 'report'
  | 'upload'
  | 'vigil'
  | 'seance'
  | 'necromancy'
  | 'vigil-schedule';

type Flags = Readonly<Partial<Record<FlagName, boolean>>>;

const NONE: Flags = {};
const FeaturesContext = createContext<Flags>(NONE);

/**
 * The feature flags, read once per page load from `GET /v1/features` (weekend-rites WR-FLAG-5). Until the answer arrives,
 * and when the request fails, every flag is off: a hidden feature never flashes into view. Tests pass `flags` to skip
 * the request.
 */
export function FeaturesProvider({
  children,
  flags,
  client,
}: {
  children: ReactNode;
  flags?: Flags;
  client?: Client;
}) {
  const [loaded, setLoaded] = useState<Flags>(NONE);
  useEffect(() => {
    if (flags !== undefined) return;
    const controller = new AbortController();
    (client ?? getClient()).getFeatures(controller.signal).then(
      (features) => {
        if (!controller.signal.aborted) setLoaded(features.flags);
      },
      () => undefined, // fail closed: every flag stays off
    );
    return () => controller.abort();
  }, [flags, client]);
  return <FeaturesContext.Provider value={flags ?? loaded}>{children}</FeaturesContext.Provider>;
}

/** True only when the flag is on. Outside a provider every flag is off. */
export function useFeature(name: FlagName): boolean {
  return useContext(FeaturesContext)[name] === true;
}

/** Renders its children only when the flag is on. */
export function Feature({ name, children }: { name: FlagName; children: ReactNode }) {
  return useFeature(name) ? <>{children}</> : null;
}
