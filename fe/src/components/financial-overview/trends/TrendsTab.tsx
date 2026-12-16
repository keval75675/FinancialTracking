import { ReactNode, useMemo } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartLine, X } from "lucide-react";
import useTrends from "../../../hooks/useTrends";
import { useChartColors } from "../../../theme";
import { formatMoney } from "../../../lib/format";
import { CategoryMonthlyRow, SubCategoryMonthlyRow } from "../../../services/trendsService";
import {
	axisProps,
	Card,
	CardHeader,
	ChartTooltip,
	Checkbox,
	DateRangePicker,
	EmptyState,
	ErrorState,
	gridProps,
	IconButton,
	legendProps,
	Money,
	Select,
	Skeleton,
} from "../../ui";
import { RequestState } from "../../../hooks/useRequest";

type Trends = ReturnType<typeof useTrends>;

const compact = (value: number) => formatMoney(value, { compact: true });

/** per month rows -> one row per month with one key per series ("s_<id>") */
function pivot<T>(
	rows: T[],
	monthKey: (row: T) => string,
	monthLabel: (row: T) => string,
	seriesId: (row: T) => string | number | null,
	seriesName: (row: T) => string,
) {
	const series = new Map<string, string>();
	const months = new Map<string, Record<string, any>>();
	rows.forEach((row) => {
		const id = `s_${seriesId(row) ?? "none"}`;
		series.set(id, seriesName(row));
		const key = monthKey(row);
		const entry = months.get(key) || { key, month: monthLabel(row) };
		entry[id] = (Number(entry[id]) || 0) + (Number((row as any).amount) || 0);
		months.set(key, entry);
	});
	return {
		series: Array.from(series.entries()).map(([id, name]) => ({ id, name })),
		data: Array.from(months.values()).sort((a, b) => String(a.key).localeCompare(String(b.key))),
	};
}

function ChartCard({
	title,
	subtitle,
	actions,
	state,
	label,
	isEmpty,
	emptyText,
	children,
	testId,
}: {
	title: ReactNode;
	subtitle?: ReactNode;
	actions?: ReactNode;
	state: RequestState<any>;
	label: string;
	isEmpty: boolean;
	emptyText: string;
	children: ReactNode;
	testId?: string;
}) {
	return (
		<Card data-testid={testId}>
			<CardHeader
				as='h2'
				title={title}
				subtitle={subtitle}
				actions={actions}
			/>
			{state.loading && !state.data ? (
				<div role='status'>
					<span className='sr-only'>Loading {label}…</span>
					<Skeleton className='h-[300px] w-full rounded-2xl' />
				</div>
			) : state.error && !state.data ? (
				<ErrorState
					title={`Couldn't load ${label}`}
					message={state.error}
					onRetry={state.reload}
					className='border-0 bg-transparent'
				/>
			) : isEmpty ? (
				<EmptyState
					compact
					bordered={false}
					icon={ChartLine}
					title={emptyText}
				/>
			) : (
				<div className={state.loading ? "opacity-60 transition-opacity" : undefined}>{children}</div>
			)}
		</Card>
	);
}

/**
 * Trends tab of Reports (the charts of the old Dashboard): income, expense and saving per month,
 * spending per category per month (click a category for its sub categories) and the cash flow.
 */
