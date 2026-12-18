import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { Metrics } from '../api';
import { mockFetch, renderApp } from '../test/renderApp';
import { cumulativeByMonth } from './SolvedChart';

afterEach(() => vi.unstubAllGlobals());

const EMPTY: Metrics = {
  unique_rna: [], prepped: [], failed_prep: [], not_prepped: [], collected: [], not_collected: [], processing: [], no_go: [],
  more_states: [], structure: [], high_res: [], med_res: [], low_res: [], resolution_pending: [],
  modeled: [], not_modeled: [], timeline: []
};

test('the header links to the metrics page, which shows each count and the names behind it', async () => {
  mockFetch({
    '/api/metrics': { ...EMPTY, unique_rna: ['Ba23', 'Mol110', 'Myc'], failed_prep: ['Mol8'], not_prepped: ['Mol110'], more_states: ['Ba23_postcat'] }
  });
  renderApp('/about');
  await userEvent.click(await screen.findByRole('link', { name: 'Metrics' }));
  expect(await screen.findByRole('heading', { name: 'Metrics' })).toBeInTheDocument();
  const unique = await screen.findByRole('button', { name: /^Unique RNA\s*3/ });
  expect(screen.getByRole('button', { name: /^Failed Prep\s*1/ })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /^Not Prepped\s*1/ })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /^No Go\s*0/ })).toBeInTheDocument();
  await userEvent.click(unique);
  expect(screen.getAllByRole('listitem').map(li => li.textContent)).toEqual(['Ba23', 'Mol110', 'Myc']);
  expect(screen.getByText('No collection dates yet.')).toBeInTheDocument();
});

test('the solved chart section counts solved and not solved RNAs', async () => {
  const timeline = [
    { label: 'INFG cp-oi', date: '2025-09-03', solved: false },
    { label: 'BISPR', date: '2025-09-05', solved: true },
    { label: 'Pli', date: '2025-11-06', solved: true }
  ];
  mockFetch({ '/api/metrics': { ...EMPTY, timeline } });
  renderApp('/metrics');
  expect(await screen.findByRole('heading', { name: 'Unique RNAs solved and not solved' })).toBeInTheDocument();
  expect(screen.getByText(/2 solved and 1 not solved/)).toBeInTheDocument();
});

test('cumulative counts run through every month, including one with no collection', () => {
  expect(
    cumulativeByMonth([
      { label: 'a', date: '2025-12-03', solved: false },
      { label: 'b', date: '2025-12-09', solved: true },
      { label: 'c', date: '2026-02-12', solved: true }
    ])
  ).toEqual({ months: ['2025-12', '2026-01', '2026-02'], solved: [1, 1, 2], unsolved: [1, 1, 1] });
  expect(cumulativeByMonth([])).toEqual({ months: [], solved: [], unsolved: [] });
});
