/** Static list - src/constants/investment.ts (same as the API, app/constants/investment_type.py) */
export type InvestmentTypeCode = "MF" | "STOCK" | "GOLD" | "NPS" | "SSY" | "NSC" | "KVP" | "SCSS" | "PO_RD" | "LIC" | "OTHER";

export interface InvestmentMaster extends InvestmentMarketData {
	id: string;
	/** InvestmentTypeCode - rows stored before the list may have another one */
	investment_type: string;
	code: string;
	name: string;
	isin?: string;
	amc_name?: string;
	exchange?: string;
	category?: string;
	sector?: string;
	currency?: string;
	is_active: boolean;
	/** empty = shared (CAS import), set = private to the user */
	user_id?: number | null;
	created_at?: string;
	updated_at?: string;
}

export interface InvestmentMasterForm {
	investment_type: string;
	code: string;
	name: string;
	isin: string;
	amc_name: string;
	exchange: string;
	category: string;
	sector: string;
	currency: string;
	is_active: boolean;
}

export interface InvestmentFilterModel {
	investment_type: string;
	category: string;
	exchange: string;
	sector: string;
	is_active: string;
	search: string;
	/** fund house */
	amc_name?: string;
	/** MANUAL / CAS / AMFI / NSE / BSE */
	data_source?: string;
	/** "true" / "false" - has a price of the market data */
	has_price?: string;
}

/** Where the details of an investment come from */
export type DataSource = "MANUAL" | "CAS" | "AMFI" | "NSE" | "BSE";

/** Details kept up to date by the market data (read only) - on every master */
export interface InvestmentMarketData {
	amfi_code?: string | null;
	isin_reinvest?: string | null;
	scheme_type?: string | null;
	/** DIRECT / REGULAR */
	plan_type?: string | null;
	/** GROWTH / IDCW */
	option_type?: string | null;
	nse_symbol?: string | null;
	nse_series?: string | null;
	bse_code?: string | null;
	bse_group?: string | null;
	data_source?: DataSource | string | null;
	/** MF / STOCK: latest NAV / close - the price of every holding */
	last_price?: number | string | null;
	last_price_date?: string | null;
	previous_close?: number | string | null;
	price_source?: string | null;
	day_change?: number | string | null;
	day_change_percentage?: number | string | null;
	last_synced_at?: string | null;
	missing_since?: string | null;
	history_from?: string | null;
}


/** GET /investments/search */
export interface InvestmentMasterPage {
	items: InvestmentMaster[];
	total: number;
	page: number;
	page_size: number;
	total_pages: number;
}

export type InvestmentSortKey =
	| "name"
	| "code"
	| "investment_type"
	| "amc_name"
	| "category"
	| "sector"
	| "exchange"
	| "data_source"
	| "last_price"
	| "last_price_date"
	| "updated_at";

export interface InvestmentSearchParams {
	filter: InvestmentFilterModel;
	sort_by: InvestmentSortKey;
	sort_order: "asc" | "desc";
	page: number;
	page_size: number;
}

/** Search as you type (holding form) */
export interface InvestmentLookupItem {
	id: string;
	investment_type: string;
	code: string;
	name: string;
	isin?: string | null;
	amc_name?: string | null;
	category?: string | null;
	sector?: string | null;
	exchange?: string | null;
	nse_symbol?: string | null;
	bse_code?: string | null;
	plan_type?: string | null;
	option_type?: string | null;
	last_price?: number | string | null;
	last_price_date?: string | null;
	user_id?: number | null;
}

/** Values the master list can be filtered on (GET /investments/filters) */
export interface InvestmentFilterOptions {
	categories: string[];
	amc_names: string[];
	sectors: string[];
	exchanges: string[];
	data_sources: string[];
}

export interface PricePoint {
	price_date: string;
	close: number | string;
	open?: number | string | null;
	high?: number | string | null;
	low?: number | string | null;
	previous_close?: number | string | null;
	volume?: number | null;
	source: string;
}

/** GET /investments/{id}/prices */
export interface InvestmentPriceHistory {
	investment_id: string;
	market?: string | null;
	markets: string[];
	interval: "DAY" | "WEEK" | "MONTH";
	from_date: string;
	to_date: string;
	prices: PricePoint[];
}

/** Price entered by hand - funds / stocks in no market data list */
export interface ManualPriceForm {
	price: number | "";
	price_date: string;
}
