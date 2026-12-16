import { KeyboardEvent, useRef } from "react";
import { cn } from "../../lib/cn";

export interface PageTab<T extends string> {
	value: T;
	label: string;
	/** small number after the label */
	count?: number;
}

interface Props<T extends string> {
	tabs: PageTab<T>[];
	value: T;
	onChange: (value: T) => void;
	/** accessible name of the tab list */
	label: string;
	className?: string;
}

/**
 * The section switch at the top of a page (Reports, Categories): a card with pill tabs that fills the
 * width on phones. The panel below is rendered by the page (one panel at a time). Arrow keys move between tabs.
 */
export function PageTabs<T extends string>({ tabs, value, onChange, label, className }: Props<T>) {
	const refs = useRef<(HTMLButtonElement | null)[]>([]);

	const onKeyDown = (e: KeyboardEvent, index: number) => {
		const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
		if (!step) return;
		e.preventDefault();
		const next = (index + step + tabs.length) % tabs.length;
		refs.current[next]?.focus();
		onChange(tabs[next].value);
	};

	return (
		<div
			role='tablist'
			aria-label={label}
			className={cn(
				"scrollbar-none flex w-full gap-1 overflow-x-auto rounded-card border border-border bg-surface p-1.5 shadow-card",
				className,
			)}
		>
			{tabs.map((tab, index) => {
				const active = tab.value === value;
				return (
					<button
						key={tab.value}
						ref={(el) => {
							refs.current[index] = el;
						}}
						type='button'
						role='tab'
						aria-selected={active}
						tabIndex={active ? 0 : -1}
						onClick={() => onChange(tab.value)}
						onKeyDown={(e) => onKeyDown(e, index)}
						className={cn(
							"inline-flex h-10 flex-1 shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-xl px-4 text-sm font-semibold transition md:flex-none",
							"focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary",
							active ? "bg-primary text-primary-fg shadow-sm" : "text-muted hover:bg-surface-2 hover:text-fg",
						)}
					>
						{tab.label}
						{tab.count !== undefined && (
							<span
								className={cn("num rounded-md px-1.5 text-[11px]", active ? "bg-black/20" : "bg-surface-2 text-muted")}
								aria-hidden
							>
								{tab.count}
							</span>
						)}
					</button>
				);
			})}
		</div>
	);
}

export default PageTabs;
