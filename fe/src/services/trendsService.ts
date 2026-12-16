import api from "./api";

/** Filter of the Trends reports (same query parameters as the old dashboard) */
export interface TrendsQuery {
	from_date: string;
	to_date: string;
	/** "" = all accounts */
	account_id: string;
	include_in_reports: boolean;
}

export interface MonthlyReportRow {
	month: string;
	month_number?: number;
	year?: number;
	income: number;
	expense: number;
	saving: number;
}

export interface CategoryMonthlyRow {
	month: string;
	month_key: string;
	category: string;
	category_id: number;
	amount: number;
}

export interface SubCategoryRow {
	subcategory: string;
	subcategory_id?: number | null;
	amount: number;
}

export interface SubCategoryMonthlyRow {
	month: string;
	month_label: string;
	subcategory: string;
	subcategory_id: number | null;
	amount: number;
}

export interface CashFlowRow {
	date: string;
	description?: string | null;
	inflow: number;
	outflow: number;
	balance: number;
}

const toParams = (query: TrendsQuery, extra: Record<string, string | number> = {}) => {
	const params: Record<string, string | number | boolean> = {
		from_date: query.from_date,
		to_date: query.to_date,
		include_in_reports: query.include_in_reports,
		...extra,
	};
	if (query.account_id) params.account_id = query.account_id;
	return params;
};

/** Month by month reports of the Trends tab (/dashboard/* endpoints). */
export const trendsService = {
	async getMonthly(query: TrendsQuery): Promise<MonthlyReportRow[]> {
		return (await api.get("/dashboard/monthly-report", { params: toParams(query) })).data;
	},
	async getCategoryMonthly(query: TrendsQuery): Promise<CategoryMonthlyRow[]> {
		return (await api.get("/dashboard/category-monthly-report", { params: toParams(query) })).data;
	},
	async getSubCategories(query: TrendsQuery, categoryId: number): Promise<SubCategoryRow[]> {
		return (await api.get("/dashboard/subcategory-report", { params: toParams(query, { category_id: categoryId }) })).data;
	},
	async getSubCategoryMonthly(query: TrendsQuery, categoryId: number): Promise<SubCategoryMonthlyRow[]> {
		return (await api.get("/dashboard/subcategory-monthly-report", { params: toParams(query, { category_id: categoryId }) })).data;
	},
	async getCashFlow(query: TrendsQuery): Promise<CashFlowRow[]> {
		return (await api.get("/dashboard/cash-flow", { params: toParams(query) })).data;
	},
};
