import { Link } from "react-router-dom";
import { Cell, Pie, PieChart, ResponsiveContainer } from "recharts";
import { ShoppingBag } from "lucide-react";
import dayjs from "dayjs";
import { IncomeExpenseReport } from "../../models/financialOverview";
import { RequestState } from "../../hooks/useRequest";
import { useChartColors } from "../../theme";
import { cn } from "../../lib/cn";
import { Card, CardHeader } from "../ui/Card";
import { EmptyState } from "../ui/EmptyState";
import { Money } from "../ui/Money";
import { Skeleton } from "../ui/Skeleton";
import { solidTone } from "../ui/tone";
import { CardState } from "./CardState";

/** categories with a slice of their own - the rest are "Other" */
export const SPENDING_TOP = 5;
/** the Income & Expense report of this month */
export const SPENDING_DETAILS_LINK = "/overview?tab=income-expense&period=THIS_MONTH";

const DOTS = [solidTone["chart-1"], solidTone["chart-2"], solidTone["chart-3"], solidTone["chart-4"], solidTone["chart-5"], solidTone["chart-6"]];

export interface SpendingSlice {
	name: string;
	amount: number;
	share: number;
}

/** biggest categories first, the rest summed up as "Other" */
export function buildSpendingSlices(report: Pick<IncomeExpenseReport, "expense_categories">, top = SPENDING_TOP): SpendingSlice[] {
	const lines = report.expense_categories
		.map((line) => ({
			name: line.category_name || "Uncategorised",
			amount: Number(line.amount) || 0,
			share: Math.round((Number(line.share_percentage) || 0) * 10) / 10,
		}))
		.filter((line) => line.amount > 0)
		.sort((a, b) => b.amount - a.amount);
	if (lines.length <= top + 1) return lines;
	const rest = lines.slice(top);
	return [
		...lines.slice(0, top),
		{
			name: "Other",
			amount: rest.reduce((sum, line) => sum + line.amount, 0),
			share: Math.round(rest.reduce((sum, line) => sum + line.share, 0) * 10) / 10,
		},
	];
}

interface Props {
	state: RequestState<IncomeExpenseReport>;
	className?: string;
}

/** Where this month's money went: donut + category list. */
export function SpendingCard({ state, className }: Props) {
	const colors = useChartColors();
	const report = state.data;
	const slices = report ? buildSpendingSlices(report) : [];
	const month = dayjs(report?.start_date || undefined).format("MMM");

	return (
		<Card className={className}>
			<CardHeader
				as='h2'
				title='Spending'
				subtitle={`This month · ${dayjs(report?.start_date || undefined).format("MMMM")}`}
				actions={
					<Link
						to={SPENDING_DETAILS_LINK}
						className='text-sm font-semibold text-primary hover:underline'
					>
						Details
					</Link>
				}
			/>
			<CardState
				loading={state.loading}
				error={state.error}
				hasData={!!report}
				onRetry={state.reload}
				label='spending'
				skeleton={
					<div className='flex flex-col items-center gap-4'>
						<Skeleton className='h-40 w-40 rounded-full' />
						<Skeleton className='h-3 w-full' />
						<Skeleton className='h-3 w-2/3' />
					</div>
				}
			>
				{slices.length === 0 ? (
					<EmptyState
						compact
						bordered={false}
						icon={ShoppingBag}
						title='No spending yet this month'
						description='Expenses you add or import show up here by category.'
					/>
				) : (
					<>
						<div className='relative mx-auto h-[176px] w-[176px]'>
							<ResponsiveContainer
								width='100%'
								height='100%'
							>
								<PieChart>
									<Pie
										data={slices}
										dataKey='amount'
										nameKey='name'
										innerRadius={62}
										outerRadius={84}
										paddingAngle={2}
										cornerRadius={4}
										stroke='none'
										isAnimationActive={false}
									>
										{slices.map((slice, i) => (
											<Cell
												key={slice.name}
												fill={colors.series[i % colors.series.length]}
											/>
										))}
									</Pie>
								</PieChart>
							</ResponsiveContainer>
							<div className='pointer-events-none absolute inset-0 grid place-items-center text-center'>
								<div>
									<div className='text-xs text-muted'>Spent in {month}</div>
									<Money
										value={report?.summary.expense}
										className='block font-display text-lg font-semibold text-fg'
									/>
								</div>
							</div>
						</div>
						<ul
							aria-label='Spending by category'
							className='mt-4 space-y-2'
						>
							{slices.map((slice, i) => (
								<li
									key={slice.name}
									data-testid='spending-category'
									className='flex items-center justify-between gap-3 text-[13px]'
								>
									<span className='flex min-w-0 items-center gap-2'>
										<span
											aria-hidden
											className={cn("h-2.5 w-2.5 shrink-0 rounded-full", DOTS[i % DOTS.length])}
										/>
										<span className='truncate text-fg'>{slice.name}</span>
										<span className='num text-xs text-subtle'>{slice.share}%</span>
									</span>
									<Money
										value={slice.amount}
										className='font-semibold text-fg'
									/>
								</li>
							))}
						</ul>
					</>
				)}
			</CardState>
		</Card>
	);
}

export default SpendingCard;
