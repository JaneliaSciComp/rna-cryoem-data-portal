import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import { Accordion, AccordionDetails, AccordionSummary, Alert, CircularProgress, Stack, Typography } from '@mui/material';
import { useQuery } from '@tanstack/react-query';
import { metricsQuery, type Stage } from '../api';
import { SolvedChart } from './SolvedChart';

// The backend's sheet.pipeline and /metrics define each number; the About page should say the
// same once the team confirms the definitions.

// The team's pipeline, in order. Each stage: its key in /metrics, its label, what it counts.
const PIPELINE: readonly (readonly [string, readonly (readonly [Stage, string, string])[]])[] = [
  [
    'Design',
    [
      [
        'unique_rna',
        'Unique RNA',
        'distinct RNA Sample values in the collection sheet, whatever the construct. Each RNA in a comma-separated cell counts.'
      ]
    ]
  ],
  [
    'Prep',
    [
      ['prepped', 'Prepped', 'unique RNAs with a Prepped? of Yes on any row.'],
      ['failed_prep', 'Failed Prep', 'unique RNAs with a Prepped? of Failed on any row, and Yes on none.'],
      ['not_prepped', 'Not Prepped', 'unique RNAs with a blank Prepped? on every row.']
    ]
  ],
  [
    'Collect',
    [
      ['collected', 'Collected', 'prepped RNAs with a Scientist on any row.'],
      ['not_collected', 'Not Collected', 'prepped RNAs with no Scientist.'],
      ['more_states', 'More States', 'RNA Portal Names after the first on a row: the extra structures one dataset gave.']
    ]
  ],
  [
    'Process',
    [
      ['processing', 'Processing', 'collected RNAs with a blank Structure? and no Yes.'],
      ['no_go', 'No Go', 'collected RNAs whose every Structure? is No.'],
      [
        'structure',
        'Structure',
        'RNA Portal Names of collected RNAs with a Structure? of Yes on any row. An RNA with no portal name yet is listed by its sample.'
      ]
    ]
  ],
  [
    'Resolution',
    [
      ['high_res', 'High (< 3.5 Å)', 'structures by masked resolution at FSC 0.143, from the cryoSPARC log in the portal folder.'],
      ['med_res', 'Medium (3.5–5.0 Å)', 'as above.'],
      ['low_res', 'Low (≥ 5.0 Å)', 'as above.'],
      ['resolution_pending', 'Resolution pending', 'structures with no portal folder of that name, or no cryoSPARC log in it.']
    ]
  ],
  [
    'Model',
    [
      ['modeled', 'Modeled', 'structures with a resolution whose portal folder has a model file outside its Predicted folders.'],
      ['not_modeled', 'Not Modeled', 'structures with a resolution and no such model file.']
    ]
  ]
];

export function MetricsPage() {
  const { data, isPending, error } = useQuery(metricsQuery());
  if (isPending) {
    return <CircularProgress aria-label="Loading metrics" />;
  }
  if (error) {
    return <Alert severity="error">Couldn't load the metrics: {error.message}</Alert>;
  }
  const solved = data.timeline.filter(e => e.solved).length;
  return (
    <Stack spacing={3}>
      <Typography component="h1" variant="h4">
        Metrics
      </Typography>
      <Alert severity="warning">
        This page is under development. It is for preview and prototyping use only; the numbers and their definitions may change.
      </Alert>
      <Typography>Counted from the collection sheet. Open a number to see the RNA names it counts.</Typography>
      <Typography>
        <strong>Note:</strong> The sheet has a row for each grid, so several rows can share an RNA Sample value. Those rows count as
        one unique RNA. In a definition, "on any row" means on at least one of a unique RNA's rows, and "on every row" means on all
        of them.
      </Typography>
      {PIPELINE.map(([step, stages]) => (
        <Stack key={step} spacing={1}>
          <Typography component="h2" variant="h6">
            {step}
          </Typography>
          <div>
            {stages.map(([key, label, definition]) => (
              <Accordion disableGutters key={key}>
                <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                  <Typography sx={{ fontWeight: 600, width: 200, flexShrink: 0 }}>{label}</Typography>
                  <Typography color="primary.dark" sx={{ fontWeight: 700, width: 56, flexShrink: 0 }}>
                    {data[key].length}
                  </Typography>
                  <Typography color="text.secondary" variant="body2">
                    {definition}
                  </Typography>
                </AccordionSummary>
                <AccordionDetails>
                  {data[key].length === 0 ? (
                    <Typography variant="body2">None.</Typography>
                  ) : (
                    // Names run down each column, as many columns as fit.
                    <Typography component="ul" sx={{ m: 0, p: 0, listStyle: 'none', columnWidth: '14em', columnGap: 3 }} variant="body2">
                      {data[key].map((name, i) => (
                        // The index: a name the sheet gives two RNAs is listed twice.
                        <li key={i}>{name}</li>
                      ))}
                    </Typography>
                  )}
                </AccordionDetails>
              </Accordion>
            ))}
          </div>
        </Stack>
      ))}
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
