import { ReactNode, useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import { cn } from "../../lib/cn";
import { BREAKPOINTS, useMediaQuery } from "../../hooks/useMediaQuery";
import { Button } from "./Button";
import { FilterSheet } from "./FilterSheet";

interface Props {
	/** search box (usually <SearchInput/>) - always visible */
	search?: ReactNode;
	/** <FilterChip/>s shown inline on wide screens */
	chips?: ReactNode;
	/** form shown in a bottom sheet on narrow screens; without it the chips wrap inline */
	sheet?: ReactNode;
	/** number of active filters (badge on the phone "Filters" button) */
	activeCount?: number;
	onClearAll?: () => void;
	onSheetApply?: () => void;
	sheetApplyText?: string;
	/** extra controls on the right (view switch, column picker) */
	actions?: ReactNode;
	/** where the inline chips start (default lg = 1024 px) */
	breakpoint?: "md" | "lg";
	className?: string;
}

/** Search + filter chips + "Clear all"; on phones the chips move into a filter sheet. */
export function FilterBar({
	search,
	chips,
	sheet,
	activeCount = 0,
	onClearAll,
	onSheetApply,
	sheetApplyText,
	actions,
	breakpoint = "lg",
	className,
}: Props) {
	const wide = useMediaQuery(`(min-width: ${BREAKPOINTS[breakpoint]}px)`, true);
	const [open, setOpen] = useState(false);
	const useSheet = !wide && !!sheet;

	return (
		<div className={cn("flex flex-wrap items-center gap-2", className)}>
			{search && <div className='min-w-0 flex-1 sm:max-w-xs'>{search}</div>}
			{useSheet ? (
				<>
					<Button
						variant='secondary'
						onClick={() => setOpen(true)}
						leftIcon={
							<SlidersHorizontal
								size={16}
								aria-hidden
							/>
						}
						aria-label={activeCount ? `Filters, ${activeCount} active` : "Filters"}
					>
						<span className='hidden sm:inline'>Filters</span>
						{activeCount > 0 && (
							<span className='num grid h-5 min-w-5 place-items-center rounded-full bg-primary px-1 text-[11px] font-bold text-primary-fg'>
								{activeCount}
							</span>
						)}
					</Button>
					<FilterSheet
						open={open}
						onOpenChange={setOpen}
						onReset={onClearAll}
						onApply={onSheetApply}
						applyText={sheetApplyText}
					>
						{sheet}
					</FilterSheet>
				</>
			) : (
				<>
					{chips}
					{onClearAll && activeCount > 0 && (
						<Button
							variant='ghost'
							size='sm'
							onClick={onClearAll}
						>
							Clear all
						</Button>
					)}
				</>
			)}
			{actions && <div className='ml-auto flex items-center gap-1'>{actions}</div>}
		</div>
	);
}

export default FilterBar;
