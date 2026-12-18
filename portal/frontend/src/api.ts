import { keepPreviousData, queryOptions } from '@tanstack/react-query';
import { redirectToLogin } from './session';

export type Kind = 'model' | 'map' | 'plot' | 'micrograph' | 'report' | 'log' | 'sequence';
export type Source = 'deposited' | 'predicted' | 'experimental' | 'other';

export type MoleculeSummary = {
  id: string;
  name: string;
  pdb_id: string | null;
  resolution_a: number | null;
  nomask_resolution_a: number | null;
  particle_count: number | null;
  thumbnail_url: string | null;
  // From the molecule's row in the data collection sheet, when it has exactly one.
  movies: number | null;
  microscope: string | null;
  scanned_at: string;
};

// GET /api/molecules: one page of the molecules that match the search.
export type MoleculePage = {
  found: number;
  // Every molecule in the catalog, before the search narrows them.
  total: number;
  molecules: MoleculeSummary[];
  // Matches per value among this search's results.
  facets: { kinds?: Partial<Record<Kind, number>>; microscope?: Record<string, number> };
};

export type SortKey =
  | 'name'
  | 'pdb_id'
  | 'resolution_a'
  | 'nomask_resolution_a'
  | 'particle_count'
  | 'movies'
  | 'microscope'
  | 'scanned_at';

export type MoleculeSearch = {
  q?: string;
  // Every listed kind must be present.
  kind?: Kind[];
  max_resolution?: number;
  max_nomask_resolution?: number;
  min_particles?: number;
  min_movies?: number;
  // Any listed microscope.
  microscope?: string[];
  sort?: SortKey;
  order?: 'asc' | 'desc';
  page?: number;
  per_page?: number;
};

// The kinds the list filters by. Models and maps aren't filters, so a link's kind=model or kind=map
// is dropped rather than narrowing the list with no chip to show it.
const KINDS: readonly Kind[] = ['plot', 'micrograph', 'report', 'log', 'sequence'];
const SORT_KEYS: readonly SortKey[] = [
  'name',
  'pdb_id',
  'resolution_a',
  'nomask_resolution_a',
  'particle_count',
  'movies',
  'microscope',
  'scanned_at'
];
const positive = (v: unknown) => (Number(v) > 0 && Number.isFinite(Number(v)) ? Number(v) : undefined);
const positiveInt = (v: unknown) => (Number.isInteger(positive(v)) ? Number(v) : undefined);

// A search from the page URL, which anyone can edit or share: unknown values are dropped, so
// the API only sees searches it accepts.
export function parseMoleculeSearch(raw: Record<string, unknown>): MoleculeSearch {
  const kind = [raw.kind].flat().filter((k): k is Kind => KINDS.includes(k as Kind));
  // The router parses `?microscope=null` as null and `?microscope=3` as a number.
  const microscope = [raw.microscope]
    .flat()
    .filter((m): m is string | number => (typeof m === 'string' && m !== '') || typeof m === 'number')
    .map(String);
  const perPage = positiveInt(raw.per_page);
  return {
    // The router parses `?q=10` as a number.
    q: raw.q === undefined || raw.q === '' ? undefined : String(raw.q),
    kind: kind.length ? kind : undefined,
    max_resolution: positive(raw.max_resolution),
    max_nomask_resolution: positive(raw.max_nomask_resolution),
    min_particles: positiveInt(raw.min_particles),
    min_movies: positiveInt(raw.min_movies),
    microscope: microscope.length ? microscope : undefined,
    sort: SORT_KEYS.includes(raw.sort as SortKey) ? (raw.sort as SortKey) : undefined,
    order: raw.order === 'asc' || raw.order === 'desc' ? raw.order : undefined,
    page: positiveInt(raw.page),
    per_page: perPage && perPage <= 250 ? perPage : undefined
  };
}

export function moleculesUrl(search: MoleculeSearch) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(search)) {
    for (const v of Array.isArray(value) ? value : [value]) {
      if (v !== undefined && v !== '') {
        params.append(key, String(v));
      }
    }
  }
  const query = params.toString();
  return query ? `/api/molecules?${query}` : '/api/molecules';
}

export type MoleculeFile = {
  id: number;
  name: string;
  path: string;
  kind: Kind;
  source: Source;
  size: number;
  url: string;
};

export type MoleculeDetail = Omit<MoleculeSummary, 'movies' | 'microscope'> & {
  // The data collection sheet's rows for this molecule: {column: value}. Meant to be one; more is a mistake in the sheet.
  collections: Record<string, string>[];
  // From the cryoSPARC log, like the resolutions.
  fsc05_a: number | null;
  nomask_fsc05_a: number | null;
  point_group: string | null;
  files: MoleculeFile[];
};

export class NotFound extends Error {}

async function checkedFetch(url: string): Promise<Response> {
  const response = await fetch(url, { credentials: 'same-origin' });
  if (response.redirected && new URL(response.url).pathname === '/login.html') {
    redirectToLogin();
    throw new Error('signed out');
  }
  if (response.status === 404) {
    throw new NotFound(url);
  }
  if (!response.ok) {
    throw new Error(`${response.status} from ${url}`);
  }
  return response;
}

async function getJson<T>(url: string): Promise<T> {
  return (await (await checkedFetch(url)).json()) as T;
}

export async function getText(url: string): Promise<string> {
  return (await checkedFetch(url)).text();
}

export const moleculesQuery = (search: MoleculeSearch = {}) =>
  queryOptions({
    queryKey: ['molecules', search],
    queryFn: () => getJson<MoleculePage>(moleculesUrl(search)),
    // Keeps the current page on screen while the next one loads, instead of a spinner.
    placeholderData: keepPreviousData
  });

export const moleculeQuery = (id: string) =>
  queryOptions({
    queryKey: ['molecule', id],
    queryFn: () => getJson<MoleculeDetail>(`/api/molecules/${encodeURIComponent(id)}`),
    retry: (failures, error) => !(error instanceof NotFound) && failures < 2
  });

// One unique RNA the team collected (an RNA Sample): solved when a sheet row for it has an RNA
// Portal Name. `date` (ISO) is its first collection with a portal name, else its first collection.
export type TimelineEntry = { label: string; date: string; solved: boolean };
// The backend's /metrics: the names each number counts, so the number is the list's length.
// RNA Samples up to no_go; RNA Portal Names from more_states on.
export type Stage =
  | 'unique_rna'
  | 'prepped'
  | 'failed_prep'
  | 'not_prepped'
  | 'collected'
  | 'not_collected'
  | 'processing'
  | 'no_go'
  | 'more_states'
  | 'structure'
  | 'high_res'
  | 'med_res'
  | 'low_res'
  | 'resolution_pending'
  | 'modeled'
  | 'not_modeled';
export type Metrics = Record<Stage, string[]> & { timeline: TimelineEntry[] };

export const metricsQuery = () => queryOptions({ queryKey: ['metrics'], queryFn: () => getJson<Metrics>('/api/metrics') });
