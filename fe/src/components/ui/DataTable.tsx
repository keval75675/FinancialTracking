import { Fragment, ReactNode } from "react";
import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";
import { cn } from "../../lib/cn";
import { Checkbox } from "./Checkbox";
import { Skeleton } from "./Skeleton";

export type SortOrder = "asc" | "desc";
export type Breakpoint = "sm" | "md" | "lg" | "xl";

export interface DataTableColumn<T> {
	key: string;
	header: ReactNode;
	/** cell content; default: String(row[key]) */
	cell?: (row: T, index: number) => ReactNode;
	align?: "left" | "right" | "center";
	sortable?: boolean;
	/** CSS width, e.g. "140px" */
	width?: string;
	/** hide the column below this breakpoint (less important columns on tablets) */
	hideBelow?: Breakpoint;
	className?: string;
	headerClassName?: string;
}

export interface DataTableSelection {
	selected: (string | number)[];
	onChange: (ids: (string | number)[]) => void;
	/** accessible name of a row checkbox, default "Select row" */
	rowLabel?: (row: any) => string;
}

export interface DataTableProps<T> {
	columns: DataTableColumn<T>[];
	rows: T[];
	getRowId?: (row: T, index: number) => string | number;
	loading?: boolean;
	/** shown when there are no rows (use <EmptyState/>) */
	empty?: ReactNode;
	sort?: { by: string; order: SortOrder };
	onSort?: (key: string) => void;
	/** "icon" arrows (default) or text arrows ↑ ↓ (kept by the legacy adapter) */
	sortIndicator?: "icon" | "text";
	selection?: DataTableSelection;
	/** last cell - usually an <ActionMenu/> */
	rowActions?: (row: T) => ReactNode;
	onRowClick?: (row: T) => void;
	rowClassName?: (row: T) => string | undefined;
	/** screen-reader caption */
	caption?: string;
	stickyHeader?: boolean;
	/** e.g. "70vh" - scrolls inside the table with a sticky header */
	maxHeight?: string;
	/** skeleton rows while loading */
	loadingRows?: number;
	className?: string;
	footer?: ReactNode;
	"data-testid"?: string;
}

const hideClass: Record<Breakpoint, string> = {
	sm: "hidden sm:table-cell",
	md: "hidden md:table-cell",
	lg: "hidden lg:table-cell",
	xl: "hidden xl:table-cell",
};
const alignClass = { left: "text-left", right: "text-right", center: "text-center" };

/**
 * Table with sorting, selection, sticky header, density (data-density) and a row menu.
 * Use <ResponsiveList/> when phones should get cards instead.
 */
