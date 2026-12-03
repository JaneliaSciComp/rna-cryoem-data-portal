import { Box } from '@mui/material';
import { BarChart } from '@mui/x-charts/BarChart';
import { useDrawingArea, useXScale, useYScale } from '@mui/x-charts/hooks';
import type { TimelineEntry } from '../api';

// Two categorical hues that stay apart under color blindness. Not solved isn't a failure, so no red.
const SOLVED = '#257de0';
const UNSOLVED = '#f47230';
const INK = '#191919';
const LABEL_GAP = 12; // px between the centers of neighboring labels
const BOTTOM = 250; // room under the bars for the month names, the date line, and the labels

/** Running totals at the end of each month ('2026-01'), from the first entry's month to the last. */
export function cumulativeByMonth(entries: readonly TimelineEntry[]) {
  const months: string[] = [];
  const solved: number[] = [];
  const unsolved: number[] = [];
  if (entries.length === 0) {
    return { months, solved, unsolved };
  }
  const keys = entries.map(e => e.date.slice(0, 7)).sort();
  const [endYear, endMonth] = keys[keys.length - 1].split('-').map(Number);
  let [year, month] = keys[0].split('-').map(Number);
  while (year < endYear || (year === endYear && month <= endMonth)) {
    const key = `${year}-${String(month).padStart(2, '0')}`;
    months.push(key);
    solved.push(entries.filter(e => e.solved && e.date.slice(0, 7) <= key).length);
    unsolved.push(entries.filter(e => !e.solved && e.date.slice(0, 7) <= key).length);
    month += 1;
    if (month > 12) {
      month = 1;
      year += 1;
    }
  }
  return { months, solved, unsolved };
}

// 'Jan 2026' for a January and for the first month, so every year is named once; else 'Feb'.
function monthLabel(key: string, first: string) {
  const day = new Date(`${key}-01T00:00:00Z`);
  const withYear = key.endsWith('-01') || key === first;
  return day.toLocaleString('en-US', { month: 'short', year: withYear ? 'numeric' : undefined, timeZone: 'UTC' });
}

// Drawn inside the bar chart's SVG, so each dot sits under its month's bar: the stack totals,
// then a date line with one dot per RNA and a leader line to its name.
function Timeline({ entries, totals }: { readonly entries: readonly TimelineEntry[]; readonly totals: Record<string, number> }) {
  const { left, top, width, height } = useDrawingArea();
  const x = useXScale<'band'>();
  const y = useYScale<'linear'>();
  const lineY = top + height + 52;
  const labelY = lineY + 40;

  const dots = entries.map(e => {
    const [yy, mm, dd] = e.date.split('-').map(Number);
    const daysInMonth = new Date(Date.UTC(yy, mm, 0)).getUTCDate();
    return (x(e.date.slice(0, 7)) ?? left) + ((dd - 0.5) / daysInMonth) * x.bandwidth();
  });
  // Spread the names so none overlap, each group of crowded names centered on its dots: a name
  // joins the group before it while the two would touch. Then keep both ends inside the plot.
  const groups: { sum: number; n: number }[] = [];
  const start = (g: { sum: number; n: number }) => g.sum / g.n - ((g.n - 1) * LABEL_GAP) / 2;
  for (const dot of dots) {
    let group = { sum: dot, n: 1 };
    for (let prev = groups.at(-1); prev && start(prev) + prev.n * LABEL_GAP > start(group); prev = groups.at(-1)) {
      group = { sum: prev.sum + group.sum, n: prev.n + group.n };
      groups.pop();
    }
    groups.push(group);
  }
  const labels = groups.flatMap(g => Array.from({ length: g.n }, (_, i) => start(g) + i * LABEL_GAP));
  for (let i = 0, min = left; i < labels.length; i += 1, min += LABEL_GAP) {
    labels[i] = Math.max(labels[i], min);
  }
  for (let i = labels.length - 1, max = left + width; i >= 0; i -= 1, max -= LABEL_GAP) {
    labels[i] = Math.min(labels[i], max);
  }

  return (
    <g fontFamily="inherit">
      {Object.entries(totals).map(([key, total]) => (
        <text fill={INK} fontSize={12} fontWeight={700} key={key} textAnchor="middle" x={(x(key) ?? 0) + x.bandwidth() / 2} y={y(total) - 6}>
          {total}
        </text>
      ))}
      <line stroke={INK} x1={left} x2={left + width} y1={lineY} y2={lineY} />
      {Object.keys(totals).map(key => (
        <line key={key} stroke={INK} x1={x(key)} x2={x(key)} y1={lineY - 6} y2={lineY + 6} />
      ))}
      {entries.map((e, i) => {
        const color = e.solved ? SOLVED : UNSOLVED;
        return (
          <g key={`${e.label} ${e.solved}`}>
            <title>{`${e.label}: ${e.solved ? 'solved' : 'not solved'}, first collected ${e.date}`}</title>
            <line stroke={color} strokeOpacity={0.6} x1={dots[i]} x2={labels[i]} y1={lineY + 5} y2={labelY - 4} />
            {/* Filled is solved, hollow is not: the color isn't the only cue. */}
            <circle cx={dots[i]} cy={lineY} fill={e.solved ? color : '#fff'} r={4} stroke={e.solved ? '#fff' : color} strokeWidth={2} />
            <text dominantBaseline="central" fill={INK} fontSize={10} textAnchor="end" transform={`translate(${labels[i]} ${labelY}) rotate(-90)`}>
              {e.label}
            </text>
          </g>
        );
      })}
    </g>
  );
}

export function SolvedChart({ entries }: { readonly entries: readonly TimelineEntry[] }) {
  const { months, solved, unsolved } = cumulativeByMonth(entries);
  const totals = Object.fromEntries(months.map((m, i) => [m, solved[i] + unsolved[i]]));
  // A count only where the segment is tall enough to hold it.
  const barLabel = (item: { value: number | null }, context: { bar: { height: number } }) =>
    context.bar.height < 18 ? null : String(item.value);
  return (
    // Scrolls sideways on a narrow screen rather than squeezing the names together.
    <Box sx={{ overflowX: 'auto' }}>
      <Box sx={{ minWidth: Math.max(720, entries.length * LABEL_GAP + 100) }}>
        <BarChart
          barLabel={barLabel}
          grid={{ horizontal: true }}
          height={300 + BOTTOM}
          margin={{ top: 60, bottom: BOTTOM, left: 70, right: 20 }}
          series={[
            { data: solved, label: `Solved (${solved[solved.length - 1]})`, stack: 'rna', color: SOLVED },
            { data: unsolved, label: `Not solved (${unsolved[unsolved.length - 1]})`, stack: 'rna', color: UNSOLVED }
          ]}
          skipAnimation
          slotProps={{ legend: { position: { vertical: 'top', horizontal: 'left' } } }}
          sx={{
            '& .MuiBarLabel-root': { fill: '#fff', fontWeight: 700 },
            // Clear of the tick numbers.
            '& .MuiChartsAxis-left .MuiChartsAxis-label': { transform: 'translateX(-14px)' }
          }}
          xAxis={[
            {
              data: months,
              scaleType: 'band' as const,
              disableLine: true,
              disableTicks: true,
              valueFormatter: (key: string) => monthLabel(key, months[0])
            }
          ]}
          yAxis={[{ label: 'Cumulative RNAs' }]}
        >
          <Timeline entries={entries} totals={totals} />
        </BarChart>
      </Box>
    </Box>
  );
}