export default function TrendsTab({ trends }: { trends: Trends }) {
	const colors = useChartColors();
	const { filter, monthly, categories, cashFlow, category, subCategories } = trends;

	const totals = useMemo(
		() =>
			(monthly.data || []).reduce(
				(sum, row) => ({
					income: sum.income + (Number(row.income) || 0),
					expense: sum.expense + (Number(row.expense) || 0),
					saving: sum.saving + (Number(row.saving) || 0),
				}),
				{ income: 0, expense: 0, saving: 0 },
			),
		[monthly.data],
	);

	const categoryChart = useMemo(
		() =>
			pivot<CategoryMonthlyRow>(
				categories.data || [],
				(row) => row.month_key,
				(row) => row.month,
				(row) => row.category_id,
				(row) => row.category,
			),
		[categories.data],
	);

	const subChart = useMemo(
		() =>
			pivot<SubCategoryMonthlyRow>(
				subCategories.data?.months || [],
				(row) => row.month,
				(row) => row.month_label,
				(row) => row.subcategory_id,
				(row) => row.subcategory || "No sub category",
			),
		[subCategories.data],
	);

	const colorOf = (index: number) => [...colors.series.slice(0, 5), colors.primary, colors.warning, colors.series[5]][index % 8];
	const subTotal = (subCategories.data?.totals || []).reduce((sum, row) => sum + (Number(row.amount) || 0), 0);

	return (
		<div className='space-y-4 md:space-y-5'>
			{/* FILTER (applied at once) */}
			<div
				data-testid='trends-filter'
				className='flex flex-wrap items-center gap-2'
			>
				<DateRangePicker
					label='Period'
					value={filter.range}
					onChange={(range) => trends.changeFilter({ range })}
				/>
				<Select
					aria-label='Account'
					value={filter.accountId}
					onChange={(e) => trends.changeFilter({ accountId: e.target.value })}
					placeholder='All Accounts'
					options={trends.accounts.map((account) => ({ value: account.id, label: account.name }))}
					className='w-48'
				/>
				<Checkbox
					checked={filter.includeInReports}
					onCheckedChange={(includeInReports) => trends.changeFilter({ includeInReports })}
					label='Include categories excluded from reports'
				/>
			</div>

			{/* MONTHLY */}
			<ChartCard
				testId='trends-monthly'
				title='Income, expense and saving by month'
				subtitle={
					monthly.data && monthly.data.length > 0 ? (
						<span className='flex flex-wrap gap-x-4'>
							<span>
								Income{" "}
								<Money
									value={totals.income}
									className='font-semibold text-success'
								/>
							</span>
							<span>
								Expense{" "}
								<Money
									value={totals.expense}
									className='font-semibold text-danger'
								/>
							</span>
							<span>
								Saving{" "}
								<Money
									value={totals.saving}
									tone='signed'
									className='font-semibold'
								/>
							</span>
						</span>
					) : undefined
				}
				state={monthly}
				label='the monthly report'
				isEmpty={(monthly.data || []).length === 0}
				emptyText='No income or expense in this period.'
			>
				<div
					className='h-[320px]'
					aria-hidden
				>
					<ResponsiveContainer
						width='100%'
						height='100%'
					>
						<BarChart
							accessibilityLayer={false}
							data={(monthly.data || []).map((row) => ({
								...row,
								income: Number(row.income),
								expense: Number(row.expense),
								saving: Number(row.saving),
							}))}
							margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
						>
							<CartesianGrid {...gridProps(colors)} />
							<XAxis
								dataKey='month'
								{...axisProps(colors)}
							/>
							<YAxis
								width={64}
								tickFormatter={compact}
								{...axisProps(colors)}
							/>
							<Tooltip
								cursor={{ fill: colors.grid, opacity: 0.4 }}
								content={<ChartTooltip />}
							/>
							<Legend {...legendProps(colors)} />
							<Bar
								dataKey='income'
								name='Income'
								fill={colors.income}
								radius={[6, 6, 0, 0]}
							/>
							<Bar
								dataKey='expense'
								name='Expense'
								fill={colors.expense}
								radius={[6, 6, 0, 0]}
							/>
							<Bar
								dataKey='saving'
								name='Saving'
								fill={colors.primary}
								radius={[6, 6, 0, 0]}
							/>
						</BarChart>
					</ResponsiveContainer>
				</div>
			</ChartCard>

			{/* CATEGORIES */}
			<ChartCard
				testId='trends-categories'
				title='Spending by category'
				subtitle='Month by month - pick a category to see its sub categories'
				state={categories}
				label='the category report'
				isEmpty={categoryChart.data.length === 0}
				emptyText='No category expenses found for the selected filters.'
			>
				<div
					className='h-[340px]'
					aria-hidden
				>
					<ResponsiveContainer
						width='100%'
						height='100%'
					>
						<BarChart
							accessibilityLayer={false}
							data={categoryChart.data}
							margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
						>
							<CartesianGrid {...gridProps(colors)} />
							<XAxis
								dataKey='month'
								{...axisProps(colors)}
							/>
							<YAxis
								width={64}
								tickFormatter={compact}
								{...axisProps(colors)}
							/>
							<Tooltip
								cursor={{ fill: colors.grid, opacity: 0.4 }}
								content={<ChartTooltip />}
							/>
							<Legend {...legendProps(colors)} />
							{categoryChart.series.map((series, index) => (
								<Bar
									key={series.id}
									dataKey={series.id}
									name={series.name}
									stackId='categories'
									fill={colorOf(index)}
									cursor='pointer'
									onClick={() => trends.selectCategory({ id: Number(series.id.slice(2)), name: series.name })}
								/>
							))}
						</BarChart>
					</ResponsiveContainer>
				</div>
				{/* the same categories as buttons - keyboard / screen reader friendly */}
				<div
					role='group'
					aria-label='Show the sub categories of'
					className='mt-3 flex flex-wrap gap-1.5'
				>
					{categoryChart.series.map((series, index) => (
						<button
							key={series.id}
							type='button'
							aria-pressed={category?.id === Number(series.id.slice(2))}
							onClick={() => trends.selectCategory({ id: Number(series.id.slice(2)), name: series.name })}
							className='inline-flex items-center gap-1.5 rounded-full border border-border px-2.5 py-1 text-xs font-semibold text-muted hover:bg-surface-2 hover:text-fg aria-pressed:border-primary aria-pressed:bg-primary/10 aria-pressed:text-primary'
						>
							<span
								aria-hidden
								className='h-2 w-2 rounded-full'
								style={{ background: colorOf(index) }}
							/>
							{series.name}
						</button>
					))}
				</div>
			</ChartCard>

			{/* SUB CATEGORIES OF THE PICKED CATEGORY */}
			{category && (
				<ChartCard
					testId='trends-subcategories'
					title={`${category.name} Breakdown`}
					subtitle='Sub categories month by month'
					actions={
						<IconButton
							icon={X}
							label='Close the breakdown'
							onClick={() => trends.selectCategory(null)}
							size='sm'
						/>
					}
					state={subCategories}
					label='the sub categories'
					isEmpty={(subCategories.data?.totals || []).length === 0}
					emptyText='No subcategory expenses found for the selected filters.'
				>
					<div className='grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]'>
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
									data={subChart.data}
									margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
								>
									<CartesianGrid {...gridProps(colors)} />
									<XAxis
										dataKey='month'
										{...axisProps(colors)}
									/>
									<YAxis
										width={64}
										tickFormatter={compact}
										{...axisProps(colors)}
									/>
									<Tooltip
										cursor={{ fill: colors.grid, opacity: 0.4 }}
										content={<ChartTooltip />}
									/>
									<Legend {...legendProps(colors)} />
									{subChart.series.map((series, index) => (
										<Bar
											key={series.id}
											dataKey={series.id}
											name={series.name}
											fill={colorOf(index)}
											radius={[4, 4, 0, 0]}
										/>
									))}
								</BarChart>
							</ResponsiveContainer>
						</div>
						<ul
							className='divide-y divide-border'
							aria-label={`Sub categories of ${category.name}`}
						>
							{(subCategories.data?.totals || []).map((row, i) => (
								<li
									key={row.subcategory || i}
									className='flex items-center justify-between gap-3 py-2.5 text-sm'
								>
									<span className='truncate text-fg'>{row.subcategory || "No sub category"}</span>
									<span className='text-right'>
										<Money
											value={row.amount}
											className='font-semibold text-fg'
										/>
										<span className='num block text-xs text-muted'>
											{subTotal ? ((Number(row.amount) / subTotal) * 100).toFixed(1) : "0.0"}%
										</span>
									</span>
								</li>
							))}
						</ul>
					</div>
				</ChartCard>
			)}

			{/* CASH FLOW */}
			<ChartCard
				testId='trends-cash-flow'
				title='Cash flow'
				subtitle='Money in, money out and the running balance'
				state={cashFlow}
				label='the cash flow'
				isEmpty={(cashFlow.data || []).length === 0}
				emptyText='No transactions in this period.'
			>
				<div
					className='h-[300px]'
					aria-hidden
				>
					<ResponsiveContainer
						width='100%'
						height='100%'
					>
						<AreaChart
							accessibilityLayer={false}
							data={(cashFlow.data || []).map((row) => ({
								...row,
								inflow: Number(row.inflow),
								outflow: Number(row.outflow),
								balance: Number(row.balance),
							}))}
							margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
						>
							<CartesianGrid {...gridProps(colors)} />
							<XAxis
								dataKey='date'
								{...axisProps(colors)}
								minTickGap={24}
							/>
							<YAxis
								width={64}
								tickFormatter={compact}
								{...axisProps(colors)}
							/>
							<Tooltip content={<ChartTooltip />} />
							<Legend {...legendProps(colors)} />
							<Area
								type='monotone'
								dataKey='inflow'
								name='Money in'
								stroke={colors.income}
								fill={colors.income}
								fillOpacity={0.15}
							/>
							<Area
								type='monotone'
								dataKey='outflow'
								name='Money out'
								stroke={colors.expense}
								fill={colors.expense}
								fillOpacity={0.15}
							/>
							<Area
								type='monotone'
								dataKey='balance'
								name='Balance'
								stroke={colors.primary}
								fill={colors.primary}
								fillOpacity={0.12}
								strokeWidth={2}
							/>
						</AreaChart>
					</ResponsiveContainer>
				</div>
			</ChartCard>
		</div>
	);
}
