import { useCallback, useEffect, useState } from "react";
import { DEFAULT_MASTER_PAGE_SIZE, SEARCH_DEBOUNCE_MS } from "../constants/marketData";
import {
	InvestmentFilterModel,
	InvestmentFilterOptions,
	InvestmentMaster,
	InvestmentMasterForm,
	InvestmentMasterPage,
	InvestmentSortKey,
	ManualPriceForm,
} from "../models/investmentMaster";
import { investmentMasterService } from "../services/investmentMasterService";
import { notify } from "../utils/noty";
import { apiErrorMessage, emptyMasterFilter } from "../utils/marketData";

const emptyPage: InvestmentMasterPage = { items: [], total: 0, page: 1, page_size: DEFAULT_MASTER_PAGE_SIZE, total_pages: 0 };

const emptyOptions: InvestmentFilterOptions = { categories: [], amc_names: [], sectors: [], exchanges: [], data_sources: [] };

/**
 * Investment master list - filtered, sorted and paged by the API (thousands
 * of funds and stocks), search sent once the user stops typing.
 */
export default function useInvestmentMasters(initialType: string = "MF") {
	const [filter, setFilter] = useState<InvestmentFilterModel>({ ...emptyMasterFilter(), investment_type: initialType });
	// search box - copied to the filter after a pause
	const [searchText, setSearchText] = useState("");
	const [page, setPage] = useState(1);
	const [pageSize, setPageSize] = useState(DEFAULT_MASTER_PAGE_SIZE);
	const [sortBy, setSortBy] = useState<InvestmentSortKey>("name");
	const [sortOrder, setSortOrder] = useState<"asc" | "desc">("asc");
	const [data, setData] = useState<InvestmentMasterPage>(emptyPage);
	const [options, setOptions] = useState<InvestmentFilterOptions>(emptyOptions);
	const [loading, setLoading] = useState(true);
	const [error, setError] = useState("");

	const load = useCallback(async () => {
		setLoading(true);
		try {
			const result = await investmentMasterService.search({ filter, sort_by: sortBy, sort_order: sortOrder, page, page_size: pageSize });
			setData(result);
			setError("");
		} catch (err) {
			console.error(err);
			setError(apiErrorMessage(err, "Could not load the investments"));
		} finally {
			setLoading(false);
		}
	}, [filter, sortBy, sortOrder, page, pageSize]);

	useEffect(() => {
		load();
	}, [load]);

	// categories / AMCs / sectors of the type chosen
	useEffect(() => {
		investmentMasterService
			.getFilters(filter.investment_type || undefined)
			.then(setOptions)
			.catch(() => setOptions(emptyOptions));
	}, [filter.investment_type]);

	// search once the user stops typing
	useEffect(() => {
		if (searchText === filter.search) return;
		const timer = setTimeout(() => {
			setFilter((prev) => ({ ...prev, search: searchText }));
			setPage(1);
		}, SEARCH_DEBOUNCE_MS);
		return () => clearTimeout(timer);
	}, [searchText, filter.search]);

	/** Filters except the search box (it has its own pause) */
	const changeFilter = (next: InvestmentFilterModel) => {
		setSearchText(next.search);
		setFilter({ ...next, search: filter.search });
		setPage(1);
	};

	const clearFilters = () => {
		setSearchText("");
		setFilter({ ...emptyMasterFilter(), investment_type: filter.investment_type });
		setPage(1);
	};

	/** Same column: other direction - another column: ascending */
	const changeSort = (field: string) => {
		if (field === sortBy) {
			setSortOrder(sortOrder === "asc" ? "desc" : "asc");
		} else {
			setSortBy(field as InvestmentSortKey);
			setSortOrder("asc");
		}
		setPage(1);
	};

	const changePageSize = (size: number) => {
		setPageSize(size);
		setPage(1);
	};

	// -----------------------------
	// Actions
	// -----------------------------
	const save = async (form: InvestmentMasterForm, investment?: InvestmentMaster | null) => {
		try {
			if (investment) {
				await investmentMasterService.update(investment.id, form);
				notify.success("Investment updated");
			} else {
				await investmentMasterService.create(form);
				notify.success("Investment added");
			}
		} catch (err) {
			// e.g. the code already exists - the form stays open to fix it
			notify.error(apiErrorMessage(err, "Failed to save investment"));
			throw err;
		}
		await load();
	};

	const remove = async (investment: InvestmentMaster) => {
		try {
			await investmentMasterService.delete(investment.id);
			notify.success(`${investment.name} deleted`);
		} catch (err) {
			// e.g. used by holdings - set it inactive instead
			notify.error(apiErrorMessage(err, "Failed to delete investment"));
			return false;
		}
		await load();
		return true;
	};

	const setPrice = async (investment: InvestmentMaster, form: ManualPriceForm) => {
		try {
			await investmentMasterService.setPrice(investment.id, form);
			notify.success(`Price of ${investment.name} saved`);
		} catch (err) {
			notify.error(apiErrorMessage(err, "Failed to save the price"));
			throw err;
		}
		await load();
	};

	return {
		data,
		options,
		loading,
		error,
		filter,
		searchText,
		page,
		pageSize,
		sortBy,
		sortOrder,
		setSearchText,
		changeFilter,
		clearFilters,
		changeSort,
		setPage,
		changePageSize,
		reload: load,
		save,
		remove,
		setPrice,
	};
}
