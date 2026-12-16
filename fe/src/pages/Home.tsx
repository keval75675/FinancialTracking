import { useNavigate } from "react-router-dom";
import { ArrowDownLeft, ArrowLeftRight, ArrowUpRight, Target, Upload } from "lucide-react";
import useHome from "../hooks/useHome";
import { useCurrentUser } from "../app/session";
import { ReportPeriod } from "../models/financialOverview";
import { defaultIncomeExpenseFilter, OVERVIEW_TAB_PARAM } from "../constants/financialOverview";
import { toFilterSearchParams, calculateChange, getChangeTone } from "../utils/financialOverview";
import { formatMoney, MINUS } from "../lib/format";
import { cn } from "../lib/cn";
import { PageHero, useQuickAdd, useShell } from "../components/shell";
import { HeroStat, OverlapContent, QuickActions, QuickAction } from "../components/hero";
import { Money } from "../components/ui";
import {
	AccountsCard,
	AttentionCard,
	BudgetsCard,
	CashFlowCard,
	IncomeExpenseCard,
	MonthSummaryStrip,
	NetWorthBreakdownCard,
	RecentTransactionsCard,
	SpendingCard,
	UpcomingCard,
	describePointsChange,
	greeting,
} from "../components/home";
import { formatSavingsRate } from "../components/home/homeUtils";
import dayjs from "dayjs";

/** hero change line of an amount: "12.4%" with the arrow of the direction */
function heroChange(current: unknown, previous: unknown, higherIsBetter: boolean) {
	const change = calculateChange(current as number, previous as number);
	if (change.amount === 0 || change.percentage === null) return {};
	const tone = getChangeTone(change.amount, higherIsBetter);
	return {
		change: `${Math.abs(change.percentage)}%`,
		direction: change.amount > 0 ? ("up" as const) : ("down" as const),
		changeTone: tone === "good" ? ("pos" as const) : tone === "bad" ? ("neg" as const) : ("none" as const),
	};
}

/**
 * Home (/): net worth, this month, accounts, income vs expenses, spending, what needs attention,
 * recent transactions, budgets, what is coming up and where the money is - everything as of today.
 * Replaces the old Dashboard and the "Overview" tab of Reports.
 */
