import { useCallback, useEffect, useRef, useState } from "react";
import API from "../services/api";
import { financialOverviewService } from "../services/financialOverviewService";
import { defaultIncomeExpenseFilter } from "../constants/financialOverview";
import { FILTER_STORAGE_KEY, TransactionCloneSource, TransactionSplitModel } from "../models/Transactions";
import { IncomeExpenseSummary } from "../models/financialOverview";
import { buildCloneSource, getSavedFilters } from "../utils/transaction";
import { toSplitPayload } from "../utils/transactionSplit";
import { notify } from "../utils/noty";
import { TRANSACTIONS_CHANGED_EVENT } from "../app/events";

/** what the list is filtered by (kept in localStorage between visits) */
export interface TransactionFilterValues {
	search: string;
	startDate: string;
	endDate: string;
	typeId: string;
	categoryId: string;
	subCategoryId: string;
	accountId: string;
}

export type ExportKind = "page" | "filtered" | "selected";

export interface MasterData {
	types: any[];
	categories: any[];
	subCategories: any[];
	accounts: any[];
}

const FILTER_KEYS: (keyof TransactionFilterValues)[] = ["search", "startDate", "endDate", "typeId", "categoryId", "subCategoryId", "accountId"];

const pickFilters = (saved: Record<string, any>): TransactionFilterValues =>
	FILTER_KEYS.reduce((all, key) => ({ ...all, [key]: saved[key] ?? "" }), {} as TransactionFilterValues);

/** list filters -> query parameters of GET /transactions (and the export) */
export const toFilterParams = (filters: TransactionFilterValues) => {
	const params: Record<string, string> = {};
	if (filters.search) params.search = filters.search;
	if (filters.startDate) params.start_date = filters.startDate;
	if (filters.endDate) params.end_date = filters.endDate;
	if (filters.typeId) params.type_id = filters.typeId;
	if (filters.categoryId) params.category_id = filters.categoryId;
	if (filters.subCategoryId) params.subcategory_id = filters.subCategoryId;
	if (filters.accountId) params.account_id = filters.accountId;
	return params;
};

const downloadFile = (blob: Blob, filename: string) => {
	const url = window.URL.createObjectURL(blob);
	const link = document.createElement("a");
	link.href = url;
	link.download = filename;
	link.click();
	window.URL.revokeObjectURL(url);
};

/**
 * Everything the Transactions page does with data: the filtered / sorted / paged list (loaded 400 ms after
 * the last change), master data, selection, money in / out of the dates, exports, clone, split, merge and
 * delete. The page only renders.
 */
