import { ChevronLeft, ChevronRight } from "lucide-react";
import { cn } from "../../lib/cn";

interface Props {
	page: number;
	totalPages: number;
	totalRecords: number;
	pageSize: number;
	onPageChange: (page: number) => void;
	onPageSizeChange?: (size: number) => void;
	pageSizeOptions?: number[];
	/** what is counted: "1–20 of 248 transactions" */
	recordLabel?: string;
	className?: string;
}

/** page numbers with gaps: 1 … 4 5 6 … 13 */
export function pageItems(page: number, totalPages: number): (number | "gap")[] {
	if (totalPages <= 7) return Array.from({ length: totalPages }, (_, i) => i + 1);
	const items: (number | "gap")[] = [1];
	const start = Math.max(2, page - 1);
	const end = Math.min(totalPages - 1, page + 1);
	if (start > 2) items.push("gap");
	for (let i = start; i <= end; i++) items.push(i);
	if (end < totalPages - 1) items.push("gap");
	items.push(totalPages);
	return items;
}

/** Record count, page size and page buttons. Phones get "Page 2 of 13" with previous / next only. */
export function Pagination({
	page,
	totalPages,
	totalRecords,
	pageSize,
	onPageChange,
	onPageSizeChange,
	pageSizeOptions = [10, 20, 50, 100],
	recordLabel = "records",
	className,
}: Props) {
	const start = totalRecords === 0 ? 0 : (page - 1) * pageSize + 1;
	const end = Math.min(page * pageSize, totalRecords);
	const pages = Math.max(totalPages, 1);
	const navButton =
		"grid h-10 w-10 place-items-center rounded-xl border border-border bg-surface text-fg transition hover:bg-surface-2 disabled:opacity-40 md:h-9 md:w-9";

	return (
		<div className={cn("flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm text-muted", className)}>
			<div className='flex items-center gap-3'>
				{onPageSizeChange && (
					<label className='flex items-center gap-2'>
						<span className='hidden sm:inline'>Rows</span>
						<select
							aria-label='Rows per page'
							value={pageSize}
							onChange={(e) => {
								onPageChange(1);
								onPageSizeChange(Number(e.target.value));
							}}
							className='h-9 rounded-lg border border-border bg-surface px-2 text-sm text-fg focus:border-primary focus:outline-none'
						>
							{pageSizeOptions.map((size) => (
								<option
									key={size}
									value={size}
								>
									{size}
								</option>
							))}
						</select>
					</label>
				)}
				<div className='num'>
					<span className='font-semibold text-fg'>
						{start}–{end}
					</span>{" "}
					of <span className='font-semibold text-fg'>{totalRecords}</span> {recordLabel}
				</div>
			</div>
			<nav
				aria-label='Pagination'
				className='flex items-center gap-1'
			>
				<button
					type='button'
					aria-label='Previous'
					disabled={page <= 1}
					onClick={() => onPageChange(page - 1)}
					className={navButton}
				>
					<ChevronLeft size={17} />
				</button>
				<span className='num px-2 sm:hidden'>
					Page {page} of {pages}
				</span>
				<div className='hidden items-center gap-1 sm:flex'>
					{pageItems(page, pages).map((item, i) =>
						item === "gap" ? (
							<span
								key={`gap-${i}`}
								className='px-1 text-subtle'
							>
								…
							</span>
						) : (
							<button
								key={item}
								type='button'
								aria-current={item === page ? "page" : undefined}
								onClick={() => onPageChange(item)}
								className={cn(
									"num h-9 min-w-9 rounded-xl px-2.5 text-sm font-semibold transition",
									item === page ? "bg-primary/10 text-primary" : "text-fg hover:bg-surface-2",
								)}
							>
								{item}
							</button>
						),
					)}
				</div>
				<button
					type='button'
					aria-label='Next'
					disabled={page >= pages}
					onClick={() => onPageChange(page + 1)}
					className={navButton}
				>
					<ChevronRight size={17} />
				</button>
			</nav>
		</div>
	);
}

export default Pagination;