export default function Home() {
	const navigate = useNavigate();
	const user = useCurrentUser();
	const { isDesktop } = useShell();
	const { openQuickAdd } = useQuickAdd();
	const { overview, trend, trendRange, setTrendRange, spending, recent, budgets } = useHome();

	const data = overview.data;
	const month = data?.cash_flow.find((x) => x.period === "THIS_MONTH");
	const year = data?.cash_flow.find((x) => x.period === "FY_TO_DATE");
	const monthName = dayjs(month?.start_date || undefined).format("MMM");
	const hello = `${greeting()}${user.first_name ? `, ${user.first_name}` : ""}`;

	// "View details" of a period card: the Income & Expense report of that period
	const openPeriod = (period: ReportPeriod) => {
		const params = new URLSearchParams({
			[OVERVIEW_TAB_PARAM]: "income-expense",
			...toFilterSearchParams({ ...defaultIncomeExpenseFilter, period }),
		});
		navigate(`/overview?${params.toString()}`);
	};

	const actions: QuickAction[] = [
		{ label: "Expense", icon: ArrowUpRight, onClick: () => openQuickAdd("expense") },
		{ label: "Income", icon: ArrowDownLeft, onClick: () => openQuickAdd("income") },
		{ label: "Transfer", icon: ArrowLeftRight, onClick: () => openQuickAdd("transfer") },
		{ label: "Import", icon: Upload, onClick: () => navigate("/import") },
		...(isDesktop ? [{ label: "Budget", icon: Target, onClick: () => navigate("/budgets") }] : []),
	];

	const savings = Number(month?.summary.savings) || 0;
	const savedLine = month ? (
		<span className='sensitive'>
			{savings >= 0
				? `+${formatMoney(savings)} saved this month`
				: `${MINUS}${formatMoney(Math.abs(savings))} more spent than earned this month`}
		</span>
	) : null;
	const negativeNetWorth = Number(data?.net_worth.net_worth) < 0;
	const netWorthValue = (
		<Money
			data-testid='net-worth-value'
			value={data ? data.net_worth.net_worth : null}
		/>
	);
	const rateChange = month?.comparison ? describePointsChange(month.summary.savings_rate, month.comparison.savings_rate) : null;

	const stats = (
		<div className='flex flex-col gap-5'>
			<div className='flex flex-wrap items-end gap-x-4 gap-y-2'>
				<HeroStat
					label='Net worth'
					value={netWorthValue}
					valueTone={negativeNetWorth ? "neg" : "none"}
					size='xl'
				/>
				{savedLine && (
					<span
						className={cn(
							"num mb-1 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold ring-1 ring-white/15",
							savings >= 0 ? "text-hero-pos" : "text-hero-neg",
						)}
					>
						{savedLine}
					</span>
				)}
			</div>
			{month && (
				<div className='flex flex-wrap gap-x-10 gap-y-3'>
					<HeroStat
						label={`Income · ${monthName}`}
						value={<Money value={month.summary.income} />}
						{...(month.comparison ? heroChange(month.summary.income, month.comparison.income, true) : {})}
					/>
					<HeroStat
						label={`Expenses · ${monthName}`}
						value={<Money value={month.summary.expense} />}
						{...(month.comparison ? heroChange(month.summary.expense, month.comparison.expense, false) : {})}
					/>
					<HeroStat
						label='Saved'
						value={formatSavingsRate(month.summary.savings_rate)}
						change={rateChange && rateChange.points !== 0 ? rateChange.text.replace(/^[+\u2212]/, "") : undefined}
						direction={rateChange ? (rateChange.points > 0 ? "up" : "down") : undefined}
						changeTone={rateChange ? (rateChange.tone === "good" ? "pos" : "neg") : "none"}
					/>
				</div>
			)}
		</div>
	);

	const mobileSummary = (
		<div>
			<div className='text-[13px] text-hero-fg/75'>Net worth</div>
			<div className={cn("num mt-1 font-display text-[34px] font-semibold leading-none", negativeNetWorth && "text-hero-neg")}>
				{netWorthValue}
			</div>
			{savedLine && <div className={cn("num mt-2 text-sm font-semibold", savings >= 0 ? "text-hero-pos" : "text-hero-neg")}>{savedLine}</div>}
			<QuickActions
				actions={actions}
				className='mt-6'
			/>
		</div>
	);

	const onPhone = (order: string) => cn(order, "md:order-none");

	return (
		<>
			<PageHero
				title={
					isDesktop ? (
						hello
					) : (
						<>
							<span className='block text-xs font-medium text-hero-fg/75'>{greeting()}</span> {user.first_name || "Welcome"}
						</>
					)
				}
				subtitle={data ? `As of ${dayjs(data.as_of).format("D MMMM YYYY")}` : undefined}
				stats={stats}
				actions={<QuickActions actions={actions} />}
				overlap='md'
				mobileSummary={mobileSummary}
			/>
			<OverlapContent
				amount='md'
				className={cn(!isDesktop && "mt-4")}
			>
				<div className='grid grid-cols-1 gap-4 md:grid-cols-2 md:gap-5 xl:grid-cols-3'>
					{!isDesktop && (
						<MonthSummaryStrip
							item={month}
							loading={overview.loading}
							className='md:col-span-2'
						/>
					)}
					<AccountsCard
						state={overview}
						className={onPhone("order-1 md:col-span-2 xl:col-span-3")}
					/>
					<IncomeExpenseCard
						state={trend}
						range={trendRange}
						onRangeChange={setTrendRange}
						className={onPhone("order-6 md:col-span-2")}
					/>
					<SpendingCard
						state={spending}
						className={onPhone("order-4")}
					/>
					<CashFlowCard
						item={month}
						period='THIS_MONTH'
						loading={overview.loading}
						error={overview.error}
						onRetry={overview.reload}
						onOpen={openPeriod}
						className={onPhone("order-8")}
					/>
					<CashFlowCard
						item={year}
						period='FY_TO_DATE'
						loading={overview.loading}
						error={overview.error}
						onRetry={overview.reload}
						onOpen={openPeriod}
						className={onPhone("order-9")}
					/>
					<AttentionCard
						state={overview}
						className={onPhone("order-2")}
					/>
					<RecentTransactionsCard
						state={recent}
						onAdd={() => openQuickAdd()}
						className={onPhone("order-3")}
					/>
					<BudgetsCard
						state={budgets}
						className={onPhone("order-5")}
					/>
					<UpcomingCard
						state={overview}
						className={onPhone("order-7 md:col-span-2 xl:col-span-1")}
					/>
					<NetWorthBreakdownCard
						state={overview}
						className={onPhone("order-10 md:col-span-2 xl:col-span-3")}
					/>
				</div>
			</OverlapContent>
		</>
	);
}
