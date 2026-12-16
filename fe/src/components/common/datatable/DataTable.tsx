import { useMemo, useState } from "react";
import { DataTable as UiDataTable, DataTableColumn } from "../../ui/DataTable";
import { InlineEdit } from "../../ui/InlineEdit";
import { Pagination } from "../../ui/Pagination";
import { cn } from "../../../lib/cn";

export interface ColumnDef<T> {
	key: string;
	title: string;
	width?: string;
	sortable?: boolean;
	editable?: boolean;
	render?: (row: T) => React.ReactNode;
}

interface Props<T> {
	data: T[];
	columns: ColumnDef<T>[];
	loading?: boolean;
	page?: number;
	totalPages?: number;
	totalRecords?: number;
	pageSize?: number;
	onPageChange?: (page: number) => void;
	setPageSize?: (size: number) => void;
	sortBy?: string;
	sortOrder?: string;
	onSort?: (field: string) => void;
	selectedIds?: number[];
	onSelectionChange?: (ids: number[]) => void;
	onInlineSave?: (row: T, field: string, value: any) => Promise<void>;
	toolbar?: React.ReactNode;
	mode?: "client" | "server";
	filters?: React.ReactNode;
	/** "of 120 {recordLabel}" in the pagination */
	recordLabel?: string;
	/** text of an empty table */
	emptyText?: string;
}

/**
 * Compatibility adapter - the old DataTable API on top of components/ui/DataTable + Pagination
 * (new look, sticky header, density, accessible sorting and inline editing). Client mode sorts and
 * pages in the browser; server mode shows the page it is given. New code should use ui/DataTable or
 * ui/ResponsiveList directly.
 */
export default function DataTable<T extends { id: number | any }>({
	data,
	columns,
	page,
	totalPages,
	totalRecords,
	pageSize = 20,
	onPageChange,
	setPageSize,
	sortBy,
	sortOrder,
	onSort,
	selectedIds,
	onSelectionChange,
	onInlineSave,
	toolbar,
	mode = "server",
	filters,
	loading = false,
	recordLabel = "transactions",
	emptyText = "No Records Found",
}: Props<T>) {
	const [clientPage, setClientPage] = useState(1);
	const [clientSortBy, setClientSortBy] = useState(sortBy || "");
	const [clientSortOrder, setClientSortOrder] = useState<"asc" | "desc">(sortOrder === "desc" ? "desc" : "asc");
	const [clientPageSize, setClientPageSize] = useState(pageSize);

	const sortedData = useMemo(() => {
		if (mode !== "client" || !clientSortBy) return data;
		return [...data].sort((a: any, b: any) => {
			const order = String(a[clientSortBy] ?? "").localeCompare(String(b[clientSortBy] ?? ""), undefined, {
				numeric: true,
				sensitivity: "base",
			});
			return clientSortOrder === "asc" ? order : -order;
		});
	}, [data, clientSortBy, clientSortOrder, mode]);

	const client = mode === "client";
	const rows = client ? sortedData.slice((clientPage - 1) * clientPageSize, clientPage * clientPageSize) : data;
	const clientTotalPages = Math.ceil(sortedData.length / clientPageSize);

	const handleSort = (field: string) => {
		if (!client) {
			onSort?.(field);
			return;
		}
		if (clientSortBy === field) setClientSortOrder(clientSortOrder === "asc" ? "desc" : "asc");
		else {
			setClientSortBy(field);
			setClientSortOrder("asc");
		}
	};

	const uiColumns: DataTableColumn<T>[] = columns.map((col) => ({
		key: col.key,
		header: col.title,
		sortable: col.sortable,
		width: col.width,
		cell: (row: T) => {
			if (col.editable && onInlineSave) {
				return (
					<InlineEdit
						label={col.title}
						value={String((row as any)[col.key] ?? "")}
						onSave={(value) => onInlineSave(row, col.key, value)}
					/>
				);
			}
			return col.render ? col.render(row) : String((row as any)[col.key] ?? "");
		},
	}));

	const activeSort = client ? clientSortBy : sortBy;
	const activeOrder = client ? clientSortOrder : sortOrder === "asc" ? "asc" : "desc";

	return (
		<div className='space-y-4'>
			{toolbar}
			{filters}
			<div className={cn("overflow-hidden rounded-card border border-border bg-surface shadow-card")}>
				<UiDataTable
					columns={uiColumns}
					rows={rows}
					loading={loading}
					empty={<div className='py-8 text-center text-sm text-muted'>{loading ? "Loading..." : emptyText}</div>}
					sort={activeSort ? { by: activeSort, order: activeOrder } : undefined}
					onSort={handleSort}
					sortIndicator='text'
					maxHeight='650px'
					selection={
						selectedIds && onSelectionChange
							? { selected: selectedIds, onChange: (ids) => onSelectionChange(ids as number[]) }
							: undefined
					}
				/>
				{rows.length !== 0 && (
					<Pagination
						className='border-t border-border'
						page={page || clientPage}
						totalPages={totalPages || clientTotalPages}
						totalRecords={totalRecords || data.length}
						pageSize={client ? clientPageSize : pageSize}
						onPageChange={onPageChange || setClientPage}
						onPageSizeChange={setPageSize || setClientPageSize}
						recordLabel={recordLabel}
					/>
				)}
			</div>
		</div>
	);
}
