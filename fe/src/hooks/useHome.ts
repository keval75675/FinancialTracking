import { useEffect, useState } from "react";
import API from "../services/api";
import { budgetService } from "../services/budgetService";
import { financialOverviewService } from "../services/financialOverviewService";
import { defaultIncomeExpenseFilter } from "../constants/financialOverview";
import { Granularity, IncomeExpenseFilterModel, ReportPeriod } from "../models/financialOverview";
import { Budget, BudgetReport } from "../models/budget";
import { TRANSACTIONS_CHANGED_EVENT } from "../app/events";
import { useRequest } from "./useRequest";

/** range of the "Income vs expenses" chart */
export type TrendRange = "6M" | "FY" | "1Y";

export const TREND_RANGES: { value: TrendRange; label: string; period: ReportPeriod; description: string }[] = [
	{ value: "6M", label: "6M", period: "LAST_6_MONTHS", description: "Last 6 months" },
	{ value: "FY", label: "FY", period: "FY_TO_DATE", description: "Financial year so far" },
	{ value: "1Y", label: "1Y", period: "LAST_12_MONTHS", description: "Last 12 months" },
];

/** transactions in the "Recent transactions" card */
export const RECENT_COUNT = 5;

const reportFilter = (period: ReportPeriod, granularity: Granularity): IncomeExpenseFilterModel => ({
	...defaultIncomeExpenseFilter,
	period,
	granularity,
	compare: "NONE",
});

export interface HomeBudgets {
	/** active budgets with a period running today */
	budgets: Budget[];
	/** budget vs actual of the first one (its category lines) */
	report: BudgetReport | null;
}

/**
 * Data of the Home page. Every card loads on its own (one slow or failing request never blocks
 * the others) and everything that depends on transactions reloads after a quick add.
 */
export default function useHome() {
	const overview = useRequest(() => financialOverviewService.getOverview(), [], "Failed to load the overview");

	const [trendRange, setTrendRange] = useState<TrendRange>("FY");
	const trendPeriod = TREND_RANGES.find((x) => x.value === trendRange)?.period || "FY_TO_DATE";
	const trend = useRequest(
		() => financialOverviewService.getIncomeExpenseReport(reportFilter(trendPeriod, "MONTH")),
		[trendPeriod],
		"Failed to load income and expenses",
	);

	const spending = useRequest(
		() => financialOverviewService.getIncomeExpenseReport(reportFilter("THIS_MONTH", "AUTO")),
		[],
		"Failed to load this month's spending",
	);

	const recent = useRequest<any[]>(
		async () => {
			const res = await API.get("/transactions", { params: { page: 1, page_size: RECENT_COUNT, sort_by: "date", sort_order: "desc" } });
			return res.data?.items || [];
		},
		[],
		"Failed to load the recent transactions",
	);

	const budgets = useRequest<HomeBudgets>(
		async () => {
			const all = await budgetService.getAll({ status: "ACTIVE" });
			const running = all.filter((budget) => budget.current_period);
			const report = running.length > 0 ? await budgetService.getReport(running[0].id) : null;
			return { budgets: running, report };
		},
		[],
		"Failed to load the budgets",
	);

	// a transaction was added with the quick add: refresh everything that depends on transactions
	const { reload: reloadOverview } = overview;
	const { reload: reloadTrend } = trend;
	const { reload: reloadSpending } = spending;
	const { reload: reloadRecent } = recent;
	const { reload: reloadBudgets } = budgets;
	useEffect(() => {
		const refresh = () => {
			reloadOverview();
			reloadTrend();
			reloadSpending();
			reloadRecent();
			reloadBudgets();
		};
		window.addEventListener(TRANSACTIONS_CHANGED_EVENT, refresh);
		return () => window.removeEventListener(TRANSACTIONS_CHANGED_EVENT, refresh);
	}, [reloadOverview, reloadTrend, reloadSpending, reloadRecent, reloadBudgets]);

	return { overview, trend, trendRange, setTrendRange, spending, recent, budgets };
}
