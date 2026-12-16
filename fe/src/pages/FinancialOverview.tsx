import { useSearchParams } from "react-router-dom";
import { Gauge, RefreshCw } from "lucide-react";
import IncomeExpenseTab from "../components/financial-overview/income-expense/IncomeExpenseTab";
import InvestmentsTab from "../components/financial-overview/investments/InvestmentsTab";
import LiabilitiesTab from "../components/financial-overview/liabilities/LiabilitiesTab";
import useIncomeExpenseReport from "../hooks/useIncomeExpenseReport";
import useInvestmentOverview from "../hooks/useInvestmentOverview";
import useLiabilityOverview from "../hooks/useLiabilityOverview";
import { IncomeExpenseFilterModel, OverviewTab as OverviewTabType } from "../models/financialOverview";
import { OVERVIEW_TAB_PARAM, overviewTabs } from "../constants/financialOverview";
import { getOverviewTab, toFilterSearchParams } from "../utils/financialOverview";

/**
 * Reports (/overview) - net worth, this month / FY so far, attention and upcoming are on Home (/):
 * - Income & Expense: filtered by period, compared, drill-down to transactions
 * - Investments: portfolio value, allocation, holdings and FDs (as of today)
 * - Liabilities: outstanding, EMIs, interest, debt free date, balance over time (as of today)
 * The tab and the applied filter are kept in the url.
 */
export default function FinancialOverviewPage() {
	const [searchParams, setSearchParams] = useSearchParams();
	const tab = getOverviewTab(searchParams);

	const investments = useInvestmentOverview(tab === "investments");
	const liabilities = useLiabilityOverview(tab === "liabilities");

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
	const current = { "income-expense": incomeExpense, investments, liabilities }[tab];
	const refresh = () => current.reload();
	const refreshing = current.loading;

	return (
		<>
			{/* a minmax(0, 1fr) column never grows wider than the page - wide tables scroll inside their card */}
			<div className='grid grid-cols-[minmax(0,1fr)]'>
				<div className='mb-6 flex flex-wrap items-center justify-between gap-4'>
					<div>
						<h2 className='flex items-center gap-2 text-xl font-semibold text-slate-900'>
							<Gauge size={22} />
							Financial Overview
						</h2>
						<p className='mt-1 text-sm text-slate-500'>{overviewTabs.find((x) => x.value === tab)?.description}</p>
					</div>

					<button
						type='button'
						onClick={refresh}
						disabled={refreshing}
						className='flex items-center gap-2 rounded-lg border bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60'
					>
						<RefreshCw
							size={16}
							className={refreshing ? "animate-spin" : ""}
						/>
						Refresh
					</button>
				</div>

				<div
					role='tablist'
					className='mb-6 flex gap-1 border-b border-slate-200'
				>
					{overviewTabs.map((item) => (
						<button
							key={item.value}
							type='button'
							role='tab'
							aria-selected={tab === item.value}
							onClick={() => changeTab(item.value)}
							className={`-mb-px border-b-2 px-4 py-2.5 text-sm font-semibold transition ${
								tab === item.value ? "border-blue-600 text-blue-600" : "border-transparent text-slate-500 hover:text-slate-700"
							}`}
						>
							{item.label}
						</button>
					))}
				</div>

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
		</>
	);
}
