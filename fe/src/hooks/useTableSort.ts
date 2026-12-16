import { useMemo, useState } from "react";
import { SortOrder } from "../components/ui/DataTable";

export interface TableSort {
	by: string;
	order: SortOrder;
}

/** numbers (also numeric strings) compare as numbers, the rest as lower-case text; empty values go last */
export const defaultSortValue = (row: any, key: string): string | number => {
	const value = row?.[key];
	if (value === null || value === undefined || value === "") return "";
	if (typeof value === "number") return value;
	if (typeof value === "boolean") return value ? 1 : 0;
	const text = String(value);
	return /^-?\d+(\.\d+)?$/.test(text) ? Number(text) : text.toLowerCase();
};

/**
 * Client-side sorting for <DataTable/> / <ResponsiveList/>: the sorted rows, the current sort and the
 * header click handler (same column toggles asc / desc).
 */
export default function useTableSort<T>(items: T[], initial: TableSort, sortValue: (row: T, key: string) => string | number = defaultSortValue) {
	const [sort, setSort] = useState<TableSort>(initial);

	const rows = useMemo(() => {
		const sorted = [...items].sort((a, b) => {
			const x = sortValue(a, sort.by);
			const y = sortValue(b, sort.by);
			if (x === "" && y !== "") return 1;
			if (y === "" && x !== "") return -1;
			if (typeof x === "number" && typeof y === "number") return x - y;
			return String(x).localeCompare(String(y), undefined, { numeric: true });
		});
		return sort.order === "asc" ? sorted : sorted.reverse();
	}, [items, sort, sortValue]);

	const onSort = (key: string) => setSort((prev) => ({ by: key, order: prev.by === key && prev.order === "asc" ? "desc" : "asc" }));

	return { rows, sort, onSort };
}
