import api from "./api";

import {
	InvestmentFilterOptions,
	InvestmentLookupItem,
	InvestmentMaster,
	InvestmentMasterForm,
	InvestmentMasterPage,
	InvestmentPriceHistory,
	InvestmentSearchParams,
	ManualPriceForm,
} from "../models/investmentMaster";
import { toSearchQuery } from "../utils/marketData";

const API = "/investments";

export const investmentMasterService = {
	/** Every master the user sees (small lists - e.g. gold / saving schemes) */
	async getAll(): Promise<InvestmentMaster[]> {
		const response = await api.get(API);
		return response.data;
	},

	/** Master list - filtered, sorted and paged on the server */
	async search(params: InvestmentSearchParams): Promise<InvestmentMasterPage> {
		const response = await api.get(`${API}/search`, { params: toSearchQuery(params) });
		return response.data;
	},

	/** Search as you type - active investments, best matches first */
	async lookup(q: string, investmentType?: string, limit?: number): Promise<InvestmentLookupItem[]> {
		const params: Record<string, string | number> = { q };
		if (investmentType) params.investment_type = investmentType;
		if (limit) params.limit = limit;
		const response = await api.get(`${API}/lookup`, { params });
		return response.data;
	},

	/** Categories, AMCs, sectors ... of the stored masters */
	async getFilters(investmentType?: string): Promise<InvestmentFilterOptions> {
		const response = await api.get(`${API}/filters`, { params: investmentType ? { investment_type: investmentType } : {} });
		return response.data;
	},

	async getById(id: string): Promise<InvestmentMaster> {
		const response = await api.get(`${API}/${id}`);
		return response.data;
	},

	async create(data: InvestmentMasterForm): Promise<InvestmentMaster> {
		const response = await api.post(API, data);
		return response.data;
	},

	async update(id: string, data: InvestmentMasterForm): Promise<InvestmentMaster> {
		const response = await api.put(`${API}/${id}`, data);
		return response.data;
	},

	async delete(id: string) {
		await api.delete(`${API}/${id}`);
	},

	// -----------------------------
	// Prices
	// -----------------------------

	/** Day end prices for the chart (NAV / the exchange of the investment by default) */
	async getPrices(
		id: string,
		params: { market?: string; from_date?: string; to_date?: string; interval?: string } = {},
	): Promise<InvestmentPriceHistory> {
		const query = Object.fromEntries(Object.entries(params).filter(([, value]) => value));
		const response = await api.get(`${API}/${id}/prices`, { params: query });
		return response.data;
	},

	/** Price entered by hand - funds / stocks in no market data list */
	async setPrice(id: string, data: ManualPriceForm): Promise<InvestmentMaster> {
		const response = await api.put(`${API}/${id}/price`, { price: Number(data.price), price_date: data.price_date });
		return response.data;
	},
};
