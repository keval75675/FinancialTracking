import type { ChartColors } from "../../theme/useChartColors";

/**
 * Shared Recharts styling from the theme colours, so every chart looks the same:
 *   <CartesianGrid {...gridProps(colors)} />  <XAxis {...axisProps(colors)} dataKey="label" />
 */
export const gridProps = (colors: ChartColors) => ({ vertical: false, strokeDasharray: "4 4", stroke: colors.grid });

export const axisProps = (colors: ChartColors) => ({
	tickLine: false,
	axisLine: false,
	tick: { fill: colors.axis, fontSize: 12 },
	tickMargin: 8,
});

/** legend text in the muted colour */
export const legendProps = (colors: ChartColors) => ({
	iconType: "circle" as const,
	iconSize: 8,
	wrapperStyle: { fontSize: 12, color: colors.text, paddingTop: 8 },
	// keep the order of the series (not alphabetical) and the muted text colour
	itemSorter: () => 0,
	formatter: (value: unknown) => <span style={{ color: colors.text }}>{String(value)}</span>,
});
