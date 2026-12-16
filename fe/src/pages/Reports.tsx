import { useSearchParams } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import IncomeExpenseTab from "../components/financial-overview/income-expense/IncomeExpenseTab";
import InvestmentsTab from "../components/financial-overview/investments/InvestmentsTab";
import LiabilitiesTab from "../components/financial-overview/liabilities/LiabilitiesTab";
import TrendsTab from "../components/financial-overview/trends/TrendsTab";
import useIncomeExpenseReport from "../hooks/useIncomeExpenseReport";
import useInvestmentOverview from "../hooks/useInvestmentOverview";
import useLiabilityOverview from "../hooks/useLiabilityOverview";
import useTrends from "../hooks/useTrends";
import { IncomeExpenseFilterModel, OverviewTab as OverviewTabType } from "../models/financialOverview";
import { OVERVIEW_TAB_PARAM, overviewTabs } from "../constants/financialOverview";
import { getOverviewTab, toFilterSearchParams } from "../utils/financialOverview";
import { formatPercent } from "../lib/format";
import { PageLayout } from "../components/shell";
import { HeroStat } from "../components/hero";
import { Button, Money, PageTabs } from "../components/ui";

/**
 * Reports (/overview) - net worth, this month / FY so far, attention and upcoming are on Home (/):
 * - Income & Expense: filtered by period, compared, drill-down to transactions
 * - Trends: month by month charts (income / expense / saving, categories, cash flow)
 * - Investments: portfolio value, allocation, holdings and FDs (as of today)
 * - Loans: outstanding, EMIs, interest, debt free date, balance over time (as of today)
 * The tab and the applied filter are kept in the url.
 */
export default function ReportsPage() {
	const [searchParams, setSearchParams] = useSearchParams();
	const tab = getOverviewTab(searchParams);

	const investments = useInvestmentOverview(tab === "investments");
	const liabilities = useLiabilityOverview(tab === "liabilities");
	const trends = useTrends(tab === "trends");

	const applyFilter = (filter: IncomeExpenseFilterModel) => {
		setSearchParams({ [OVERVIEW_TAB_PARAM]: "income-expense", ...toFilterSearchParams(filter) });
	};

	const incomeExpense = useIncomeExpenseReport({
		params: searchParams,
		onApply: applyFilter,
		enabled: tab === "income-expense",
	});

	// the filter stays in the url while switching tabs
	const changeTab = (value: OverviewTabType) => {
		const next = new URLSearchParams(searchParams);
		next.set(OVERVIEW_TAB_PARAM, value);
		setSearchParams(next);
	};

	// the tab on screen
	const current = { "income-expense": incomeExpense, trends, investments, liabilities }[tab];
	const refreshing = current.loading;

	// key numbers of the tab on the hero band
	const report = incomeExpense.report;
	const portfolio = investments.data;
	const loans = liabilities.data;
	const stats =
		tab === "income-expense" && report ? (
			<>
				<HeroStat
					label='Income'
					value={<Money value={report.summary.income} />}
					valueTone='pos'
				/>
				<HeroStat
					label='Expense'
					value={<Money value={report.summary.expense} />}
					valueTone='neg'
				/>
				<HeroStat
					label='Net savings'
					value={
						<Money
							value={report.summary.savings}
							sign='always'
						/>
					}
				/>
				<HeroStat
					label='Savings rate'
					value={
						report.summary.savings_rate === null || report.summary.savings_rate === undefined
							? "—"
							: formatPercent(report.summary.savings_rate)
					}
				/>
			</>
		) : tab === "investments" && portfolio ? (
			<>
				<HeroStat
					label='Portfolio value'
					value={<Money value={portfolio.summary.total_value} />}
				/>
				<HeroStat
					label='Invested'
					value={<Money value={portfolio.summary.total_invested} />}
				/>
				<HeroStat
					label='Gain'
					value={
						<Money
							value={portfolio.summary.total_gain}
							sign='always'
						/>
					}
					valueTone={Number(portfolio.summary.total_gain) < 0 ? "neg" : "pos"}
					change={
						portfolio.summary.gain_percentage === null || portfolio.summary.gain_percentage === undefined
							? undefined
							: formatPercent(portfolio.summary.gain_percentage, { sign: "always" })
					}
				/>
			</>
		) : tab === "liabilities" && loans ? (
			<>
				<HeroStat
					label='Outstanding'
					value={<Money value={loans.summary.total_outstanding} />}
				/>
				<HeroStat
					label='Monthly EMI'
					value={<Money value={loans.summary.total_monthly_emi} />}
				/>
				<HeroStat
					label='Interest still to pay'
					value={<Money value={loans.summary.remaining_interest} />}
				/>
			</>
		) : undefined;

	return (
		<PageLayout
			title='Reports'
			subtitle={overviewTabs.find((x) => x.value === tab)?.description}
			stats={stats}
			actions={
				<Button
					variant='glass'
					onClick={() => current.reload()}
					disabled={refreshing}
					leftIcon={
						<RefreshCw
							size={16}
							aria-hidden
							className={refreshing ? "animate-spin" : ""}
						/>
					}
				>
					Refresh
				</Button>
			}
		>
			{/* a minmax(0, 1fr) column never grows wider than the page - wide tables scroll inside their card */}
			<div className='grid grid-cols-[minmax(0,1fr)] gap-4 md:gap-5'>
				<PageTabs
					label='Reports'
					tabs={overviewTabs}
					value={tab}
					onChange={changeTab}
				/>

				{tab === "income-expense" && (
					<IncomeExpenseTab
						filter={incomeExpense.filter}
						errors={incomeExpense.errors}
						isDirty={incomeExpense.isDirty}
						loading={incomeExpense.loading}
						report={incomeExpense.report}
						error={incomeExpense.error}
						accounts={incomeExpense.accounts}
						drilldown={incomeExpense.drilldown}
						onFilterChange={incomeExpense.updateFilter}
						onApply={incomeExpense.apply}
						onReset={incomeExpense.reset}
						onRetry={incomeExpense.reload}
						onOpenDrilldown={incomeExpense.openDrilldown}
						onCloseDrilldown={incomeExpense.closeDrilldown}
					/>
				)}

				{tab === "trends" && <TrendsTab trends={trends} />}

				{tab === "investments" && (
					<InvestmentsTab
						loading={investments.loading}
						data={investments.data}
						error={investments.error}
						onRetry={investments.reload}
					/>
				)}

				{tab === "liabilities" && (
					<LiabilitiesTab
						loading={liabilities.loading}
						data={liabilities.data}
						error={liabilities.error}
						onRetry={liabilities.reload}
						onChanged={liabilities.reload}
					/>
				)}
			</div>
		</PageLayout>
	);
}