export function DataTable<T>({
	columns,
	rows,
	getRowId = (row: any, index) => row?.id ?? index,
	loading,
	empty,
	sort,
	onSort,
	sortIndicator = "icon",
	selection,
	rowActions,
	onRowClick,
	rowClassName,
	caption,
	stickyHeader = true,
	maxHeight,
	loadingRows = 5,
	className,
	footer,
	...rest
}: DataTableProps<T>) {
	const ids = rows.map((row, i) => getRowId(row, i));
	const selectedOnPage = selection ? ids.filter((id) => selection.selected.includes(id)) : [];
	const allChecked = ids.length > 0 && selectedOnPage.length === ids.length;
	const someChecked = selectedOnPage.length > 0 && !allChecked;
	const colCount = columns.length + (selection ? 1 : 0) + (rowActions ? 1 : 0);

	const toggleAll = (checked: boolean) => {
		if (!selection) return;
		selection.onChange(checked ? Array.from(new Set([...selection.selected, ...ids])) : selection.selected.filter((id) => !ids.includes(id)));
	};
	const toggleRow = (id: string | number, checked: boolean) => {
		if (!selection) return;
		selection.onChange(checked ? [...selection.selected, id] : selection.selected.filter((x) => x !== id));
	};

	const sortIcon = (key: string) => {
		const active = sort?.by === key;
		if (sortIndicator === "text") return active ? (sort!.order === "asc" ? " ↑" : " ↓") : null;
		if (!active)
			return (
				<ChevronsUpDown
					size={13}
					aria-hidden
					className='opacity-40'
				/>
			);
		return sort!.order === "asc" ? (
			<ArrowUp
				size={13}
				aria-hidden
			/>
		) : (
			<ArrowDown
				size={13}
				aria-hidden
			/>
		);
	};

	return (
		<div
			className={cn("overflow-auto", className)}
			style={maxHeight ? { maxHeight } : undefined}
			data-testid={rest["data-testid"]}
		>
			<table className='w-full border-collapse text-sm'>
				{caption && <caption className='sr-only'>{caption}</caption>}
				<thead className={cn(stickyHeader && "sticky top-0 z-10", "bg-surface")}>
					<tr className='border-b border-border'>
						{selection && (
							<th className='w-12 px-4'>
								<Checkbox
									aria-label='Select all rows'
									checked={someChecked ? "indeterminate" : allChecked}
									onCheckedChange={toggleAll}
								/>
							</th>
						)}
						{columns.map((col) => {
							const active = sort?.by === col.key;
							return (
								<th
									key={col.key}
									scope='col'
									aria-sort={active ? (sort!.order === "asc" ? "ascending" : "descending") : undefined}
									style={col.width ? { width: col.width } : undefined}
									className={cn(
										"h-11 whitespace-nowrap px-4 text-xs font-semibold text-muted",
										alignClass[col.align ?? "left"],
										col.hideBelow && hideClass[col.hideBelow],
										col.headerClassName,
									)}
								>
									{col.sortable && onSort ? (
										<button
											type='button'
											onClick={() => onSort(col.key)}
											className={cn(
												"inline-flex items-center gap-1 rounded hover:text-fg",
												active && "text-fg",
												col.align === "right" && "flex-row-reverse",
											)}
										>
											{col.header}
											{sortIcon(col.key)}
										</button>
									) : (
										col.header
									)}
								</th>
							);
						})}
						{rowActions && (
							<th className='w-14 px-2'>
								<span className='sr-only'>Actions</span>
							</th>
						)}
					</tr>
				</thead>
				<tbody>
					{loading && rows.length === 0 ? (
						Array.from({ length: loadingRows }, (_, i) => (
							<tr
								key={`sk-${i}`}
								className='border-b border-border last:border-0'
							>
								<td
									colSpan={colCount}
									className='px-4 py-row-y'
								>
									{i === 0 && <span className='sr-only'>Loading...</span>}
									<Skeleton className='h-5 w-full' />
								</td>
							</tr>
						))
					) : rows.length === 0 ? (
						<tr>
							<td
								colSpan={colCount}
								className='px-4 py-6'
							>
								{empty ?? <div className='py-6 text-center text-sm text-muted'>Nothing to show</div>}
							</td>
						</tr>
					) : (
						rows.map((row, index) => {
							const id = ids[index];
							const checked = selection?.selected.includes(id) ?? false;
							return (
								<Fragment key={id}>
									<tr
										data-state={checked ? "selected" : undefined}
										onClick={onRowClick ? () => onRowClick(row) : undefined}
										className={cn(
											"border-b border-border transition last:border-0",
											checked ? "bg-primary/5" : "hover:bg-surface-2/60",
											onRowClick && "cursor-pointer",
											rowClassName?.(row),
										)}
									>
										{selection && (
											<td
												className='w-12 px-4'
												onClick={(e) => e.stopPropagation()}
											>
												<Checkbox
													aria-label={selection.rowLabel?.(row) ?? "Select row"}
													checked={checked}
													onCheckedChange={(c) => toggleRow(id, c)}
												/>
											</td>
										)}
										{columns.map((col) => (
											<td
												key={col.key}
												className={cn(
													"px-4 py-row-y align-middle text-fg",
													alignClass[col.align ?? "left"],
													col.hideBelow && hideClass[col.hideBelow],
													col.className,
												)}
											>
												{col.cell ? col.cell(row, index) : String((row as any)?.[col.key] ?? "")}
											</td>
										))}
										{rowActions && (
											<td
												className='w-14 px-2 text-right'
												onClick={(e) => e.stopPropagation()}
											>
												{rowActions(row)}
											</td>
										)}
									</tr>
								</Fragment>
							);
						})
					)}
				</tbody>
				{footer && <tfoot className='border-t border-border bg-surface-2/60 font-semibold'>{footer}</tfoot>}
			</table>
		</div>
	);
}

export default DataTable;
