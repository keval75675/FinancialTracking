import { useEffect, useState } from "react";
import { DateRangeValue, rangeForPeriod } from "../lib/dateRanges";
import { masterDataService } from "../services/masterDataService";
import { trendsService, TrendsQuery } from "../services/trendsService";
import { AccountModel } from "../models/account";
import { useRequest } from "./useRequest";

export interface TrendsFilter {
	range: DateRangeValue;
	/** "" = all accounts */
	accountId: string;
	includeInReports: boolean;
}

export const defaultTrendsFilter = (): TrendsFilter => ({
	range: { period: "currentFY", ...rangeForPeriod("currentFY") },
	accountId: "",
	includeInReports: false,
});

/**
 * Trends tab of Reports: income / expense / saving per month, spending per category per month
 * (with a drill-down into the sub categories of one category) and the running cash flow.
 * Loaded when the tab is opened (`enabled`) and again whenever the filter changes.
 */
export default function useTrends(enabled: boolean) {
	const [filter, setFilter] = useState<TrendsFilter>(defaultTrendsFilter);
	const [category, setCategory] = useState<{ id: number; name: string } | null>(null);
	const [accounts, setAccounts] = useState<AccountModel[]>([]);
	const query: TrendsQuery = {
		from_date: filter.range.from,
		to_date: filter.range.to,
		account_id: filter.accountId,
		include_in_reports: filter.includeInReports,
	};
	const key = enabled ? JSON.stringify(query) : "";

	useEffect(() => {
		if (!enabled || accounts.length) return;
		masterDataService
			.getAccounts()
			.then(setAccounts)
			.catch((err) => console.error(err));
	}, [enabled, accounts.length]);

	const none = async () => null;
	const monthly = useRequest(() => (key ? trendsService.getMonthly(query) : none()), [key], "Failed to load the monthly report");
	const categories = useRequest(() => (key ? trendsService.getCategoryMonthly(query) : none()), [key], "Failed to load the category report");
	const cashFlow = useRequest(() => (key ? trendsService.getCashFlow(query) : none()), [key], "Failed to load the cash flow");
	const subCategories = useRequest(
		async () => {
			if (!key || !category) return null;
			const [totals, months] = await Promise.all([
				trendsService.getSubCategories(query, category.id),
				trendsService.getSubCategoryMonthly(query, category.id),
			]);
			return { totals, months };
		},
		[key, category?.id],
		"Failed to load the sub categories",
	);

	const changeFilter = (changes: Partial<TrendsFilter>) => setFilter((prev) => ({ ...prev, ...changes }));

	const reload = async () => {
		await Promise.all([monthly.reload(), categories.reload(), cashFlow.reload(), subCategories.reload()]);
	};

	return {
		filter,
		changeFilter,
		accounts,
		monthly,
		categories,
		cashFlow,
		category,
		selectCategory: setCategory,
		subCategories,
		loading: monthly.loading || categories.loading || cashFlow.loading,
		reload,
	};
}
