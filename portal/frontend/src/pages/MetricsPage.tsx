import { Alert, CircularProgress, Paper, Stack, Typography } from '@mui/material';
import { useQuery } from '@tanstack/react-query';
import { metricsQuery } from '../api';
import { SolvedChart } from './SolvedChart';

// The backend's sheet.metrics and /metrics define each number; the About page should say the
// same once the team confirms the definitions.

const DEFINITIONS = [
  [
    'Total RNA',
    'distinct RNA Sequence and Modification pairs in the collection sheet. A repeat collection of the same pair counts once; each RNA in a pooled collection counts.'
  ],
  ['Unique RNA', 'distinct RNA Sequence values in the collection sheet, whatever the modification.'],
  ['Models', 'collection sheet rows with an RNA Portal Name.']
] as const;

function Tile({
  label,
  value,
  color = 'primary.dark'
}: {
  readonly label: string;
  readonly value: number | null;
  readonly color?: string;
}) {
  return (
    <Paper
      elevation={0}
      sx={{
        px: 3,
        py: 2,
        minWidth: 180,
        textAlign: 'center',
        borderRadius: 3,
        border: 1,
        borderColor: 'divider',
        boxShadow: '0 1px 4px rgba(0, 0, 0, 0.08)'
      }}
    >
      <Typography sx={{ fontWeight: 600 }} variant="body2">
        {label}
      </Typography>
      {/* A dash: the sheet can't give this count yet, which isn't zero. */}
      <Typography color={color} sx={{ fontWeight: 700 }} variant="h3">
        {value ?? '—'}
      </Typography>
    </Paper>
  );
}

export function MetricsPage() {
  const { data, isPending, error } = useQuery(metricsQuery());
  if (isPending) {
    return <CircularProgress aria-label="Loading metrics" />;
  }
  if (error) {
    return <Alert severity="error">Couldn't load the metrics: {error.message}</Alert>;
  }
  const resolved = data.high_res + data.med_res + data.low_res;
  const solved = data.timeline.filter(e => e.solved).length;
  return (
    <Stack spacing={3}>
      <Typography component="h1" variant="h4">
        Metrics
      </Typography>
      <Alert severity="warning">
        This page is under development. It is for preview and prototyping use only; the numbers and their definitions may change.
      </Alert>
      <Stack direction={{ xs: 'column', md: 'row' }} sx={{ gap: 2, alignItems: { md: 'center' } }}>
        <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 2 }}>
          <Tile label="Total RNA" value={data.total_rna} />
          <Tile label="Unique RNA" value={data.unique_rna} />
          <Tile label="Models" value={data.models} />
        </Stack>
        <Stack component="dl" spacing={0.5} sx={{ m: 0, flex: 1, minWidth: 0 }}>
          {DEFINITIONS.map(([term, definition]) => (
            <Typography color="text.secondary" component="div" key={term} variant="body2">
              <Typography component="dt" sx={{ display: 'inline', fontWeight: 600 }} variant="body2">
                {term}:
              </Typography>{' '}
              <Typography component="dd" sx={{ display: 'inline', m: 0 }} variant="body2">
                {definition}
              </Typography>
            </Typography>
          ))}
        </Stack>
      </Stack>
      <Stack spacing={1}>
        <Typography component="h2" variant="h6">
          Resolution
        </Typography>
        <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 2 }}>
          <Tile label="High (< 3.5 Å)" value={data.high_res} color="success.main" />
          <Tile label="Medium (3.5–5.0 Å)" value={data.med_res} color="warning.main" />
          <Tile label="Low (≥ 5.0 Å)" value={data.low_res} color="text.secondary" />
        </Stack>
        <Typography color="text.secondary" variant="body2">
          Masked resolution at FSC 0.143. {resolved} {resolved === 1 ? 'structure' : 'structures'}.
        </Typography>
      </Stack>
      <Stack spacing={1}>
        <Typography component="h2" variant="h6">
          Unique RNAs solved and not solved
        </Typography>
        {data.timeline.length === 0 ? (
          <Typography color="text.secondary">No collection dates yet.</Typography>
        ) : (
          <>
            <Typography color="text.secondary" variant="body2">
              {solved} solved and {data.timeline.length - solved} not solved, of the unique RNAs with a collection date. Solved: a sheet row
              for the RNA has an RNA Portal Name.
            </Typography>
            <SolvedChart entries={data.timeline} />
          </>
        )}
      </Stack>
    </Stack>
  );
}
