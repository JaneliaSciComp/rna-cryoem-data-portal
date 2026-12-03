import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { mockFetch, renderApp } from '../test/renderApp';
import { cumulativeByMonth } from './SolvedChart';

afterEach(() => vi.unstubAllGlobals());

test('the header links to the metrics page, which shows the counts', async () => {
  mockFetch({ '/api/metrics': { total_rna: 60, unique_rna: 48, models: 35, high_res: 30, med_res: 7, low_res: 12, timeline: [] } });
  renderApp('/about');
  await userEvent.click(await screen.findByRole('link', { name: 'Metrics' }));
  expect(await screen.findByRole('heading', { name: 'Metrics' })).toBeInTheDocument();
  expect(await screen.findByText('60')).toBeInTheDocument();
  expect(screen.getByText('48')).toBeInTheDocument();
  expect(screen.getByText('35')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'Resolution' })).toBeInTheDocument();
  for (const [label, count] of [['High (< 3.5 Å)', '30'], ['Medium (3.5–5.0 Å)', '7'], ['Low (≥ 5.0 Å)', '12']]) {
    expect(screen.getByText(label).parentElement).toHaveTextContent(count);
  }
  expect(screen.getByText(/49 structures/)).toBeInTheDocument();
  expect(screen.getByText('No collection dates yet.')).toBeInTheDocument();
});

test('counts the sheet cannot give show a dash, not zero', async () => {
  mockFetch({ '/api/metrics': { total_rna: null, unique_rna: null, models: 35, high_res: 0, med_res: 0, low_res: 0, timeline: [] } });
  renderApp('/metrics');
  expect(await screen.findAllByText('—')).toHaveLength(2);
  expect(screen.getAllByText('0')).toHaveLength(3);
});

test('the solved chart section counts solved and not solved RNAs', async () => {
  const timeline = [
    { label: 'INFG cp-oi', date: '2025-09-03', solved: false },
    { label: 'BISPR', date: '2025-09-05', solved: true },
    { label: 'Pli', date: '2025-11-06', solved: true }
  ];
  mockFetch({ '/api/metrics': { total_rna: 3, unique_rna: 3, models: 2, high_res: 0, med_res: 0, low_res: 0, timeline } });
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
