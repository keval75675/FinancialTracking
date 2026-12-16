import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartColumnBig } from "lucide-react";
import { AssetAllocation } from "../../../models/financialOverview";
import { getAssetLabel } from "../../../utils/investmentOverview";
import { useChartColors } from "../../../theme";
import { formatMoney } from "../../../lib/format";
import { axisProps, Card, CardHeader, ChartTooltip, EmptyState, gridProps, legendProps } from "../../ui";

interface Props {
	allocation: AssetAllocation[];
}

/** What was put in vs what it is worth today, per asset type (funds, stocks, FDs ...). */
export default function ValueByAssetCard({ allocation }: Props) {
	const colors = useChartColors();
	const data = allocation
		.map((item) => ({
			name: getAssetLabel(item.asset),
			value: Number(item.amount) || 0,
			invested: item.invested_amount === null || item.invested_amount === undefined ? null : Number(item.invested_amount) || 0,
		}))
		.filter((item) => item.value > 0);

	return (
		<Card data-testid='value-by-asset'>
			<CardHeader
				as='h2'
				title='Value vs invested'
				subtitle='By asset type, as of today'
			/>
			{data.length === 0 ? (
				<EmptyState
					compact
					bordered={false}
					icon={ChartColumnBig}
					title='No investments yet'
				/>
			) : (
				<div
					className='h-[300px]'
					aria-hidden
				>
					<ResponsiveContainer
						width='100%'
						height='100%'
					>
						<BarChart
							accessibilityLayer={false}
							data={data}
							margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
						>
							<CartesianGrid {...gridProps(colors)} />
							<XAxis
								dataKey='name'
								{...axisProps(colors)}
								interval={0}
								tick={{ fill: colors.axis, fontSize: 11 }}
							/>
							<YAxis
								width={64}
								tickFormatter={(value: number) => formatMoney(value, { compact: true })}
								{...axisProps(colors)}
							/>
							<Tooltip
								cursor={{ fill: colors.grid, opacity: 0.4 }}
								content={<ChartTooltip />}
							/>
							<Legend {...legendProps(colors)} />
							<Bar
								dataKey='invested'
								name='Invested'
								fill={colors.series[5]}
								radius={[6, 6, 0, 0]}
							/>
							<Bar
								dataKey='value'
								name='Current value'
								fill={colors.primary}
								radius={[6, 6, 0, 0]}
							/>
						</BarChart>
					</ResponsiveContainer>
				</div>
			)}
		</Card>
	);
}