export default function useTransactions() {
	const saved = useRef(getSavedFilters()).current;
	const [master, setMaster] = useState<MasterData>({ types: [], categories: [], subCategories: [], accounts: [] });
	const [filters, setFilterValues] = useState<TransactionFilterValues>(pickFilters(saved));
	// the list always opens on the first page
	const [page, setPage] = useState(1);
	const [pageSize, setPageSize] = useState<number>(saved.pageSize || 10);
	const [sortBy, setSortBy] = useState<string>(saved.sortBy || "date");
	const [sortOrder, setSortOrder] = useState<string>(saved.sortOrder || "desc");

	const [transactions, setTransactions] = useState<any[]>([]);
	const [totalPages, setTotalPages] = useState(0);
	const [totalRecords, setTotalRecords] = useState(0);
	const [loading, setLoading] = useState(true);
	const [selectedIds, setSelectedIds] = useState<number[]>([]);
	const [summary, setSummary] = useState<IncomeExpenseSummary | null>(null);

	// the latest values for callbacks that outlive a render (event listeners, timers)
	const query = useRef({ filters, page, pageSize, sortBy, sortOrder });
	query.current = { filters, page, pageSize, sortBy, sortOrder };

	const loadTransactions = useCallback(async () => {
		const { filters: current, page: currentPage, pageSize: size, sortBy: by, sortOrder: order } = query.current;
		try {
			setLoading(true);
			const res = await API.get("/transactions", {
				params: { page: currentPage, page_size: size, sort_by: by, sort_order: order, ...toFilterParams(current) },
			});
			setTransactions(res.data.items || []);
			setTotalPages(res.data.total_pages || 0);
			setTotalRecords(res.data.total || 0);
		} catch (err) {
			console.error(err);
		} finally {
			setLoading(false);
		}
	}, []);

	/** money in / out of the dates and account on screen (every category, like a bank statement) */
	const loadSummary = useCallback(async () => {
		const { startDate, endDate, accountId } = query.current.filters;
		if (!startDate || !endDate || startDate > endDate) {
			setSummary(null);
			return;
		}
		try {
			const report = await financialOverviewService.getIncomeExpenseReport({
				...defaultIncomeExpenseFilter,
				period: "CUSTOM",
				from_date: startDate,
				to_date: endDate,
				compare: "NONE",
				account_id: accountId,
				include_in_reports: true,
			});
			setSummary(report?.summary || null);
		} catch (err) {
			console.error(err);
			setSummary(null);
		}
	}, []);

	/** after a change: the list and the totals */
	const refresh = useCallback(() => {
		loadTransactions();
		loadSummary();
	}, [loadTransactions, loadSummary]);

	// master data once
	useEffect(() => {
		const load = async (url: string, key: keyof MasterData) => {
			try {
				const res = await API.get(url);
				setMaster((prev) => ({ ...prev, [key]: res.data || [] }));
			} catch (err) {
				console.error(err);
			}
		};
		load("/master/types", "types");
		load("/master/categories", "categories");
		load("/master/subcategories", "subCategories");
		load("/master/accounts", "accounts");
	}, []);

	// list: remembered and loaded 400 ms after the last change (typing in the search)
	useEffect(() => {
		localStorage.setItem(FILTER_STORAGE_KEY, JSON.stringify({ ...filters, page, sortBy, sortOrder, pageSize }));
		const timer = setTimeout(loadTransactions, 400);
		return () => clearTimeout(timer);
	}, [filters, page, sortBy, sortOrder, pageSize, loadTransactions]);

	// totals: when the dates or the account change
	useEffect(() => {
		loadSummary();
	}, [filters.startDate, filters.endDate, filters.accountId, loadSummary]);

	// a transaction was added with the global quick add (header "+", Ctrl K, Home)
	useEffect(() => {
		window.addEventListener(TRANSACTIONS_CHANGED_EVENT, refresh);
		return () => window.removeEventListener(TRANSACTIONS_CHANGED_EVENT, refresh);
	}, [refresh]);

	/** change some filters - the list goes back to page 1 and reloads */
	const setFilters = useCallback((changes: Partial<TransactionFilterValues>) => {
		setFilterValues((prev) => {
			const next = { ...prev, ...changes };
			// a sub category belongs to one category
			if (changes.categoryId !== undefined && changes.categoryId !== prev.categoryId && changes.subCategoryId === undefined)
				next.subCategoryId = "";
			return next;
		});
		setPage(1);
		setSelectedIds([]);
	}, []);

	/** back to the defaults (this month so far, no filters) */
	const resetFilters = useCallback(() => {
		localStorage.removeItem(FILTER_STORAGE_KEY);
		const defaults = getSavedFilters();
		setFilterValues(pickFilters(defaults));
		setPage(1);
		setPageSize(10);
		setSortBy("date");
		setSortOrder("desc");
		setSelectedIds([]);
	}, []);

	const toggleSort = useCallback(
		(field: string) => {
			if (sortBy === field) setSortOrder(sortOrder === "asc" ? "desc" : "asc");
			else {
				setSortBy(field);
				setSortOrder(field === "date" ? "desc" : "asc");
			}
		},
		[sortBy, sortOrder],
	);

	const changePageSize = useCallback((size: number) => {
		setPageSize(size);
		setPage(1);
	}, []);

	// -----------------------------
	// Actions
	// -----------------------------
	const deleteTransaction = async (txn: any) => {
		try {
			await API.delete(`/transactions/${txn.id}`);
			notify.success("Transaction deleted");
			setSelectedIds((prev) => prev.filter((id) => id !== txn.id));
			refresh();
			return true;
		} catch (err) {
			console.error(err);
			notify.error("Delete failed");
			return false;
		}
	};

	/** one part of a split, or the whole split */
	const deleteSplit = async (txn: any, scope: "part" | "group") => {
		try {
			if (scope === "part") {
				const res = await API.delete(`/transactions/${txn.id}`);
				const remaining = res.data?.remaining_parts;
				notify.success(remaining === 1 ? "Part deleted - the remaining part is a normal transaction now" : "Part deleted");
			} else {
				await API.delete(`/transactions/split-group/${txn.split_group_id}`);
				notify.success(`Split transaction deleted (${txn.split_count} parts)`);
			}
			setSelectedIds([]);
			refresh();
			return true;
		} catch (err) {
			console.error(err);
			notify.error("Delete failed");
			return false;
		}
	};

	const bulkDelete = async () => {
		try {
			await API.post("/transactions/bulk-delete", selectedIds);
			notify.success(`${selectedIds.length} transactions deleted`);
			setSelectedIds([]);
			refresh();
			return true;
		} catch (err) {
			console.error(err);
			notify.error("Delete failed");
			return false;
		}
	};

	const exportTransactions = async (kind: ExportKind) => {
		const params: Record<string, any> = { export_type: kind, ...toFilterParams(filters) };
		if (kind === "page") {
			params.page = page;
			params.page_size = pageSize;
		}
		if (kind === "selected") params.ids = selectedIds.join(",");
		try {
			const response = await API.get("/transactions/export", { params, responseType: "blob" });
			downloadFile(response.data, `transactions-${kind}.xlsx`);
		} catch (err) {
			console.error(err);
			notify.error("Export failed");
		}
	};

	/** values for a NEW transaction copied from `txn` - a split part copies the whole split (null when the parts cannot be loaded) */
	const cloneSource = async (txn: any): Promise<TransactionCloneSource | null> => {
		let parts: any[] = [];
		if (txn.split_group_id) {
			try {
				const res = await API.get("/transactions", { params: { split_group_id: txn.split_group_id, page: 1, page_size: 100 } });
				parts = res.data.items;
			} catch (err) {
				console.error(err);
				notify.error("Could not load the split parts to clone");
				return null;
			}
		}
		return buildCloneSource(txn, parts);
	};

	const split = async (txn: any, splits: TransactionSplitModel[]) => {
		try {
			await API.post(`/transactions/${txn.id}/split`, { splits: toSplitPayload(Number(txn.amount), splits) });
			notify.success(`Transaction split into ${splits.length} parts`);
			refresh();
			return true;
		} catch (err: any) {
			console.error(err);
			notify.error(err?.response?.data?.detail || "Split failed");
			return false;
		}
	};

	/** the parts of a split back into one transaction */
	const merge = async (txn: any) => {
		try {
			await API.post(`/transactions/split-group/${txn.split_group_id}/merge`);
			notify.success("Split transaction merged");
			setSelectedIds([]);
			refresh();
			return true;
		} catch (err) {
			console.error(err);
			notify.error("Merge failed");
			return false;
		}
	};

	/** inline edit of one field (category from the table) */
	const updateCell = async (txn: any, changes: Record<string, any>) => {
		const payload = {
			txn_date: txn.txn_date,
			description: changes.description ?? txn.description,
			amount: changes.amount ?? txn.amount,
			type_id: changes.type_id ?? txn.type_id,
			category_id: changes.category_id === "" ? null : (changes.category_id ?? txn.category_id),
			subcategory_id: changes.subcategory_id === "" ? null : (changes.subcategory_id ?? txn.subcategory_id),
			account_id: changes.account_id === "" ? null : (changes.account_id ?? txn.account_id),
		};
		try {
			await API.put(`/transactions/${txn.id}`, payload);
			refresh();
		} catch (err) {
			console.error(err);
			notify.error("Save failed");
		}
	};

	return {
		master,
		filters,
		setFilters,
		resetFilters,
		page,
		setPage,
		pageSize,
		setPageSize: changePageSize,
		sortBy,
		sortOrder,
		toggleSort,
		transactions,
		totalPages,
		totalRecords,
		loading,
		summary,
		selectedIds,
		setSelectedIds,
		refresh,
		deleteTransaction,
		deleteSplit,
		bulkDelete,
		exportTransactions,
		cloneSource,
		split,
		merge,
		updateCell,
	};
}
