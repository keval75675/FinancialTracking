import { ReactNode } from "react";
import { cn } from "../../lib/cn";

export interface ToggleOption<T extends string> {
	value: T;
	label: ReactNode;
	/** shown as a small number after the label: "Active 3" (accessible name "Active (3)" - the visible text plus a hidden "(3)") */
	count?: number;
	icon?: ReactNode;
	/** accessible name when the label is not plain text */
	ariaLabel?: string;
	/** show only the icon below sm (the label stays the accessible name) */
	iconOnlyOnPhone?: boolean;
}

interface Props<T extends string> {
	options: ToggleOption<T>[];
	value: T;
	onChange: (value: T) => void;
	/** accessible name of the group */
	label: string;
	/** "segmented": one grey track (view switches) · "pills": separate rounded pills (status tabs) */
	variant?: "segmented" | "pills";
	size?: "sm" | "md";
	className?: string;
}

/**
 * Buttons that pick one of a few options (status tabs, Cards / List / Calendar). Each is a button with
 * aria-pressed - for filters that change the list below. Use <Tabs/> for switching panels.
 */
export function ToggleGroup<T extends string>({ options, value, onChange, label, variant = "segmented", size = "md", className }: Props<T>) {
	const segmented = variant === "segmented";
	return (
		<div
			role='group'
			aria-label={label}
			className={cn(
				"scrollbar-none flex max-w-full items-center gap-1 overflow-x-auto",
				segmented && "w-fit rounded-xl bg-surface-2 p-1",
				!segmented && "gap-2",
				className,
			)}
		>
			{options.map((option) => {
				const active = option.value === value;
				const text = typeof option.label === "string" ? option.label : undefined;
				// the name comes from the visible text ("Active" + a hidden " (3)"), so voice control users can say what they see
				const name = option.ariaLabel;
				return (
					<button
						key={option.value || "all"}
						type='button'
						aria-pressed={active}
						aria-label={name}
						title={option.iconOnlyOnPhone ? text : undefined}
						onClick={() => onChange(option.value)}
						className={cn(
							"relative inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap font-semibold transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary",
							size === "sm" ? "h-8 px-2.5 text-xs" : "h-10 px-3.5 text-[13px] md:h-9",
							segmented
								? cn("rounded-lg", active ? "bg-surface text-fg shadow-sm" : "text-muted hover:text-fg")
								: cn(
										"rounded-full border",
										active
											? "border-primary bg-primary text-primary-fg shadow-sm"
											: "border-border bg-surface text-muted hover:bg-surface-2 hover:text-fg",
									),
						)}
					>
						{option.icon}
						<span className={cn(option.iconOnlyOnPhone && option.icon && "hidden sm:inline")}>{option.label}</span>
						{option.count !== undefined && (
							<span
								aria-hidden
								className={cn(
									"num rounded-full px-1.5 text-[11px] leading-5",
									active ? (segmented ? "bg-surface-2 text-muted" : "bg-black/20 text-primary-fg") : "bg-surface-2 text-muted",
								)}
							>
								{option.count}
							</span>
						)}
						{option.count !== undefined && <span className='sr-only'>{` (${option.count})`}</span>}
					</button>
				);
			})}
		</div>
	);
}

export default ToggleGroup;
